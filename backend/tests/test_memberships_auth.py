"""Principal / membership-based auth (SPEC §3.1, §3.3, §3.4; TASKS T08).

One account, two leagues: admin in A, plain user in B. The role used for
authorization always comes from league_memberships for the token's league.
"""
from datetime import date

import pytest

from app.core.security import create_access_token
from app.models import Game, LeagueMembership, Player, Season, Team
from app.services.memberships import add_membership
from tests.conftest import make_league, make_user

PASSWORD = "TestPass123!"


def _bearer(user_id: int, league_id: int | None, role: str = "user") -> dict[str, str]:
    """Hand-signed access token. `role` is deliberately a free parameter: the
    server must ignore it."""
    token = create_access_token(user_id=user_id, role=role, league_id=league_id, token_version=0)
    return {"Authorization": f"Bearer {token}"}


def _league_with_data(db_session, name: str, slug: str) -> dict:
    league = make_league(db_session, name=name, slug=slug)
    season = Season(league_id=league.id, year=2026, name="2026")
    home = Team(league_id=league.id, name=f"{name} Home")
    away = Team(league_id=league.id, name=f"{name} Away")
    db_session.add_all([season, home, away])
    db_session.flush()
    player = Player(league_id=league.id, team_id=home.id, name=f"{name} P", number=1)
    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1),
        home_team_id=home.id, away_team_id=away.id,
    )
    db_session.add_all([player, game])
    db_session.flush()
    return {"league": league, "season": season, "home": home, "away": away, "player": player, "game": game}


@pytest.fixture
def two_leagues(db_session):
    a = _league_with_data(db_session, "League A", "league-a")
    b = _league_with_data(db_session, "League B", "league-b")
    user = make_user(db_session, email="both@x.test", role="admin", league_id=a["league"].id)
    add_membership(db_session, user.id, b["league"].id, "user")
    db_session.commit()
    return {"a": a, "b": b, "user": user}


def _create_game_body(side: dict) -> dict:
    return {
        "season_id": side["season"].id, "game_date": "2026-06-01",
        "home_team_id": side["home"].id, "away_team_id": side["away"].id,
    }


def test_role_and_scope_follow_the_tokens_league(client, two_leagues) -> None:
    user, a, b = two_leagues["user"], two_leagues["a"], two_leagues["b"]
    token_a = _bearer(user.id, a["league"].id, role="admin")
    token_b = _bearer(user.id, b["league"].id, role="user")

    assert client.post("/api/v1/games", json=_create_game_body(a), headers=token_a).status_code == 201
    resp = client.post("/api/v1/games", json=_create_game_body(b), headers=token_b)
    assert resp.status_code == 403

    for path in (
        f"/api/v1/teams/{b['home'].id}",
        f"/api/v1/games/{b['game'].id}",
        f"/api/v1/players/{b['player'].id}",
    ):
        assert client.get(path, headers=token_a).status_code == 404, path


def test_role_claim_in_token_is_ignored(client, two_leagues) -> None:
    user, b = two_leagues["user"], two_leagues["b"]
    forged = _bearer(user.id, b["league"].id, role="admin")  # actually 'user' in B
    resp = client.post("/api/v1/games", json=_create_game_body(b), headers=forged)
    assert resp.status_code == 403
    me = client.get("/api/v1/me", headers=forged).json()
    assert me["role"] == "user"


def test_token_for_league_without_membership_is_401(client, db_session, two_leagues) -> None:
    other = make_league(db_session, name="League C", slug="league-c")
    db_session.commit()
    resp = client.get("/api/v1/me", headers=_bearer(two_leagues["user"].id, other.id, role="admin"))
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_token"


def test_token_without_league_for_regular_user_is_401(client, two_leagues) -> None:
    resp = client.get("/api/v1/me", headers=_bearer(two_leagues["user"].id, None))
    assert resp.status_code == 401


def test_inactive_membership_revokes_existing_token_immediately(client, db_session, two_leagues) -> None:
    user, a = two_leagues["user"], two_leagues["a"]
    headers = _bearer(user.id, a["league"].id)
    assert client.get("/api/v1/me", headers=headers).status_code == 200

    db_session.query(LeagueMembership).filter(
        LeagueMembership.user_id == user.id, LeagueMembership.league_id == a["league"].id,
    ).update({"status": "inactive"})
    db_session.commit()

    resp = client.get("/api/v1/me", headers=headers)
    assert resp.status_code == 401
    assert resp.json()["code"] == "invalid_token"


def test_inactive_league_rejects_token(client, db_session, two_leagues) -> None:
    user, a = two_leagues["user"], two_leagues["a"]
    a["league"].status = "inactive"
    db_session.commit()
    assert client.get("/api/v1/me", headers=_bearer(user.id, a["league"].id)).status_code == 401


def _login(client, **extra):
    return client.post("/api/v1/auth/login", json={"email": "both@x.test", "password": PASSWORD, **extra})


def test_login_league_selection(client, db_session, two_leagues) -> None:
    a, b = two_leagues["a"], two_leagues["b"]
    expected_memberships = [
        {"league_id": a["league"].id, "league_name": "League A", "role": "admin"},
        {"league_id": b["league"].id, "league_name": "League B", "role": "user"},
    ]

    default = _login(client)
    assert default.status_code == 200
    body = default.json()
    assert body["active_league_id"] == a["league"].id  # users.league_id = default league
    assert body["memberships"] == expected_memberships
    assert body["access_token"]
    assert "refresh_token" not in body  # T12: refresh token lives in the sc_refresh cookie

    picked = _login(client, league_id=b["league"].id)
    assert picked.status_code == 200
    assert picked.json()["active_league_id"] == b["league"].id
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {picked.json()['access_token']}"})
    assert me.json()["league_id"] == b["league"].id and me.json()["role"] == "user"

    other = make_league(db_session, name="League C", slug="league-c")
    db_session.commit()
    denied = _login(client, league_id=other.id)
    assert denied.status_code == 403
    assert denied.json()["code"] == "forbidden"


def test_login_falls_back_when_default_membership_inactive(client, db_session, two_leagues) -> None:
    user, a, b = two_leagues["user"], two_leagues["a"], two_leagues["b"]
    db_session.query(LeagueMembership).filter(
        LeagueMembership.user_id == user.id, LeagueMembership.league_id == a["league"].id,
    ).update({"status": "inactive"})
    db_session.commit()
    resp = _login(client)
    assert resp.status_code == 200
    assert resp.json()["active_league_id"] == b["league"].id
    assert [m["league_id"] for m in resp.json()["memberships"]] == [b["league"].id]


def test_login_with_no_active_membership_is_403(client, db_session, two_leagues) -> None:
    db_session.query(LeagueMembership).filter(
        LeagueMembership.user_id == two_leagues["user"].id,
    ).update({"status": "inactive"})
    db_session.commit()
    resp = _login(client)
    assert resp.status_code == 403
    assert resp.json()["code"] == "no_active_membership"


def test_me_reports_current_league_and_memberships(client, two_leagues) -> None:
    user, a, b = two_leagues["user"], two_leagues["a"], two_leagues["b"]
    me = client.get("/api/v1/me", headers=_bearer(user.id, b["league"].id)).json()
    assert me["league_id"] == b["league"].id
    assert me["league_name"] == "League B"
    assert me["role"] == "user"
    assert [m["league_id"] for m in me["memberships"]] == [a["league"].id, b["league"].id]


def test_super_admin_me_and_login_have_no_memberships(client, db_session) -> None:
    make_user(db_session, email="sa@x.test", role="super_admin", league_id=None)
    db_session.commit()
    login = client.post("/api/v1/auth/login", json={"email": "sa@x.test", "password": PASSWORD})
    assert login.status_code == 200
    assert login.json()["active_league_id"] is None
    assert login.json()["memberships"] == []
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"})
    assert me.status_code == 200
    assert me.json()["role"] == "super_admin"
    assert me.json()["league_id"] is None
    assert me.json()["memberships"] == []


# --- inactive *league* (not just inactive membership): login must agree with
# get_current_user, which 401s any token for an inactive league ---

def test_login_skips_inactive_default_league(client, db_session, two_leagues) -> None:
    a, b = two_leagues["a"], two_leagues["b"]
    a["league"].status = "inactive"
    db_session.commit()

    resp = _login(client)
    assert resp.status_code == 200
    body = resp.json()
    assert body["active_league_id"] == b["league"].id
    assert body["memberships"] == [
        {"league_id": b["league"].id, "league_name": "League B", "role": "user"},
    ]
    # the issued token actually works
    me = client.get("/api/v1/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.status_code == 200
    assert me.json()["league_id"] == b["league"].id
    assert [m["league_id"] for m in me.json()["memberships"]] == [b["league"].id]


def test_login_requesting_inactive_league_is_403(client, db_session, two_leagues) -> None:
    a = two_leagues["a"]
    a["league"].status = "inactive"
    db_session.commit()
    resp = _login(client, league_id=a["league"].id)
    assert resp.status_code == 403
    assert resp.json()["code"] == "forbidden"


def test_login_with_only_inactive_leagues_is_403(client, db_session, two_leagues) -> None:
    for side in ("a", "b"):
        two_leagues[side]["league"].status = "inactive"
    db_session.commit()
    resp = _login(client)
    assert resp.status_code == 403
    assert resp.json()["code"] == "no_active_membership"
