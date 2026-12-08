"""Ghost players in Boxscore / report highlights / report image data / Excel (SPEC §2.4, TASKS T03).

One balanced, finalized 7-inning game: home 3 - 1 away. Home's Ghost #1
scores 2 (with a HR); home also has a hitless Ghost #2 and a Ghost #1 relief
pitcher. If any display path drops Ghost rows, home R falls from 3 to 1.
"""
from datetime import date
from io import BytesIO

import openpyxl
import pytest

from app.models import Game, Player, Season, Team
from app.services.report_template import build_report_data, render_report_html
from tests.conftest import auth_headers, make_league, make_user

INNINGS = [
    {"inning_no": 1, "away_runs": 0, "home_runs": 0},
    {"inning_no": 2, "away_runs": 0, "home_runs": 2},
    {"inning_no": 3, "away_runs": 1, "home_runs": 0},
    {"inning_no": 4, "away_runs": 0, "home_runs": 1},
    {"inning_no": 5, "away_runs": 0, "home_runs": 0},
    {"inning_no": 6, "away_runs": 0, "home_runs": 0},
    {"inning_no": 7, "away_runs": 0, "home_runs": None},
]


@pytest.fixture
def ghost_final(client, db_session):
    league = make_league(db_session, name="Ghost Display", slug="ghost-display")
    admin = make_user(db_session, email="admin@ghost-display.test", role="admin", league_id=league.id)
    season = Season(league_id=league.id, year=2026, name="2026", innings_per_game=7)
    home = Team(league_id=league.id, name="Home")
    away = Team(league_id=league.id, name="Away")
    db_session.add_all([season, home, away])
    db_session.flush()
    db_session.add_all([
        Player(league_id=league.id, team_id=home.id, name="Home Real", number=1),
        Player(league_id=league.id, team_id=home.id, name="Home Ace", number=2),
        Player(league_id=league.id, team_id=away.id, name="Away Real", number=1),
    ])
    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1),
        home_team_id=home.id, away_team_id=away.id, code="GH1",
    )
    db_session.add(game)
    db_session.commit()
    headers = auth_headers(admin)
    dv = 0

    def put(path, body):
        nonlocal dv
        resp = client.put(f"/api/v1/games/{game.id}/{path}", json={**body, "data_version": dv}, headers=headers)
        assert resp.status_code == 200, resp.text
        dv += 1
        return resp.json()

    home_lineup = put(f"lineups/{home.id}", {"rows": [
        {"number": 1, "bat_order": 1},
        {"ghost_no": 1, "bat_order": 2},
        {"ghost_no": 2, "bat_order": 3},
    ]})
    away_lineup = put(f"lineups/{away.id}", {"rows": [{"number": 1, "bat_order": 1}]})
    put(f"batting/{home.id}", {"lines": [
        {"lineup_id": home_lineup[0]["id"], "ab": 4, "h": 1, "r": 1},
        {"lineup_id": home_lineup[1]["id"], "ab": 3, "h": 2, "hr": 1, "r": 2, "rbi": 2},
        {"lineup_id": home_lineup[2]["id"], "ab": 3, "so": 1},
    ]})
    put(f"batting/{away.id}", {"lines": [
        {"lineup_id": away_lineup[0]["id"], "ab": 4, "h": 1, "r": 1, "so": 2},
    ]})
    put(f"pitching/{home.id}", {"lines": [
        {"number": 2, "seq": 1, "outs": 18, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 3, "is_win": True},
        {"ghost_no": 1, "seq": 2, "outs": 3, "so": 1, "ab": 1},
    ]})
    put(f"pitching/{away.id}", {"lines": [
        {"number": 1, "seq": 1, "outs": 18, "h": 3, "r": 3, "er": 3, "so": 1, "hr": 1, "ab": 10,
         "is_loss": True},
    ]})
    put("innings", {"innings": INNINGS})
    put("team-totals", {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}})

    resp = client.post(
        f"/api/v1/games/{game.id}/finalize", json={"data_version": dv},
        headers={**headers, "Idempotency-Key": f"ghost-{game.id}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["needs_confirmation"] is False, resp.json()
    db_session.refresh(game)
    assert game.status == "final"
    return {"game": game, "headers": headers}


def _boxscore(client, g) -> dict:
    resp = client.get(f"/api/v1/games/{g['game'].id}/boxscore", headers=g["headers"])
    assert resp.status_code == 200, resp.text
    return resp.json()


def test_team_scores_include_ghost_runs_everywhere(client, db_session, ghost_final) -> None:
    g = ghost_final
    innings_home = sum(i["home_runs"] or 0 for i in INNINGS)
    innings_away = sum(i["away_runs"] for i in INNINGS)
    assert (innings_home, innings_away) == (3, 1)

    box = _boxscore(client, g)
    assert box["line_score"]["home_totals"]["r"] == innings_home
    assert box["line_score"]["away_totals"]["r"] == innings_away
    assert box["line_score"]["home_totals"]["h"] == 3

    hl = client.get(f"/api/v1/games/{g['game'].id}/report-highlights", headers=g["headers"])
    assert hl.status_code == 200
    assert hl.json()["home_score"] == innings_home
    assert hl.json()["away_score"] == innings_away

    data = build_report_data(db_session, g["game"])
    assert data["home_totals"]["r"] == innings_home
    assert data["away_totals"]["r"] == innings_away
    assert data["winner"] == "home"


def test_boxscore_lists_ghost_rows(client, ghost_final) -> None:
    home = _boxscore(client, ghost_final)["home"]

    batting = home["batting"]
    assert [r["name"] for r in batting] == ["Home Real", "Ghost #1", "Ghost #2"]
    real, ghost1, ghost2 = batting
    assert real["is_ghost"] is False and real["player_id"] is not None and real["avg"] is not None
    for ghost in (ghost1, ghost2):
        assert ghost["is_ghost"] is True
        assert ghost["player_id"] is None
        assert ghost["avg"] is None

    pitching = home["pitching"]
    assert [p["name"] for p in pitching] == ["Home Ace", "Ghost #1"]
    assert pitching[0]["is_ghost"] is False and pitching[0]["decision"] == "W"
    ghost_p = pitching[1]
    assert ghost_p["is_ghost"] is True
    assert ghost_p["player_id"] is None
    assert ghost_p["decision"] is None


def test_ghost_home_run_is_named_in_notes_and_highlights(client, ghost_final) -> None:
    g = ghost_final
    box = _boxscore(client, g)
    assert box["home"]["batting_notes"]["HR"] == ["Ghost #1"]

    hl = client.get(f"/api/v1/games/{g['game'].id}/report-highlights", headers=g["headers"]).json()
    assert {"player": "Ghost #1", "count": 1} in hl["home_runs"]
    assert {"player": "Ghost #1", "hits": 2} in hl["multi_hit_batters"]
    assert hl["winning_pitcher"] == "Home Ace"
    assert hl["losing_pitcher"] == "Away Real"


def test_report_html_shows_ghost(db_session, ghost_final) -> None:
    data = build_report_data(db_session, ghost_final["game"])
    assert [c["name"] for c in data["home_pitchers"]] == ["Home Ace", "Ghost #1"]
    assert data["home_pitchers"][1]["badge"] == ""
    html = render_report_html(data)
    assert "Ghost #1" in html


def test_boxscore_xlsx_includes_ghost_rows(client, ghost_final) -> None:
    g = ghost_final
    resp = client.get(f"/api/v1/games/{g['game'].id}/boxscore.xlsx", headers=g["headers"])
    assert resp.status_code == 200, resp.text
    wb = openpyxl.load_workbook(BytesIO(resp.content))
    batting_names = [row[2] for row in wb["打擊"].iter_rows(min_row=2, values_only=True)]
    assert "Ghost #1" in batting_names and "Ghost #2" in batting_names
    pitching_names = [row[1] for row in wb["投手"].iter_rows(min_row=2, values_only=True)]
    assert "Ghost #1" in pitching_names
