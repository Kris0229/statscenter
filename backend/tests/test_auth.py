import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import decode_token, hash_password
from app.db.session import get_db
from app.main import app as fastapi_app
from app.models import League, LeagueMembership, RefreshToken, User
from app.services.memberships import add_membership
from app.services.refresh_tokens import hash_token
from tests.conftest import auth_headers, make_league, make_user

CSRF = {"X-Requested-With": "statscenter"}


def test_login_success_returns_tokens_with_correct_claims(client, db_session) -> None:
    league = make_league(db_session, name="Login League", slug="login-league")
    user = make_user(
        db_session, email="admin@login-league.test", role="admin",
        league_id=league.id, password="CorrectHorse1!",
    )

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@login-league.test", "password": "CorrectHorse1!"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"

    access_claims = decode_token(body["access_token"], expected_type="access")
    assert access_claims["sub"] == str(user.id)
    assert access_claims["role"] == "admin"
    assert access_claims["league_id"] == league.id

    # T12: the refresh token is an httpOnly cookie, never in the body.
    assert "refresh_token" not in body
    assert resp.cookies.get("sc_refresh")


def test_login_wrong_password_rejected(client, db_session) -> None:
    league = make_league(db_session, name="Bad PW League", slug="bad-pw-league")
    make_user(
        db_session, email="user@bad-pw-league.test", role="user",
        league_id=league.id, password="RightPass1!",
    )

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "user@bad-pw-league.test", "password": "WrongPass1!"},
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_credentials"


def test_login_unknown_email_rejected(client) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@nowhere.test", "password": "whatever"},
    )
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_credentials"


def test_refresh_issues_new_access_token(client, db_session) -> None:
    league = make_league(db_session, name="Refresh League", slug="refresh-league")
    make_user(
        db_session, email="admin@refresh-league.test", role="admin",
        league_id=league.id, password="RefreshMe1!",
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@refresh-league.test", "password": "RefreshMe1!"},
    )
    assert login_resp.status_code == 200

    # T12: cookie-only (the TestClient keeps sc_refresh from login) + CSRF header.
    resp = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert resp.status_code == 200
    new_access_token = resp.json()["access_token"]
    decode_token(new_access_token, expected_type="access")  # doesn't raise


def test_refresh_rejects_an_access_token(client, db_session) -> None:
    league = make_league(db_session, name="Refresh Reject League", slug="refresh-reject")
    make_user(
        db_session, email="admin@refresh-reject.test", role="admin",
        league_id=league.id, password="RefreshMe1!",
    )
    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@refresh-reject.test", "password": "RefreshMe1!"},
    )
    access_token = login_resp.json()["access_token"]

    # T12: an access JWT placed in the refresh cookie is not a refresh token.
    client.cookies.clear()
    client.cookies.set("sc_refresh", access_token)
    resp = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert resp.status_code == 401


def test_protected_endpoint_requires_auth(client) -> None:
    resp = client.get("/api/v1/admin/leagues")
    assert resp.status_code == 401


def test_me_includes_league_name_for_a_league_scoped_user(client, db_session) -> None:
    league = make_league(db_session, name="Me League", slug="me-league")
    admin = make_user(
        db_session, email="admin@me-league.test", role="admin", league_id=league.id,
    )

    resp = client.get("/api/v1/me", headers=auth_headers(admin))
    assert resp.status_code == 200
    body = resp.json()
    assert body["league_id"] == league.id
    assert body["league_name"] == "Me League"


def test_me_has_no_league_name_for_super_admin(client, db_session) -> None:
    super_admin = make_user(
        db_session, email="super@me-league.test", role="super_admin", league_id=None,
    )

    resp = client.get("/api/v1/me", headers=auth_headers(super_admin))
    assert resp.status_code == 200
    body = resp.json()
    assert body["league_id"] is None
    assert body["league_name"] is None


# --- T12: refresh cookie, rotation, logout, switch-league (SPEC §3.4, §4.3) ---

PASSWORD = "CookiePass1!"


def _login(client, email: str, **extra):
    resp = client.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD, **extra})
    assert resp.status_code == 200, resp.text
    return resp


def _set_cookie_header(resp) -> str:
    headers = [h for h in resp.headers.get_list("set-cookie") if h.startswith("sc_refresh=")]
    assert len(headers) == 1, headers
    return headers[0]


def _use_cookie(client, value: str) -> None:
    client.cookies.clear()
    client.cookies.set("sc_refresh", value)


@pytest.fixture
def cookie_user(db_session):
    league = make_league(db_session, name="Cookie League", slug="cookie-league")
    user = make_user(
        db_session, email="cookie@x.test", role="admin", league_id=league.id, password=PASSWORD,
    )
    db_session.commit()
    return {"league": league, "user": user}


def test_login_sets_httponly_refresh_cookie_and_no_body_token(client, cookie_user) -> None:
    resp = _login(client, "cookie@x.test")
    assert "refresh_token" not in resp.json()
    header = _set_cookie_header(resp)
    lowered = header.lower()
    assert "httponly" in lowered
    assert "path=/api/v1/auth" in lowered
    assert f"max-age={get_settings().JWT_REFRESH_TTL}" in lowered
    assert "samesite=lax" in lowered
    assert "secure" not in lowered.replace("samesite", "")


def test_cookie_attributes_follow_settings(client, cookie_user, monkeypatch) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "COOKIE_SECURE", True)
    monkeypatch.setattr(settings, "COOKIE_SAMESITE", "none")
    header = _set_cookie_header(_login(client, "cookie@x.test")).lower()
    assert "; secure" in header
    assert "samesite=none" in header


def test_refresh_rotates_cookie_and_needs_csrf_header_and_cookie(client, cookie_user) -> None:
    first = _login(client, "cookie@x.test").cookies.get("sc_refresh")

    assert client.post("/api/v1/auth/refresh").status_code == 403  # no X-Requested-With
    assert client.post("/api/v1/auth/refresh", headers={"X-Requested-With": "nope"}).status_code == 403

    resp = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert resp.status_code == 200
    claims = decode_token(resp.json()["access_token"], expected_type="access")
    assert claims["league_id"] == cookie_user["league"].id
    second = resp.cookies.get("sc_refresh")
    assert second and second != first

    client.cookies.clear()
    no_cookie = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert no_cookie.status_code == 401
    assert no_cookie.json()["code"] == "invalid_token"


def test_reusing_rotated_cookie_after_grace_revokes_family(client, db_session, cookie_user) -> None:
    old = _login(client, "cookie@x.test").cookies.get("sc_refresh")
    new = client.post("/api/v1/auth/refresh", headers=CSRF).cookies.get("sc_refresh")

    # push the old token's rotation past the 10 s grace window
    db_session.execute(
        text("UPDATE refresh_tokens SET rotated_at = :t WHERE token_hash = :h"),
        {"t": datetime.now(timezone.utc) - timedelta(seconds=30), "h": hash_token(old)},
    )
    db_session.flush()

    _use_cookie(client, old)
    reused = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert reused.status_code == 401
    assert 'sc_refresh=""' in _set_cookie_header(reused) or "max-age=0" in _set_cookie_header(reused).lower()

    _use_cookie(client, new)
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401


def test_logout_revokes_and_clears_cookie_and_is_idempotent(client, cookie_user) -> None:
    cookie = _login(client, "cookie@x.test").cookies.get("sc_refresh")
    assert client.post("/api/v1/auth/logout").status_code == 403  # CSRF header required

    resp = client.post("/api/v1/auth/logout", headers=CSRF)
    assert resp.status_code == 204
    assert "max-age=0" in _set_cookie_header(resp).lower()

    _use_cookie(client, cookie)
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401

    client.cookies.clear()
    assert client.post("/api/v1/auth/logout", headers=CSRF).status_code == 204
    _use_cookie(client, "not-a-real-token")
    assert client.post("/api/v1/auth/logout", headers=CSRF).status_code == 204


def test_switch_league(client, db_session, cookie_user) -> None:
    league_a, user = cookie_user["league"], cookie_user["user"]
    league_b = make_league(db_session, name="Cookie B", slug="cookie-b")
    league_c = make_league(db_session, name="Cookie C", slug="cookie-c")
    add_membership(db_session, user.id, league_b.id, "user")
    db_session.commit()

    access = _login(client, "cookie@x.test").json()["access_token"]
    headers = {**CSRF, "Authorization": f"Bearer {access}"}

    assert client.post(
        "/api/v1/auth/switch-league", json={"league_id": league_c.id}, headers=headers,
    ).status_code == 404

    resp = client.post("/api/v1/auth/switch-league", json={"league_id": league_b.id}, headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert "refresh_token" not in body
    assert body["active_league_id"] == league_b.id
    claims = decode_token(body["access_token"], expected_type="access")
    assert (claims["league_id"], claims["role"]) == (league_b.id, "user")
    assert resp.cookies.get("sc_refresh")

    # the rotated refresh token is bound to B
    refreshed = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert refreshed.status_code == 200
    assert decode_token(refreshed.json()["access_token"], expected_type="access")["league_id"] == league_b.id

    client.cookies.clear()
    no_cookie = client.post(
        "/api/v1/auth/switch-league", json={"league_id": league_a.id},
        headers={**CSRF, "Authorization": f"Bearer {refreshed.json()['access_token']}"},
    )
    assert no_cookie.status_code == 401
    assert league_a.id != league_b.id


def test_switch_league_rejects_super_admin_and_missing_csrf(client, db_session, cookie_user) -> None:
    make_user(db_session, email="sa-cookie@x.test", role="super_admin", league_id=None, password=PASSWORD)
    db_session.commit()
    access = _login(client, "sa-cookie@x.test").json()["access_token"]
    body = {"league_id": cookie_user["league"].id}
    bearer = {"Authorization": f"Bearer {access}"}
    assert client.post("/api/v1/auth/switch-league", json=body, headers=bearer).status_code == 403
    assert client.post(
        "/api/v1/auth/switch-league", json=body, headers={**CSRF, **bearer},
    ).status_code == 403


def test_refresh_after_membership_deactivated_is_401(client, db_session, cookie_user) -> None:
    _login(client, "cookie@x.test")
    db_session.query(LeagueMembership).filter(
        LeagueMembership.user_id == cookie_user["user"].id,
    ).update({"status": "inactive"})
    db_session.commit()
    resp = client.post("/api/v1/auth/refresh", headers=CSRF)
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_token"


def test_cors_credentials_only_with_explicit_origins() -> None:
    assert Settings(CORS_ORIGINS="*").cors_allow_credentials is False
    assert Settings(CORS_ORIGINS="").cors_allow_credentials is False
    assert Settings(CORS_ORIGINS="http://localhost:5173").cors_allow_credentials is True
    assert Settings(
        CORS_ORIGINS="https://a.example, https://b.example",
    ).cors_allow_credentials is True

    cors = [m for m in fastapi_app.user_middleware if m.cls is CORSMiddleware]
    assert len(cors) == 1
    assert cors[0].kwargs["allow_credentials"] is get_settings().cors_allow_credentials
    if get_settings().cors_origins_list == ["*"]:
        assert cors[0].kwargs["allow_credentials"] is False


# --- revocations must really be committed (T11 review nit): verified from a
# separate DB session, with requests running on real, independently
# committing sessions (not the rolled-back shared test session). ---

@pytest.fixture
def committing_client(db_engine, migrated_schema):
    def _get_db():
        session = Session(bind=db_engine)
        try:
            yield session
        finally:
            session.close()  # like app.db.session.get_db: no implicit commit

    suffix = uuid.uuid4().hex[:8]
    with Session(bind=db_engine) as s:
        league = League(name=f"Commit {suffix}", slug=f"commit-{suffix}")
        s.add(league)
        s.flush()
        user = User(
            league_id=league.id, email=f"commit-{suffix}@x.test", password_hash=hash_password(PASSWORD),
            display_name="Commit", role="admin",
        )
        s.add(user)
        s.flush()
        add_membership(s, user.id, league.id, "admin")
        s.commit()
        ids = {"league_id": league.id, "user_id": user.id, "email": user.email}

    fastapi_app.dependency_overrides[get_db] = _get_db
    try:
        yield TestClient(fastapi_app), ids
    finally:
        fastapi_app.dependency_overrides.pop(get_db, None)
        with db_engine.begin() as conn:
            params = {"u": ids["user_id"], "l": ids["league_id"]}
            conn.execute(text("DELETE FROM refresh_tokens WHERE user_id = :u"), params)
            conn.execute(text("DELETE FROM league_memberships WHERE user_id = :u"), params)
            conn.execute(text("DELETE FROM users WHERE id = :u"), params)
            conn.execute(text("DELETE FROM leagues WHERE id = :l"), params)


def _family_revoked_at(db_engine, user_id: int) -> list:
    with Session(bind=db_engine) as fresh:
        return [r.revoked_at for r in fresh.query(RefreshToken).filter(RefreshToken.user_id == user_id)]


def test_reuse_revocation_is_committed(committing_client, db_engine) -> None:
    client, ids = committing_client
    old = _login(client, ids["email"]).cookies.get("sc_refresh")
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 200
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE refresh_tokens SET rotated_at = :t WHERE token_hash = :h"),
            {"t": datetime.now(timezone.utc) - timedelta(seconds=30), "h": hash_token(old)},
        )

    _use_cookie(client, old)
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401

    revoked = _family_revoked_at(db_engine, ids["user_id"])
    assert len(revoked) == 2 and all(r is not None for r in revoked)


def test_inactive_membership_revocation_is_committed(committing_client, db_engine) -> None:
    client, ids = committing_client
    _login(client, ids["email"])
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE league_memberships SET status = 'inactive' WHERE user_id = :u"),
            {"u": ids["user_id"]},
        )
    assert client.post("/api/v1/auth/refresh", headers=CSRF).status_code == 401

    revoked = _family_revoked_at(db_engine, ids["user_id"])
    assert revoked and all(r is not None for r in revoked)


def test_logout_revocation_is_committed(committing_client, db_engine) -> None:
    client, ids = committing_client
    _login(client, ids["email"])
    assert client.post("/api/v1/auth/logout", headers=CSRF).status_code == 204
    revoked = _family_revoked_at(db_engine, ids["user_id"])
    assert revoked and all(r is not None for r in revoked)
