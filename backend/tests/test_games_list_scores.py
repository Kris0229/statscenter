"""Tests for GET /api/v1/games official scores on finalized games and multi-season filtering (T34)."""
from datetime import date

from app.core.security import create_access_token, hash_password
from app.models import Game, GameInning, League, LeagueMembership, Season, Team, User


def _seed_two_seasons(db):
    league = League(name="T34 測試聯盟", slug="t34-test-league")
    db.add(league)
    db.flush()

    admin = User(
        league_id=league.id,
        email="t34-admin@example.test",
        password_hash=hash_password("Pass123!"),
        display_name="T34 Admin",
        role="admin",
        status="active",
    )
    db.add(admin)
    db.flush()
    db.add(LeagueMembership(user_id=admin.id, league_id=league.id, role="admin", status="active"))

    s1 = Season(league_id=league.id, year=2025, name="2025 秋季", is_current=False)
    s2 = Season(league_id=league.id, year=2026, name="2026 春季", is_current=True)
    db.add_all([s1, s2])
    db.flush()

    t_home = Team(league_id=league.id, name="山城飛鷹")
    t_away = Team(league_id=league.id, name="河岸野狼")
    db.add_all([t_home, t_away])
    db.flush()

    g_final = Game(
        league_id=league.id,
        season_id=s2.id,
        game_date=date(2026, 4, 12),
        home_team_id=t_home.id,
        away_team_id=t_away.id,
        status="final",
        code="G-FINAL",
    )
    g_final_no_innings = Game(
        league_id=league.id,
        season_id=s2.id,
        game_date=date(2026, 4, 13),
        home_team_id=t_home.id,
        away_team_id=t_away.id,
        status="final",
        code="G-NO-INN",
    )
    g_sched = Game(
        league_id=league.id,
        season_id=s2.id,
        game_date=date(2026, 4, 19),
        home_team_id=t_away.id,
        away_team_id=t_home.id,
        status="scheduled",
        code="G-SCHED",
    )
    g_old = Game(
        league_id=league.id,
        season_id=s1.id,
        game_date=date(2025, 10, 5),
        home_team_id=t_away.id,
        away_team_id=t_home.id,
        status="final",
        code="G-OLD",
    )
    db.add_all([g_final, g_final_no_innings, g_sched, g_old])
    db.flush()

    # g_final: 主隊提前結束下半局 home_runs=None，合計 home=3, away=5
    db.add_all([
        GameInning(league_id=league.id, game_id=g_final.id, inning_no=1, away_runs=2, home_runs=1),
        GameInning(league_id=league.id, game_id=g_final.id, inning_no=2, away_runs=3, home_runs=2),
        GameInning(league_id=league.id, game_id=g_final.id, inning_no=3, away_runs=0, home_runs=None),
        # g_sched 即使已有暫存局數也不該顯示成最終比分
        GameInning(league_id=league.id, game_id=g_sched.id, inning_no=1, away_runs=1, home_runs=0),
        # g_old: 舊球季比分 home=4, away=2
        GameInning(league_id=league.id, game_id=g_old.id, inning_no=1, away_runs=2, home_runs=4),
    ])
    db.commit()

    tok = create_access_token(user_id=admin.id, role="admin", league_id=league.id, token_version=0)
    return {"headers": {"Authorization": f"Bearer {tok}"}, "s1": s1.id, "s2": s2.id}


def test_list_games_includes_scores_only_for_finalized_games_with_innings(client, db_session):
    env = _seed_two_seasons(db_session)

    resp = client.get(f"/api/v1/games?season_id={env['s2']}", headers=env["headers"])
    assert resp.status_code == 200
    by_code = {g["code"]: g for g in resp.json()}

    assert set(by_code) == {"G-FINAL", "G-NO-INN", "G-SCHED"}
    assert by_code["G-FINAL"]["home_score"] == 3
    assert by_code["G-FINAL"]["away_score"] == 5
    assert by_code["G-NO-INN"]["home_score"] is None
    assert by_code["G-NO-INN"]["away_score"] is None
    assert by_code["G-SCHED"]["home_score"] is None
    assert by_code["G-SCHED"]["away_score"] is None

    # 舊球季比賽仍可獨立查詢且比分完整
    old_resp = client.get(f"/api/v1/games?season_id={env['s1']}", headers=env["headers"])
    assert old_resp.status_code == 200
    old_games = old_resp.json()
    assert len(old_games) == 1
    assert old_games[0]["code"] == "G-OLD"
    assert old_games[0]["home_score"] == 4
    assert old_games[0]["away_score"] == 2
