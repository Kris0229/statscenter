"""T38: users.token_version — a password change ends every access token
already handed out, at once (not up to 15 minutes later).

Access tokens carry the version in their `tv` claim; get_current_user
compares it with the users row it already reads. Tokens without the claim
count as version 0. change-password bumps the version and answers 200 with a
new access token for the device that made the change."""
import secrets
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager

import pytest
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import _create_token, create_access_token, hash_password
from app.main import app as fastapi_app
from app.api import auth as auth_api
from app.api import invitations as invitations_api
from app.models import Invitation, League, Player, Team, User
from app.services import refresh_tokens
from app.services.memberships import add_membership
from tests.conftest import auth_headers, make_league, make_user

CSRF = {"X-Requested-With": "statscenter"}
OLD = "OldPassword1!"
NEW = "BrandNewPass2!"
NEWER = "EvenNewerPass3!"
ME = "/api/v1/me"


def _claims(access_token: str) -> dict:
    return jwt.decode(access_token, get_settings().JWT_SECRET, algorithms=["HS256"])


def _bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}", **CSRF}


def _login(client: TestClient, email: str, password: str = OLD, **extra):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password, **extra})


def _device(email: str, password: str = OLD) -> tuple[TestClient, str]:
    """A separate browser (own cookie jar), logged in; returns its access token."""
    device = TestClient(fastapi_app)
    resp = _login(device, email, password)
    assert resp.status_code == 200, resp.text
    return device, resp.json()["access_token"]


def _change(device: TestClient, token: str, current: str = OLD, new: str = NEW):
    return device.post(
        "/api/v1/auth/change-password",
        json={"current_password": current, "new_password": new}, headers=_bearer(token),
    )


def _assert_token_rejected(client: TestClient, token: str) -> None:
    resp = client.get(ME, headers=_bearer(token))
    assert resp.status_code == 401, resp.text
    # Same code and message as any other bad token, so the client runs its usual refresh.
    assert resp.json() == {"detail": "invalid or expired token", "code": "invalid_token"}


@pytest.fixture
def league(db_session):
    return make_league(db_session, name="TV League", slug="tv-league")


@pytest.fixture
def account(db_session, league):
    user = make_user(db_session, email="tv@x.test", role="admin", league_id=league.id, password=OLD)
    db_session.commit()
    return user


# --- the check itself -----------------------------------------------------------


def test_other_devices_access_tokens_stop_at_once(client, db_session, account) -> None:
    phone, phone_token = _device("tv@x.test")
    laptop, laptop_token = _device("tv@x.test")
    assert phone.get(ME, headers=_bearer(phone_token)).status_code == 200

    resp = _change(laptop, laptop_token)
    assert resp.status_code == 200, resp.text

    # The phone's access token is refused right away, and it can't refresh.
    _assert_token_rejected(phone, phone_token)
    assert phone.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401
    db_session.refresh(account)
    assert account.token_version == 1


def test_this_device_gets_a_new_token_and_its_old_one_ends(client, db_session, account) -> None:
    laptop, old_token = _device("tv@x.test")
    resp = _change(laptop, old_token)
    assert resp.status_code == 200, resp.text
    new_token = resp.json()["access_token"]

    assert _claims(new_token)["tv"] == 1
    assert _claims(new_token)["league_id"] == account.league_id
    me = laptop.get(ME, headers=_bearer(new_token))  # next request: no 401, no re-login
    assert me.status_code == 200 and me.json()["role"] == "admin"
    _assert_token_rejected(laptop, old_token)  # the token used for the change is outdated too

    # This device's refresh token keeps working, and hands out the new version.
    refreshed = laptop.post("/api/v1/auth/refresh", headers=CSRF)
    assert refreshed.status_code == 200, refreshed.text
    assert _claims(refreshed.json()["access_token"])["tv"] == 1
    assert laptop.get(ME, headers=_bearer(refreshed.json()["access_token"])).status_code == 200


def test_two_changes_in_a_row(client, db_session, account) -> None:
    laptop, token0 = _device("tv@x.test")
    token1 = _change(laptop, token0).json()["access_token"]
    second = _change(laptop, token1, current=NEW, new=NEWER)
    assert second.status_code == 200, second.text
    token2 = second.json()["access_token"]

    assert _claims(token2)["tv"] == 2
    _assert_token_rejected(laptop, token0)
    _assert_token_rejected(laptop, token1)
    assert laptop.get(ME, headers=_bearer(token2)).status_code == 200
    assert _login(client, "tv@x.test", NEWER).status_code == 200


def test_failed_change_does_not_bump_the_version(client, db_session, account) -> None:
    laptop, token = _device("tv@x.test")
    assert _change(laptop, token, current="wrong-one").status_code == 400
    assert _change(laptop, token, new=OLD).status_code == 422
    db_session.refresh(account)
    assert account.token_version == 0
    assert laptop.get(ME, headers=_bearer(token)).status_code == 200


def _token_without_claim(user: User) -> str:
    """An access token as signed before T38: no `tv` claim."""
    return _create_token(
        user_id=user.id, role=user.role, league_id=user.league_id,
        ttl_seconds=900, token_type="access",
    )


def test_tokens_without_the_claim_count_as_version_0(client, db_session, account) -> None:
    legacy = _token_without_claim(account)
    assert "tv" not in _claims(legacy)
    # Signed in before the deploy: still works while the account is at version 0.
    assert client.get(ME, headers=_bearer(legacy)).status_code == 200

    account.token_version = 1
    db_session.commit()
    _assert_token_rejected(client, legacy)


@pytest.mark.parametrize("bad", ["0", None, True, 1.0, -1])
def test_a_malformed_claim_is_rejected(client, db_session, account, bad) -> None:
    token = _create_token(
        user_id=account.id, role=account.role, league_id=account.league_id,
        ttl_seconds=900, token_type="access", extra_claims={"tv": bad},
    )
    _assert_token_rejected(client, token)


def test_a_token_from_a_newer_version_is_rejected_too(client, db_session, account) -> None:
    ahead = create_access_token(
        user_id=account.id, role="admin", league_id=account.league_id, token_version=5,
    )
    _assert_token_rejected(client, ahead)


def test_public_and_anonymous_endpoints_are_unaffected(client, db_session, account) -> None:
    account.token_version = 7
    db_session.commit()
    assert client.get("/api/v1/health").status_code == 200
    assert client.get("/api/v1/public/leagues/tv-league").status_code == 404  # not public: 404, never 401


# --- every place that hands out an access token carries the current version --------


def test_every_issuer_carries_the_current_version(client, db_session, league, account) -> None:
    other_league = make_league(db_session, name="TV League 2", slug="tv-league-2")
    add_membership(db_session, account.id, other_league.id, "user")
    account.token_version = 3  # not 0, so "left out" and "current" differ
    db_session.commit()

    device = TestClient(fastapi_app)
    login = _login(device, "tv@x.test")
    assert login.status_code == 200, login.text
    assert _claims(login.json()["access_token"])["tv"] == 3

    refreshed = device.post("/api/v1/auth/refresh", headers=CSRF)
    assert refreshed.status_code == 200, refreshed.text
    assert _claims(refreshed.json()["access_token"])["tv"] == 3

    switched = device.post(
        "/api/v1/auth/switch-league", json={"league_id": other_league.id},
        headers=_bearer(refreshed.json()["access_token"]),
    )
    assert switched.status_code == 200, switched.text
    assert _claims(switched.json()["access_token"])["tv"] == 3
    assert _claims(switched.json()["access_token"])["league_id"] == other_league.id
    assert device.get(ME, headers=_bearer(switched.json()["access_token"])).status_code == 200

    changed = _change(device, switched.json()["access_token"])
    assert changed.status_code == 200, changed.text
    after = _claims(changed.json()["access_token"])
    assert after["tv"] == 4
    assert after["league_id"] == other_league.id  # stays in the league it was switched to


def _team_with_player(db_session, league: League) -> Player:
    team = Team(league_id=league.id, name="TV Tigers")
    db_session.add(team)
    db_session.flush()
    player = Player(league_id=league.id, team_id=team.id, name="TV Batter", number=7)
    db_session.add(player)
    db_session.commit()
    return player


def test_accepting_an_invitation_carries_the_version(client, db_session, league, account) -> None:
    joining_league = make_league(db_session, name="TV Join", slug="tv-join")
    admin = make_user(db_session, email="admin@tv-join.test", role="admin", league_id=joining_league.id)
    first = _team_with_player(db_session, joining_league)
    account.token_version = 2
    db_session.commit()

    # An existing account joining: its current version.
    inv = client.post(f"/api/v1/players/{first.id}/invitations", headers=auth_headers(admin))
    assert inv.status_code == 201, inv.text
    ok = client.post(f"/api/v1/invitations/{inv.json()['token']}/accept", json={"email": "tv@x.test", "password": OLD})
    assert ok.status_code == 200, ok.text
    assert _claims(ok.json()["access_token"])["tv"] == 2
    assert client.get(ME, headers=_bearer(ok.json()["access_token"])).status_code == 200

    # A brand-new account: version 0.
    second = Player(league_id=joining_league.id, team_id=first.team_id, name="TV Rookie", number=8)
    db_session.add(second)
    db_session.commit()
    inv2 = client.post(f"/api/v1/players/{second.id}/invitations", headers=auth_headers(admin))
    new = client.post(
        f"/api/v1/invitations/{inv2.json()['token']}/accept",
        json={"email": "rookie@tv.test", "password": "RookiePass1!", "display_name": "新人"},
    )
    assert new.status_code == 200, new.text
    assert _claims(new.json()["access_token"])["tv"] == 0
    assert client.get(ME, headers=_bearer(new.json()["access_token"])).status_code == 200


def test_super_admin(client, db_session) -> None:
    make_user(db_session, email="root@tv.test", role="super_admin", league_id=None, password=OLD)
    db_session.commit()
    phone, phone_token = _device("root@tv.test")
    laptop, laptop_token = _device("root@tv.test")
    assert _claims(laptop_token)["tv"] == 0

    resp = _change(laptop, laptop_token)
    assert resp.status_code == 200, resp.text
    claims = _claims(resp.json()["access_token"])
    assert (claims["tv"], claims["league_id"], claims["role"]) == (1, None, "super_admin")
    me = laptop.get(ME, headers=_bearer(resp.json()["access_token"]))
    assert me.status_code == 200 and me.json()["role"] == "super_admin"
    _assert_token_rejected(phone, phone_token)
    _assert_token_rejected(laptop, laptop_token)


def test_change_in_one_league_ends_tokens_for_every_league(client, db_session, league, account) -> None:
    other_league = make_league(db_session, name="TV League 3", slug="tv-league-3")
    add_membership(db_session, account.id, other_league.id, "power")
    db_session.commit()
    phone, _ = _device("tv@x.test")
    phone_other = _login(phone, "tv@x.test", league_id=other_league.id).json()["access_token"]
    laptop, laptop_token = _device("tv@x.test")

    assert _change(laptop, laptop_token).status_code == 200
    # The version belongs to the account, not to a league.
    _assert_token_rejected(phone, phone_other)


# --- concurrency: real connections, committed rows ---------------------------------


@contextmanager
def _committed_account(db_engine, suffix: str) -> Iterator[str]:
    """A committed league + admin account so separate connections see it;
    everything is deleted afterwards."""
    email = f"race-{suffix}@tv.test"
    with Session(bind=db_engine) as s:
        league = League(name=f"TV Race {suffix}", slug=f"tv-race-{suffix}")
        s.add(league)
        s.flush()
        user = User(email=email, role="admin", league_id=league.id, password_hash=hash_password(OLD),
                    display_name="並發帳號")
        s.add(user)
        s.flush()
        add_membership(s, user.id, league.id, "admin")
        s.commit()
        league_id, user_id = league.id, user.id
    try:
        yield email
    finally:
        with db_engine.begin() as conn:
            conn.execute(text("DELETE FROM refresh_tokens WHERE user_id = :u"), {"u": user_id})
            conn.execute(text("DELETE FROM league_memberships WHERE user_id = :u"), {"u": user_id})
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})
            conn.execute(text("DELETE FROM leagues WHERE id = :l"), {"l": league_id})


def _version(db_engine, email: str) -> int:
    with db_engine.connect() as conn:
        return conn.execute(text("SELECT token_version FROM users WHERE email = :e"), {"e": email}).scalar_one()


def _live_tokens(db_engine, email: str) -> int:
    with db_engine.connect() as conn:
        return conn.execute(text(
            "SELECT count(*) FROM refresh_tokens r JOIN users u ON u.id = r.user_id"
            " WHERE u.email = :e AND r.revoked_at IS NULL"), {"e": email}).scalar_one()


def _pause_after(monkeypatch, module, name: str, seconds: float = 0.8) -> threading.Event:
    """Make module.name sleep (holding its transaction's locks) the first time
    it runs; the returned event is set once it has started sleeping."""
    original = getattr(module, name)
    started = threading.Event()

    def paused(*args, **kwargs):
        result = original(*args, **kwargs)
        if not started.is_set():
            started.set()
            time.sleep(seconds)
        return result

    monkeypatch.setattr(module, name, paused)
    return started


def _in_thread(fn) -> tuple[threading.Thread, list]:
    out: list = []
    thread = threading.Thread(target=lambda: out.append(fn()))
    thread.start()
    return thread, out


def test_refresh_during_a_password_change_is_refused(db_engine, migrated_schema, monkeypatch) -> None:
    """The change has revoked the other sessions but not committed yet when the
    phone refreshes: the phone waits, then is refused — it must not end up
    with a fresh refresh token that escaped the revocation."""
    with _committed_account(db_engine, "a") as email:
        phone, _ = _device(email)
        laptop, laptop_token = _device(email)
        paused = _pause_after(monkeypatch, refresh_tokens, "revoke_user_tokens")

        change_thread, change_out = _in_thread(lambda: _change(laptop, laptop_token))
        assert paused.wait(10)
        refresh = phone.post("/api/v1/auth/refresh", headers=CSRF)
        change_thread.join(30)

        assert change_out[0].status_code == 200, change_out[0].text
        assert refresh.status_code == 401, refresh.text
        assert _version(db_engine, email) == 1
        assert _live_tokens(db_engine, email) == 1  # only the laptop's session is left


def test_password_change_during_a_refresh_still_ends_it(db_engine, migrated_schema, monkeypatch) -> None:
    """The phone's refresh is under way (new refresh token not committed yet)
    when the laptop changes the password: the change waits for the refresh,
    then revokes the token the refresh just handed out."""
    with _committed_account(db_engine, "b") as email:
        phone, _ = _device(email)
        laptop, laptop_token = _device(email)
        paused = _pause_after(monkeypatch, refresh_tokens, "rotate")

        refresh_thread, refresh_out = _in_thread(lambda: phone.post("/api/v1/auth/refresh", headers=CSRF))
        assert paused.wait(10)
        change = _change(laptop, laptop_token)
        refresh_thread.join(30)

        assert refresh_out[0].status_code == 200, refresh_out[0].text  # it went first
        assert change.status_code == 200, change.text
        # …but what it got no longer works.
        _assert_token_rejected(phone, refresh_out[0].json()["access_token"])
        assert phone.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401
        assert _live_tokens(db_engine, email) == 1


def test_login_with_the_old_password_during_a_change(db_engine, migrated_schema, monkeypatch) -> None:
    with _committed_account(db_engine, "c") as email:
        laptop, laptop_token = _device(email)
        paused = _pause_after(monkeypatch, refresh_tokens, "revoke_user_tokens")

        change_thread, change_out = _in_thread(lambda: _change(laptop, laptop_token))
        assert paused.wait(10)
        login = _login(TestClient(fastapi_app), email, OLD)
        change_thread.join(30)

        assert change_out[0].status_code == 200
        assert login.status_code == 401  # waited for the change, then saw the new password
        assert _live_tokens(db_engine, email) == 1


def test_two_changes_at_the_same_time(db_engine, migrated_schema) -> None:
    with _committed_account(db_engine, "d") as email:
        a, a_token = _device(email)
        b, b_token = _device(email)
        barrier = threading.Barrier(2)

        def change(device, token, new):
            barrier.wait()
            return _change(device, token, new=new)

        ta, out_a = _in_thread(lambda: change(a, a_token, NEW))
        tb, out_b = _in_thread(lambda: change(b, b_token, NEWER))
        ta.join(30)
        tb.join(30)

        statuses = sorted([out_a[0].status_code, out_b[0].status_code])
        # One wins; the other then finds the current password changed (or its
        # token outdated) instead of overwriting it.
        assert statuses[0] == 200 and statuses[1] in (400, 401), (out_a[0].text, out_b[0].text)
        assert _version(db_engine, email) == 1
        winner = out_a[0] if out_a[0].status_code == 200 else out_b[0]
        assert TestClient(fastapi_app).get(ME, headers=_bearer(winner.json()["access_token"])).status_code == 200


# --- review T38-1 / must-fix 1: nothing is read from the ORM after commit -------------
#
# commit releases the FOR SHARE lock and expires the ORM objects; reading
# user.token_version afterwards re-SELECTs it without the lock and could pick
# up a password change made in between. Each test runs another device's real
# password change right after the endpoint commits (set_refresh_cookie runs
# between commit and the response) and checks that the token handed out still
# carries the version read under the lock — so the very next request is refused.


@contextmanager
def _committed_world(db_engine, suffix: str) -> Iterator[dict]:
    """A committed account in two leagues, plus a team/player in the second
    league with a pending invitation for that player. All deleted afterwards."""
    email = f"post-commit-{suffix}@tv.test"
    with Session(bind=db_engine) as s:
        first = League(name=f"TV PC {suffix} 1", slug=f"tv-pc-{suffix}-1")
        second = League(name=f"TV PC {suffix} 2", slug=f"tv-pc-{suffix}-2")
        s.add_all([first, second])
        s.flush()
        user = User(email=email, role="admin", league_id=first.id, password_hash=hash_password(OLD),
                    display_name="提交後帳號")
        s.add(user)
        s.flush()
        add_membership(s, user.id, first.id, "admin")
        team = Team(league_id=second.id, name="提交後隊")
        s.add(team)
        s.flush()
        player = Player(league_id=second.id, team_id=team.id, name="提交後球員", number=11)
        s.add(player)
        s.flush()
        invitation = Invitation(
            league_id=second.id, team_id=team.id, player_id=player.id, role="user",
            token=secrets.token_urlsafe(24), created_by_user_id=user.id,
            expires_at=datetime.now(timezone.utc) + timedelta(days=1),
        )
        s.add(invitation)
        s.commit()
        ids = {"user": user.id, "leagues": [first.id, second.id], "team": team.id, "player": player.id}
        world = {"email": email, "first": first.id, "second": second.id, "invite": invitation.token}
    try:
        yield world
    finally:
        with db_engine.begin() as conn:
            conn.execute(text("DELETE FROM invitations WHERE league_id = ANY(:l)"), {"l": ids["leagues"]})
            conn.execute(text("DELETE FROM players WHERE id = :p"), {"p": ids["player"]})
            conn.execute(text("DELETE FROM teams WHERE id = :t"), {"t": ids["team"]})
            conn.execute(text("DELETE FROM refresh_tokens WHERE user_id = :u"), {"u": ids["user"]})
            conn.execute(text("DELETE FROM league_memberships WHERE user_id = :u"), {"u": ids["user"]})
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": ids["user"]})
            conn.execute(text("DELETE FROM leagues WHERE id = ANY(:l)"), {"l": ids["leagues"]})


def _change_right_after_commit(monkeypatch, module, laptop: TestClient, laptop_token: str) -> list:
    """The next time `module` sets the refresh cookie (after its commit, before
    it signs the access token), the laptop changes the password for real."""
    original = module.set_refresh_cookie
    changes: list = []

    def hooked(response, raw_token):
        if not changes:
            changes.append(_change(laptop, laptop_token))
        return original(response, raw_token)

    monkeypatch.setattr(module, "set_refresh_cookie", hooked)
    return changes


def _assert_issued_before_the_change(issued: str, changes: list) -> None:
    assert changes and changes[0].status_code == 200, changes and changes[0].text
    assert _claims(issued)["tv"] == 0  # the version read under the lock, not the new one
    _assert_token_rejected(TestClient(fastapi_app), issued)


def test_login_signs_the_version_read_before_commit(db_engine, migrated_schema, monkeypatch) -> None:
    with _committed_world(db_engine, "login") as w:
        laptop, laptop_token = _device(w["email"])
        changes = _change_right_after_commit(monkeypatch, auth_api, laptop, laptop_token)
        resp = _login(TestClient(fastapi_app), w["email"], OLD)
        assert resp.status_code == 200, resp.text
        _assert_issued_before_the_change(resp.json()["access_token"], changes)


def test_refresh_signs_the_version_read_before_commit(db_engine, migrated_schema, monkeypatch) -> None:
    with _committed_world(db_engine, "refresh") as w:
        phone, _ = _device(w["email"])
        laptop, laptop_token = _device(w["email"])
        changes = _change_right_after_commit(monkeypatch, auth_api, laptop, laptop_token)
        resp = phone.post("/api/v1/auth/refresh", headers=CSRF)
        assert resp.status_code == 200, resp.text
        _assert_issued_before_the_change(resp.json()["access_token"], changes)
        assert phone.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401  # revoked by the change


def test_switch_league_signs_the_version_read_before_commit(db_engine, migrated_schema, monkeypatch) -> None:
    with _committed_world(db_engine, "switch") as w:
        with Session(bind=db_engine) as s:
            add_membership(s, s.query(User).filter_by(email=w["email"]).one().id, w["second"], "user")
            s.commit()
        phone, phone_token = _device(w["email"])
        laptop, laptop_token = _device(w["email"])
        changes = _change_right_after_commit(monkeypatch, auth_api, laptop, laptop_token)
        resp = phone.post("/api/v1/auth/switch-league", json={"league_id": w["second"]}, headers=_bearer(phone_token))
        assert resp.status_code == 200, resp.text
        assert resp.json()["active_league_id"] == w["second"]
        _assert_issued_before_the_change(resp.json()["access_token"], changes)


def test_accept_invitation_signs_the_version_read_before_commit(db_engine, migrated_schema, monkeypatch) -> None:
    with _committed_world(db_engine, "accept") as w:
        laptop, laptop_token = _device(w["email"])
        changes = _change_right_after_commit(monkeypatch, invitations_api, laptop, laptop_token)
        resp = TestClient(fastapi_app).post(
            f"/api/v1/invitations/{w['invite']}/accept", json={"email": w["email"], "password": OLD},
        )
        assert resp.status_code == 200, resp.text
        _assert_issued_before_the_change(resp.json()["access_token"], changes)
