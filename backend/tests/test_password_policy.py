"""T37: New passwords must be >= 8 characters, not all whitespace, and <= 72 UTF-8 bytes.

Applies to every "set new password" entry point:
  1. POST /api/v1/auth/change-password (new_password only)
  2. POST /api/v1/invitations/{token}/accept (new account branch only)
  3. POST /api/v1/teams/{team_id}/captain-account
  4. POST /api/v1/players/{player_id}/account
  5. POST /api/v1/admin/leagues/{league_id}/admins
  6. app.db.bootstrap_superadmin.bootstrap_superadmin

Must NOT affect:
  - POST /api/v1/auth/login (legacy short or >72-byte passwords still log in)
  - POST /api/v1/auth/change-password current_password (legacy short or >72-byte
    passwords can be exchanged for a compliant new password)
  - POST /api/v1/invitations/{token}/accept for an existing account (verifies
    the existing password, never applies new-password rules)
"""
import json
from types import SimpleNamespace

import pytest

from app.core import security
from app.core.security import hash_password, verify_password
from app.db import bootstrap_superadmin as bootstrap_mod
from app.models import Player, Team, User
from app.services.memberships import add_membership
from app.services.rate_limit import login_limiter
from tests.conftest import auth_headers, make_league, make_user

CSRF = {"X-Requested-With": "statscenter"}

BLANK_PASSWORDS = ["", " ", "       ", "        ", "\t\n\r     ", "\u3000" * 8]
SHORT_PASSWORDS = ["a", "1234567", "  ab   "]  # 7 chars with spaces is still too short
TOO_LONG_PASSWORDS = [
    "a" * 73,  # 73 ASCII bytes
    "中" * 24 + "a",  # 73 UTF-8 bytes (24*3 + 1)
    "中" * 25,  # 75 UTF-8 bytes
]
VALID_PASSWORDS = [
    "12345678",  # 8 digits only (no complexity requirement)
    "abcdefgh",  # 8 lowercase letters only
    "一二三四五六七八",  # 8 CJK characters (24 bytes)
    "  abcde ",  # 8 chars with leading/trailing spaces (kept verbatim)
    "a" * 72,  # exact 72 ASCII bytes
    "中" * 24,  # exact 72 UTF-8 bytes (24*3)
]

ALL_BAD_CASES = (
    [(p, "password_too_short") for p in SHORT_PASSWORDS]
    + [(p, "password_blank") for p in BLANK_PASSWORDS]
    + [(p, "password_too_long") for p in TOO_LONG_PASSWORDS]
    + [("abcd\x00efgh", "password_invalid_char"), ("abcd\ud800efgh", "password_invalid_char")]
)


def _post_json(client, url: str, body: dict, headers: dict[str, str] | None = None):
    """Send JSON with ensure_ascii=True so lone surrogates (e.g. \\ud800) are
    transmitted as valid JSON escapes rather than failing in httpx's UTF-8 encoder."""
    raw = json.dumps(body, ensure_ascii=True).encode("ascii")
    merged = {"Content-Type": "application/json", **(headers or {})}
    return client.post(url, content=raw, headers=merged)


def _setup_league_and_team(db_session, slug: str):
    league = make_league(db_session, name=f"Policy {slug}", slug=slug)
    admin = make_user(db_session, email=f"admin@{slug}.test", role="admin", league_id=league.id)
    team = Team(league_id=league.id, name="Tigers")
    db_session.add(team)
    db_session.flush()
    player = Player(league_id=league.id, team_id=team.id, name="Batter", number=7)
    db_session.add(player)
    db_session.commit()
    return league, admin, team, player


# ---------------------------------------------------------------------------
# 1. POST /api/v1/auth/change-password
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("bad", "expected_code"), ALL_BAD_CASES)
def test_change_password_rejects_bad_new_password(client, db_session, bad: str, expected_code: str) -> None:
    league = make_league(db_session, name="CP Bad", slug="cp-bad")
    user = make_user(db_session, email="cp-bad@x.test", role="user", league_id=league.id, password="OldPassword1!")
    db_session.commit()

    resp = _post_json(
        client,
        "/api/v1/auth/change-password",
        {"current_password": "OldPassword1!", "new_password": bad},
        headers={**auth_headers(user), **CSRF},
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == expected_code
    db_session.refresh(user)
    assert verify_password("OldPassword1!", user.password_hash)


@pytest.mark.parametrize("good", VALID_PASSWORDS)
def test_change_password_accepts_valid_new_password_verbatim(client, db_session, good: str) -> None:
    league = make_league(db_session, name="CP Good", slug="cp-good")
    user = make_user(db_session, email="cp-good@x.test", role="user", league_id=league.id, password="OldPassword1!")
    db_session.commit()

    resp = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "OldPassword1!", "new_password": good},
        headers={**auth_headers(user), **CSRF},
    )
    assert resp.status_code == 200, resp.text
    # Must match verbatim (leading/trailing spaces are NOT stripped).
    assert client.post("/api/v1/auth/login", json={"email": "cp-good@x.test", "password": good}).status_code == 200
    if good != good.strip():
        assert (
            client.post("/api/v1/auth/login", json={"email": "cp-good@x.test", "password": good.strip()}).status_code
            == 401
        )


def test_change_password_checks_current_password_before_new_password_policy(client, db_session) -> None:
    league = make_league(db_session, name="CP Order", slug="cp-order")
    user = make_user(db_session, email="cp-order@x.test", role="user", league_id=league.id, password="OldPassword1!")
    db_session.commit()

    # Even with an invalid new_password (short or overlong), wrong current_password must fail 400 first.
    for invalid_new in ("123", "a" * 73):
        resp = client.post(
            "/api/v1/auth/change-password",
            json={"current_password": "wrong", "new_password": invalid_new},
            headers={**auth_headers(user), **CSRF},
        )
        assert (resp.status_code, resp.json()["code"]) == (400, "invalid_current_password")


# ---------------------------------------------------------------------------
# 2. POST /api/v1/invitations/{token}/accept (new account)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("bad", "expected_code"), ALL_BAD_CASES)
def test_invite_accept_new_account_rejects_bad_password(client, db_session, bad: str, expected_code: str) -> None:
    _, admin, _, player = _setup_league_and_team(db_session, "inv-bad")
    inv = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    assert inv.status_code == 201
    token = inv.json()["token"]

    resp = _post_json(
        client,
        f"/api/v1/invitations/{token}/accept",
        {"email": "newbie@inv-bad.test", "password": bad, "display_name": "Newbie"},
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == expected_code
    assert db_session.query(User).filter(User.email == "newbie@inv-bad.test").one_or_none() is None


@pytest.mark.parametrize("good", VALID_PASSWORDS)
def test_invite_accept_new_account_accepts_valid_password_verbatim(client, db_session, good: str) -> None:
    _, admin, _, player = _setup_league_and_team(db_session, "inv-good")
    inv = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    assert inv.status_code == 201
    token = inv.json()["token"]

    resp = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "newbie@inv-good.test", "password": good, "display_name": "Newbie"},
    )
    assert resp.status_code == 200, resp.text
    assert client.post("/api/v1/auth/login", json={"email": "newbie@inv-good.test", "password": good}).status_code == 200
    if good != good.strip():
        assert (
            client.post("/api/v1/auth/login", json={"email": "newbie@inv-good.test", "password": good.strip()}).status_code
            == 401
        )


# ---------------------------------------------------------------------------
# 3. POST /api/v1/teams/{team_id}/captain-account
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("bad", "expected_code"), ALL_BAD_CASES)
def test_captain_account_rejects_bad_password(client, db_session, bad: str, expected_code: str) -> None:
    _, admin, team, _ = _setup_league_and_team(db_session, "cap-bad")

    resp = _post_json(
        client,
        f"/api/v1/teams/{team.id}/captain-account",
        {"email": "cap@cap-bad.test", "password": bad, "display_name": "Captain"},
        headers=auth_headers(admin),
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == expected_code
    assert db_session.query(User).filter(User.email == "cap@cap-bad.test").one_or_none() is None


@pytest.mark.parametrize("good", VALID_PASSWORDS)
def test_captain_account_accepts_valid_password_verbatim(client, db_session, good: str) -> None:
    _, admin, team, _ = _setup_league_and_team(db_session, "cap-good")

    resp = client.post(
        f"/api/v1/teams/{team.id}/captain-account",
        json={"email": "cap@cap-good.test", "password": good, "display_name": "Captain"},
        headers=auth_headers(admin),
    )
    assert resp.status_code == 201, resp.text
    assert client.post("/api/v1/auth/login", json={"email": "cap@cap-good.test", "password": good}).status_code == 200
    if good != good.strip():
        assert (
            client.post("/api/v1/auth/login", json={"email": "cap@cap-good.test", "password": good.strip()}).status_code
            == 401
        )


# ---------------------------------------------------------------------------
# 4. POST /api/v1/players/{player_id}/account
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("bad", "expected_code"), ALL_BAD_CASES)
def test_player_account_rejects_bad_password(client, db_session, bad: str, expected_code: str) -> None:
    _, admin, _, player = _setup_league_and_team(db_session, "ply-bad")

    resp = _post_json(
        client,
        f"/api/v1/players/{player.id}/account",
        {"email": "ply@ply-bad.test", "password": bad},
        headers=auth_headers(admin),
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == expected_code
    assert db_session.query(User).filter(User.email == "ply@ply-bad.test").one_or_none() is None


@pytest.mark.parametrize("good", VALID_PASSWORDS)
def test_player_account_accepts_valid_password_verbatim(client, db_session, good: str) -> None:
    _, admin, _, player = _setup_league_and_team(db_session, "ply-good")

    resp = client.post(
        f"/api/v1/players/{player.id}/account",
        json={"email": "ply@ply-good.test", "password": good},
        headers=auth_headers(admin),
    )
    assert resp.status_code == 201, resp.text
    assert client.post("/api/v1/auth/login", json={"email": "ply@ply-good.test", "password": good}).status_code == 200
    if good != good.strip():
        assert (
            client.post("/api/v1/auth/login", json={"email": "ply@ply-good.test", "password": good.strip()}).status_code
            == 401
        )


# ---------------------------------------------------------------------------
# 5. POST /api/v1/admin/leagues/{league_id}/admins
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(("bad", "expected_code"), ALL_BAD_CASES)
def test_bootstrap_league_admin_rejects_bad_password(client, db_session, bad: str, expected_code: str) -> None:
    sa = make_user(db_session, email="sa@adm-bad.test", role="super_admin", league_id=None)
    league = make_league(db_session, name="Adm Bad", slug="adm-bad")
    db_session.commit()

    resp = _post_json(
        client,
        f"/api/v1/admin/leagues/{league.id}/admins",
        {"email": "newadmin@adm-bad.test", "display_name": "Admin", "password": bad},
        headers=auth_headers(sa),
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == expected_code
    assert db_session.query(User).filter(User.email == "newadmin@adm-bad.test").one_or_none() is None


@pytest.mark.parametrize("good", VALID_PASSWORDS)
def test_bootstrap_league_admin_accepts_valid_password_verbatim(client, db_session, good: str) -> None:
    sa = make_user(db_session, email="sa@adm-good.test", role="super_admin", league_id=None)
    league = make_league(db_session, name="Adm Good", slug="adm-good")
    db_session.commit()

    resp = client.post(
        f"/api/v1/admin/leagues/{league.id}/admins",
        json={"email": "newadmin@adm-good.test", "display_name": "Admin", "password": good},
        headers=auth_headers(sa),
    )
    assert resp.status_code == 201, resp.text
    assert client.post("/api/v1/auth/login", json={"email": "newadmin@adm-good.test", "password": good}).status_code == 200
    if good != good.strip():
        assert (
            client.post(
                "/api/v1/auth/login", json={"email": "newadmin@adm-good.test", "password": good.strip()},
            ).status_code
            == 401
        )


# ---------------------------------------------------------------------------
# 6. CLI bootstrap_superadmin
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bad", ["1234567", "        ", "a" * 73, "中" * 24 + "a", "abcd\x00efgh", "abcd\ud800efgh"],
)
def test_bootstrap_superadmin_cli_rejects_bad_password_for_new_account(
    monkeypatch, db_session, bad: str,
) -> None:
    monkeypatch.setattr(
        bootstrap_mod,
        "get_settings",
        lambda: SimpleNamespace(SUPERADMIN_EMAIL="sa-cli-new@x.test", SUPERADMIN_PASSWORD=bad),
    )
    monkeypatch.setattr(bootstrap_mod, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    with pytest.raises(SystemExit):
        bootstrap_mod.bootstrap_superadmin()


def test_bootstrap_superadmin_cli_is_noop_when_account_already_exists(monkeypatch, db_session) -> None:
    existing = make_user(db_session, email="sa-cli-exists@x.test", role="super_admin", league_id=None, password="123")
    db_session.commit()
    monkeypatch.setattr(
        bootstrap_mod,
        "get_settings",
        lambda: SimpleNamespace(SUPERADMIN_EMAIL="sa-cli-exists@x.test", SUPERADMIN_PASSWORD="123"),
    )
    monkeypatch.setattr(bootstrap_mod, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)

    result = bootstrap_mod.bootstrap_superadmin()
    assert result.id == existing.id


# ---------------------------------------------------------------------------
# NUL / lone-surrogate handling & invite email/rate-limit rules (T37 審查 1 & 2)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_pw", ["abcd\x00efgh", "abcd\ud800efgh", "\ud800"])
def test_invalid_char_password_never_returns_500_on_verification_paths(
    client, db_session, bad_pw: str,
) -> None:
    league_a, _, _, _ = _setup_league_and_team(db_session, "invch-a")
    user = make_user(db_session, email="invch@x.test", role="user", league_id=league_a.id, password="ValidPass1!")
    _, admin_b, _, player_b = _setup_league_and_team(db_session, "invch-b")
    inv = client.post(f"/api/v1/players/{player_b.id}/invitations", headers=auth_headers(admin_b))
    assert inv.status_code == 201
    token = inv.json()["token"]
    db_session.commit()

    assert verify_password(bad_pw, user.password_hash) is False

    # 1. Login with NUL or lone surrogate -> 401 (not 500)
    login_resp = _post_json(client, "/api/v1/auth/login", {"email": "invch@x.test", "password": bad_pw})
    assert (login_resp.status_code, login_resp.json()["code"]) == (401, "invalid_credentials")

    # 2. change-password current_password with NUL or lone surrogate -> 400 (not 500)
    cp_resp = _post_json(
        client,
        "/api/v1/auth/change-password",
        {"current_password": bad_pw, "new_password": "BrandNewPass1!"},
        headers={**auth_headers(user), **CSRF},
    )
    assert (cp_resp.status_code, cp_resp.json()["code"]) == (400, "invalid_current_password")

    # 3. Invitation accept for existing account with NUL or lone surrogate -> 401 (not 500)
    inv_resp = _post_json(
        client,
        f"/api/v1/invitations/{token}/accept",
        {"email": "invch@x.test", "password": bad_pw},
    )
    assert (inv_resp.status_code, inv_resp.json()["code"]) == (401, "invalid_credentials")


def test_invite_new_account_invalid_password_is_rate_limited_and_success_does_not_clear_failures(
    client, db_session,
) -> None:
    class _Clock:
        now = 2000.0

        def __call__(self) -> float:
            return self.now

    login_limiter.clock = _Clock()

    _, admin, _, player = _setup_league_and_team(db_session, "inv-rl")
    inv = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    assert inv.status_code == 201
    token = inv.json()["token"]

    # Normal user making 2 typos is not locked out and succeeds on the 3rd try.
    for _ in range(2):
        r = client.post(
            f"/api/v1/invitations/{token}/accept",
            json={"email": "normal@inv-rl.test", "password": "short"},
        )
        assert (r.status_code, r.json()["code"]) == (422, "password_too_short")

    # Probing the same unregistered email 10 times triggers 429 rate_limited on the 11th attempt.
    for _ in range(10):
        r = client.post(
            f"/api/v1/invitations/{token}/accept",
            json={"email": "probe@inv-rl.test", "password": "1"},
        )
        assert (r.status_code, r.json()["code"]) == (422, "password_too_short")

    blocked = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "probe@inv-rl.test", "password": "ValidPass1!"},
    )
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1

    # The normal user (2 earlier failures) can still join immediately…
    ok = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "normal@inv-rl.test", "password": "ValidPass1!"},
    )
    assert ok.status_code == 200, ok.text

    # …and creating the new account did NOT clear those 2 failures (8 more wrong
    # logins reach the 10-failure threshold, so the next attempt returns 429).
    for _ in range(8):
        r = client.post("/api/v1/auth/login", json={"email": "normal@inv-rl.test", "password": "wrong"})
        assert r.status_code == 401
    locked = client.post("/api/v1/auth/login", json={"email": "normal@inv-rl.test", "password": "ValidPass1!"})
    assert (locked.status_code, locked.json()["code"]) == (429, "rate_limited")


def test_whitespace_padded_existing_email_uses_existing_branch_and_cannot_reset_rate_limit(
    client, db_session,
) -> None:
    """Regression for T37 Review 2: passing ' victim@x ' to invite-accept must
    route to the existing-account branch (requiring the real password) and must
    never create a duplicate padded user or clear the victim's failure count."""
    league_a = make_league(db_session, name="Victim A", slug="victim-a")
    make_user(db_session, email="victim@x.test", role="user", league_id=league_a.id, password="RealPassword1!")
    _, admin_b, _, player_b = _setup_league_and_team(db_session, "victim-b")
    inv = client.post(f"/api/v1/players/{player_b.id}/invitations", headers=auth_headers(admin_b))
    assert inv.status_code == 201
    token = inv.json()["token"]
    db_session.commit()

    # 9 wrong login attempts (just below the 10-attempt lockout).
    for _ in range(9):
        r = client.post("/api/v1/auth/login", json={"email": "victim@x.test", "password": "wrong"})
        assert r.status_code == 401

    # Attacker tries whitespace-padded victim email on invitation accept with a random compliant password.
    attack = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": " victim@x.test ", "password": "AttackerPass1!"},
    )
    assert (attack.status_code, attack.json()["code"]) == (401, "invalid_credentials")
    assert db_session.query(User).filter(User.email == " victim@x.test ").one_or_none() is None

    # The 10th failure above now locks out the victim's email (count was NOT cleared).
    locked = client.post("/api/v1/auth/login", json={"email": "victim@x.test", "password": "RealPassword1!"})
    assert (locked.status_code, locked.json()["code"]) == (429, "rate_limited")


def test_account_creation_endpoints_strip_email_whitespace(client, db_session, monkeypatch) -> None:
    _, admin, team, player = _setup_league_and_team(db_session, "strip-a")
    player2 = Player(league_id=team.league_id, team_id=team.id, name="Batter 2", number=8)
    db_session.add(player2)
    db_session.commit()

    # 1. Invitation accept (new account)
    inv = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    assert inv.status_code == 201
    r_inv = client.post(
        f"/api/v1/invitations/{inv.json()['token']}/accept",
        json={"email": "  inv-trim@x.test  ", "password": "ValidPass1!"},
    )
    assert r_inv.status_code == 200, r_inv.text
    assert db_session.query(User).filter(User.email == "inv-trim@x.test").one_or_none() is not None
    assert db_session.query(User).filter(User.email == "  inv-trim@x.test  ").one_or_none() is None

    # 2. Captain account
    r_cap = client.post(
        f"/api/v1/teams/{team.id}/captain-account",
        json={"email": "  cap-trim@x.test  ", "password": "ValidPass1!", "display_name": "Cap"},
        headers=auth_headers(admin),
    )
    assert r_cap.status_code == 201, r_cap.text
    assert r_cap.json()["email"] == "cap-trim@x.test"

    # 3. Player account
    r_ply = client.post(
        f"/api/v1/players/{player2.id}/account",
        json={"email": "  ply-trim@x.test  ", "password": "ValidPass1!"},
        headers=auth_headers(admin),
    )
    assert r_ply.status_code == 201, r_ply.text
    assert r_ply.json()["email"] == "ply-trim@x.test"

    # 4. Bootstrap league admin
    sa = make_user(db_session, email="sa-strip@x.test", role="super_admin", league_id=None)
    db_session.commit()
    r_adm = client.post(
        f"/api/v1/admin/leagues/{team.league_id}/admins",
        json={"email": "  adm-trim@x.test  ", "display_name": "Adm", "password": "ValidPass1!"},
        headers=auth_headers(sa),
    )
    assert r_adm.status_code == 201, r_adm.text
    assert r_adm.json()["email"] == "adm-trim@x.test"

    # 5. CLI bootstrap_superadmin
    monkeypatch.setattr(
        bootstrap_mod,
        "get_settings",
        lambda: SimpleNamespace(SUPERADMIN_EMAIL="  sa-cli-trim@x.test  ", SUPERADMIN_PASSWORD="ValidPass1!"),
    )
    monkeypatch.setattr(bootstrap_mod, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    created_sa = bootstrap_mod.bootstrap_superadmin()
    assert created_sa.email == "sa-cli-trim@x.test"


def test_legacy_padded_email_account_still_logs_in_and_cannot_be_shadowed(client, db_session) -> None:
    """If the DB already has a legacy account with leading/trailing whitespace
    in email, login still works verbatim and account creation / invite accept
    recognizes it instead of creating a new shadowing account."""
    league_a = make_league(db_session, name="Padded A", slug="padded-a")
    legacy = make_user(
        db_session, email=" legacy-ws@x.test", role="user", league_id=league_a.id, password="LegacyPass1!",
    )
    _, admin_b, team_b, player_b = _setup_league_and_team(db_session, "padded-b")
    sa = make_user(db_session, email="sa-padded@x.test", role="super_admin", league_id=None)
    db_session.commit()

    # 1. Legacy login with verbatim padded email still works.
    assert (
        client.post("/api/v1/auth/login", json={"email": " legacy-ws@x.test", "password": "LegacyPass1!"}).status_code
        == 200
    )

    # 2. Direct account creation cannot shadow the legacy account with a stripped copy.
    r_cap = client.post(
        f"/api/v1/teams/{team_b.id}/captain-account",
        json={"email": "legacy-ws@x.test", "password": "AnotherPass1!", "display_name": "Shadow"},
        headers=auth_headers(admin_b),
    )
    assert r_cap.status_code == 409

    r_adm = client.post(
        f"/api/v1/admin/leagues/{team_b.league_id}/admins",
        json={"email": "legacy-ws@x.test", "display_name": "Shadow", "password": "AnotherPass1!"},
        headers=auth_headers(sa),
    )
    assert r_adm.status_code == 409

    # 3. Invite accept with stripped email routes to the legacy account (wrong pw -> 401, right pw -> 200).
    inv = client.post(f"/api/v1/players/{player_b.id}/invitations", headers=auth_headers(admin_b))
    assert inv.status_code == 201
    token = inv.json()["token"]

    r_wrong = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "legacy-ws@x.test", "password": "WrongPassword1!"},
    )
    assert (r_wrong.status_code, r_wrong.json()["code"]) == (401, "invalid_credentials")

    r_ok = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "legacy-ws@x.test", "password": "LegacyPass1!"},
    )
    assert r_ok.status_code == 200, r_ok.text
    db_session.refresh(player_b)
    assert player_b.user_id == legacy.id
    assert db_session.query(User).filter(User.email == "legacy-ws@x.test").one_or_none() is None


# ---------------------------------------------------------------------------
# Non-impact guarantees: legacy short & >72-byte passwords keep working
# ---------------------------------------------------------------------------


def test_legacy_short_password_can_login_and_change_to_compliant_password(client, db_session) -> None:
    league = make_league(db_session, name="Legacy", slug="legacy-short")
    legacy = make_user(db_session, email="legacy@x.test", role="user", league_id=league.id, password="1234")
    db_session.commit()

    # 1. Login with legacy 4-char password still succeeds.
    login_resp = client.post("/api/v1/auth/login", json={"email": "legacy@x.test", "password": "1234"})
    assert login_resp.status_code == 200, login_resp.text
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}", **CSRF}

    # 2. Trying to change to a 7-char password is rejected.
    short_resp = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "1234", "new_password": "1234567"},
        headers=headers,
    )
    assert short_resp.status_code == 422
    assert short_resp.json()["code"] == "password_too_short"

    # 3. Changing from legacy 4-char password to a compliant 8-char password succeeds.
    ok_resp = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": "1234", "new_password": "newpass8"},
        headers=headers,
    )
    assert ok_resp.status_code == 200, ok_resp.text
    assert client.post("/api/v1/auth/login", json={"email": "legacy@x.test", "password": "1234"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "legacy@x.test", "password": "newpass8"}).status_code == 200
    del legacy


def test_existing_account_with_legacy_short_password_can_accept_invitation(client, db_session) -> None:
    league_a = make_league(db_session, name="Legacy A", slug="legacy-a")
    make_user(db_session, email="legacy-multi@x.test", role="user", league_id=league_a.id, password="1234")

    _, admin_b, _, player_b = _setup_league_and_team(db_session, "legacy-b")
    inv = client.post(f"/api/v1/players/{player_b.id}/invitations", headers=auth_headers(admin_b))
    assert inv.status_code == 201
    token = inv.json()["token"]

    # Wrong short password for an existing account must return 401 invalid_credentials (NOT 422 password_too_short).
    wrong = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "legacy-multi@x.test", "password": "9999"},
    )
    assert wrong.status_code == 401
    assert wrong.json()["code"] == "invalid_credentials"

    # Correct short password for an existing account succeeds without hitting the 8-char rule.
    ok = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": "legacy-multi@x.test", "password": "1234"},
    )
    assert ok.status_code == 200, ok.text


@pytest.mark.parametrize(
    "legacy_overlong",
    [
        "a" * 72 + "EXTRA_TAIL",  # 82 ASCII bytes
        "a" + "中" * 25,  # 76 UTF-8 bytes (72nd byte splits a 3-byte CJK char)
    ],
)
def test_legacy_overlong_password_can_login_accept_invite_and_change_password(
    client, db_session, legacy_overlong: str,
) -> None:
    # Produce a genuine pre-T37 hash via passlib CryptContext.hash(str) directly,
    # bypassing _bcrypt_secret truncation.
    league_a = make_league(db_session, name="Overlong A", slug="overlong-a")
    legacy_hash = security._pwd_context.hash(legacy_overlong)
    user = User(
        league_id=league_a.id,
        email="overlong@x.test",
        password_hash=legacy_hash,
        display_name="Overlong",
        role="user",
    )
    db_session.add(user)
    db_session.flush()
    add_membership(db_session, user.id, league_a.id, "user")
    db_session.commit()

    # 1. Login with the legacy >72-byte password still succeeds.
    login_resp = client.post("/api/v1/auth/login", json={"email": "overlong@x.test", "password": legacy_overlong})
    assert login_resp.status_code == 200, login_resp.text
    headers = {"Authorization": f"Bearer {login_resp.json()['access_token']}", **CSRF}

    # 2. Existing account with >72-byte password can still accept an invitation to another league.
    _, admin_b, _, player_b = _setup_league_and_team(db_session, "overlong-b")
    inv = client.post(f"/api/v1/players/{player_b.id}/invitations", headers=auth_headers(admin_b))
    assert inv.status_code == 201
    inv_resp = client.post(
        f"/api/v1/invitations/{inv.json()['token']}/accept",
        json={"email": "overlong@x.test", "password": legacy_overlong},
    )
    assert inv_resp.status_code == 200, inv_resp.text

    # 3. Trying to change to another >72-byte password is rejected.
    bad_change = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": legacy_overlong, "new_password": "b" * 73},
        headers=headers,
    )
    assert bad_change.status_code == 422
    assert bad_change.json()["code"] == "password_too_long"

    # 4. Changing from the legacy >72-byte password to a compliant password succeeds.
    ok_change = client.post(
        "/api/v1/auth/change-password",
        json={"current_password": legacy_overlong, "new_password": "Compliant8!"},
        headers=headers,
    )
    assert ok_change.status_code == 200, ok_change.text
    assert client.post("/api/v1/auth/login", json={"email": "overlong@x.test", "password": "Compliant8!"}).status_code == 200
    assert (
        client.post("/api/v1/auth/login", json={"email": "overlong@x.test", "password": legacy_overlong}).status_code
        == 401
    )
    del user


def test_verify_password_caps_at_72_bytes_for_strict_bcrypt_compatibility(monkeypatch) -> None:
    """Even if a future bcrypt upgrade raises ValueError on >72-byte inputs,
    verify_password must pass at most 72 UTF-8 bytes and match legacy hashes."""
    ascii_long = "a" * 72 + "EXTRA"
    cjk_split = "a" + "中" * 25  # 76 bytes; byte 72 cuts mid-character
    ascii_hash = hash_password(ascii_long)
    cjk_hash = hash_password(cjk_split)

    real_ctx = security._pwd_context

    class _StrictBcryptProxy:
        def verify(self, secret, hashed):
            raw = secret.encode("utf-8") if isinstance(secret, str) else secret
            if len(raw) > 72:
                raise ValueError("password cannot be longer than 72 bytes")
            return real_ctx.verify(secret, hashed)

    monkeypatch.setattr(security, "_pwd_context", _StrictBcryptProxy())

    assert verify_password(ascii_long, ascii_hash) is True
    assert verify_password("b" * 80, ascii_hash) is False
    assert verify_password(cjk_split, cjk_hash) is True
    assert verify_password("b" + "中" * 25, cjk_hash) is False
