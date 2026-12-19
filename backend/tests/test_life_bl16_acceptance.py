"""BL16 任務 4：補齊規格 §9.2 與 §17.1 端到端閉環驗收測試（只新增，不改既有測試）。

涵蓋：
1. §9.2 第 1 列：客隊 9 安、主隊投手被打 8 安 → 首次 finalize 提示確認、force=True 保留完賽，
   結算後雙方各自保留個人數字（9 安與被打 8 安），不修改或平帳。
2. §9.2 第 2 列：確認提示期間其他人更新成績（data_version 遞增）→ 舊版本確認被 409 攔下，
   重讀後提示新差異，不沿用舊確認。
3. §9.2 第 3 列 ＋ §17.1 D01 端到端：同一球員同場兩筆打擊＋兩筆投球，工作重送兩次 →
   只有一次出賽、一張卡，投打成長事件各只計一次。
4. §17.1 P01 撤銷綁定補強：球員撤銷綁定後對卡片／置頂／挑戰／報告讀寫全面禁止（404）且帶 no-store。
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from app.core import config as core_config
from app.core.security import hash_password
from app.life.models import (
    LifeCharacter,
    LifeEvent,
    LifeGameResult,
    LifeJob,
    LifeLeagueSettings,
)
from app.life.r1_params import LineageCode
from app.life.rulesets import create_ruleset_version
from app.life.worker import run_worker_once_in_session
from app.models.game import Game, GameInning
from app.models.roster import Player, Season, Team
from app.models.tenancy import League, LeagueMembership, User
from app.services import report_image
from tests.conftest import (
    auth_headers,
    make_batting_line,
    make_batting_stat_line,
    make_lineup,
    make_pitching_line,
    make_season_roster,
)

TAIPEI = ZoneInfo("Asia/Taipei")


def _taipei_utc(y: int, m: int, d: int, hh: int = 0, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=TAIPEI).astimezone(timezone.utc)


def _setup_bl16_world(db, *, slug: str, capabilities: dict[str, str] | None = None) -> dict:
    league = League(name=f"BL16驗收聯盟-{slug}", slug=slug, status="active", sport="baseball")
    db.add(league)
    db.flush()
    season = Season(league_id=league.id, year=2026, name="2026 驗收季", is_current=True)
    home = Team(league_id=league.id, name="合成主隊", status="active")
    away = Team(league_id=league.id, name="合成客隊", status="active")
    db.add_all([season, home, away])
    db.flush()

    settings = LifeLeagueSettings(
        league_id=league.id,
        enabled=True,
        timezone="Asia/Taipei",
        capabilities=dict(capabilities or {}),
    )
    db.add(settings)
    db.flush()
    create_ruleset_version(db, league.id, "R1", effective_at=_taipei_utc(2026, 3, 1))

    pw = hash_password("Pass1234!")
    admin = User(
        league_id=league.id,
        email=f"adm-{slug}@bl16.invalid",
        password_hash=pw,
        display_name="合成管理員",
        role="admin",
        status="active",
    )
    user_h = User(
        league_id=league.id,
        email=f"uh-{slug}@bl16.invalid",
        password_hash=pw,
        display_name="合成主隊球員",
        role="user",
        status="active",
    )
    user_a = User(
        league_id=league.id,
        email=f"ua-{slug}@bl16.invalid",
        password_hash=pw,
        display_name="合成客隊球員",
        role="user",
        status="active",
    )
    db.add_all([admin, user_h, user_a])
    db.flush()
    db.add_all(
        [
            LeagueMembership(user_id=admin.id, league_id=league.id, role="admin", status="active"),
            LeagueMembership(user_id=user_h.id, league_id=league.id, role="user", status="active"),
            LeagueMembership(user_id=user_a.id, league_id=league.id, role="user", status="active"),
        ]
    )

    p_home = Player(league_id=league.id, team_id=home.id, user_id=user_h.id, name="合成主投", number=18)
    p_away = Player(league_id=league.id, team_id=away.id, user_id=user_a.id, name="合成客打", number=24)
    db.add_all([p_home, p_away])
    db.flush()

    init_attrs = {"POW": 34, "CON": 42, "EYE": 37, "SPD": 32, "DEF": 30, "ARM": 30, "CTL": 30, "STA": 31}
    ch_home = LifeCharacter(
        league_id=league.id,
        season_id=season.id,
        player_id=p_home.id,
        status="active",
        version=1,
        origin_code="city",
        lineage_code=LineageCode.TWO_WAY.value,
        initial_attributes=dict(init_attrs),
        activated_at=_taipei_utc(2026, 3, 20),
    )
    ch_away = LifeCharacter(
        league_id=league.id,
        season_id=season.id,
        player_id=p_away.id,
        status="active",
        version=1,
        origin_code="city",
        lineage_code=LineageCode.BATTER.value,
        initial_attributes=dict(init_attrs),
        activated_at=_taipei_utc(2026, 3, 20),
    )
    db.add_all([ch_home, ch_away])
    db.flush()

    return {
        "league": league,
        "season": season,
        "home": home,
        "away": away,
        "admin": admin,
        "user_h": user_h,
        "user_a": user_a,
        "p_home": p_home,
        "p_away": p_away,
        "ch_home": ch_home,
        "ch_away": ch_away,
    }


def _enable_life(monkeypatch, league_id: int) -> None:
    monkeypatch.setenv("LIFE_ENABLED", "true")
    monkeypatch.setenv("LIFE_PILOT_LEAGUE_IDS", str(league_id))
    core_config.get_settings.cache_clear()
    monkeypatch.setattr(report_image, "generate_report_image_job", lambda _gid: None)


def test_spec_9_2_row1_hit_discrepancy_9_vs_8_force_finalize_preserves_each_side(
    db_session, client, monkeypatch
) -> None:
    """SPEC §9.2 第 1 列：客隊合計 9 安、主隊投手被打 8 安 → 首次 finalize 回 needs_confirmation，
    選擇保留完賽（force=True）後結算，雙方個人數字原樣保留（9 與 8）不平帳。"""
    w = _setup_bl16_world(
        db_session,
        slug="s92-r1",
        capabilities={"pitching_bf_control": "complete"},
    )
    _enable_life(monkeypatch, w["league"].id)

    g = Game(
        league_id=w["league"].id,
        season_id=w["season"].id,
        code="S92-R1",
        game_date=date(2026, 4, 10),
        home_team_id=w["home"].id,
        away_team_id=w["away"].id,
        status="in_progress",
        data_version=1,
    )
    db_session.add(g)
    db_session.flush()
    db_session.add(GameInning(league_id=w["league"].id, game_id=g.id, inning_no=1, home_runs=2, away_runs=3))

    # 客隊打者合計 9 安（主角色 3 安 + 隊友兩名各 3 安）
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["away"], player=w["p_away"], bat_order=1, ab=4, h=3, r=1, rbi=1
    )
    for idx in (2, 3):
        tm = Player(league_id=w["league"].id, team_id=w["away"].id, name=f"客隊友{idx}", number=30 + idx)
        db_session.add(tm)
        db_session.flush()
        make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["away"], player=tm, bat_order=idx, ab=4, h=3, r=1, rbi=1
        )

    # 主隊打者得分 2 分匹配 GameInning
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["p_home"], bat_order=1, ab=3, h=2, r=2, rbi=2
    )
    # 主隊投手被打 8 安（與客隊合計 9 安差 1 安）
    r_home = make_season_roster(
        db_session, league_id=w["league"].id, season=w["season"], team=w["home"], player=w["p_home"]
    )
    make_pitching_line(
        db_session, game=g, team=w["home"], roster=r_home, seq=1, outs=9, bf=12, h=8, bb=0, so=2, r=3, er=3
    )
    r_away = make_season_roster(
        db_session, league_id=w["league"].id, season=w["season"], team=w["away"], player=w["p_away"]
    )
    make_pitching_line(
        db_session, game=g, team=w["away"], roster=r_away, seq=1, outs=9, bf=10, h=2, bb=0, so=1, r=2, er=2
    )
    db_session.commit()

    adm_h = auth_headers(w["admin"])
    # 1. 不帶 force → 回傳 needs_confirmation=True 且列出跨隊安打差異
    r_warn = client.post(
        f"/api/v1/games/{g.id}/finalize",
        json={"data_version": 1, "force": False},
        headers={**adm_h, "Idempotency-Key": "s92-r1-warn"},
    )
    assert r_warn.status_code == 200, r_warn.text
    warn_body = r_warn.json()
    assert warn_body["needs_confirmation"] is True and warn_body["game"] is None
    assert any(c["ok"] is False for c in warn_body["checks"])

    # 2. 管理員選擇保留完賽（force=True）→ 200 final
    r_fin = client.post(
        f"/api/v1/games/{g.id}/finalize",
        json={"data_version": 1, "force": True},
        headers={**adm_h, "Idempotency-Key": "s92-r1-force"},
    )
    assert r_fin.status_code == 200 and r_fin.json()["game"]["status"] == "final"

    # 3. 結算後檢視雙方個人卡片：各自數字完全不被平帳或修改
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 11, 12, 0))
    card_away = client.get(
        f"/api/v1/life/characters/{w['ch_away'].id}/games/{g.id}", headers=auth_headers(w["user_a"])
    ).json()
    card_home = client.get(
        f"/api/v1/life/characters/{w['ch_home'].id}/games/{g.id}", headers=auth_headers(w["user_h"])
    ).json()
    assert card_away["stats"]["batting"]["h"] == 3
    assert card_home["stats"]["pitching"]["h"] == 8  # 主隊投手被打 8 安原樣保留，未被改成 9


def test_spec_9_2_row2_stale_version_rejected_during_confirmation_prompt(
    db_session, client, monkeypatch
) -> None:
    """SPEC §9.2 第 2 列：確認提示期間其他人更新成績（data_version 變 2）→ 舊版本確認被 409 攔下，
    重讀後提示新差異且需用新 data_version 才能定稿。"""
    w = _setup_bl16_world(db_session, slug="s92-r2")
    _enable_life(monkeypatch, w["league"].id)

    g = Game(
        league_id=w["league"].id,
        season_id=w["season"].id,
        code="S92-R2",
        game_date=date(2026, 4, 12),
        home_team_id=w["home"].id,
        away_team_id=w["away"].id,
        status="in_progress",
        data_version=1,
    )
    db_session.add(g)
    db_session.flush()
    db_session.add(GameInning(league_id=w["league"].id, game_id=g.id, inning_no=1, home_runs=1, away_runs=2))
    bl_away = make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["away"], player=w["p_away"], bat_order=1, ab=4, h=3, r=2, rbi=2
    )
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["p_home"], bat_order=1, ab=3, h=1, r=1, rbi=1
    )
    r_home = make_season_roster(
        db_session, league_id=w["league"].id, season=w["season"], team=w["home"], player=w["p_home"]
    )
    make_pitching_line(db_session, game=g, team=w["home"], roster=r_home, seq=1, outs=9, bf=10, h=2, r=2, er=2)
    db_session.commit()

    adm_h = auth_headers(w["admin"])
    # 1. 管理員 A 送 finalize(data_version=1, force=False) → 收到確認提示
    r_prompt = client.post(
        f"/api/v1/games/{g.id}/finalize",
        json={"data_version": 1, "force": False},
        headers={**adm_h, "Idempotency-Key": "s92-r2-p1"},
    )
    assert r_prompt.status_code == 200 and r_prompt.json()["needs_confirmation"] is True

    # 2. 確認期間管理員 B 修改成績使 data_version 遞增為 2
    bl_away.h = 4
    g.data_version = 2
    db_session.commit()

    # 3. 管理員 A 沿用舊版本（data_version=1, force=True）送出 → 被 409 攔下！
    r_stale = client.post(
        f"/api/v1/games/{g.id}/finalize",
        json={"data_version": 1, "force": True},
        headers={**adm_h, "Idempotency-Key": "s92-r2-stale"},
    )
    assert r_stale.status_code == 409

    # 4. 重讀最新差異並以新版本（data_version=2）確認定稿 → 200 final
    r_recheck = client.post(
        f"/api/v1/games/{g.id}/finalize",
        json={"data_version": 2, "force": False},
        headers={**adm_h, "Idempotency-Key": "s92-r2-p2"},
    )
    assert r_recheck.status_code == 200 and r_recheck.json()["needs_confirmation"] is True
    r_ok = client.post(
        f"/api/v1/games/{g.id}/finalize",
        json={"data_version": 2, "force": True},
        headers={**adm_h, "Idempotency-Key": "s92-r2-ok"},
    )
    assert r_ok.status_code == 200 and r_ok.json()["game"]["status"] == "final"


def test_spec_9_2_row3_d01_two_way_multi_lines_and_duplicate_job_redelivery(
    db_session, client, monkeypatch
) -> None:
    """SPEC §9.2 第 3 列 ＋ §17.1 D01 端到端：同一球員同場兩筆打擊列＋兩筆投球列，
    工作重送兩次 → 只有一次出賽、一張卡，投打成長事件各只計一次。"""
    w = _setup_bl16_world(db_session, slug="s92-r3-d01")
    _enable_life(monkeypatch, w["league"].id)

    g = Game(
        league_id=w["league"].id,
        season_id=w["season"].id,
        code="D01-TW",
        game_date=date(2026, 4, 15),
        home_team_id=w["home"].id,
        away_team_id=w["away"].id,
        status="final",
        data_version=1,
        finalized_at=_taipei_utc(2026, 4, 15, 17, 0),
    )
    db_session.add(g)
    db_session.flush()
    db_session.add(GameInning(league_id=w["league"].id, game_id=g.id, inning_no=1, home_runs=4, away_runs=1))

    # 同一球員兩筆打擊列（bat_order=1 sub=0 與 bat_order=5 sub=1）＋兩筆投球列（seq=1 與 seq=2）
    roster = make_season_roster(
        db_session, league_id=w["league"].id, season=w["season"], team=w["home"], player=w["p_home"]
    )
    lu1 = make_lineup(db_session, game=g, team=w["home"], roster=roster, bat_order=1, sub_index=0)
    lu2 = make_lineup(db_session, game=g, team=w["home"], roster=roster, bat_order=5, sub_index=1, is_pinch=True)
    make_batting_line(db_session, lineup=lu1, ab=2, h=1, r=1, rbi=1)
    make_batting_line(db_session, lineup=lu2, ab=2, h=1, r=1, rbi=1)
    make_pitching_line(db_session, game=g, team=w["home"], roster=roster, seq=1, outs=3, bf=4, so=2)
    make_pitching_line(db_session, game=g, team=w["home"], roster=roster, seq=2, outs=3, bf=4, so=1)
    db_session.commit()

    t1 = _taipei_utc(2026, 4, 16, 12, 0)
    run_worker_once_in_session(db_session, now=t1)
    db_session.flush()

    # 刻意再塞入一筆重複的 character_replay 模擬工作重送第二次
    db_session.add(
        LifeJob(
            league_id=w["league"].id,
            season_id=w["season"].id,
            character_id=w["ch_home"].id,
            event_type="character_replay",
            data_version=0,
            source_fingerprint="d01-redeliver-2",
            state="pending",
            attempts=0,
            next_run_at=t1 + timedelta(minutes=1),
        )
    )
    db_session.flush()
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=2))
    db_session.flush()

    cards = db_session.execute(
        select(LifeGameResult).where(
            LifeGameResult.character_id == w["ch_home"].id, LifeGameResult.game_id == g.id
        )
    ).scalars().all()
    assert len(cards) == 1

    # 驗證合併後打擊為 4 AB 2 H、投球為 6 outs 3 SO，且有效事件不重複放大
    card_api = client.get(
        f"/api/v1/life/characters/{w['ch_home'].id}/games/{g.id}", headers=auth_headers(w["user_h"])
    ).json()
    assert card_api["stats"]["batting"]["ab"] == 4 and card_api["stats"]["batting"]["h"] == 2
    assert card_api["stats"]["pitching"]["outs"] == 6 and card_api["stats"]["pitching"]["so"] == 3
    active_events = db_session.execute(
        select(func.count())
        .select_from(LifeEvent)
        .where(
            LifeEvent.character_id == w["ch_home"].id,
            LifeEvent.game_id == g.id,
            LifeEvent.superseded_at.is_(None),
        )
    ).scalar_one()
    # 每個來源事件只計一次（出賽、勝場、安打、投球三振、投球出局）
    assert active_events > 0
    # 確認沒有重複的 (attr_code, source_code) 有效事件
    active_pairs = db_session.execute(
        select(LifeEvent.attr_code, LifeEvent.source_code, func.count())
        .where(
            LifeEvent.character_id == w["ch_home"].id,
            LifeEvent.game_id == g.id,
            LifeEvent.superseded_at.is_(None),
        )
        .group_by(LifeEvent.attr_code, LifeEvent.source_code)
        .having(func.count() > 1)
    ).all()
    assert active_pairs == []


def test_spec_17_1_p01_revoked_binding_blocks_all_reads_and_writes_with_no_store(
    db_session, client, monkeypatch
) -> None:
    """SPEC §17.1 P01 補強：撤銷球員綁定後，所有角色私人資料讀取與寫入（卡片、置頂、偏好、挑戰、徽章、狀態、報告）
    一律回 404 且帶 Cache-Control: private, no-store，/me 不回角色資料。"""
    w = _setup_bl16_world(db_session, slug="p01-unbind")
    _enable_life(monkeypatch, w["league"].id)

    g = Game(
        league_id=w["league"].id,
        season_id=w["season"].id,
        code="P01-G1",
        game_date=date(2026, 4, 10),
        home_team_id=w["home"].id,
        away_team_id=w["away"].id,
        status="final",
        data_version=1,
        finalized_at=_taipei_utc(2026, 4, 10, 17, 0),
    )
    db_session.add(g)
    db_session.flush()
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["away"], player=w["p_away"], bat_order=1, ab=4, h=2
    )
    db_session.flush()
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 11, 12, 0))
    db_session.commit()

    # 撤銷綁定（user_id 設為 None）
    w["p_away"].user_id = None
    db_session.commit()

    h = auth_headers(w["user_a"])
    cid = w["ch_away"].id

    r_me = client.get("/api/v1/life/me", headers=h)
    assert r_me.status_code == 200 and r_me.headers["cache-control"] == "private, no-store"
    assert r_me.json()["binding"]["state"] == "unbound" and "character" not in r_me.json()

    for method, url, payload, extra_h in [
        ("GET", f"/api/v1/life/characters/{cid}/games", None, {}),
        ("GET", f"/api/v1/life/characters/{cid}/games/{g.id}", None, {}),
        ("PATCH", f"/api/v1/life/characters/{cid}/games/{g.id}", {"pinned": True}, {}),
        ("PATCH", f"/api/v1/life/characters/{cid}/preferences", {"hidden": True}, {}),
        ("GET", f"/api/v1/life/characters/{cid}/badges", None, {}),
        ("GET", f"/api/v1/life/characters/{cid}/challenge", None, {}),
        ("PUT", f"/api/v1/life/characters/{cid}/challenge", {"target_code": "hit"}, {"Idempotency-Key": "p01-u1"}),
        ("GET", f"/api/v1/life/characters/{cid}/state", None, {}),
        ("GET", f"/api/v1/life/characters/{cid}/summary", None, {}),
    ]:
        r = client.request(method, url, json=payload, headers={**h, **extra_h})
        assert r.status_code == 404, f"{method} {url} 預期 404，實際 {r.status_code}: {r.text}"
        assert r.headers["cache-control"] == "private, no-store"
