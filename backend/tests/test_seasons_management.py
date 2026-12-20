"""Tests for T34 revision 1: set-current season endpoint, field validation, and duplicate season guard."""
from datetime import date

import pytest

from app.models import AuditLog, Game, GameInning, Player, Season, Team
from tests.conftest import auth_headers, make_league, make_pitching_line, make_season_roster, make_user


def _seed_two_leagues(db_session):
    league_a = make_league(db_session, name="T34 聯盟 A", slug="t34-rev1-a")
    league_b = make_league(db_session, name="T34 聯盟 B", slug="t34-rev1-b")
    admin_a = make_user(db_session, email="admin-a@t34.test", role="admin", league_id=league_a.id)
    power_a = make_user(db_session, email="power-a@t34.test", role="power", league_id=league_a.id)
    user_a = make_user(db_session, email="user-a@t34.test", role="user", league_id=league_a.id)
    sa = make_user(db_session, email="sa@t34.test", role="super_admin", league_id=None)
    admin_b = make_user(db_session, email="admin-b@t34.test", role="admin", league_id=league_b.id)

    s1 = Season(league_id=league_a.id, year=2025, name="2025 秋季", is_current=False)
    s2 = Season(league_id=league_a.id, year=2026, name="2026 春季", is_current=True)
    sb = Season(league_id=league_b.id, year=2026, name="2026 春季", is_current=True)
    db_session.add_all([s1, s2, sb])
    db_session.commit()
    return {
        "league_a": league_a,
        "league_b": league_b,
        "admin_a": auth_headers(admin_a),
        "power_a": auth_headers(power_a),
        "user_a": auth_headers(user_a),
        "sa": auth_headers(sa),
        "admin_b": auth_headers(admin_b),
        "s1": s1,
        "s2": s2,
        "sb": sb,
    }


def test_set_current_season_switches_atomically_and_writes_audit(client, db_session):
    env = _seed_two_leagues(db_session)

    # 切回舊球季 s1
    resp = client.post(f"/api/v1/seasons/{env['s1'].id}/set-current", headers=env["admin_a"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["id"] == env["s1"].id
    assert body["is_current"] is True

    # 該聯盟恰好一個目前球季（s1），且聯盟 B 不受影響
    db_session.expire_all()
    a_seasons = db_session.query(Season).filter(Season.league_id == env["league_a"].id).all()
    current_a = [s.id for s in a_seasons if s.is_current]
    assert current_a == [env["s1"].id]
    b_season = db_session.get(Season, env["sb"].id)
    assert b_season.is_current is True

    # 寫有稽核紀錄
    audits = (
        db_session.query(AuditLog)
        .filter(AuditLog.entity == "season", AuditLog.entity_id == env["s1"].id, AuditLog.action == "set_current")
        .all()
    )
    assert len(audits) == 1
    assert audits[0].before == {"previous_current_season_id": env["s2"].id}
    assert audits[0].after == {"current_season_id": env["s1"].id}

    # 再切回 s2，依然恰好一個目前球季
    resp2 = client.post(f"/api/v1/seasons/{env['s2'].id}/set-current", headers=env["admin_a"])
    assert resp2.status_code == 200
    db_session.expire_all()
    a_seasons2 = db_session.query(Season).filter(Season.league_id == env["league_a"].id).all()
    assert [s.id for s in a_seasons2 if s.is_current] == [env["s2"].id]


def test_set_current_season_permissions_and_tenant_isolation(client, db_session):
    env = _seed_two_leagues(db_session)
    s1_id = env["s1"].id
    sb_id = env["sb"].id

    # 未登入 401
    assert client.post(f"/api/v1/seasons/{s1_id}/set-current").status_code == 401
    # user / power / super_admin 一律 403
    assert client.post(f"/api/v1/seasons/{s1_id}/set-current", headers=env["user_a"]).status_code == 403
    assert client.post(f"/api/v1/seasons/{s1_id}/set-current", headers=env["power_a"]).status_code == 403
    assert client.post(f"/api/v1/seasons/{s1_id}/set-current", headers=env["sa"]).status_code == 403
    # 跨聯盟與不存在的球季一律 404
    assert client.post(f"/api/v1/seasons/{sb_id}/set-current", headers=env["admin_a"]).status_code == 404
    assert client.post("/api/v1/seasons/999999/set-current", headers=env["admin_a"]).status_code == 404


@pytest.mark.parametrize(
    "payload",
    [
        {"year": 2026, "name": "   ", "innings_per_game": 7},
        {"year": -1, "name": "負年度", "innings_per_game": 7},
        {"year": 1800, "name": "太早年度", "innings_per_game": 7},
        {"year": 2200, "name": "太晚年度", "innings_per_game": 7},
        {"year": 2026, "name": "零局", "innings_per_game": 0},
        {"year": 2026, "name": "負局", "innings_per_game": -3},
        {"year": 2026, "name": "過多局", "innings_per_game": 25},
        {"year": 2026, "name": "負打擊門檻", "pa_qualifier_factor": "-1.00"},
        {"year": 2026, "name": "破表打擊門檻", "pa_qualifier_factor": "100.00"},
        {"year": 2026, "name": "負投手門檻", "ip_qualifier_factor": "-0.50"},
        {"year": 2026, "name": "破表投手門檻", "ip_qualifier_factor": "100.00"},
    ],
)
def test_create_season_rejects_invalid_fields_with_422(client, db_session, payload):
    env = _seed_two_leagues(db_session)
    resp = client.post("/api/v1/seasons", json=payload, headers=env["admin_a"])
    assert resp.status_code == 422, f"expected 422 for {payload}, got {resp.status_code}: {resp.text}"


def test_create_season_rejects_duplicate_year_and_name_in_same_league(client, db_session):
    env = _seed_two_leagues(db_session)

    # 同聯盟同名同年度（含前後空白）回 409 與中文訊息
    dup = client.post(
        "/api/v1/seasons",
        json={"year": 2026, "name": "  2026 春季  ", "is_current": False},
        headers=env["admin_a"],
    )
    assert dup.status_code == 409
    assert "同名" in dup.json()["detail"]

    # 不同年度同名可以建立
    diff_year = client.post(
        "/api/v1/seasons",
        json={"year": 2027, "name": "2026 春季", "is_current": False},
        headers=env["admin_a"],
    )
    assert diff_year.status_code == 201

    # 不同聯盟同名同年度不受影響（聯盟 B 已有 2026 春季，改測聯盟 B 建聯盟 A 的 2025 秋季）
    other_league = client.post(
        "/api/v1/seasons",
        json={"year": 2025, "name": "2025 秋季", "is_current": False},
        headers=env["admin_b"],
    )
    assert other_league.status_code == 201


# --- T41：賽季建立後修改每場局數與門檻係數 ---

def _add_game(db_session, env, season, *, status="scheduled", code="G-T41"):
    league = env["league_a"]
    home = Team(league_id=league.id, name=f"{code}主")
    away = Team(league_id=league.id, name=f"{code}客")
    db_session.add_all([home, away])
    db_session.flush()
    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 4, 1),
        home_team_id=home.id, away_team_id=away.id, status=status, code=code,
    )
    db_session.add(game)
    db_session.commit()
    return game, home, away


def test_update_season_settings_changes_fields_and_writes_audit(client, db_session):
    env = _seed_two_leagues(db_session)
    s2_id = env["s2"].id
    resp = client.patch(
        f"/api/v1/seasons/{s2_id}",
        json={"innings_per_game": 9, "pa_qualifier_factor": "3.1", "ip_qualifier_factor": "0.80"},
        headers=env["admin_a"],
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["innings_per_game"] == 9
    assert body["pa_qualifier_factor"] in ("3.10", "3.1")
    assert body["ip_qualifier_factor"] in ("0.80", "0.8")

    db_session.expire_all()
    season = db_session.get(Season, s2_id)
    assert season.innings_per_game == 9
    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.entity == "season", AuditLog.entity_id == s2_id, AuditLog.action == "update_settings")
        .one()
    )
    assert audit.before == {"innings_per_game": 7, "pa_qualifier_factor": "2.00", "ip_qualifier_factor": "1.00"}
    assert audit.after["innings_per_game"] == 9

    # 只送部分欄位：其他欄位不變；值沒變則不寫稽核
    resp2 = client.patch(f"/api/v1/seasons/{s2_id}", json={"pa_qualifier_factor": "3.10"}, headers=env["admin_a"])
    assert resp2.status_code == 200
    assert resp2.json()["innings_per_game"] == 9
    assert db_session.query(AuditLog).filter(AuditLog.action == "update_settings").count() == 1


def test_update_season_permissions_and_tenant_isolation(client, db_session):
    env = _seed_two_leagues(db_session)
    s1_id = env["s1"].id
    payload = {"pa_qualifier_factor": "2.50"}
    assert client.patch(f"/api/v1/seasons/{s1_id}", json=payload).status_code == 401
    for who in ("user_a", "power_a", "sa"):
        assert client.patch(f"/api/v1/seasons/{s1_id}", json=payload, headers=env[who]).status_code == 403
    # 跨聯盟與不存在的賽季一律 404，且資料不變
    assert client.patch(f"/api/v1/seasons/{env['sb'].id}", json=payload, headers=env["admin_a"]).status_code == 404
    assert client.patch("/api/v1/seasons/999999", json=payload, headers=env["admin_a"]).status_code == 404
    db_session.expire_all()
    assert str(db_session.get(Season, env["sb"].id).pa_qualifier_factor) == "2.00"


@pytest.mark.parametrize(
    "payload",
    [
        {"innings_per_game": 0},
        {"innings_per_game": 21},
        {"innings_per_game": -1},
        {"pa_qualifier_factor": "-0.01"},
        {"pa_qualifier_factor": "100.00"},
        {"ip_qualifier_factor": "-1"},
        {"ip_qualifier_factor": "100"},
        {"ip_qualifier_factor": "1.234"},
    ],
)
def test_update_season_rejects_out_of_range_with_422(client, db_session, payload):
    env = _seed_two_leagues(db_session)
    resp = client.patch(f"/api/v1/seasons/{env['s2'].id}", json=payload, headers=env["admin_a"])
    assert resp.status_code == 422, f"expected 422 for {payload}, got {resp.status_code}"


def test_update_innings_allowed_with_only_scheduled_games_without_data(client, db_session):
    env = _seed_two_leagues(db_session)
    _add_game(db_session, env, env["s2"], status="scheduled")
    resp = client.patch(f"/api/v1/seasons/{env['s2'].id}", json={"innings_per_game": 5}, headers=env["admin_a"])
    assert resp.status_code == 200
    assert resp.json()["innings_per_game"] == 5


@pytest.mark.parametrize("status", ["in_progress", "final", "reopened"])
def test_update_innings_blocked_once_a_game_started(client, db_session, status):
    env = _seed_two_leagues(db_session)
    _add_game(db_session, env, env["s2"], status=status)
    s2_id = env["s2"].id
    resp = client.patch(f"/api/v1/seasons/{s2_id}", json={"innings_per_game": 9}, headers=env["admin_a"])
    assert resp.status_code == 409
    assert "每場局數" in resp.json()["detail"]
    db_session.expire_all()
    assert db_session.get(Season, s2_id).innings_per_game == 7

    # 門檻係數仍可修改；送相同局數不算修改局數
    ok = client.patch(
        f"/api/v1/seasons/{s2_id}",
        json={"innings_per_game": 7, "ip_qualifier_factor": "1.50"},
        headers=env["admin_a"],
    )
    assert ok.status_code == 200
    assert ok.json()["ip_qualifier_factor"] in ("1.50", "1.5")


def test_update_innings_blocked_by_saved_inning_scores_on_scheduled_game(client, db_session):
    env = _seed_two_leagues(db_session)
    game, _, _ = _add_game(db_session, env, env["s2"], status="scheduled")
    db_session.add(GameInning(league_id=game.league_id, game_id=game.id, inning_no=7, away_runs=1, home_runs=0))
    db_session.commit()
    resp = client.patch(f"/api/v1/seasons/{env['s2'].id}", json={"innings_per_game": 5}, headers=env["admin_a"])
    assert resp.status_code == 409


def test_update_innings_blocked_by_saved_pitching_lines(client, db_session):
    env = _seed_two_leagues(db_session)
    game, home, _ = _add_game(db_session, env, env["s2"], status="scheduled")
    player = Player(league_id=game.league_id, team_id=home.id, name="投手甲", number=11)
    db_session.add(player)
    db_session.flush()
    roster = make_season_roster(db_session, league_id=game.league_id, season=env["s2"], team=home, player=player)
    make_pitching_line(db_session, game=game, team=home, roster=roster, outs=3)
    db_session.commit()
    resp = client.patch(f"/api/v1/seasons/{env['s2'].id}", json={"innings_per_game": 9}, headers=env["admin_a"])
    assert resp.status_code == 409


def test_update_innings_ignores_other_seasons_games(client, db_session):
    env = _seed_two_leagues(db_session)
    _add_game(db_session, env, env["s1"], status="final")
    resp = client.patch(f"/api/v1/seasons/{env['s2'].id}", json={"innings_per_game": 9}, headers=env["admin_a"])
    assert resp.status_code == 200
