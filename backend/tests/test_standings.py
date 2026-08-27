"""Team win-loss standings — app/services/standings.py."""
from datetime import date

from app.models import Game, GameInning, Season, Team
from tests.conftest import auth_headers, make_league, make_user


def _make_season(db_session, league_id: int, **kwargs) -> Season:
    season = Season(league_id=league_id, year=2026, name="2026", innings_per_game=7, **kwargs)
    db_session.add(season)
    db_session.flush()
    return season


def _make_final_game(db_session, *, league_id, season_id, home, away, home_runs, away_runs, code) -> Game:
    game = Game(
        league_id=league_id, season_id=season_id, game_date=date(2026, 5, 1),
        home_team_id=home.id, away_team_id=away.id, code=code, status="final",
    )
    db_session.add(game)
    db_session.flush()
    db_session.add(GameInning(league_id=league_id, game_id=game.id, inning_no=1, home_runs=home_runs, away_runs=away_runs))
    db_session.flush()
    return game


def _setup(db_session, suffix: str):
    league = make_league(db_session, name=f"Standings {suffix}", slug=f"standings-{suffix.lower()}")
    admin = make_user(db_session, email=f"admin@standings-{suffix.lower()}.test", role="admin", league_id=league.id)
    season = _make_season(db_session, league.id)
    teams = [Team(league_id=league.id, name=f"{suffix}隊{i}") for i in range(1, 4)]
    db_session.add_all(teams)
    db_session.flush()
    return league, admin, season, teams


def test_ungrouped_standings_when_no_division_set(client, db_session) -> None:
    league, admin, season, (a, b, c) = _setup(db_session, "Flat")
    # A beats B, B beats C, A beats C -> A: 2-0, B: 1-1, C: 0-2
    _make_final_game(db_session, league_id=league.id, season_id=season.id, home=a, away=b, home_runs=5, away_runs=2, code="G1")
    _make_final_game(db_session, league_id=league.id, season_id=season.id, home=b, away=c, home_runs=3, away_runs=1, code="G2")
    _make_final_game(db_session, league_id=league.id, season_id=season.id, home=a, away=c, home_runs=4, away_runs=0, code="G3")

    resp = client.get(f"/api/v1/standings?season_id={season.id}", headers=auth_headers(admin))
    assert resp.status_code == 200
    body = resp.json()
    assert body["grouped"] is False
    assert len(body["groups"]) == 1
    rows = body["groups"][0]["teams"]
    assert [r["team_name"] for r in rows] == ["Flat隊1", "Flat隊2", "Flat隊3"]
    assert rows[0]["wins"] == 2 and rows[0]["losses"] == 0 and rows[0]["win_pct"] == 1.0
    assert rows[1]["wins"] == 1 and rows[1]["losses"] == 1
    assert rows[2]["games_back"] == 2.0


def test_tie_recorded_but_excluded_from_win_pct(client, db_session) -> None:
    league, admin, season, (a, b, _c) = _setup(db_session, "Tie")
    _make_final_game(db_session, league_id=league.id, season_id=season.id, home=a, away=b, home_runs=3, away_runs=3, code="G1")

    resp = client.get(f"/api/v1/standings?season_id={season.id}", headers=auth_headers(admin))
    rows = {r["team_name"]: r for r in resp.json()["groups"][0]["teams"]}
    assert rows["Tie隊1"]["ties"] == 1
    assert rows["Tie隊1"]["wins"] == 0 and rows["Tie隊1"]["losses"] == 0
    assert rows["Tie隊1"]["win_pct"] is None  # 0 decided games -> no rate, not 0/1


def test_grouped_standings_by_division(client, db_session) -> None:
    league, admin, season, (a, b, c) = _setup(db_session, "Grouped")
    headers = auth_headers(admin)

    put_a = client.put(
        f"/api/v1/teams/{a.id}/season-division",
        json={"season_id": season.id, "division": "A組"},
        headers=headers,
    )
    assert put_a.status_code == 200
    client.put(f"/api/v1/teams/{b.id}/season-division", json={"season_id": season.id, "division": "A組"}, headers=headers)
    # c is left unassigned but has played -> should land in the None/unassigned bucket
    _make_final_game(db_session, league_id=league.id, season_id=season.id, home=a, away=b, home_runs=5, away_runs=1, code="G1")
    _make_final_game(db_session, league_id=league.id, season_id=season.id, home=c, away=a, home_runs=2, away_runs=6, code="G2")

    resp = client.get(f"/api/v1/standings?season_id={season.id}", headers=headers)
    body = resp.json()
    assert body["grouped"] is True
    divisions = {g["division"] for g in body["groups"]}
    assert divisions == {"A組", None}
    a_group = next(g for g in body["groups"] if g["division"] == "A組")
    assert {r["team_name"] for r in a_group["teams"]} == {"Grouped隊1", "Grouped隊2"}
    unassigned_group = next(g for g in body["groups"] if g["division"] is None)
    assert [r["team_name"] for r in unassigned_group["teams"]] == ["Grouped隊3"]
    assert unassigned_group["teams"][0]["losses"] == 1


def test_clearing_division_ungroups_team(client, db_session) -> None:
    league, admin, season, (a, _b, _c) = _setup(db_session, "Clear")
    headers = auth_headers(admin)
    client.put(f"/api/v1/teams/{a.id}/season-division", json={"season_id": season.id, "division": "A組"}, headers=headers)
    clear = client.put(f"/api/v1/teams/{a.id}/season-division", json={"season_id": season.id, "division": None}, headers=headers)
    assert clear.status_code == 200
    assert clear.json()["division"] is None

    resp = client.get(f"/api/v1/standings?season_id={season.id}", headers=headers)
    assert resp.json()["grouped"] is False


def test_set_division_requires_admin(client, db_session) -> None:
    league, _admin, season, (a, _b, _c) = _setup(db_session, "Perm")
    power = make_user(db_session, email="power@standings-perm.test", role="power", league_id=league.id)
    resp = client.put(
        f"/api/v1/teams/{a.id}/season-division",
        json={"season_id": season.id, "division": "A組"},
        headers=auth_headers(power),
    )
    assert resp.status_code == 403


def test_set_division_cross_tenant_is_404(client, db_session) -> None:
    _league_a, admin_a, season_a, (a, _b, _c) = _setup(db_session, "TenA")
    _league_b, _admin_b, _season_b, _teams_b = _setup(db_session, "TenB")
    league_b_admin = _admin_b

    resp = client.put(
        f"/api/v1/teams/{a.id}/season-division",
        json={"season_id": season_a.id, "division": "A組"},
        headers=auth_headers(league_b_admin),
    )
    assert resp.status_code == 404
