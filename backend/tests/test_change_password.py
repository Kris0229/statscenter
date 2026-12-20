"""T36: POST /auth/change-password — change your own (account-level) password."""
import logging

from fastapi.testclient import TestClient
import pytest

from app.core.security import verify_password
from app.main import app as fastapi_app
from app.models import User
from app.services.rate_limit import login_limiter
from tests.conftest import auth_headers, make_league, make_user

URL = "/api/v1/auth/change-password"
CSRF = {"X-Requested-With": "statscenter"}
OLD = "OldPassword1!"
NEW = "BrandNewPass2!"


class _FakeClock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def league(db_session):
    return make_league(db_session, name="PW League", slug="pw-league")


@pytest.fixture
def account(db_session, league):
    user = make_user(db_session, email="pw@x.test", role="admin", league_id=league.id, password=OLD)
    db_session.commit()
    return user


def _login(client, email: str, password: str = OLD, **extra):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password, **extra})


def _device(email: str, password: str = OLD) -> tuple[TestClient, dict[str, str]]:
    """A separate browser: its own cookie jar, logged in, with its bearer header."""
    device = TestClient(fastapi_app)
    resp = _login(device, email, password)
    assert resp.status_code == 200, resp.text
    return device, {"Authorization": f"Bearer {resp.json()['access_token']}", **CSRF}


def _change(client, headers, current: str = OLD, new: str = NEW):
    return client.post(URL, json={"current_password": current, "new_password": new}, headers=headers)


def test_success_changes_the_password(client, account) -> None:
    device, headers = _device("pw@x.test")
    resp = _change(device, headers)
    assert resp.status_code == 200, resp.text

    assert _login(client, "pw@x.test", OLD).status_code == 401
    assert _login(client, "pw@x.test", NEW).status_code == 200


def test_wrong_current_password_is_400_without_details(client, db_session, account) -> None:
    resp = _change(client, {**auth_headers(account), **CSRF}, current="not-it")
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == "invalid_current_password"
    assert "not-it" not in resp.text and NEW not in resp.text
    db_session.refresh(account)
    assert verify_password(OLD, account.password_hash)


@pytest.mark.parametrize("new", ["", OLD])
def test_new_password_rules(client, db_session, account, new) -> None:
    resp = _change(client, {**auth_headers(account), **CSRF}, new=new)
    assert resp.status_code == 422
    assert resp.json()["code"] == ("password_blank" if new == "" else "password_unchanged")
    db_session.refresh(account)
    assert verify_password(OLD, account.password_hash)


def test_same_password_check_does_not_bypass_the_current_password_check(client, account) -> None:
    # A wrong current password is reported as such even when new == current guess,
    # so the "must differ" rule can't be used to probe the real password.
    resp = _change(client, {**auth_headers(account), **CSRF}, current="guess", new="guess")
    assert (resp.status_code, resp.json()["code"]) == (400, "invalid_current_password")


def test_requires_login_and_csrf_header(client, account) -> None:
    assert _change(client, CSRF).status_code == 401
    assert _change(client, auth_headers(account)).status_code == 403


def test_other_devices_are_logged_out_this_one_stays(client, account) -> None:
    phone, phone_headers = _device("pw@x.test")
    laptop, laptop_headers = _device("pw@x.test")

    assert _change(laptop, laptop_headers).status_code == 200

    # The other device's refresh token no longer works…
    assert phone.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401
    # …this one's still does, and keeps rotating.
    first = laptop.post("/api/v1/auth/refresh", headers=CSRF)
    assert first.status_code == 200, first.text
    assert laptop.post("/api/v1/auth/refresh", headers=CSRF).status_code == 200
    del phone_headers, client


def test_without_a_refresh_cookie_every_session_is_revoked(client, account) -> None:
    phone, _ = _device("pw@x.test")
    assert _change(client, {**auth_headers(account), **CSRF}).status_code == 200
    assert phone.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401


def test_someone_elses_cookie_is_not_kept(client, db_session, league, account) -> None:
    other = make_user(db_session, email="other@x.test", role="user", league_id=league.id, password=OLD)
    db_session.commit()
    others_device, _ = _device("other@x.test")
    mine, _ = _device("pw@x.test")

    # Present the other account's cookie while authenticated as `account`.
    cookie = others_device.cookies.get("sc_refresh")
    client.cookies.set("sc_refresh", cookie)
    assert _change(client, {**auth_headers(account), **CSRF}).status_code == 200

    assert mine.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401
    # The other account's session is untouched.
    assert others_device.post("/api/v1/auth/refresh", headers=CSRF).status_code == 200
    del other


def test_wrong_current_passwords_share_the_login_rate_limit(client, account) -> None:
    login_limiter.clock = _FakeClock()
    headers = {**auth_headers(account), **CSRF}
    for _ in range(10):
        assert _change(client, headers, current="wrong").status_code == 400

    blocked = _change(client, headers)  # even the right password is blocked now
    assert blocked.status_code == 429
    assert blocked.json()["code"] == "rate_limited"
    assert int(blocked.headers["Retry-After"]) >= 1
    # Same bucket as login.
    assert _login(client, "pw@x.test").status_code == 429

    login_limiter.clock.now += 15 * 60 + 1
    assert _change(client, headers).status_code == 200


def test_failed_logins_also_block_change_password(client, account) -> None:
    login_limiter.clock = _FakeClock()
    for _ in range(10):
        assert _login(client, "pw@x.test", "wrong").status_code == 401
    assert _change(client, {**auth_headers(account), **CSRF}).status_code == 429


@pytest.mark.parametrize("role", ["super_admin", "admin", "power", "user"])
def test_every_role_can_change_its_own_password(client, db_session, league, role) -> None:
    user = make_user(
        db_session, email=f"{role}@x.test", role=role,
        league_id=None if role == "super_admin" else league.id, password=OLD,
    )
    db_session.commit()
    device, headers = _device(user.email)
    assert _change(device, headers).status_code == 200
    assert _login(client, user.email, NEW).status_code == 200


def test_password_is_per_account_across_leagues(client, db_session, league) -> None:
    from app.services.memberships import add_membership

    other_league = make_league(db_session, name="PW League 2", slug="pw-league-2")
    user = make_user(db_session, email="multi@x.test", role="user", league_id=league.id, password=OLD)
    add_membership(db_session, user.id, other_league.id, "power")
    db_session.commit()

    device, headers = _device("multi@x.test")  # logged into the first league
    assert _change(device, headers).status_code == 200

    # One password for the account: the new one works for the other league too.
    resp = _login(client, "multi@x.test", NEW, league_id=other_league.id)
    assert resp.status_code == 200, resp.text
    assert resp.json()["active_league_id"] == other_league.id
    assert _login(client, "multi@x.test", OLD, league_id=other_league.id).status_code == 401
    assert db_session.query(User).filter(User.email == "multi@x.test").count() == 1


def test_passwords_never_reach_the_logs(client, account, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    headers = {**auth_headers(account), **CSRF}
    _change(client, headers, current="WrongGuess9!")
    _change(client, headers)
    for secret in ("WrongGuess9!", OLD, NEW):
        assert secret not in caplog.text
