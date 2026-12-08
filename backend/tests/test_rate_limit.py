"""Login & invitation-accept rate limiting tests (SPEC §4.5, TASKS T13)."""
from datetime import datetime, timedelta, timezone

import pytest

from app.core.config import Settings, get_settings
from app.models import Invitation, Team
from app.services import rate_limit
from app.services.rate_limit import login_limiter
from tests.conftest import make_league, make_user


class _FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = start

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


@pytest.fixture
def clock():
    c = _FakeClock()
    login_limiter.clock = c
    return c


@pytest.fixture
def users(db_session):
    league_a = make_league(db_session, name="RL League A", slug="rl-league-a")
    league_b = make_league(db_session, name="RL League B", slug="rl-league-b")
    alice = make_user(
        db_session, email="alice@rl.test", role="admin", league_id=league_a.id, password="CorrectPassword1!",
    )
    bob = make_user(
        db_session, email="bob@rl.test", role="user", league_id=league_a.id, password="BobPassword1!",
    )
    team_b = Team(league_id=league_b.id, name="RL Team B")
    db_session.add(team_b)
    db_session.flush()
    inv_b = Invitation(
        league_id=league_b.id,
        team_id=team_b.id,
        player_id=None,
        role="power",
        token="rl-invite-token",
        created_by_user_id=alice.id,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
    )
    db_session.add(inv_b)
    db_session.commit()
    return {"alice": alice, "bob": bob, "invite_token": inv_b.token}


def test_ten_failures_lock_out_even_correct_password_and_unlock_after_15_min(
    client, users, clock,
) -> None:
    for _ in range(10):
        resp = client.post("/api/v1/auth/login", json={"email": "alice@rl.test", "password": "wrong"})
        assert resp.status_code == 401

    # 11th attempt with the CORRECT password is still blocked with 429 + Retry-After.
    locked = client.post(
        "/api/v1/auth/login", json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
    )
    assert locked.status_code == 429
    assert locked.json()["code"] == "rate_limited"
    assert "Retry-After" in locked.headers
    retry_after = int(locked.headers["Retry-After"])
    assert 1 <= retry_after <= 900

    # Still locked just before 15 minutes pass.
    clock.advance(899)
    still_locked = client.post(
        "/api/v1/auth/login", json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
    )
    assert still_locked.status_code == 429

    # Advancing to 15 minutes (900s) clears the window -> login succeeds.
    clock.advance(1)
    ok = client.post(
        "/api/v1/auth/login", json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
    )
    assert ok.status_code == 200
    assert "access_token" in ok.json()


def test_successful_login_after_nine_failures_resets_counter(client, users, clock) -> None:
    for _ in range(9):
        resp = client.post("/api/v1/auth/login", json={"email": "alice@rl.test", "password": "wrong"})
        assert resp.status_code == 401

    ok = client.post(
        "/api/v1/auth/login", json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
    )
    assert ok.status_code == 200

    # Counter was cleared: 9 more failures still return 401 (not locked).
    for _ in range(9):
        resp = client.post("/api/v1/auth/login", json={"email": "alice@rl.test", "password": "wrong"})
        assert resp.status_code == 401

    # 10th failure hits the threshold, so the next attempt is 429.
    assert client.post(
        "/api/v1/auth/login", json={"email": "alice@rl.test", "password": "wrong"},
    ).status_code == 401
    assert client.post(
        "/api/v1/auth/login", json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
    ).status_code == 429


def test_email_case_insensitive_and_isolated_per_account(client, users, clock) -> None:
    variants = ["alice@rl.test", "ALICE@RL.TEST", "Alice@Rl.Test"]
    for i in range(10):
        resp = client.post("/api/v1/auth/login", json={"email": variants[i % len(variants)], "password": "wrong"})
        assert resp.status_code == 401

    # Upper-case variant is locked too.
    assert client.post(
        "/api/v1/auth/login", json={"email": "ALICE@RL.TEST", "password": "CorrectPassword1!"},
    ).status_code == 429

    # Account B is completely unaffected.
    bob_ok = client.post(
        "/api/v1/auth/login", json={"email": "bob@rl.test", "password": "BobPassword1!"},
    )
    assert bob_ok.status_code == 200


def test_invitation_accept_existing_account_shares_login_rate_limit(client, users, clock) -> None:
    token = users["invite_token"]
    # 6 failures via /auth/login + 4 failures via /invitations/{token}/accept = 10 total.
    for _ in range(6):
        resp = client.post("/api/v1/auth/login", json={"email": "alice@rl.test", "password": "wrong"})
        assert resp.status_code == 401

    for _ in range(4):
        resp = client.post(
            f"/api/v1/invitations/{token}/accept",
            json={"email": "Alice@RL.test", "password": "wrong"},
        )
        assert resp.status_code == 401

    # Next invitation accept (even with the correct password) returns 429 rate_limited + Retry-After.
    locked = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
    )
    assert locked.status_code == 429
    assert locked.json()["code"] == "rate_limited"
    assert int(locked.headers["Retry-After"]) >= 1

    # After 15 minutes, accepting with the right password succeeds.
    clock.advance(900)
    ok = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
    )
    assert ok.status_code == 200


def test_ip_rate_limit_disabled_by_default_and_active_when_trust_xff_true(
    client, users, clock, monkeypatch,
) -> None:
    xff = {"X-Forwarded-For": "203.0.113.42, 10.0.0.1"}

    # Default RATE_LIMIT_TRUST_XFF=False: 55 failures across distinct emails never trigger IP 429.
    assert get_settings().RATE_LIMIT_TRUST_XFF is False
    for i in range(55):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": f"nobody-{i}@rl.test", "password": "wrong"},
            headers=xff,
        )
        assert resp.status_code == 401

    # Enable RATE_LIMIT_TRUST_XFF=True: 50 failures from the same XFF IP lock out the 51st attempt.
    login_limiter.reset()
    login_limiter.clock = clock
    base = get_settings()
    trust_settings = Settings(
        DATABASE_URL=base.DATABASE_URL,
        JWT_SECRET=base.JWT_SECRET,
        RATE_LIMIT_TRUST_XFF=True,
    )
    monkeypatch.setattr(rate_limit, "get_settings", lambda: trust_settings)

    for i in range(50):
        resp = client.post(
            "/api/v1/auth/login",
            json={"email": f"spray-{i}@rl.test", "password": "wrong"},
            headers=xff,
        )
        assert resp.status_code == 401

    locked_51 = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
        headers=xff,
    )
    assert locked_51.status_code == 429
    assert locked_51.json()["code"] == "rate_limited"
    assert int(locked_51.headers["Retry-After"]) >= 1

    # Different IP is unaffected.
    other_ip_ok = client.post(
        "/api/v1/auth/login",
        json={"email": "alice@rl.test", "password": "CorrectPassword1!"},
        headers={"X-Forwarded-For": "198.51.100.99"},
    )
    assert other_ip_ok.status_code == 200
