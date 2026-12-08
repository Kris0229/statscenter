"""Ghost players in score entry: lineups / batting / pitching API (SPEC §2.3, TASKS T02)."""
from datetime import date

import pytest

from app.models import Game, GameLineup, PitchingLine, Player, Season, Team
from tests.conftest import auth_headers, make_league, make_user

DECISIONS = ["is_win", "is_loss", "is_save", "is_hold", "is_blown_save", "is_save_opportunity"]


@pytest.fixture
def ghost_game(client, db_session):
    league = make_league(db_session, name="Ghost League", slug="ghost-league")
    admin = make_user(db_session, email="admin@ghost.test", role="admin", league_id=league.id)
    season = Season(league_id=league.id, year=2026, name="2026", innings_per_game=7)
    home = Team(league_id=league.id, name="Home")
    away = Team(league_id=league.id, name="Away")
    db_session.add_all([season, home, away])
    db_session.flush()
    db_session.add_all([
        Player(league_id=league.id, team_id=home.id, name="Real One", number=1),
        Player(league_id=league.id, team_id=home.id, name="Real Two", number=2),
    ])
    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1),
        home_team_id=home.id, away_team_id=away.id,
    )
    db_session.add(game)
    db_session.commit()
    return {"league": league, "admin": admin, "home": home, "away": away, "game": game}


def _dv(client, g) -> int:
    resp = client.get(f"/api/v1/games/{g['game'].id}", headers=auth_headers(g["admin"]))
    return resp.json()["data_version"]


def _put(client, g, path, body, user=None, data_version=None):
    dv = _dv(client, g) if data_version is None else data_version
    return client.put(
        f"/api/v1/games/{g['game'].id}/{path}",
        json={**body, "data_version": dv},
        headers=auth_headers(user or g["admin"]),
    )


def _get(client, g, path):
    return client.get(f"/api/v1/games/{g['game'].id}/{path}", headers=auth_headers(g["admin"]))


def _mixed_lineup(client, g):
    resp = _put(client, g, f"lineups/{g['home'].id}", {"rows": [
        {"number": 1, "bat_order": 1},
        {"ghost_no": 1, "bat_order": 2},
        {"number": 2, "bat_order": 3},
    ]})
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_mixed_lineup_saves_and_reads_back(client, ghost_game) -> None:
    put_rows = _mixed_lineup(client, ghost_game)
    got = _get(client, ghost_game, f"lineups/{ghost_game['home'].id}")
    assert got.status_code == 200
    for rows in (put_rows, got.json()):
        assert [r["is_ghost"] for r in rows] == [False, True, False]
        ghost = rows[1]
        assert ghost["name"] == "Ghost #1"
        assert ghost["ghost_no"] == 1
        assert ghost["roster_id"] is None
        assert ghost["player_id"] is None
        assert ghost["number"] is None
        real = rows[0]
        assert real["name"] == "Real One" and real["number"] == 1 and real["ghost_no"] is None


@pytest.mark.parametrize("row", [
    {"number": 1, "ghost_no": 1, "bat_order": 1},   # both given
    {"bat_order": 1},                                # neither given
    {"ghost_no": 0, "bat_order": 1},                 # ghost_no < 1
])
def test_lineup_rejects_bad_ghost_rows(client, ghost_game, row) -> None:
    resp = _put(client, ghost_game, f"lineups/{ghost_game['home'].id}", {"rows": [row]})
    assert resp.status_code == 422
    assert resp.json()["code"] == "invalid_input"


def test_lineup_rejects_duplicate_ghost_no_in_team(client, ghost_game, db_session) -> None:
    _mixed_lineup(client, ghost_game)
    resp = _put(client, ghost_game, f"lineups/{ghost_game['home'].id}", {"rows": [
        {"ghost_no": 1, "bat_order": 1},
        {"ghost_no": 1, "bat_order": 2},
    ]})
    assert resp.status_code == 422
    assert resp.json()["code"] == "invalid_input"
    # the previously saved lineup is untouched
    assert db_session.query(GameLineup).filter(GameLineup.game_id == ghost_game["game"].id).count() == 3


def test_ghost_batting_line_saves_and_reads_back(client, ghost_game) -> None:
    rows = _mixed_lineup(client, ghost_game)
    ghost_lineup_id = rows[1]["id"]
    resp = _put(client, ghost_game, f"batting/{ghost_game['home'].id}", {"lines": [
        {"lineup_id": ghost_lineup_id, "ab": 3, "h": 2, "hr": 1, "r": 2, "rbi": 1},
        {"lineup_id": rows[0]["id"], "ab": 3, "h": 1},
    ]})
    assert resp.status_code == 200, resp.text
    got = _get(client, ghost_game, f"batting?team_id={ghost_game['home'].id}")
    assert got.status_code == 200
    ghost = next(line for line in got.json() if line["lineup_id"] == ghost_lineup_id)
    assert ghost["is_ghost"] is True and ghost["ghost_no"] == 1
    assert ghost["name"] == "Ghost #1"
    assert ghost["player_id"] is None and ghost["roster_id"] is None and ghost["number"] is None
    assert (ghost["ab"], ghost["h"], ghost["hr"], ghost["r"], ghost["rbi"]) == (3, 2, 1, 2, 1)


def test_ghost_pitcher_saves_and_reads_back(client, ghost_game) -> None:
    resp = _put(client, ghost_game, f"pitching/{ghost_game['home'].id}", {"lines": [
        {"number": 1, "seq": 1, "outs": 15, "is_win": True},
        {"ghost_no": 1, "seq": 2, "outs": 6, "so": 2, "h": 1},
    ]})
    assert resp.status_code == 200, resp.text
    got = _get(client, ghost_game, f"pitching?team_id={ghost_game['home'].id}")
    assert got.status_code == 200
    real, ghost = got.json()
    assert real["name"] == "Real One" and real["is_ghost"] is False and real["is_win"] is True
    assert ghost["name"] == "Ghost #1" and ghost["is_ghost"] is True and ghost["ghost_no"] == 1
    assert ghost["roster_id"] is None and ghost["player_id"] is None and ghost["number"] is None
    assert (ghost["outs"], ghost["so"], ghost["h"]) == (6, 2, 1)
    assert not any(ghost[f] for f in DECISIONS)


@pytest.mark.parametrize("line", [
    {"number": 1, "ghost_no": 1},
    {},
    {"ghost_no": 0},
])
def test_pitching_rejects_bad_ghost_rows(client, ghost_game, line) -> None:
    resp = _put(client, ghost_game, f"pitching/{ghost_game['home'].id}", {"lines": [{"seq": 1, **line}]})
    assert resp.status_code == 422
    assert resp.json()["code"] == "invalid_input"


@pytest.mark.parametrize("flag", DECISIONS)
def test_ghost_pitcher_decision_flag_is_rejected_and_nothing_written(
    client, ghost_game, db_session, flag,
) -> None:
    ok = _put(client, ghost_game, f"pitching/{ghost_game['home'].id}", {"lines": [
        {"number": 1, "seq": 1, "outs": 21},
    ]})
    assert ok.status_code == 200
    dv_before = _dv(client, ghost_game)

    resp = _put(client, ghost_game, f"pitching/{ghost_game['home'].id}", {"lines": [
        {"number": 1, "seq": 1, "outs": 18},
        {"ghost_no": 1, "seq": 2, "outs": 3, flag: True},
    ]})
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "invalid_input"
    assert "Ghost 投手不記勝敗救援" in body["detail"]

    db_session.expire_all()
    lines = db_session.query(PitchingLine).filter(PitchingLine.game_id == ghost_game["game"].id).all()
    assert [(pl.roster_id is not None, pl.outs, pl.ghost_no) for pl in lines] == [(True, 21, None)]
    assert _dv(client, ghost_game) == dv_before


def test_five_ghosts_on_one_team(client, ghost_game) -> None:
    resp = _put(client, ghost_game, f"lineups/{ghost_game['home'].id}", {"rows": [
        {"ghost_no": n, "bat_order": n} for n in range(1, 6)
    ]})
    assert resp.status_code == 200, resp.text
    assert [r["name"] for r in resp.json()] == [f"Ghost #{n}" for n in range(1, 6)]
    resp = _put(client, ghost_game, f"pitching/{ghost_game['home'].id}", {"lines": [
        {"ghost_no": n, "seq": n, "outs": 3} for n in range(1, 6)
    ]})
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 5


def test_data_version_bumps_and_stale_version_conflicts(client, ghost_game) -> None:
    g = ghost_game
    dv0 = _dv(client, g)
    _mixed_lineup(client, g)
    assert _dv(client, g) == dv0 + 1
    ok = _put(client, g, f"pitching/{g['home'].id}", {"lines": [{"ghost_no": 1, "seq": 1}]})
    assert ok.status_code == 200
    assert _dv(client, g) == dv0 + 2

    stale = _put(
        client, g, f"lineups/{g['home'].id}", {"rows": [{"ghost_no": 1, "bat_order": 1}]},
        data_version=dv0,
    )
    assert stale.status_code == 409
    stale = _put(
        client, g, f"pitching/{g['home'].id}", {"lines": [{"ghost_no": 1, "seq": 1}]},
        data_version=dv0,
    )
    assert stale.status_code == 409


@pytest.mark.parametrize("role", ["power", "user"])
def test_non_admin_roles_cannot_enter_ghosts(client, ghost_game, db_session, role) -> None:
    g = ghost_game
    user = make_user(db_session, email=f"{role}@ghost.test", role=role, league_id=g["league"].id)
    db_session.commit()
    resp = _put(client, g, f"lineups/{g['home'].id}", {"rows": [{"ghost_no": 1, "bat_order": 1}]}, user=user)
    assert resp.status_code == 403
    resp = _put(client, g, f"pitching/{g['home'].id}", {"lines": [{"ghost_no": 1, "seq": 1}]}, user=user)
    assert resp.status_code == 403


def test_gets_return_200_with_ghost_rows(client, ghost_game) -> None:
    g = ghost_game
    rows = _mixed_lineup(client, g)
    assert _put(client, g, f"batting/{g['home'].id}", {"lines": [
        {"lineup_id": r["id"], "ab": 1} for r in rows
    ]}).status_code == 200
    assert _put(client, g, f"pitching/{g['home'].id}", {"lines": [
        {"ghost_no": 1, "seq": 1, "outs": 3},
    ]}).status_code == 200
    for path in (f"lineups/{g['home'].id}", "batting", "pitching"):
        resp = _get(client, g, path)
        assert resp.status_code == 200, (path, resp.text)
        assert any(row["is_ghost"] for row in resp.json())
