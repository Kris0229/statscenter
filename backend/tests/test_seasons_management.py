"""Tests for T34 revision 1: set-current season endpoint, field validation, and duplicate season guard."""
import pytest

from app.models import AuditLog, Season
from tests.conftest import auth_headers, make_league, make_user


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
