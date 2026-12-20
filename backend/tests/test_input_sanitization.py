"""T44: Invalid character rejection (NUL / lone surrogates) and Unicode whitespace
email normalization / legacy-account protection."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from app.core.errors import ApiError
from app.db import bootstrap_superadmin as bootstrap_mod
from app.models import Player, Team, User
from app.services import users as users_service
from app.services.rate_limit import login_limiter
from tests.conftest import auth_headers, make_league, make_user

CSRF = {"X-Requested-With": "statscenter"}


def _post_raw_json(client, path: str, payload: dict, *, headers: dict | None = None):
    """Send JSON with ensure_ascii=True so lone surrogates (\\ud800) survive
    UTF-8 serialization into FastAPI's JSON parser."""
    body = json.dumps(payload, ensure_ascii=True).encode("ascii")
    merged_headers = {"Content-Type": "application/json", **(headers or {})}
    return client.post(path, content=body, headers=merged_headers)


def _setup_league_and_team(db_session, slug: str):
    league = make_league(db_session, name=f"League {slug}", slug=slug)
    admin = make_user(db_session, email=f"admin@{slug}.test", role="admin", league_id=league.id)
    team = Team(league_id=league.id, name=f"Team {slug}")
    db_session.add(team)
    db_session.flush()
    player = Player(league_id=league.id, team_id=team.id, name="Batter One", number=7)
    db_session.add(player)
    db_session.commit()
    return league, admin, team, player


# ---------------------------------------------------------------------------
# 1. NUL / lone-surrogate rejection across auth, account, and general endpoints
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad", ["bad\x00value", "bad\ud800value", "\udfff"])
def test_login_email_with_invalid_chars_returns_401_and_rate_limits(client, bad: str) -> None:
    resp = _post_raw_json(client, "/api/v1/auth/login", {"email": bad, "password": "ValidPassword1!"})
    assert (resp.status_code, resp.json()["code"]) == (401, "invalid_credentials")

    # Remaining 9 attempts hit the 10-failure threshold; 11th returns 429.
    for _ in range(9):
        r = _post_raw_json(client, "/api/v1/auth/login", {"email": bad, "password": "ValidPassword1!"})
        assert (r.status_code, r.json()["code"]) == (401, "invalid_credentials")
    blocked = _post_raw_json(client, "/api/v1/auth/login", {"email": bad, "password": "ValidPassword1!"})
    assert (blocked.status_code, blocked.json()["code"]) == (429, "rate_limited")


@pytest.mark.parametrize("bad", ["bad\x00value", "bad\ud800value", "\udfff"])
def test_auth_and_account_endpoints_reject_invalid_chars_with_422(
    client, db_session, bad: str,
) -> None:
    league, admin, team, player = _setup_league_and_team(db_session, "badchar")
    sa = make_user(db_session, email="sa@badchar.test", role="super_admin", league_id=None)
    db_session.commit()

    inv = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    assert inv.status_code == 201
    token = inv.json()["token"]

    # 1. Invitation accept: bad email & bad display_name
    r_inv_email = _post_raw_json(
        client, f"/api/v1/invitations/{token}/accept", {"email": bad, "password": "ValidPass1!"},
    )
    assert (r_inv_email.status_code, r_inv_email.json()["code"]) == (422, "invalid_characters")

    r_inv_name = _post_raw_json(
        client,
        f"/api/v1/invitations/{token}/accept",
        {"email": "clean-inv@badchar.test", "password": "ValidPass1!", "display_name": bad},
    )
    assert (r_inv_name.status_code, r_inv_name.json()["code"]) == (422, "invalid_characters")

    # 2. Captain account: bad email & bad display_name
    r_cap_email = _post_raw_json(
        client,
        f"/api/v1/teams/{team.id}/captain-account",
        {"email": bad, "password": "ValidPass1!", "display_name": "Cap"},
        headers=auth_headers(admin),
    )
    assert (r_cap_email.status_code, r_cap_email.json()["code"]) == (422, "invalid_characters")

    r_cap_name = _post_raw_json(
        client,
        f"/api/v1/teams/{team.id}/captain-account",
        {"email": "clean-cap@badchar.test", "password": "ValidPass1!", "display_name": bad},
        headers=auth_headers(admin),
    )
    assert (r_cap_name.status_code, r_cap_name.json()["code"]) == (422, "invalid_characters")

    # 3. Player account: bad email
    r_ply_email = _post_raw_json(
        client,
        f"/api/v1/players/{player.id}/account",
        {"email": bad, "password": "ValidPass1!"},
        headers=auth_headers(admin),
    )
    assert (r_ply_email.status_code, r_ply_email.json()["code"]) == (422, "invalid_characters")

    # 4. Bootstrap league admin: bad email & bad display_name
    r_adm_email = _post_raw_json(
        client,
        f"/api/v1/admin/leagues/{league.id}/admins",
        {"email": bad, "display_name": "Adm", "password": "ValidPass1!"},
        headers=auth_headers(sa),
    )
    assert (r_adm_email.status_code, r_adm_email.json()["code"]) == (422, "invalid_characters")

    r_adm_name = _post_raw_json(
        client,
        f"/api/v1/admin/leagues/{league.id}/admins",
        {"email": "clean-adm@badchar.test", "display_name": bad, "password": "ValidPass1!"},
        headers=auth_headers(sa),
    )
    assert (r_adm_name.status_code, r_adm_name.json()["code"]) == (422, "invalid_characters")

    # 5. Promote league admin by email: bad email
    r_promote = _post_raw_json(
        client,
        f"/api/v1/admin/leagues/{league.id}/admins/promote",
        {"email": bad},
        headers=auth_headers(sa),
    )
    assert (r_promote.status_code, r_promote.json()["code"]) == (422, "invalid_characters")

    # 6. General non-auth endpoint (e.g. create team) is also protected globally
    r_team = _post_raw_json(
        client,
        "/api/v1/teams",
        {"name": bad},
        headers=auth_headers(admin),
    )
    assert (r_team.status_code, r_team.json()["code"]) == (422, "invalid_characters")

    # 7. /api/v1/life/* 422 still gets Cache-Control: private, no-store from LifeNoStoreMiddleware
    r_life = _post_raw_json(
        client,
        "/api/v1/life/characters",
        {"origin_code": bad},
        headers=auth_headers(admin),
    )
    assert (r_life.status_code, r_life.json()["code"]) == (422, "invalid_characters")
    assert "no-store" in r_life.headers.get("cache-control", "")


def test_path_query_and_raw_invalid_utf8_return_422_not_500(client, db_session) -> None:
    _, admin, _, _ = _setup_league_and_team(db_session, "pathq")

    # NUL in path parameter
    r_path = client.get("/api/v1/invitations/abc%00def/preview")
    assert (r_path.status_code, r_path.json()["code"]) == (422, "invalid_characters")

    # NUL in query parameter
    r_query = client.get("/api/v1/teams?q=abc%00def", headers=auth_headers(admin))
    assert (r_query.status_code, r_query.json()["code"]) == (422, "invalid_characters")

    # Raw invalid UTF-8 bytes in JSON body (UTF-8-encoded surrogate 0xED 0xA0 0x80)
    r_raw = client.post(
        "/api/v1/teams",
        content=b'{"name": "\xed\xa0\x80"}',
        headers={"Content-Type": "application/json", **auth_headers(admin)},
    )
    assert (r_raw.status_code, r_raw.json()["code"]) == (422, "invalid_characters")


def test_valid_unicode_escapes_and_surrogate_pair_emoji_are_accepted(client, db_session) -> None:
    _, admin, _, _ = _setup_league_and_team(db_session, "emoji")

    # \u4e2d\u6587 ("中文") + valid surrogate pair \ud83d\ude00 ("😀")
    r = _post_raw_json(
        client,
        "/api/v1/teams",
        {"name": "中文隊 😀"},
        headers=auth_headers(admin),
    )
    assert r.status_code == 201, r.text
    assert r.json()["name"] == "中文隊 😀"


@pytest.mark.parametrize("bad", ["a\x00b@x.test", "a\ud800b@x.test"])
def test_normalize_account_email_raises_invalid_characters(bad: str) -> None:
    with pytest.raises(ApiError) as exc:
        users_service.normalize_account_email(bad)
    assert (exc.value.status_code, exc.value.code) == (422, "invalid_characters")


# ---------------------------------------------------------------------------
# 2. Unicode whitespace normalization (NBSP, full-width space, etc.)
# ---------------------------------------------------------------------------


def test_strip_chars_matches_python_unicode_whitespace_exactly() -> None:
    py_ws = "".join(chr(cp) for cp in range(0x110000) if chr(cp).isspace())
    assert set(users_service._STRIP_CHARS) == set(py_ws)
    assert len(users_service._STRIP_CHARS) == len(py_ws)
    assert "\u00a0" in users_service._STRIP_CHARS  # NBSP
    assert "\u3000" in users_service._STRIP_CHARS  # ideographic full-width space
    assert "\u202f" in users_service._STRIP_CHARS  # narrow NBSP


@pytest.mark.parametrize("ws", ["\u00a0", "\u3000", "\u202f", "\u2003"])
def test_account_creation_strips_unicode_whitespace_and_rejects_blank(
    client, db_session, monkeypatch, ws: str,
) -> None:
    _, admin, team, player = _setup_league_and_team(db_session, f"uws-{ord(ws):x}")
    player2 = Player(league_id=team.league_id, team_id=team.id, name="Batter Two", number=8)
    db_session.add(player2)
    sa = make_user(db_session, email=f"sa-{ord(ws):x}@uws.test", role="super_admin", league_id=None)
    db_session.commit()

    # All-whitespace email is rejected as blank
    r_blank = client.post(
        f"/api/v1/players/{player.id}/account",
        json={"email": ws * 3, "password": "ValidPass1!"},
        headers=auth_headers(admin),
    )
    assert (r_blank.status_code, r_blank.json()["code"]) == (422, "invalid_input")

    # 1. Invitation accept strips Unicode whitespace
    inv = client.post(f"/api/v1/players/{player.id}/invitations", headers=auth_headers(admin))
    assert inv.status_code == 201
    r_inv = client.post(
        f"/api/v1/invitations/{inv.json()['token']}/accept",
        json={"email": f"{ws}inv-{ord(ws):x}@uws.test{ws}", "password": "ValidPass1!"},
    )
    assert r_inv.status_code == 200, r_inv.text
    assert db_session.query(User).filter(User.email == f"inv-{ord(ws):x}@uws.test").one_or_none() is not None

    # 2. Captain account strips Unicode whitespace
    r_cap = client.post(
        f"/api/v1/teams/{team.id}/captain-account",
        json={"email": f"{ws}cap-{ord(ws):x}@uws.test{ws}", "password": "ValidPass1!", "display_name": "Cap"},
        headers=auth_headers(admin),
    )
    assert r_cap.status_code == 201, r_cap.text
    assert r_cap.json()["email"] == f"cap-{ord(ws):x}@uws.test"

    # 3. Player account strips Unicode whitespace
    r_ply = client.post(
        f"/api/v1/players/{player2.id}/account",
        json={"email": f"{ws}ply-{ord(ws):x}@uws.test{ws}", "password": "ValidPass1!"},
        headers=auth_headers(admin),
    )
    assert r_ply.status_code == 201, r_ply.text
    assert r_ply.json()["email"] == f"ply-{ord(ws):x}@uws.test"

    # 4. Bootstrap league admin strips Unicode whitespace
    r_adm = client.post(
        f"/api/v1/admin/leagues/{team.league_id}/admins",
        json={"email": f"{ws}adm-{ord(ws):x}@uws.test{ws}", "display_name": "Adm", "password": "ValidPass1!"},
        headers=auth_headers(sa),
    )
    assert r_adm.status_code == 201, r_adm.text
    assert r_adm.json()["email"] == f"adm-{ord(ws):x}@uws.test"

    # 5. CLI bootstrap_superadmin strips Unicode whitespace
    monkeypatch.setattr(
        bootstrap_mod,
        "get_settings",
        lambda: SimpleNamespace(
            SUPERADMIN_EMAIL=f"{ws}cli-{ord(ws):x}@uws.test{ws}",
            SUPERADMIN_PASSWORD="ValidPass1!",
        ),
    )
    monkeypatch.setattr(bootstrap_mod, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    created_sa = bootstrap_mod.bootstrap_superadmin()
    assert created_sa.email == f"cli-{ord(ws):x}@uws.test"


@pytest.mark.parametrize("ws", ["\u00a0", "\u3000", "\u202f", "\u2003"])
def test_legacy_unicode_whitespace_email_still_logs_in_and_cannot_be_shadowed(
    client, db_session, monkeypatch, ws: str,
) -> None:
    """Regression for T37 Review 3 Detail 1: a legacy DB account stored with
    leading/trailing NBSP or full-width space keeps logging in verbatim, and
    cannot be shadowed by a newly created trimmed twin."""
    tag = f"leg-{ord(ws):x}"
    padded_email = f"{ws}{tag}@x.test{ws}"
    clean_email = f"{tag}@x.test"

    league_a = make_league(db_session, name=f"Legacy A {tag}", slug=f"la-{tag}")
    legacy = make_user(
        db_session, email=padded_email, role="user", league_id=league_a.id, password="LegacyPass1!",
    )
    _, admin_b, team_b, player_b = _setup_league_and_team(db_session, f"lb-{tag}")
    sa = make_user(db_session, email=f"sa-{tag}@x.test", role="super_admin", league_id=None)
    db_session.commit()

    # 1. Login stays unchanged: verbatim padded email works, stripped email does not.
    assert (
        client.post("/api/v1/auth/login", json={"email": padded_email, "password": "LegacyPass1!"}).status_code
        == 200
    )
    assert (
        client.post("/api/v1/auth/login", json={"email": clean_email, "password": "LegacyPass1!"}).status_code
        == 401
    )
    login_limiter.reset()

    # 2. Account-creation endpoints detect the legacy account and return 409 (no twin created).
    r_cap = client.post(
        f"/api/v1/teams/{team_b.id}/captain-account",
        json={"email": clean_email, "password": "AnotherPass1!", "display_name": "Twin"},
        headers=auth_headers(admin_b),
    )
    assert r_cap.status_code == 409

    r_ply = client.post(
        f"/api/v1/players/{player_b.id}/account",
        json={"email": clean_email, "password": "AnotherPass1!"},
        headers=auth_headers(admin_b),
    )
    assert r_ply.status_code == 409

    r_adm = client.post(
        f"/api/v1/admin/leagues/{team_b.league_id}/admins",
        json={"email": clean_email.upper(), "display_name": "Twin", "password": "AnotherPass1!"},
        headers=auth_headers(sa),
    )
    assert r_adm.status_code == 409

    # 3. CLI bootstrap_superadmin recognizes the legacy account (noop, no duplicate).
    monkeypatch.setattr(
        bootstrap_mod,
        "get_settings",
        lambda: SimpleNamespace(SUPERADMIN_EMAIL=clean_email, SUPERADMIN_PASSWORD="AnotherPass1!"),
    )
    monkeypatch.setattr(bootstrap_mod, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    assert bootstrap_mod.bootstrap_superadmin().id == legacy.id

    # 4. Invitation accept routes to the existing legacy account (cannot create twin or reset rate limit).
    inv = client.post(f"/api/v1/players/{player_b.id}/invitations", headers=auth_headers(admin_b))
    assert inv.status_code == 201
    token = inv.json()["token"]

    r_wrong = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": clean_email, "password": "WrongPassword1!"},
    )
    assert (r_wrong.status_code, r_wrong.json()["code"]) == (401, "invalid_credentials")

    r_ok = client.post(
        f"/api/v1/invitations/{token}/accept",
        json={"email": clean_email, "password": "LegacyPass1!"},
    )
    assert r_ok.status_code == 200, r_ok.text
    db_session.refresh(player_b)
    assert player_b.user_id == legacy.id
    assert db_session.query(User).filter(User.email == clean_email).one_or_none() is None
