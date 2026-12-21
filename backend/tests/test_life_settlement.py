"""BL10 結算工作、事件、卡片與獨立掃描程序測試（設計文件 §7、SPEC §16.2、§17.1 G01/D03/O01）。

涵蓋 BL10 全部核心驗收條件：
- #1  跨聯盟／跨賽季寫入防禦（assert_same_league_and_season）
- #2  完賽 → worker --once → 卡片、事件、角色目前屬性（規格算例 CON 42 → 45.51）
- #3  G01：同一場改判 1 安（data_version+1）→ CON 44.47，舊事件保留且 superseded_at 非空，卡片 id/pinned/seen_at 保留
- #4  重送不重算：來源沒變重跑多輪不新增事件、批次、卡片
- #5  重啟補漏（反序完賽仍依比賽實際先後計算）＋租約過期 running 工作接手
- #6  D03：過期工作不得提交（data_version／status／mvp_roster_id／更新批次四種情境）＋兩連線並發領取不重複處理
- #7  O01：LIFE_ENABLED 關、表被鎖／缺失、worker 未跑、戰報產圖失敗四種情境核心完賽皆成功＋核心零新增 app.life 引用
- #8  三層開關（全域、試辦名單、聯盟開關）與全域關閉不做事
- #9  不計成長場次（創角前、未知出賽）仍有卡片帶原因；非 final（reopened/void）更新卡片狀態並取代舊事件
- #10 剛確認創角觸發 character_replay 重播整季（創角前有卡不成長、創角後成長）
- #11 失敗處理：1/5/30 分鐘重試後轉 failed；資料不完整轉 needs_review；last_error_code 不含個資／堆疊；不擋其他工作
- #12 規則集：建立時寫入 R1 參數、批次綁定 ruleset_id、重播沿用批次綁定參數
- #13 跨聯盟資料隔離：A 聯盟工作絕不讀寫 B 聯盟
- #14 30 角色 × 20 場：完整比賽日分批聚合、查詢數與耗時實測
- #15 CLI 進入點 worker.main(["--once"])
"""
from __future__ import annotations

import logging
import re
import signal
import threading
import time as time_mod
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.session import get_db
from app.life import worker as life_worker
from app.life.models import (
    LifeBatch,
    LifeCharacter,
    LifeCharacterState,
    LifeEvent,
    LifeGameResult,
    LifeGameSource,
    LifeJob,
    LifeLeagueSettings,
    LifeRuleset,
)
from app.life.r1_params import DEFAULT_R1_PARAMS, LineageCode
from app.life.rulesets import create_ruleset_version
from app.life.settlement import (
    RETRY_BACKOFF_MINUTES,
    DataIncompleteError,
    TransientSettlementError,
    assert_same_league_and_season,
    claim_next_job,
    compute_game_fingerprint,
    execute_claimed_job,
    scan_pending_work,
)
from app.life.worker import main as worker_main
from app.life.worker import run_worker_once, run_worker_once_in_session
from app.main import app as fastapi_app
from app.models import (
    BattingLine,
    Game,
    GameInning,
    Player,
    Position,
    ReportImage,
    Season,
    SeasonRoster,
    Team,
)
from app.services import report_image, report_render
from app.services.report_image import generate_report_image_job as _real_report_job
from tests.conftest import (
    alembic_config,
    auth_headers,
    make_batting_line,
    make_batting_stat_line,
    make_league,
    make_lineup,
    make_pitching_line,
    make_season_roster,
    make_user,
)

REPO_ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# BL10 測試專用輔助（不修改 tests/life_helpers.py）
# ---------------------------------------------------------------------------

def _taipei_utc(y: int, m: int, d: int, hh: int = 0, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc)


def _spec_city_attrs() -> dict[str, str]:
    return {
        "POW": "34",
        "CON": "42",
        "EYE": "37",
        "SPD": "32",
        "DEF": "30",
        "ARM": "30",
        "CTL": "30",
        "STA": "31",
    }


def _enable_life_env(monkeypatch, *, enabled: bool = True, pilot_ids: list[int] | None = None) -> None:
    monkeypatch.setenv("LIFE_ENABLED", "true" if enabled else "false")
    ids_str = ",".join(str(i) for i in (pilot_ids or []))
    monkeypatch.setenv("LIFE_PILOT_LEAGUE_IDS", ids_str)
    get_settings.cache_clear()


@pytest.fixture(autouse=True)
def _reset_settings_cache():
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _setup_league_world(
    db: Session,
    *,
    slug: str,
    name: str = "BL10 合成聯盟",
    league_enabled: bool = True,
    capabilities: dict[str, str] | None = None,
) -> dict[str, Any]:
    league = make_league(db, name=name, slug=slug)
    admin = make_user(db, email=f"admin@{slug}.invalid", role="admin", league_id=league.id, display_name="管理員")
    season = Season(league_id=league.id, year=2026, name=f"{name} 2026", is_current=True)
    home = Team(league_id=league.id, name=f"{name} 紅隊")
    away = Team(league_id=league.id, name=f"{name} 藍隊")
    db.add_all([season, home, away])
    db.flush()

    settings_row = LifeLeagueSettings(
        league_id=league.id,
        enabled=league_enabled,
        timezone="Asia/Taipei",
        capabilities=dict(capabilities or {}),
    )
    db.add(settings_row)
    db.flush()

    pos_map = {
        p.code: p.id for p in db.query(Position).filter(Position.league_id == league.id).all()
    }
    return {
        "league": league,
        "admin": admin,
        "season": season,
        "home": home,
        "away": away,
        "pos_map": pos_map,
    }


def _make_active_character(
    db: Session,
    *,
    league_id: int,
    season_id: int,
    player_id: int,
    lineage: str = LineageCode.BATTER.value,
    origin: str = "city",
    initial_attributes: dict[str, str] | None = None,
    activated_at: datetime | None = None,
    version: int = 1,
) -> LifeCharacter:
    char = LifeCharacter(
        league_id=league_id,
        season_id=season_id,
        player_id=player_id,
        status="active",
        version=version,
        origin_code=origin,
        lineage_code=lineage,
        initial_attributes=dict(initial_attributes or _spec_city_attrs()),
        activated_at=activated_at or _taipei_utc(2026, 4, 1, 10, 0),
    )
    db.add(char)
    db.flush()
    return char


def _make_final_game(
    db: Session,
    *,
    world: dict[str, Any],
    game_date: date,
    code: str,
    home_runs: int = 1,
    away_runs: int = 3,
    data_version: int = 1,
    status: str = "final",
    start_time: time | None = None,
) -> Game:
    g = Game(
        league_id=world["league"].id,
        season_id=world["season"].id,
        game_date=game_date,
        start_time=start_time,
        home_team_id=world["home"].id,
        away_team_id=world["away"].id,
        status=status,
        data_version=data_version,
        code=code,
    )
    db.add(g)
    db.flush()
    db.add(
        GameInning(
            league_id=world["league"].id,
            game_id=g.id,
            inning_no=1,
            away_runs=away_runs,
            home_runs=home_runs,
        )
    )
    db.flush()
    return g


def _cleanup_committed_league(db_engine, league_id: int) -> None:
    """依外鍵順序清理已 commit 的測試聯盟（含 audit_logs、report_images 與全部 life_ 表）。"""
    with db_engine.begin() as conn:
        conn.execute(text("SELECT set_config('lock_timeout', '5000ms', true)"))
        conn.execute(text("SELECT set_config('statement_timeout', '15000ms', true)"))
        conn.execute(
            text("DELETE FROM audit_logs WHERE actor_id IN (SELECT id FROM users WHERE league_id = :l)"),
            {"l": league_id},
        )
        for tbl in (
            "life_season_summaries",
            "life_season_closures",
            "life_badges",
            "life_challenge_results",
            "life_challenge_choices",
            "life_events",
            "life_game_results",
            "life_character_state",
            "life_batches",
            "life_game_sources",
            "life_jobs",
            "life_audit",
            "life_characters",
            "life_rulesets",
            "life_league_settings",
            "report_images",
            "batting_lines",
            "pitching_lines",
            "game_lineups",
            "game_innings",
            "game_team_totals",
            "games",
            "season_rosters",
            "players",
            "teams",
            "seasons",
            "positions",
            "league_memberships",
            "users",
        ):
            conn.execute(text(f"DELETE FROM {tbl} WHERE league_id = :l"), {"l": league_id})
        conn.execute(text("DELETE FROM leagues WHERE id = :l"), {"l": league_id})


@contextmanager
def _committed_multi_conn_world(
    db_engine,
    *,
    slug: str,
    capabilities: dict[str, str] | None = None,
    lock_timeout_ms: int = 5000,
    statement_timeout_ms: int = 15000,
):
    """建立已 commit 的獨立測試聯盟供多連線並發／D03 掛勾測試使用，結束依外鍵順序清理。

    每一條透過 SessionFactory 開啟的交易皆強制套用 lock_timeout 與 statement_timeout，
    絕不允許跨連線測試無限等鎖卡死。
    """
    SessionFactory = sessionmaker(bind=db_engine, future=True)

    @event.listens_for(SessionFactory, "after_begin")
    def _set_test_timeouts(_session, _transaction, connection):
        connection.execute(
            text("SELECT set_config('lock_timeout', :lt, true)"),
            {"lt": f"{lock_timeout_ms}ms"},
        )
        connection.execute(
            text("SELECT set_config('statement_timeout', :st, true)"),
            {"st": f"{statement_timeout_ms}ms"},
        )

    league_id: int | None = None
    try:
        with SessionFactory() as s:
            w = _setup_league_world(s, slug=slug, capabilities=capabilities)
            league_id = w["league"].id
            p = Player(league_id=league_id, team_id=w["home"].id, name="並發測試員", number=7)
            s.add(p)
            s.flush()
            char = _make_active_character(
                s,
                league_id=league_id,
                season_id=w["season"].id,
                player_id=p.id,
                activated_at=_taipei_utc(2026, 4, 1, 10, 0),
            )
            g = _make_final_game(
                s,
                world=w,
                game_date=date(2026, 4, 5),
                code=f"{slug}-G1",
                home_runs=1,
                away_runs=3,
                data_version=1,
            )
            bl = make_batting_stat_line(
                s,
                game=g,
                season=w["season"],
                team=w["home"],
                player=p,
                ab=3,
                sh=1,
                h=2,
                r=1,
            )
            info = {
                "league_id": league_id,
                "season_id": w["season"].id,
                "home_id": w["home"].id,
                "away_id": w["away"].id,
                "player_id": p.id,
                "character_id": char.id,
                "game_id": g.id,
                "batting_line_id": bl.id,
                "session_factory": SessionFactory,
            }
            s.commit()
        yield info
    finally:
        if league_id is not None:
            _cleanup_committed_league(db_engine, league_id)


# ---------------------------------------------------------------------------
# 驗收 #1：跨聯盟／跨賽季一致性檢查
# ---------------------------------------------------------------------------

def test_cross_league_and_cross_season_scope_check(db_session):
    wa = _setup_league_world(db_session, slug="bl10-scope-a", name="甲盟")
    wb = _setup_league_world(db_session, slug="bl10-scope-b", name="乙盟")
    pa = Player(league_id=wa["league"].id, team_id=wa["home"].id, name="甲員", number=1)
    db_session.add(pa)
    db_session.flush()
    char_a = _make_active_character(
        db_session, league_id=wa["league"].id, season_id=wa["season"].id, player_id=pa.id
    )
    game_b = _make_final_game(db_session, world=wb, game_date=date(2026, 4, 5), code="B-G1")

    with pytest.raises(DataIncompleteError) as exc_info:
        assert_same_league_and_season(league_id=wa["league"].id, character=char_a, game=game_b)
    assert exc_info.value.error_code == "cross_league_mismatch"

    # 同聯盟不同賽季
    season_a2 = Season(league_id=wa["league"].id, year=2027, name="甲盟 2027", is_current=False)
    db_session.add(season_a2)
    db_session.flush()
    game_a2 = Game(
        league_id=wa["league"].id,
        season_id=season_a2.id,
        game_date=date(2027, 4, 5),
        home_team_id=wa["home"].id,
        away_team_id=wa["away"].id,
        status="final",
        code="A2-G1",
    )
    db_session.add(game_a2)
    db_session.flush()
    with pytest.raises(DataIncompleteError) as exc_s:
        assert_same_league_and_season(league_id=wa["league"].id, character=char_a, game=game_a2)
    assert exc_s.value.error_code == "cross_season_mismatch"


# ---------------------------------------------------------------------------
# 驗收 #2、#3 (G01)、#4 (重送不重算)
# ---------------------------------------------------------------------------

def test_finalize_to_card_spec_example_g01_revision_and_idempotency(db_session, monkeypatch):
    w = _setup_league_world(
        db_session,
        slug="bl10-g01",
        capabilities={"batting_sacrifices": "complete"},
    )
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p = Player(league_id=w["league"].id, team_id=w["home"].id, name="規格算例球員", number=10)
    db_session.add(p)
    db_session.flush()
    char = _make_active_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=p.id,
        lineage=LineageCode.BATTER.value,
        initial_attributes=_spec_city_attrs(),
        activated_at=_taipei_utc(2026, 4, 1, 10, 0),
    )

    # 首戰輸球（紅 1 : 藍 3）、2 安、1 犧牲觸擊 → CON 42.00 → 45.51
    g = _make_final_game(db_session, world=w, game_date=date(2026, 4, 5), code="G01-1", home_runs=1, away_runs=3)
    bl = make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=p, ab=3, sh=1, h=2, r=1)

    t1 = _taipei_utc(2026, 4, 5, 18, 0)
    cycle1 = run_worker_once_in_session(db_session, now=t1)
    assert cycle1.global_enabled is True
    assert any(r.outcome == "done" for r in cycle1.results)

    cstate = db_session.get(LifeCharacterState, char.id)
    assert cstate is not None
    assert cstate.current_attributes["CON"] == "45.51"
    assert cstate.season_peaks["CON"] == "45.51"

    card = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g.id)
    ).scalar_one()
    card_id_v1 = card.id
    assert card.state == "ready"
    assert card.counts_for_growth is True
    assert card.before_attrs["CON"] == "42.00"
    assert card.after_attrs["CON"] == "45.51"
    assert card.detail["ruleset_code"] == "R1"

    # 有效 CON 事件 delta 合計等於 3.51
    active_con_events = db_session.execute(
        select(LifeEvent).where(
            LifeEvent.character_id == char.id,
            LifeEvent.game_id == g.id,
            LifeEvent.attr_code == "CON",
            LifeEvent.superseded_at.is_(None),
        )
    ).scalars().all()
    assert len(active_con_events) == 3  # appearance, hit, sacrifice
    assert sum((e.delta for e in active_con_events), Decimal("0")) == Decimal("3.51")

    # 驗收 #4（重送不重算）：來源沒變再跑 3 輪，不新增任何事件、批次、卡片
    batches_before = db_session.query(LifeBatch).filter(LifeBatch.character_id == char.id).count()
    events_before = db_session.query(LifeEvent).filter(LifeEvent.character_id == char.id).count()
    cards_before = db_session.query(LifeGameResult).filter(LifeGameResult.character_id == char.id).count()
    for step in range(3):
        c_noop = run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=step + 1))
        assert c_noop.results == ()
    assert db_session.query(LifeBatch).filter(LifeBatch.character_id == char.id).count() == batches_before
    assert db_session.query(LifeEvent).filter(LifeEvent.character_id == char.id).count() == events_before
    assert db_session.query(LifeGameResult).filter(LifeGameResult.character_id == char.id).count() == cards_before

    # 模擬玩家置頂與已讀卡片，然後將同一場改判為 1 安並遞增 data_version（G01）
    seen_ts = _taipei_utc(2026, 4, 5, 19, 0)
    card.pinned = True
    card.seen_at = seen_ts
    bl.h = 1
    g.data_version += 1
    db_session.flush()

    t2 = t1 + timedelta(minutes=20)
    cycle2 = run_worker_once_in_session(db_session, now=t2)
    assert len(cycle2.results) == 1 and cycle2.results[0].outcome == "done"

    db_session.refresh(cstate)
    db_session.refresh(card)
    assert cstate.current_attributes["CON"] == "44.47"
    assert cstate.season_peaks["CON"] == "44.47"
    # 同一張卡片原地更新，id、pinned、seen_at 均保留
    assert card.id == card_id_v1
    assert card.pinned is True
    assert card.seen_at == seen_ts
    assert card.after_attrs["CON"] == "44.47"

    # 舊事件保留且標上 superseded_at；有效事件只有最新一組，CON 合計 2.47
    superseded_con = db_session.execute(
        select(LifeEvent).where(
            LifeEvent.character_id == char.id,
            LifeEvent.game_id == g.id,
            LifeEvent.attr_code == "CON",
            LifeEvent.superseded_at.is_not(None),
        )
    ).scalars().all()
    active_con_v2 = db_session.execute(
        select(LifeEvent).where(
            LifeEvent.character_id == char.id,
            LifeEvent.game_id == g.id,
            LifeEvent.attr_code == "CON",
            LifeEvent.superseded_at.is_(None),
        )
    ).scalars().all()
    assert len(superseded_con) == 3
    assert len(active_con_v2) == 3
    assert sum((e.delta for e in active_con_v2), Decimal("0")) == Decimal("2.47")


# ---------------------------------------------------------------------------
# 驗收 #5：重啟補漏（反序完賽仍依比賽先後）與過期租約接手
# ---------------------------------------------------------------------------

def test_restart_catchup_chronological_order_and_expired_lease_takeover(db_session, monkeypatch):
    w = _setup_league_world(db_session, slug="bl10-catchup")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p = Player(league_id=w["league"].id, team_id=w["home"].id, name="補漏球員", number=5)
    db_session.add(p)
    db_session.flush()
    # 初始 CON 59.00：打 1 場 1 安（+1.10*1.3=+1.43 → 60.43 跨過 60），
    # 下一場改用 0.6 階；所以兩場順序會影響最終 CON！
    init_attrs = {**_spec_city_attrs(), "CON": "59.00"}
    char = _make_active_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=p.id,
        lineage=LineageCode.BATTER.value,
        initial_attributes=init_attrs,
        activated_at=_taipei_utc(2026, 4, 1),
    )

    # Worker 未啟動期間：故意先完賽較晚日期（4/10，0 安），再完賽較早日期（4/05，1 安）
    g_late = _make_final_game(db_session, world=w, game_date=date(2026, 4, 10), code="LATE-G2")
    g_late.finalized_at = _taipei_utc(2026, 4, 10, 12, 0)
    make_batting_stat_line(db_session, game=g_late, season=w["season"], team=w["home"], player=p, ab=3, h=0, r=0)

    g_early = _make_final_game(db_session, world=w, game_date=date(2026, 4, 5), code="EARLY-G1")
    g_early.finalized_at = _taipei_utc(2026, 4, 11, 12, 0)  # 較晚完賽
    make_batting_stat_line(db_session, game=g_early, season=w["season"], team=w["home"], player=p, ab=3, h=1, r=1)
    db_session.flush()

    t0 = _taipei_utc(2026, 4, 12, 0, 0)
    run_worker_once_in_session(db_session, now=t0)

    c_early = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g_early.id)
    ).scalar_one()
    c_late = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g_late.id)
    ).scalar_one()
    # 必依比賽日期先後：4/05 先算 59.00 → 60.43，4/10 再從 60.43 以 0.6 階算 +0.23 → 60.66
    assert c_early.before_attrs["CON"] == "59.00"
    assert c_early.after_attrs["CON"] == "60.43"
    assert c_late.before_attrs["CON"] == "60.43"
    assert c_late.after_attrs["CON"] == "60.66"

    # 測試租約過期的 running 工作被新 worker 接手
    stuck_job = LifeJob(
        league_id=w["league"].id,
        season_id=w["season"].id,
        event_type="character_replay",
        character_id=char.id,
        data_version=char.version,
        source_fingerprint="stale-lease-test",
        state="running",
        attempts=1,
        lease_until=t0 - timedelta(seconds=10),  # 已過期
        next_run_at=t0 - timedelta(minutes=5),
        created_at=t0 - timedelta(minutes=5),
        updated_at=t0 - timedelta(minutes=5),
    )
    db_session.add(stuck_job)
    db_session.flush()

    claimed = claim_next_job(db_session, now=t0)
    assert claimed is not None and claimed.id == stuck_job.id
    assert claimed.attempts == 2
    assert claimed.lease_until is not None and claimed.lease_until > t0
    res = execute_claimed_job(db_session, claimed, now=t0)
    assert res.outcome == "done"
    assert claimed.state == "done"


# ---------------------------------------------------------------------------
# 驗收 #6 (D03)：過期工作不得提交（4 種變動情境）＋兩連線並發領取不重複處理
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("mutation_kind", ["data_version", "status", "mvp", "newer_batch"])
def test_d03_stale_job_discarded_and_rescheduled_before_commit(
    db_engine, migrated_schema, monkeypatch, mutation_kind: str
):
    with _committed_multi_conn_world(
        db_engine,
        slug=f"bl10-d03-{mutation_kind}",
        capabilities={"batting_sacrifices": "complete"},
    ) as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        SF = info["session_factory"]
        t0 = _taipei_utc(2026, 4, 6, 10, 0)

        # 先確保 R1 規則集已存在（避免 s 的懶初始化交易鎖與 hook 內 s2 建版互相等待），再掃描並領取
        with SF() as s:
            rs_init = create_ruleset_version(
                s, info["league_id"], "R1", params=DEFAULT_R1_PARAMS.to_json_dict(), effective_at=t0 - timedelta(hours=1)
            )
            ruleset_id = rs_init.id
            scan_pending_work(s, now=t0)
            s.commit()
        with SF() as s:
            job = claim_next_job(s, now=t0)
            assert job is not None and job.event_type == "game_changed"
            job_id = job.id
            s.commit()

        # 注入提交前掛勾：用另一條獨立連線在「計算完成、提交前」製造來源或批次異動
        def hook(_db: Session, _job: LifeJob) -> None:
            with SF() as s2:
                g2 = s2.get(Game, info["game_id"])
                assert g2 is not None
                if mutation_kind == "data_version":
                    g2.data_version += 1
                elif mutation_kind == "status":
                    g2.status = "reopened"
                elif mutation_kind == "mvp":
                    sr = s2.execute(
                        select(SeasonRoster).where(SeasonRoster.player_id == info["player_id"])
                    ).scalar_one()
                    g2.mvp_roster_id = sr.id
                elif mutation_kind == "newer_batch":
                    b = LifeBatch(
                        league_id=info["league_id"],
                        character_id=info["character_id"],
                        ruleset_id=ruleset_id,
                        character_version=1,
                        state="active",
                        created_at=t0,
                        completed_at=t0,
                    )
                    s2.add(b)
                s2.commit()

        with SF() as s:
            claimed = s.get(LifeJob, job_id)
            assert claimed is not None
            outcome = execute_claimed_job(s, claimed, now=t0, before_commit_hook=hook)
            s.commit()

        assert outcome.outcome == "discarded_stale"
        assert outcome.batches_discarded == 1

        # 驗證：舊結果未寫入 life_character_state / life_game_results，且已留下 discarded 批次與重新排程
        with SF() as s:
            assert s.get(LifeCharacterState, info["character_id"]) is None
            assert (
                s.query(LifeGameResult).filter(LifeGameResult.character_id == info["character_id"]).count()
                == 0
            )
            discarded = (
                s.query(LifeBatch)
                .filter(LifeBatch.character_id == info["character_id"], LifeBatch.state == "discarded")
                .count()
            )
            assert discarded == 1
            pending_cnt = (
                s.query(LifeJob)
                .filter(LifeJob.league_id == info["league_id"], LifeJob.state == "pending")
                .count()
            )
            assert pending_cnt >= 1


def test_two_concurrent_workers_do_not_claim_same_job(db_engine, migrated_schema, monkeypatch):
    with _committed_multi_conn_world(db_engine, slug="bl10-race-claim") as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        SF = info["session_factory"]
        t0 = _taipei_utc(2026, 4, 6, 10, 0)

        with SF() as s:
            job = LifeJob(
                league_id=info["league_id"],
                season_id=info["season_id"],
                event_type="game_changed",
                game_id=info["game_id"],
                data_version=1,
                source_fingerprint="race-fp",
                state="pending",
                next_run_at=t0,
                created_at=t0,
                updated_at=t0,
            )
            s.add(job)
            s.commit()
            target_job_id = job.id

        barrier = threading.Barrier(2)
        claimed_ids: list[int | None] = [None, None]
        errors: list[Exception] = []

        def worker_claim(slot: int) -> None:
            try:
                with SF() as s:
                    barrier.wait(timeout=5)
                    j = claim_next_job(s, now=t0)
                    claimed_ids[slot] = j.id if j is not None else None
                    # 刻意短暫持鎖再 commit，確保兩條連線真正同時撞 FOR UPDATE SKIP LOCKED
                    time_mod.sleep(0.15)
                    s.commit()
            except Exception as exc:  # pragma: no cover
                errors.append(exc)

        t1 = threading.Thread(target=worker_claim, args=(0,))
        t2 = threading.Thread(target=worker_claim, args=(1,))
        t1.start()
        t2.start()
        t1.join(timeout=10)
        t2.join(timeout=10)

        assert not errors, errors
        assert sorted(x for x in claimed_ids if x is not None) == [target_job_id]
        assert claimed_ids.count(None) == 1

        # 順帶驗證 run_worker_once 獨立交易入口可完整消化並寫入狀態
        summary = run_worker_once(session_factory=SF, now=t0 + timedelta(minutes=5))
        assert summary.global_enabled is True
        with SF() as s:
            assert s.get(LifeCharacterState, info["character_id"]) is not None


# ---------------------------------------------------------------------------
# 驗收 #7 (O01)：四種故障／停用情境下核心完賽皆成功，恢復後 worker 自動補上
# ---------------------------------------------------------------------------

def test_o01_core_finalize_unaffected_by_life_off_missing_tables_locked_or_report_failure(
    db_engine, migrated_schema, monkeypatch
):
    # 1. 靜態檢查：backend/app 底下 life 以外僅 models/__init__.py 與 main.py 引用 app.life
    app_dir = REPO_ROOT / "backend" / "app"
    life_refs: list[str] = []
    for py_file in app_dir.rglob("*.py"):
        rel = py_file.relative_to(app_dir).as_posix()
        if rel.startswith("life/"):
            continue
        content = py_file.read_text(encoding="utf-8")
        if re.search(r"\bapp\.life\b", content):
            life_refs.append(rel)
    assert set(life_refs) == {"models/__init__.py", "main.py"}

    # 2. (a) LIFE_ENABLED=False + (b) 全部 10 張 life 表被 ACCESS EXCLUSIVE 鎖住 +
    #    (c) worker 未跑 + (d) 戰報底層產圖真的拋例外 → 核心完賽與重開皆照常 200
    SF = sessionmaker(bind=db_engine, future=True)

    @event.listens_for(SF, "after_begin")
    def _set_timeouts(_session, _tx, connection):
        connection.execute(text("SELECT set_config('lock_timeout', '5000ms', true)"))
        connection.execute(text("SELECT set_config('statement_timeout', '15000ms', true)"))

    def _override_get_db():
        s = SF()
        try:
            yield s
        finally:
            s.close()

    league_id: int | None = None
    try:
        with SF() as s:
            w = _setup_league_world(s, slug="bl10-o01", capabilities={"batting_sacrifices": "complete"})
            league_id = w["league"].id
            season_id = w["season"].id
            home_id = w["home"].id
            away_id = w["away"].id
            p_home = Player(league_id=league_id, team_id=home_id, name="O01主", number=1)
            p_away = Player(league_id=league_id, team_id=away_id, name="O01客", number=2)
            s.add_all([p_home, p_away])
            s.flush()
            char = _make_active_character(
                s,
                league_id=league_id,
                season_id=season_id,
                player_id=p_home.id,
                activated_at=_taipei_utc(2026, 4, 1),
            )
            char_id = char.id
            headers = auth_headers(w["admin"])
            s.commit()

        _enable_life_env(monkeypatch, enabled=False, pilot_ids=[league_id])

        # (d) 恢復真正的背景產圖工作並讓底層 _render 實際拋出例外：核心完賽照常 200、不產生快取、個人結算不受影響
        render_attempts: list[int] = []

        def _exploding_render(_html: str) -> bytes:
            render_attempts.append(1)
            raise RuntimeError("chromium_render_failed")

        monkeypatch.setattr(report_image, "generate_report_image_job", _real_report_job)
        monkeypatch.setattr(report_render, "_render", _exploding_render)
        monkeypatch.setattr(report_image, "session_factory", SF)

        # (b) 在另一條獨立連線以 ACCESS EXCLUSIVE 鎖住全部 10 張 life_ 表，驗證核心建賽／完賽／重開皆零阻塞回 200
        all_life_tables = (
            "life_league_settings, life_rulesets, life_characters, life_audit, "
            "life_jobs, life_game_sources, life_batches, life_character_state, "
            "life_game_results, life_events, "
            "life_challenge_choices, life_challenge_results, life_badges"
        )
        lock_conn = db_engine.connect()
        lock_tx = lock_conn.begin()
        fastapi_app.dependency_overrides[get_db] = _override_get_db
        try:
            lock_conn.execute(text("SELECT set_config('lock_timeout', '5000ms', true)"))
            lock_conn.execute(text("SELECT set_config('statement_timeout', '15000ms', true)"))
            lock_conn.execute(text(f"LOCK TABLE {all_life_tables} IN ACCESS EXCLUSIVE MODE"))

            with TestClient(fastapi_app) as tc:
                create_r = tc.post(
                    "/api/v1/games",
                    json={
                        "season_id": season_id,
                        "game_date": "2026-04-08",
                        "home_team_id": home_id,
                        "away_team_id": away_id,
                        "code": "O01-G1",
                    },
                    headers=headers,
                )
                assert create_r.status_code == 201, create_r.text
                gid = create_r.json()["id"]
                dv = create_r.json()["data_version"]

                def put(path: str, body: dict[str, Any]) -> Any:
                    nonlocal dv
                    r = tc.put(f"/api/v1/games/{gid}/{path}", json={**body, "data_version": dv}, headers=headers)
                    assert r.status_code == 200, r.text
                    dv += 1
                    return r.json()

                hl = put(f"lineups/{home_id}", {"rows": [{"number": 1, "bat_order": 1, "sub_index": 0}]})
                al = put(f"lineups/{away_id}", {"rows": [{"number": 2, "bat_order": 1, "sub_index": 0}]})
                put(f"batting/{home_id}", {"lines": [{"lineup_id": hl[0]["id"], "ab": 3, "h": 2, "sh": 1, "r": 1}]})
                put(f"batting/{away_id}", {"lines": [{"lineup_id": al[0]["id"], "ab": 3, "h": 1, "r": 3}]})
                put(f"pitching/{home_id}", {"lines": [{"number": 1, "seq": 1, "outs": 3, "bf": 3, "ab": 3, "h": 1, "r": 3, "er": 3}]})
                put(f"pitching/{away_id}", {"lines": [{"number": 2, "seq": 1, "outs": 3, "bf": 4, "ab": 3, "h": 2, "r": 1, "er": 1}]})
                put("innings", {"innings": [{"inning_no": 1, "away_runs": 3, "home_runs": 1}]})
                put("team-totals", {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}})

                fin = tc.post(
                    f"/api/v1/games/{gid}/finalize",
                    json={"data_version": dv, "force": False},
                    headers={**headers, "Idempotency-Key": "bl10-o01-fin-1"},
                )
                assert fin.status_code == 200, fin.text
                assert fin.json()["game"]["status"] == "final"
                assert fin.json()["needs_confirmation"] is False
                dv = fin.json()["game"]["data_version"]
                assert len(render_attempts) == 1

                # 全部 life 表被鎖住時，核心重開（reopen）與再次完賽亦照常 200
                reopen = tc.post(
                    f"/api/v1/games/{gid}/reopen",
                    json={"data_version": dv, "reason": "O01鎖表重開驗證"},
                    headers=headers,
                )
                assert reopen.status_code == 200, reopen.text
                assert reopen.json()["status"] == "reopened"
                dv = reopen.json()["data_version"]

                fin2 = tc.post(
                    f"/api/v1/games/{gid}/finalize",
                    json={"data_version": dv, "force": False},
                    headers={**headers, "Idempotency-Key": "bl10-o01-fin-2"},
                )
                assert fin2.status_code == 200, fin2.text
                assert fin2.json()["game"]["status"] == "final"
                assert len(render_attempts) == 2
        finally:
            fastapi_app.dependency_overrides.pop(get_db, None)
            lock_tx.rollback()
            lock_conn.close()

        # 確認戰報快取確實未產生（產圖皆拋例外），但恢復開關並跑正式多連線 run_worker_once → 個人結算自動完成（CON 42 → 45.51）
        with SF() as s:
            assert s.query(ReportImage).filter(ReportImage.game_id == gid).count() == 0

        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[league_id])
        run_worker_once(session_factory=SF, now=_taipei_utc(2026, 4, 8, 20, 0))
        with SF() as s:
            cstate = s.get(LifeCharacterState, char_id)
            assert cstate is not None
            assert cstate.current_attributes["CON"] == "45.51"
    finally:
        if league_id is not None:
            _cleanup_committed_league(db_engine, league_id)


def _drop_token_version_added_above(db_engine, cfg) -> None:
    """Undo the hand-added users.token_version (see the test below) while the
    schema is still below 0023, so upgrading to head can add it normally."""
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory

    with db_engine.begin() as conn:
        current = MigrationContext.configure(conn).get_current_revision()
        # 0023 or anything after it (e.g. head) already owns the column.
        applied = {r.revision for r in ScriptDirectory.from_config(cfg).iterate_revisions(current, "base")}
        if "20261220_0023" not in applied:
            conn.execute(text("ALTER TABLE users DROP COLUMN IF EXISTS token_version"))


def test_o01_core_finalize_and_reopen_succeed_when_six_settlement_tables_missing(
    db_engine, migrated_schema, monkeypatch
):
    """驗收 #7 (O01)：六張 BL10 結算表尚未建立（降版至 0018）時，核心建賽／完賽／重開皆回 200；升回 0019 後 worker 自動補上。"""
    cfg = alembic_config()
    SF = sessionmaker(bind=db_engine, future=True)

    @event.listens_for(SF, "after_begin")
    def _set_timeouts(_session, _tx, connection):
        connection.execute(text("SELECT set_config('lock_timeout', '5000ms', true)"))
        connection.execute(text("SELECT set_config('statement_timeout', '15000ms', true)"))

    def _override_get_db():
        s = SF()
        try:
            yield s
        finally:
            s.close()

    league_id: int | None = None
    try:
        # 降版至 20261219_0018：六張 BL10 結算表完全不存在
        command.downgrade(cfg, "20261219_0018")
        # T38: 0023 (after the life migrations) adds users.token_version, which
        # the current core code reads. Put it back so this stays "BL10 tables
        # missing, core schema current"; dropped again before upgrading.
        with db_engine.begin() as conn:
            conn.execute(text("ALTER TABLE users ADD COLUMN token_version integer NOT NULL DEFAULT 0"))
        with db_engine.connect() as conn:
            existing_life = {
                r[0]
                for r in conn.execute(
                    text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename LIKE 'life\\_%'")
                ).all()
            }
            assert "life_jobs" not in existing_life
            assert "life_game_results" not in existing_life

        with SF() as s:
            w = _setup_league_world(s, slug="bl10-o01-notbl", capabilities={"batting_sacrifices": "complete"})
            league_id = w["league"].id
            season_id = w["season"].id
            home_id = w["home"].id
            away_id = w["away"].id
            p_home = Player(league_id=league_id, team_id=home_id, name="缺表主", number=1)
            p_away = Player(league_id=league_id, team_id=away_id, name="缺表客", number=2)
            s.add_all([p_home, p_away])
            s.flush()
            char = _make_active_character(
                s,
                league_id=league_id,
                season_id=season_id,
                player_id=p_home.id,
                activated_at=_taipei_utc(2026, 4, 1),
            )
            char_id = char.id
            headers = auth_headers(w["admin"])
            s.commit()

        fastapi_app.dependency_overrides[get_db] = _override_get_db
        try:
            with TestClient(fastapi_app) as tc:
                cr = tc.post(
                    "/api/v1/games",
                    json={
                        "season_id": season_id,
                        "game_date": "2026-04-09",
                        "home_team_id": home_id,
                        "away_team_id": away_id,
                        "code": "O01-NOTBL-G1",
                    },
                    headers=headers,
                )
                assert cr.status_code == 201, cr.text
                gid = cr.json()["id"]
                dv = cr.json()["data_version"]

                def put(path: str, body: dict[str, Any]) -> Any:
                    nonlocal dv
                    r = tc.put(f"/api/v1/games/{gid}/{path}", json={**body, "data_version": dv}, headers=headers)
                    assert r.status_code == 200, r.text
                    dv += 1
                    return r.json()

                hl = put(f"lineups/{home_id}", {"rows": [{"number": 1, "bat_order": 1, "sub_index": 0}]})
                al = put(f"lineups/{away_id}", {"rows": [{"number": 2, "bat_order": 1, "sub_index": 0}]})
                put(f"batting/{home_id}", {"lines": [{"lineup_id": hl[0]["id"], "ab": 3, "h": 2, "sh": 1, "r": 1}]})
                put(f"batting/{away_id}", {"lines": [{"lineup_id": al[0]["id"], "ab": 3, "h": 1, "r": 3}]})
                put(f"pitching/{home_id}", {"lines": [{"number": 1, "seq": 1, "outs": 3, "bf": 3, "ab": 3, "h": 1, "r": 3, "er": 3}]})
                put(f"pitching/{away_id}", {"lines": [{"number": 2, "seq": 1, "outs": 3, "bf": 4, "ab": 3, "h": 2, "r": 1, "er": 1}]})
                put("innings", {"innings": [{"inning_no": 1, "away_runs": 3, "home_runs": 1}]})
                put("team-totals", {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}})

                fin = tc.post(
                    f"/api/v1/games/{gid}/finalize",
                    json={"data_version": dv, "force": False},
                    headers={**headers, "Idempotency-Key": "bl10-o01-notbl-f1"},
                )
                assert fin.status_code == 200 and fin.json()["game"]["status"] == "final"
                dv = fin.json()["game"]["data_version"]

                reopen = tc.post(
                    f"/api/v1/games/{gid}/reopen",
                    json={"data_version": dv, "reason": "缺表重開驗證"},
                    headers=headers,
                )
                assert reopen.status_code == 200 and reopen.json()["status"] == "reopened"
                dv = reopen.json()["data_version"]

                fin2 = tc.post(
                    f"/api/v1/games/{gid}/finalize",
                    json={"data_version": dv, "force": False},
                    headers={**headers, "Idempotency-Key": "bl10-o01-notbl-f2"},
                )
                assert fin2.status_code == 200 and fin2.json()["game"]["status"] == "final"
        finally:
            fastapi_app.dependency_overrides.pop(get_db, None)

        # 恢復升到 head (0019) 並以正式多連線 run_worker_once 補結算 → CON 42 → 45.51
        _drop_token_version_added_above(db_engine, cfg)
        command.upgrade(cfg, "head")
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[league_id])
        run_worker_once(session_factory=SF, now=_taipei_utc(2026, 4, 9, 20, 0))
        with SF() as s:
            cstate = s.get(LifeCharacterState, char_id)
            assert cstate is not None
            assert cstate.current_attributes["CON"] == "45.51"
    finally:
        # 確保還原為 head 並清理本次測試聯盟資料
        _drop_token_version_added_above(db_engine, cfg)
        command.upgrade(cfg, "head")
        if league_id is not None:
            _cleanup_committed_league(db_engine, league_id)


# ---------------------------------------------------------------------------
# 驗收 #8：三層開關與全域關閉不做事
# ---------------------------------------------------------------------------

def test_three_layer_switches_gate_worker_writes(db_session, monkeypatch):
    w_on = _setup_league_world(db_session, slug="bl10-sw-on", league_enabled=True)
    w_off_league = _setup_league_world(db_session, slug="bl10-sw-off", league_enabled=False)
    w_not_pilot = _setup_league_world(db_session, slug="bl10-sw-nopilot", league_enabled=True)

    for w in (w_on, w_off_league, w_not_pilot):
        p = Player(league_id=w["league"].id, team_id=w["home"].id, name="開關員", number=1)
        db_session.add(p)
        db_session.flush()
        _make_active_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=p.id)
        g = _make_final_game(db_session, world=w, game_date=date(2026, 4, 5), code=f"{w['league'].slug}-G1")
        make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=p, ab=3, h=1, r=1)

    t0 = _taipei_utc(2026, 4, 6, 12, 0)

    # 全域關閉 → 完全不做事（零寫入）
    _enable_life_env(monkeypatch, enabled=False, pilot_ids=[w_on["league"].id, w_off_league["league"].id])
    c_off = run_worker_once_in_session(db_session, now=t0)
    assert c_off.global_enabled is False and c_off.scan is None and c_off.results == ()
    assert db_session.query(LifeJob).count() == 0

    # 全域開啟、只把 w_on 與 w_off_league 放試辦名單 → 只有 w_on 被處理，另兩盟零寫入
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w_on["league"].id, w_off_league["league"].id])
    c_on = run_worker_once_in_session(db_session, now=t0)
    assert c_on.scan is not None and c_on.scan.eligible_leagues == (w_on["league"].id,)
    assert db_session.query(LifeGameResult).filter(LifeGameResult.league_id == w_on["league"].id).count() == 1
    assert db_session.query(LifeJob).filter(LifeJob.league_id == w_off_league["league"].id).count() == 0
    assert db_session.query(LifeJob).filter(LifeJob.league_id == w_not_pilot["league"].id).count() == 0


# ---------------------------------------------------------------------------
# 驗收 #9 & #10：不計成長卡片（創角前、未知）、非 final（reopened/void）、剛確認創角重播
# ---------------------------------------------------------------------------

def test_non_growth_cards_non_final_games_and_new_character_replay(db_session, monkeypatch):
    w = _setup_league_world(db_session, slug="bl10-cards")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p = Player(league_id=w["league"].id, team_id=w["home"].id, name="全流程員", number=9)
    db_session.add(p)
    db_session.flush()

    # 創角前（4/03）已完賽一場；創角後（4/12）一場未知出賽（打序全 0）；4/15 正式出賽；4/18 之後改 void
    g_pre = _make_final_game(db_session, world=w, game_date=date(2026, 4, 3), code="PRE-ACT")
    make_batting_stat_line(db_session, game=g_pre, season=w["season"], team=w["home"], player=p, ab=3, h=2, r=1)

    g_unk = _make_final_game(db_session, world=w, game_date=date(2026, 4, 12), code="UNK-APP")
    make_batting_stat_line(db_session, game=g_unk, season=w["season"], team=w["home"], player=p, ab=0, h=0, r=0)

    g_ok = _make_final_game(db_session, world=w, game_date=date(2026, 4, 15), code="OK-APP")
    make_batting_stat_line(db_session, game=g_ok, season=w["season"], team=w["home"], player=p, ab=3, h=1, r=1)

    g_void = _make_final_game(db_session, world=w, game_date=date(2026, 4, 18), code="TO-VOID")
    make_batting_stat_line(db_session, game=g_void, season=w["season"], team=w["home"], player=p, ab=3, h=1, r=1)

    # 先跑一輪（尚未創角，只記錄 game_sources）
    t0 = _taipei_utc(2026, 4, 19, 10, 0)
    run_worker_once_in_session(db_session, now=t0)

    # 現在確認創角（activated_at = 4/10）：下一輪掃描應自動建立 character_replay 並重播整季！
    char = _make_active_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=p.id,
        activated_at=_taipei_utc(2026, 4, 10, 12, 0),
    )
    cycle_replay = run_worker_once_in_session(db_session, now=t0 + timedelta(minutes=1))
    assert any(r.event_type == "character_replay" and r.outcome == "done" for r in cycle_replay.results)

    cards = {
        c.game_id: c
        for c in db_session.execute(
            select(LifeGameResult).where(LifeGameResult.character_id == char.id)
        ).scalars().all()
    }
    assert set(cards.keys()) == {g_pre.id, g_unk.id, g_ok.id, g_void.id}
    assert cards[g_pre.id].counts_for_growth is False
    assert cards[g_pre.id].skip_growth_reason == "before_activation"
    assert cards[g_unk.id].counts_for_growth is False
    assert cards[g_unk.id].skip_growth_reason == "appearance_unknown"
    assert cards[g_ok.id].counts_for_growth is True
    assert cards[g_void.id].counts_for_growth is True

    # 將 g_ok 重開為 reopened、將 g_void 作廢為 void（兩者皆不遞增 data_version！）
    cards[g_ok.id].pinned = True
    cards[g_void.id].pinned = True
    g_ok.status = "reopened"
    g_void.status = "void"
    db_session.flush()

    run_worker_once_in_session(db_session, now=t0 + timedelta(minutes=5))
    db_session.refresh(cards[g_ok.id])
    db_session.refresh(cards[g_void.id])
    assert cards[g_ok.id].state == "revising" and cards[g_ok.id].pinned is True
    assert cards[g_void.id].state == "cancelled" and cards[g_void.id].pinned is True

    # 兩場原有的有效事件均已被標上 superseded_at，且目前屬性回到初始值
    active_ev_cnt = (
        db_session.query(LifeEvent)
        .filter(LifeEvent.character_id == char.id, LifeEvent.superseded_at.is_(None))
        .count()
    )
    assert active_ev_cnt == 0
    cstate = db_session.get(LifeCharacterState, char.id)
    assert cstate is not None and cstate.current_attributes["CON"] == "42.00"


# ---------------------------------------------------------------------------
# 驗收 #11：失敗處理（1/5/30 分鐘重試 → failed、needs_review、錯誤碼潔淨、不擋他筆）
# ---------------------------------------------------------------------------

def test_retry_backoff_failed_needs_review_and_non_blocking(db_session, monkeypatch):
    w = _setup_league_world(db_session, slug="bl10-retry")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p_bad = Player(league_id=w["league"].id, team_id=w["home"].id, name="缺料角色", number=1)
    p_good = Player(league_id=w["league"].id, team_id=w["home"].id, name="正常角色", number=2)
    db_session.add_all([p_bad, p_good])
    db_session.flush()

    # 故意建立缺少 initial_attributes 的 active 角色 → 應標 needs_review 且不阻擋 p_good
    char_bad = LifeCharacter(
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=p_bad.id,
        status="active",
        version=1,
        lineage_code=None,
        initial_attributes=None,
        activated_at=None,
    )
    db_session.add(char_bad)
    char_good = _make_active_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=p_good.id
    )
    g = _make_final_game(db_session, world=w, game_date=date(2026, 4, 5), code="RETRY-G1")
    make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=p_good, ab=3, h=1, r=1)
    db_session.flush()

    t0 = _taipei_utc(2026, 4, 6, 10, 0)
    # 排入 1 筆壞角色重播 + 1 筆好角色重播
    j_bad = LifeJob(
        league_id=w["league"].id,
        season_id=w["season"].id,
        event_type="character_replay",
        character_id=char_bad.id,
        data_version=1,
        source_fingerprint="bad-char",
        state="pending",
        next_run_at=t0,
        created_at=t0,
        updated_at=t0,
    )
    j_good = LifeJob(
        league_id=w["league"].id,
        season_id=w["season"].id,
        event_type="character_replay",
        character_id=char_good.id,
        data_version=1,
        source_fingerprint="good-char",
        state="pending",
        next_run_at=t0,
        created_at=t0,
        updated_at=t0,
    )
    db_session.add_all([j_bad, j_good])
    db_session.flush()

    # 同輪執行：j_bad 轉 needs_review，但 j_good 不受阻擋順利 done
    c_bad = claim_next_job(db_session, now=t0)
    assert c_bad is not None and c_bad.id == j_bad.id
    res_bad = execute_claimed_job(db_session, c_bad, now=t0)
    assert res_bad.outcome == "needs_review"
    assert j_bad.state == "needs_review"
    assert j_bad.last_error_code == "character_data_incomplete"
    assert "缺料角色" not in (j_bad.last_error_code or "")

    c_good = claim_next_job(db_session, now=t0)
    assert c_good is not None and c_good.id == j_good.id
    res_good = execute_claimed_job(db_session, c_good, now=t0)
    assert res_good.outcome == "done"
    assert db_session.get(LifeCharacterState, char_good.id) is not None

    # 測試暫時性錯誤 1、5、30 分鐘退避重試後轉 failed
    j_trans = LifeJob(
        league_id=w["league"].id,
        season_id=w["season"].id,
        event_type="character_replay",
        character_id=char_good.id,
        data_version=99,
        source_fingerprint="transient-test",
        state="pending",
        next_run_at=t0,
        created_at=t0,
        updated_at=t0,
    )
    db_session.add(j_trans)
    db_session.flush()

    def _raise_transient(_db: Session, _job: LifeJob) -> None:
        raise TransientSettlementError("DB Timeout! player=王小明 Traceback...")

    now_cursor = t0
    for expected_min in RETRY_BACKOFF_MINUTES:
        cl = claim_next_job(db_session, now=now_cursor)
        assert cl is not None and cl.id == j_trans.id
        out = execute_claimed_job(db_session, cl, now=now_cursor, before_commit_hook=_raise_transient)
        assert out.outcome == "retry_scheduled"
        assert cl.state == "pending"
        assert cl.next_run_at == now_cursor + timedelta(minutes=expected_min)
        assert cl.last_error_code is not None and re.fullmatch(r"[a-z0-9_]{1,64}", cl.last_error_code)
        assert "王小明" not in cl.last_error_code
        now_cursor = cl.next_run_at

    # 第 4 次仍失敗 → 轉 failed
    cl4 = claim_next_job(db_session, now=now_cursor)
    assert cl4 is not None and cl4.id == j_trans.id
    out4 = execute_claimed_job(db_session, cl4, now=now_cursor, before_commit_hook=_raise_transient)
    assert out4.outcome == "failed"
    assert cl4.state == "failed"


# ---------------------------------------------------------------------------
# 驗收 #12：規則集參數快照與重播沿用批次綁定參數
# ---------------------------------------------------------------------------

def test_ruleset_params_persisted_and_replay_uses_bound_ruleset(db_session, monkeypatch):
    w = _setup_league_world(db_session, slug="bl10-ruleset")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p = Player(league_id=w["league"].id, team_id=w["home"].id, name="規則集測試員", number=3)
    db_session.add(p)
    db_session.flush()
    char = _make_active_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=p.id,
        lineage=LineageCode.TWO_WAY.value,
        initial_attributes=_spec_city_attrs(),
        activated_at=_taipei_utc(2026, 4, 1),
    )
    g = _make_final_game(db_session, world=w, game_date=date(2026, 4, 5), code="RS-G1")
    bl = make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=p, ab=3, h=1, r=1)

    t1 = _taipei_utc(2026, 4, 5, 18, 0)
    run_worker_once_in_session(db_session, now=t1)

    # 1. 自動建立的 R1 v1 規則集必含完整 R1 參數
    rs_v1 = db_session.execute(
        select(LifeRuleset).where(LifeRuleset.league_id == w["league"].id, LifeRuleset.version == 1)
    ).scalar_one()
    assert rs_v1.params == DEFAULT_R1_PARAMS.to_json_dict()

    st = db_session.get(LifeCharacterState, char.id)
    assert st is not None
    b1 = db_session.get(LifeBatch, st.active_batch_id)
    assert b1 is not None and b1.ruleset_id == rs_v1.id
    # TWO_WAY: CON = 42.00 + 0.30 + 0.80 = 43.10
    assert st.current_attributes["CON"] == "43.10"

    # 2. 建立 v2 規則集（刻意改 hit_gain = "2.00"），再修訂同一場為 2 安並重播：
    #    此角色既已綁定 v1，重播仍須沿用 v1 參數（hit_gain = "0.80" → 42 + 0.30 + 1.60 = 43.90），
    #    而非套用 v2 的 2.00（42 + 0.30 + 4.00 = 46.30）！
    custom_v2_params = {**DEFAULT_R1_PARAMS.to_json_dict(), "hit_gain": "2.00"}
    rs_v2 = create_ruleset_version(
        db_session, w["league"].id, "R1", params=custom_v2_params, effective_at=t1 + timedelta(minutes=1)
    )
    assert rs_v2.version == 2

    bl.h = 2
    g.data_version += 1
    db_session.flush()
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=5))

    db_session.refresh(st)
    b2 = db_session.get(LifeBatch, st.active_batch_id)
    # BL12 §9.1：批次記錄重算當時最新生效版本（v2），舊場卡片本身維持開賽當時版本（v1）與舊版參數
    assert b2 is not None and b2.ruleset_id == rs_v2.id
    card_g = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g.id)
    ).scalar_one()
    assert card_g.ruleset_id == rs_v1.id
    assert st.current_attributes["CON"] == "43.90"


# ---------------------------------------------------------------------------
# 驗收 #13：跨聯盟隔離
# ---------------------------------------------------------------------------

def test_cross_league_worker_isolation(db_session, monkeypatch):
    wa = _setup_league_world(db_session, slug="bl10-iso-a", name="甲盟")
    wb = _setup_league_world(db_session, slug="bl10-iso-b", name="乙盟")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[wa["league"].id, wb["league"].id])

    pa = Player(league_id=wa["league"].id, team_id=wa["home"].id, name="甲員", number=1)
    pb = Player(league_id=wb["league"].id, team_id=wb["home"].id, name="乙員", number=1)
    db_session.add_all([pa, pb])
    db_session.flush()
    ca = _make_active_character(db_session, league_id=wa["league"].id, season_id=wa["season"].id, player_id=pa.id)
    cb = _make_active_character(db_session, league_id=wb["league"].id, season_id=wb["season"].id, player_id=pb.id)
    ga = _make_final_game(db_session, world=wa, game_date=date(2026, 4, 5), code="A-G1")
    gb = _make_final_game(db_session, world=wb, game_date=date(2026, 4, 5), code="B-G1")
    make_batting_stat_line(db_session, game=ga, season=wa["season"], team=wa["home"], player=pa, ab=3, h=2, r=1)
    make_batting_stat_line(db_session, game=gb, season=wb["season"], team=wb["home"], player=pb, ab=3, h=1, r=1)

    t0 = _taipei_utc(2026, 4, 6, 10, 0)
    scan_pending_work(db_session, now=t0)

    # 只執行 A 聯盟的工作 → B 聯盟的 state/cards/events/sources 必全為 0
    job_a = claim_next_job(db_session, now=t0, eligible_leagues=[wa["league"].id])
    assert job_a is not None and job_a.league_id == wa["league"].id
    execute_claimed_job(db_session, job_a, now=t0)

    assert db_session.get(LifeCharacterState, ca.id) is not None
    assert db_session.get(LifeCharacterState, cb.id) is None
    assert db_session.query(LifeGameResult).filter(LifeGameResult.league_id == wb["league"].id).count() == 0
    assert db_session.query(LifeEvent).filter(LifeEvent.league_id == wb["league"].id).count() == 0
    assert db_session.query(LifeGameSource).filter(LifeGameSource.league_id == wb["league"].id).count() == 0


# ---------------------------------------------------------------------------
# 驗收 #14 & #15：30 角色 × 20 場查詢數與耗時實測 + CLI 入口
# ---------------------------------------------------------------------------

def test_scale_30_characters_20_games_query_count_and_cli_entry(db_session, monkeypatch):
    w = _setup_league_world(db_session, slug="bl10-scale")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    home_players = [
        Player(league_id=w["league"].id, team_id=w["home"].id, name=f"主員{i:02d}", number=i + 1)
        for i in range(15)
    ]
    away_players = [
        Player(league_id=w["league"].id, team_id=w["away"].id, name=f"客員{i:02d}", number=i + 1)
        for i in range(15)
    ]
    all_players = home_players + away_players
    db_session.add_all(all_players)
    db_session.flush()

    for p in all_players:
        _make_active_character(
            db_session,
            league_id=w["league"].id,
            season_id=w["season"].id,
            player_id=p.id,
            activated_at=_taipei_utc(2026, 4, 1),
        )

    home_srs = [
        make_season_roster(db_session, league_id=w["league"].id, season=w["season"], team=w["home"], player=p)
        for p in home_players
    ]
    away_srs = [
        make_season_roster(db_session, league_id=w["league"].id, season=w["season"], team=w["away"], player=p)
        for p in away_players
    ]

    last_game: Game | None = None
    for g_idx in range(20):
        g = _make_final_game(
            db_session,
            world=w,
            game_date=date(2026, 4, 2) + timedelta(days=g_idx),
            code=f"SCALE-G{g_idx + 1:02d}",
            home_runs=3,
            away_runs=1,
        )
        for slot_i, sr in enumerate(home_srs):
            ln = make_lineup(db_session, game=g, team=w["home"], roster=sr, bat_order=slot_i + 1)
            make_batting_line(db_session, lineup=ln, ab=3, h=1, r=0)
        for slot_i, sr in enumerate(away_srs):
            ln = make_lineup(db_session, game=g, team=w["away"], roster=sr, bat_order=slot_i + 1)
            make_batting_line(db_session, lineup=ln, ab=3, h=1, r=0)
        make_pitching_line(db_session, game=g, team=w["home"], roster=home_srs[0], seq=1, outs=9, bf=12, h=3, so=2)
        make_pitching_line(db_session, game=g, team=w["away"], roster=away_srs[0], seq=1, outs=9, bf=12, h=3, so=2)
        last_game = g
    db_session.flush()
    assert last_game is not None

    t0 = _taipei_utc(2026, 4, 30, 10, 0)
    job = LifeJob(
        league_id=w["league"].id,
        season_id=w["season"].id,
        event_type="game_changed",
        game_id=last_game.id,
        data_version=last_game.data_version,
        source_fingerprint=compute_game_fingerprint(last_game),
        state="running",
        attempts=1,
        lease_until=t0 + timedelta(minutes=2),
        next_run_at=t0,
        created_at=t0,
        updated_at=t0,
    )
    db_session.add(job)
    db_session.flush()

    # 量測單筆工作（30 角色 × 20 場 = 600 張卡）之 SQL 查詢數與耗時
    queries: list[str] = []
    bind = db_session.get_bind()

    def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
        queries.append(statement)

    event.listen(bind, "before_cursor_execute", _on_sql)
    t_start = time_mod.perf_counter()
    try:
        res = execute_claimed_job(db_session, job, now=t0, batch_games=10)  # 強制分 2 批（各 10 完整比賽日）
    finally:
        event.remove(bind, "before_cursor_execute", _on_sql)
    elapsed_ms = (time_mod.perf_counter() - t_start) * 1000.0

    assert res.outcome == "done"
    assert res.batches_activated == 30
    assert res.cards_written == 600
    # 聚合分 2 批（2×4 支 SQL）而非 30 角色 × 20 場；整體查詢數受控（遠低於 30×20=600）
    # 註：30 角色各寫 1 個 batch 與更新/插入，總查詢數約 ~130–200，絕不隨場數線性爆增（20 場 vs 1 場僅多數支聚合查詢）
    assert len(queries) < 250, f"queries={len(queries)} elapsed_ms={elapsed_ms:.1f}"
    print(f"[bl10-scale] 30 chars x 20 games (batch=10): queries={len(queries)}, elapsed={elapsed_ms:.1f}ms")

    # 驗收 #15：CLI 入口在 LIFE_ENABLED=False 時直接回 0 不做事
    _enable_life_env(monkeypatch, enabled=False)
    assert worker_main(["--once"]) == 0


def test_reconcile_triggers_after_interval(db_session, monkeypatch):
    w = _setup_league_world(db_session, slug="bl10-reconcile")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p = Player(league_id=w["league"].id, team_id=w["home"].id, name="對帳測試員", number=4)
    db_session.add(p)
    db_session.flush()
    t0 = _taipei_utc(2026, 4, 5, 10, 0)
    _make_active_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=p.id,
        activated_at=t0 - timedelta(days=2),
    )
    g = _make_final_game(db_session, world=w, game_date=date(2026, 4, 4), code="REC-G1")
    make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=p, ab=3, h=1, r=1)

    # 超過 1 小時間隔後掃描會建立 reconcile 工作；完成後 10 分鐘內不再建立
    summary = scan_pending_work(db_session, now=t0, reconcile_interval_seconds=3600)
    assert summary.reconcile_jobs_enqueued == 1
    run_worker_once_in_session(db_session, now=t0, reconcile_interval_seconds=3600)

    summary_soon = scan_pending_work(db_session, now=t0 + timedelta(minutes=10), reconcile_interval_seconds=3600)
    assert summary_soon.reconcile_jobs_enqueued == 0

    summary_later = scan_pending_work(db_session, now=t0 + timedelta(hours=1, minutes=1), reconcile_interval_seconds=3600)
    assert summary_later.reconcile_jobs_enqueued == 1


# ---------------------------------------------------------------------------
# 鎖逾時防護：worker 取鎖／領工作皆設 lock_timeout，逾時走暫時性重試且絕不卡死
# ---------------------------------------------------------------------------

def test_worker_lock_timeout_triggers_transient_retry_and_never_hangs(
    db_engine, migrated_schema, monkeypatch
):
    with _committed_multi_conn_world(
        db_engine,
        slug="bl10-lock-timeout",
        capabilities={"batting_sacrifices": "complete"},
    ) as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        SF = info["session_factory"]
        t0 = _taipei_utc(2026, 4, 6, 10, 0)

        # 預先掃描並領取一筆工作（提交租約）
        with SF() as s:
            scan_pending_work(s, now=t0)
            s.commit()
        with SF() as s:
            job = claim_next_job(s, now=t0, lock_timeout_ms=500)
            assert job is not None
            job_id = job.id
            s.commit()

        # 情境 A：另一條連線持有該角色列鎖（FOR UPDATE），execute_claimed_job 必在 lock_timeout 內中止並排 1 分鐘重試
        with SF() as blocker:
            blocker.execute(
                select(LifeCharacter)
                .where(LifeCharacter.id == info["character_id"])
                .with_for_update()
            ).scalar_one()

            t_start = time_mod.perf_counter()
            with SF() as worker_s:
                claimed = worker_s.get(LifeJob, job_id)
                assert claimed is not None
                res = execute_claimed_job(worker_s, claimed, now=t0, lock_timeout_ms=200)
                worker_s.commit()
            elapsed = time_mod.perf_counter() - t_start

            assert elapsed < 3.0, f"execute_claimed_job 應於 lock_timeout 內快速返回，實際 {elapsed:.2f}s"
            assert res.outcome == "retry_scheduled"
            assert res.error_code == "db_lock_timeout"
            blocker.rollback()

        with SF() as s:
            j_after = s.get(LifeJob, job_id)
            assert j_after is not None
            assert j_after.state == "pending"
            assert j_after.last_error_code == "db_lock_timeout"
            assert j_after.next_run_at == t0 + timedelta(minutes=1)

        # 情境 B：另一條連線對 life_jobs 持表級 ACCESS EXCLUSIVE 鎖：
        # (1) claim_next_job 在 lock_timeout 內拋 OperationalError（55P03）而非無限等待
        # (2) run_worker_once 捕捉鎖逾時並優雅結束本輪（不崩潰、不卡死）
        t1 = t0 + timedelta(minutes=1)
        with SF() as blocker:
            blocker.execute(text("LOCK TABLE life_jobs IN ACCESS EXCLUSIVE MODE"))

            t_start = time_mod.perf_counter()
            with SF() as s:
                with pytest.raises(OperationalError):
                    claim_next_job(s, now=t1, lock_timeout_ms=200)
                s.rollback()
            assert (time_mod.perf_counter() - t_start) < 3.0

            t_start2 = time_mod.perf_counter()
            summary_blocked = run_worker_once(session_factory=SF, now=t1, lock_timeout_ms=200)
            assert (time_mod.perf_counter() - t_start2) < 3.0
            assert summary_blocked.global_enabled is True
            assert summary_blocked.results == ()
            blocker.rollback()

        # 釋放鎖後再跑一輪：重試自動完成並寫入角色狀態（CON 42 → 45.51）
        summary_ok = run_worker_once(session_factory=SF, now=t1, lock_timeout_ms=5000)
        assert any(r.outcome == "done" for r in summary_ok.results)
        with SF() as s:
            cstate = s.get(LifeCharacterState, info["character_id"])
            assert cstate is not None and cstate.current_attributes["CON"] == "45.51"


# ---------------------------------------------------------------------------
# 審查 1 必修 #1 與細節補強：並發掃描、循環容錯、停用零寫入、多 Session 正式路徑
# ---------------------------------------------------------------------------

def test_concurrent_workers_scan_same_game_and_char_no_error(db_engine, migrated_schema, monkeypatch):
    """兩條獨立連線同時執行 run_worker_once 掃描同一場新完賽與新角色：不拋 IntegrityError、不重複建工、結果正確。"""
    with _committed_multi_conn_world(
        db_engine,
        slug="bl10-conc-scan",
        capabilities={"batting_sacrifices": "complete"},
    ) as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        SF = info["session_factory"]
        t0 = _taipei_utc(2026, 4, 6, 12, 0)

        barrier = threading.Barrier(2)
        errors: list[BaseException] = []
        summaries: list[Any] = [None, None]

        def run_one(slot: int) -> None:
            try:
                barrier.wait(timeout=5)
                summaries[slot] = run_worker_once(
                    session_factory=SF,
                    now=t0,
                    reconcile_interval_seconds=1,  # 同時讓 game_changed / character_replay / reconcile 三種工作皆競爭
                )
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        t1 = threading.Thread(target=run_one, args=(0,))
        t2 = threading.Thread(target=run_one, args=(1,))
        t1.start()
        t2.start()
        t1.join(timeout=15)
        t2.join(timeout=15)
        assert not t1.is_alive() and not t2.is_alive()
        assert not errors, f"並發掃描不應拋出例外：{errors}"

        with SF() as s:
            game_jobs = (
                s.query(LifeJob)
                .filter(
                    LifeJob.league_id == info["league_id"],
                    LifeJob.event_type == "game_changed",
                    LifeJob.game_id == info["game_id"],
                )
                .all()
            )
            assert len(game_jobs) == 1
            assert game_jobs[0].state == "done"

            active_batches = (
                s.query(LifeBatch)
                .filter(LifeBatch.character_id == info["character_id"], LifeBatch.state == "active")
                .all()
            )
            assert len(active_batches) == 1

            cards = (
                s.query(LifeGameResult)
                .filter(LifeGameResult.character_id == info["character_id"])
                .all()
            )
            assert len(cards) == 1
            cstate = s.get(LifeCharacterState, info["character_id"])
            assert cstate is not None
            assert cstate.current_attributes["CON"] == "45.51"


def test_worker_loop_survives_unhandled_exception_and_once_exits_nonzero(
    monkeypatch, caplog, capsys
):
    """循環模式某輪丟出任意例外後下一輪照常執行且日誌不含個資／堆疊；--once 遇未預期例外以非零碼結束並印代碼。"""
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[1])

    # 1. 循環模式：第 1 輪拋 RuntimeError（刻意含個資與 Traceback 字樣），第 2 輪正常執行並送 SIGTERM 優雅停止
    calls = {"n": 0}

    def _flaky_cycle(*_args, **_kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("boom player=王小明\nTraceback (most recent call last): secret")
        signal.raise_signal(signal.SIGTERM)
        return life_worker.WorkerCycleSummary(global_enabled=True, scan=None, results=())

    monkeypatch.setattr(life_worker, "run_worker_once", _flaky_cycle)
    monkeypatch.setattr(life_worker.time, "sleep", lambda _sec: None)
    # 先前 migration 測試的 Alembic fileConfig 可能停用既有 logger，此處恢復啟用以驗證日誌
    life_worker.logger.disabled = False
    life_worker.logger.propagate = True

    with caplog.at_level(logging.ERROR, logger=life_worker.logger.name):
        rc_loop = worker_main([])

    assert rc_loop == 0
    assert calls["n"] == 2
    assert any("runtimeerror" in rec.getMessage() for rec in caplog.records)
    assert all("王小明" not in rec.getMessage() and "Traceback" not in rec.getMessage() for rec in caplog.records)

    # 2. --once 模式：遇到未預期例外回非零結束碼 1，stderr 僅印出潔淨錯誤代碼
    caplog.clear()

    def _always_boom(*_args, **_kwargs):
        raise ValueError("bad input player=王小明 Traceback")

    monkeypatch.setattr(life_worker, "run_worker_once", _always_boom)
    rc_once = worker_main(["--once"])
    err_out = capsys.readouterr().err

    assert rc_once == 1
    assert "valueerror" in err_out
    assert "王小明" not in err_out and "Traceback" not in err_out


def test_disabled_league_between_claim_and_execute_writes_nothing(db_session, monkeypatch):
    """審查細節 3：聯盟在領取後、執行前被停用時，execute_claimed_job 對該聯盟零寫入。"""
    w = _setup_league_world(db_session, slug="bl10-dis-race", league_enabled=True)
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p = Player(league_id=w["league"].id, team_id=w["home"].id, name="停用競態員", number=6)
    db_session.add(p)
    db_session.flush()
    _make_active_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=p.id)
    g = _make_final_game(db_session, world=w, game_date=date(2026, 4, 5), code="DIS-G1")
    make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=p, ab=3, h=1, r=1)

    t0 = _taipei_utc(2026, 4, 6, 10, 0)
    scan_pending_work(db_session, now=t0)
    claimed = claim_next_job(db_session, now=t0)
    assert claimed is not None

    # 領取後、執行前停用聯盟
    settings_row = db_session.get(LifeLeagueSettings, w["league"].id)
    assert settings_row is not None
    settings_row.enabled = False
    db_session.flush()

    res = execute_claimed_job(db_session, claimed, now=t0)
    assert res.outcome == "skipped_disabled"
    assert not db_session.new and not db_session.dirty and not db_session.deleted
    assert db_session.query(LifeBatch).filter(LifeBatch.league_id == w["league"].id).count() == 0
    assert db_session.query(LifeGameResult).filter(LifeGameResult.league_id == w["league"].id).count() == 0


def test_multi_session_run_worker_once_end_to_end_finalize_and_g01_revision(
    db_engine, migrated_schema, monkeypatch
):
    """正式多 Session 路徑 run_worker_once 端到端驗證：完賽到卡片（42 → 45.51）＋ G01 改判（→ 44.47 保留卡片與取代事件）。"""
    with _committed_multi_conn_world(
        db_engine,
        slug="bl10-e2e-multi",
        capabilities={"batting_sacrifices": "complete"},
    ) as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        SF = info["session_factory"]
        t1 = _taipei_utc(2026, 4, 5, 18, 0)

        # 1. 首輪完賽 → run_worker_once → CON 42 → 45.51
        s1 = run_worker_once(session_factory=SF, now=t1)
        assert s1.global_enabled is True
        assert any(r.outcome == "done" for r in s1.results)

        seen_ts = _taipei_utc(2026, 4, 5, 19, 0)
        with SF() as s:
            cstate = s.get(LifeCharacterState, info["character_id"])
            assert cstate is not None and cstate.current_attributes["CON"] == "45.51"
            card = s.execute(
                select(LifeGameResult).where(
                    LifeGameResult.character_id == info["character_id"],
                    LifeGameResult.game_id == info["game_id"],
                )
            ).scalar_one()
            card_id_v1 = card.id
            card.pinned = True
            card.seen_at = seen_ts
            s.commit()

        # 2. G01 改判：h 2 → 1、data_version 1 → 2，再跑正式 run_worker_once → CON 44.47、保留卡片 id/pinned/seen_at、取代舊事件
        with SF() as s:
            bl = s.get(BattingLine, info["batting_line_id"])
            g = s.get(Game, info["game_id"])
            assert bl is not None and g is not None
            bl.h = 1
            g.data_version = 2
            s.commit()

        t2 = t1 + timedelta(minutes=20)
        s2 = run_worker_once(session_factory=SF, now=t2)
        assert any(r.outcome == "done" for r in s2.results)

        with SF() as s:
            cstate2 = s.get(LifeCharacterState, info["character_id"])
            assert cstate2 is not None and cstate2.current_attributes["CON"] == "44.47"
            card2 = s.execute(
                select(LifeGameResult).where(
                    LifeGameResult.character_id == info["character_id"],
                    LifeGameResult.game_id == info["game_id"],
                )
            ).scalar_one()
            assert card2.id == card_id_v1
            assert card2.pinned is True
            assert card2.seen_at == seen_ts
            assert card2.after_attrs["CON"] == "44.47"

            superseded_cnt = (
                s.query(LifeEvent)
                .filter(
                    LifeEvent.character_id == info["character_id"],
                    LifeEvent.game_id == info["game_id"],
                    LifeEvent.superseded_at.is_not(None),
                )
                .count()
            )
            active_con_sum = sum(
                (
                    ev.delta
                    for ev in s.execute(
                        select(LifeEvent).where(
                            LifeEvent.character_id == info["character_id"],
                            LifeEvent.game_id == info["game_id"],
                            LifeEvent.attr_code == "CON",
                            LifeEvent.superseded_at.is_(None),
                        )
                    ).scalars().all()
                ),
                Decimal("0.00"),
            )
            assert superseded_cnt > 0
            assert active_con_sum == Decimal("2.47")
            assert (
                s.query(LifeBatch)
                .filter(LifeBatch.character_id == info["character_id"], LifeBatch.state == "active")
                .count()
                == 1
            )
