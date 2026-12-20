"""T47: JSON body fields that are written to a Postgres ENUM column are
limited to that enum's values at the schema layer, so an unknown value is a
422 instead of a failed enum cast (500). Every value the enum allows, and
every value the frontend actually sends, keeps working as before."""
from datetime import date

import pytest
from fastapi.testclient import TestClient

from app.main import app as fastapi_app
from app.models import Game, Media, Player, Position, Season, Team
from app.models.enums import (
    entity_status_enum,
    game_status_enum,
    player_title_enum,
)
from tests.conftest import auth_headers, make_league, make_user


@pytest.fixture
def world(db_session):
    league = make_league(db_session, name="T47 列舉", slug="t47-enum")
    admin = make_user(db_session, email="admin@t47.test", role="admin", league_id=league.id)
    root = make_user(db_session, email="root@t47.test", role="super_admin", league_id=None)
    season = Season(league_id=league.id, year=2026, name="2026", is_current=True)
    home = Team(league_id=league.id, name="主隊")
    away = Team(league_id=league.id, name="客隊")
    db_session.add_all([season, home, away])
    db_session.flush()
    player = Player(league_id=league.id, team_id=home.id, name="球員", number=1)
    game = Game(league_id=league.id, season_id=season.id, game_date=date(2026, 4, 1),
                home_team_id=home.id, away_team_id=away.id)
    position = Position(league_id=league.id, code="X1", name_zh="自訂", sort_order=99, is_custom=True)
    db_session.add_all([player, game, position])
    db_session.flush()
    media = Media(player_id=player.id, uploader_id=admin.id, type="link", url="https://x.test/m")
    db_session.add(media)
    db_session.commit()
    return {
        "league": league, "admin": auth_headers(admin), "root": auth_headers(root),
        "team": home, "game": game, "position": position, "media": media,
    }


def _cases(w):
    """(label, method, url, body field, headers) for each enum-backed input."""
    return [
        ("PATCH /teams status", "patch", f"/api/v1/teams/{w['team'].id}", "status", w["admin"]),
        ("PATCH /media status", "patch", f"/api/v1/media/{w['media'].id}", "status", w["admin"]),
        ("PATCH /admin/leagues status", "patch", f"/api/v1/admin/leagues/{w['league'].id}", "status",
         w["root"]),
        ("PATCH /games status", "patch", f"/api/v1/games/{w['game'].id}", "status", w["admin"]),
        ("PATCH /positions status", "patch", f"/api/v1/positions/{w['position'].id}", "status",
         w["admin"]),
        ("POST /teams/{id}/players title", "post", f"/api/v1/teams/{w['team'].id}/players", "title",
         w["admin"]),
    ]


def _body(field: str, value) -> dict:
    if field == "title":
        return {"name": "新球員", "number": 42, "title": value}
    return {field: value}


@pytest.mark.parametrize("bad", ["foo", "ACTIVE", " active", ""])
def test_unknown_enum_values_are_422_not_500(client, db_session, world, bad) -> None:
    # Same app and session override as `client`, but a 500 comes back as a response.
    raw = TestClient(fastapi_app, raise_server_exceptions=False)
    for label, method, url, field, headers in _cases(world):
        if field == "title" and bad == "":
            continue  # "" has always meant "use the default" (member); see below
        resp = getattr(raw, method)(url, json=_body(field, bad), headers=headers)
        db_session.rollback()  # a failed enum cast leaves the shared session aborted
        assert resp.status_code == 422, (label, bad, resp.status_code, resp.text)
        assert resp.json()["detail"][0]["loc"] == ["body", field], label


def test_every_enum_value_is_still_accepted(client, db_session, world) -> None:
    w = world
    for value in entity_status_enum.enums:
        assert client.patch(f"/api/v1/teams/{w['team'].id}", json={"status": value},
                            headers=w["admin"]).json()["status"] == value
        assert client.patch(f"/api/v1/media/{w['media'].id}", json={"status": value},
                            headers=w["admin"]).json()["status"] == value
        assert client.patch(f"/api/v1/positions/{w['position'].id}", json={"status": value},
                            headers=w["admin"]).json()["status"] == value
    for value in game_status_enum.enums:
        # From a fresh scheduled game each time: the endpoint's own status
        # rules (e.g. a postponed game is locked) are not what is tested here.
        w["game"].status = "scheduled"
        db_session.commit()
        resp = client.patch(f"/api/v1/games/{w['game'].id}", json={"status": value}, headers=w["admin"])
        if value == "final":  # unchanged: finalize has its own endpoint
            assert resp.status_code == 422 and resp.json()["code"] == "invalid_input"
        else:
            assert resp.status_code == 200 and resp.json()["status"] == value, (value, resp.text)
    for i, value in enumerate(player_title_enum.enums):
        resp = client.post(f"/api/v1/teams/{w['team'].id}/players",
                           json={"name": f"職稱{i}", "number": 50 + i, "title": value}, headers=w["admin"])
        assert resp.status_code == 201 and resp.json()["title"] == value
    # Last, and back to active: an inactive league locks its admin out.
    for value in reversed(entity_status_enum.enums):
        assert client.patch(f"/api/v1/admin/leagues/{w['league'].id}", json={"status": value},
                            headers=w["root"]).json()["status"] == value


def test_title_defaults_are_unchanged(client, world) -> None:
    """Omitted, null and "" all still create a 'member' (title or "member")."""
    w = world
    for i, extra in enumerate([{}, {"title": None}, {"title": ""}]):
        resp = client.post(f"/api/v1/teams/{w['team'].id}/players",
                           json={"name": f"預設{i}", "number": 60 + i, **extra}, headers=w["admin"])
        assert resp.status_code == 201, resp.text
        assert resp.json()["title"] == "member"


def test_values_the_frontend_sends_still_work(client, world) -> None:
    """MediaWall toggles active/inactive; TeamRosterPage sends one of the four
    titles (default member); LeaguesPage only sends public_enabled."""
    w = world
    for status in ("inactive", "active"):
        assert client.patch(f"/api/v1/media/{w['media'].id}", json={"status": status},
                            headers=w["admin"]).status_code == 200
    resp = client.post(f"/api/v1/teams/{w['team'].id}/players",
                       json={"name": "前端", "number": 77, "positions": "SS", "bats": "R", "throws": "R",
                             "title": "member", "email": None, "phone": None}, headers=w["admin"])
    assert resp.status_code == 201
    assert client.patch(f"/api/v1/admin/leagues/{w['league'].id}", json={"public_enabled": True},
                        headers=w["root"]).status_code == 200
