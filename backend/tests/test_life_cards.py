"""BL11a 本人賽後卡片與個人偏好 API 測試（設計文件 §8、SPEC §13.2/§13.3/§16.1/§17.1 P01/D01）。

涵蓋 BL11a 全部後端驗收條件（#1–#14）：
- #1  四支端點（GET /games、GET /games/{gid}、PATCH /games/{gid}、PATCH /preferences）
- #2  完賽 → worker → API 讀取卡片（規格算例 CON 42.00 / 3.51 / 45.51、全字串數值、事件來源）
- #3  改判後再讀同 game_id → CON 44.47、data_version 更新、pinned 與 seen 保留
- #4  重看不加點：多次 GET 與 PATCH pinned/seen 不新增事件／批次／工作、不改屬性
- #5  未登入仍結算：球員從未登入 worker 照常結算，登入後可讀卡與正確未讀數
- #6  GET /life/me 填入真實 latest_card 與 unread_count；草稿／無卡維持 null 與 0
- #7  列表倒序、穩定 cursor 分頁（翻頁期間新卡加入不重複不遺漏）、limit 預設 20 最大 50（>50 回 422）、
      pinned=true、作廢保留占位不計未讀、修訂中狀態
- #8  尚未結算／重算中回 202 + Retry-After + retry_after_seconds + 正式成績，絕不 500
- #9  P01 授權：他人／跨聯盟／不存在／畸形 ID 一律同 404；三層開關 404；super_admin 403；未登入 401；
      聯盟 admin 不能看他人卡片；跨聯盟同帳號僅見 token 所屬聯盟卡片
- #10 PATCH preferences：hidden／paused 獨立可重複、不影響結算、draft 409、archived 僅可改 hidden、
      鎖角色列與 BL06 一致的 version 樂觀鎖
- #11 與 worker 並發（兩獨立連線含 lock_timeout 與 statement_timeout）：置頂／已讀與偏好更新均不遺失
- #12 所有回應帶 Cache-Control: private, no-store；無他人資料、無 roll_log、無內部 batch_id／job_id
- #13 20 張卡片列表查詢次數固定（O(1)，實測並列印）
- #14 badges=[]、challenge=null；無寫入結算表
"""
from __future__ import annotations

import json
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.session import get_db
from app.life import cards as life_cards
from app.life.aggregation import aggregate_season_games
from app.life.capabilities import LeagueCapabilities
from app.life.models import (
    LifeBatch,
    LifeCharacter,
    LifeCharacterState,
    LifeEvent,
    LifeGameResult,
    LifeGameSource,
    LifeJob,
    LifeLeagueSettings,
)
from app.life.r1_params import LineageCode
from app.life.worker import run_worker_once, run_worker_once_in_session
from app.main import app as fastapi_app
from app.models import (
    BattingLine,
    Game,
    GameInning,
    LeagueMembership,
    Player,
    Season,
    SeasonRoster,
    Team,
)
from tests.conftest import (
    auth_headers,
    make_batting_stat_line,
    make_league,
    make_pitching_line,
    make_user,
)

NO_STORE = "private, no-store"
FORBIDDEN_RESPONSE_KEYS = {"roll_log", "batch_id", "job_id", "result_hash", "user_id"}


# ---------------------------------------------------------------------------
# BL11a 測試專用輔助（不修改 tests/life_helpers.py）
# ---------------------------------------------------------------------------

def _taipei_utc(y: int, m: int, d: int, hh: int = 0, mm: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc)


def _spec_city_attrs() -> dict[str, int]:
    return {
        "POW": 34,
        "CON": 42,
        "EYE": 37,
        "SPD": 32,
        "DEF": 30,
        "ARM": 30,
        "CTL": 30,
        "STA": 31,
    }


def _enable_life_env(monkeypatch, *, enabled: bool = True, pilot_ids: list[int] | None = None) -> None:
    monkeypatch.setenv("LIFE_ENABLED", "true" if enabled else "false")
    if pilot_ids is not None:
        monkeypatch.setenv("LIFE_PILOT_LEAGUE_IDS", ",".join(str(x) for x in pilot_ids))
    get_settings.cache_clear()


def _setup_world(
    db: Session,
    *,
    slug: str,
    name: str = "BL11a 合成聯盟",
    league_enabled: bool = True,
    capabilities: dict[str, str] | None = None,
) -> dict[str, Any]:
    league = make_league(db, name=name, slug=slug)
    admin = make_user(db, email=f"admin-{slug}@bl11a.invalid", role="admin", league_id=league.id)
    user_a = make_user(db, email=f"player-a-{slug}@bl11a.invalid", role="user", league_id=league.id)
    user_b = make_user(db, email=f"player-b-{slug}@bl11a.invalid", role="user", league_id=league.id)
    season = Season(league_id=league.id, year=2026, name=f"{name} 2026", is_current=True)
    home = Team(league_id=league.id, name=f"{slug}紅隊")
    away = Team(league_id=league.id, name=f"{slug}藍隊")
    db.add_all([season, home, away])
    db.flush()

    player_a = Player(
        league_id=league.id, team_id=home.id, name=f"{slug}球員甲", number=10, user_id=user_a.id
    )
    player_b = Player(
        league_id=league.id, team_id=away.id, name=f"{slug}球員乙", number=20, user_id=user_b.id
    )
    db.add_all([player_a, player_b])
    db.flush()

    settings = LifeLeagueSettings(
        league_id=league.id,
        enabled=league_enabled,
        timezone="Asia/Taipei",
        capabilities=dict(capabilities or {}),
    )
    db.add(settings)
    db.flush()
    return {
        "league": league,
        "admin": admin,
        "user_a": user_a,
        "user_b": user_b,
        "season": season,
        "home": home,
        "away": away,
        "player_a": player_a,
        "player_b": player_b,
        "settings": settings,
    }


def _make_character(
    db: Session,
    *,
    league_id: int,
    season_id: int,
    player_id: int,
    status: str = "active",
    lineage: str = LineageCode.BATTER.value,
    origin: str = "city",
    initial_attributes: dict[str, Any] | None = None,
    activated_at: datetime | None = None,
    hidden: bool = False,
    paused: bool = False,
) -> LifeCharacter:
    attrs = initial_attributes if initial_attributes is not None else _spec_city_attrs()
    act = activated_at if activated_at is not None else (_taipei_utc(2026, 4, 1, 10, 0) if status != "draft" else None)
    char = LifeCharacter(
        league_id=league_id,
        season_id=season_id,
        player_id=player_id,
        status=status,
        version=1,
        origin_code=origin,
        lineage_code=lineage,
        initial_attributes=attrs if status != "draft" else None,
        roll_log={"schema": 1, "rolls": [{"dice": [6, 4, 3, 2, 1], "rolled_at": "2026-04-01T01:00:00Z"}]},
        activated_at=act,
        hidden=hidden,
        paused=paused,
    )
    db.add(char)
    db.flush()
    return char


def _make_game(
    db: Session,
    *,
    world: dict[str, Any],
    game_date: date,
    code: str,
    status: str = "final",
    home_runs: int = 1,
    away_runs: int = 3,
    data_version: int = 1,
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
        finalized_at=_taipei_utc(game_date.year, game_date.month, game_date.day, 17, 0) if status == "final" else None,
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


def _assert_no_forbidden_keys_or_other_player(payload: Any, *, forbidden_names: tuple[str, ...] = ()) -> None:
    def _walk(obj: Any) -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                assert k not in FORBIDDEN_RESPONSE_KEYS, f"回應不應含內部鍵：{k}"
                _walk(v)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item)
    _walk(payload)
    raw = json.dumps(payload, ensure_ascii=False)
    for bad_name in forbidden_names:
        assert bad_name not in raw, f"回應不應洩漏他人姓名：{bad_name}"


def _settlement_table_counts(db: Session, league_id: int) -> dict[str, int]:
    return {
        "life_jobs": db.query(LifeJob).filter(LifeJob.league_id == league_id).count(),
        "life_game_sources": db.query(LifeGameSource).filter(LifeGameSource.league_id == league_id).count(),
        "life_batches": db.query(LifeBatch).filter(LifeBatch.league_id == league_id).count(),
        "life_character_state": db.query(LifeCharacterState).filter(LifeCharacterState.league_id == league_id).count(),
        "life_game_results": db.query(LifeGameResult).filter(LifeGameResult.league_id == league_id).count(),
        "life_events": db.query(LifeEvent).filter(LifeEvent.league_id == league_id).count(),
    }


def _cleanup_committed_league(db_engine, league_id: int) -> None:
    with db_engine.begin() as conn:
        conn.execute(text("SELECT set_config('lock_timeout', '5000ms', true)"))
        conn.execute(text("SELECT set_config('statement_timeout', '15000ms', true)"))
        conn.execute(
            text("DELETE FROM audit_logs WHERE actor_id IN (SELECT id FROM users WHERE league_id = :l)"),
            {"l": league_id},
        )
        for tbl in (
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
def _committed_multi_conn_world(db_engine, *, slug: str, capabilities: dict[str, str] | None = None):
    """建立已 commit 的獨立測試聯盟供並發實測用；每條交易皆強制套用 lock_timeout 與 statement_timeout。"""
    SF = sessionmaker(bind=db_engine, future=True)

    @event.listens_for(SF, "after_begin")
    def _set_timeouts(_session, _tx, connection):
        connection.execute(text("SELECT set_config('lock_timeout', '5000ms', true)"))
        connection.execute(text("SELECT set_config('statement_timeout', '15000ms', true)"))

    league_id: int | None = None
    try:
        with SF() as s:
            w = _setup_world(s, slug=slug, capabilities=capabilities)
            league_id = w["league"].id
            char = _make_character(
                s,
                league_id=league_id,
                season_id=w["season"].id,
                player_id=w["player_a"].id,
                activated_at=_taipei_utc(2026, 4, 1, 10, 0),
            )
            g = _make_game(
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
                player=w["player_a"],
                ab=3,
                sh=1,
                h=2,
                r=1,
            )
            info = {
                "league_id": league_id,
                "season_id": w["season"].id,
                "player_id": w["player_a"].id,
                "character_id": char.id,
                "game_id": g.id,
                "batting_line_id": bl.id,
                "headers_a": auth_headers(w["user_a"]),
                "session_factory": SF,
            }
            s.commit()
        yield info
    finally:
        if league_id is not None:
            _cleanup_committed_league(db_engine, league_id)


# ---------------------------------------------------------------------------
# 驗收 #1, #2, #3, #12, #14：完賽 → worker → API 讀卡（規格算例 42 → 45.51）與改判（→ 44.47）
# ---------------------------------------------------------------------------

def test_end_to_end_finalize_worker_to_card_spec_example_and_revision(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-spec", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 1, 10, 0),
    )
    g = _make_game(
        db_session, world=w, game_date=date(2026, 4, 5), code="SPEC-G1", home_runs=1, away_runs=3, data_version=1
    )
    bl = make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )
    # 讓對手也有打擊列，驗證回應絕不洩漏他人資料
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["away"], player=w["player_b"], ab=3, h=2, r=3
    )

    t1 = _taipei_utc(2026, 4, 5, 18, 0)
    run_worker_once_in_session(db_session, now=t1)

    headers_a = auth_headers(w["user_a"])
    r = client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a)
    assert r.status_code == 200, r.text
    assert r.headers.get("cache-control") == NO_STORE
    body = r.json()
    _assert_no_forbidden_keys_or_other_player(body, forbidden_names=(w["player_b"].name,))

    assert body["game_id"] == g.id
    assert body["game_date"] == "2026-04-05"
    assert body["team"] == {"id": w["home"].id, "name": w["home"].name}
    assert body["opponent"] == {"id": w["away"].id, "name": w["away"].name}
    assert body["score"]["team_runs"] == 1 and body["score"]["opponent_runs"] == 3
    assert body["score"]["team_result"] == "loss"
    assert body["state"] == "ready"
    assert body["data_version"] == 1
    assert body["counts_for_growth"] is True
    assert body["skip_growth_reason"] is None
    assert body["ruleset"] == "R1"
    assert body["badges"] == ["season_first_hit"]
    assert body["challenge"] is None
    assert body["stats"]["batting"]["h"] == 2
    assert body["stats"]["batting"]["sh"] == 1
    assert body["stats"]["pitching"]["outs"] == 0

    # 八項屬性數值全部為字串；驗證規格算例 CON: 42.00 + 3.51 = 45.51
    assert len(body["attributes"]) == 8
    by_code = {a["code"]: a for a in body["attributes"]}
    for a in body["attributes"]:
        for key in ("before", "delta", "after", "season_peak", "consistency_mult", "lineage_weight", "diminishing_mult"):
            assert isinstance(a[key], str), (a["code"], key, type(a[key]))

    con = by_code["CON"]
    assert con["before"] == "42.00"
    assert con["delta"] == "3.51"
    assert con["after"] == "45.51"
    ev_by_code = {e["code"]: e for e in con["events"]}
    assert ev_by_code["appearance"]["base_value"] == "0.30"
    assert ev_by_code["appearance"]["contribution"] == "0.39"
    assert ev_by_code["hit"]["count"] == 2
    assert ev_by_code["hit"]["base_value"] == "1.60"
    assert ev_by_code["hit"]["contribution"] == "2.08"
    assert ev_by_code["sacrifice"]["count"] == 1
    assert ev_by_code["sacrifice"]["base_value"] == "0.80"
    assert ev_by_code["sacrifice"]["contribution"] == "1.04"
    # 驗證全部 8 項屬性：各來源 contribution 合計精確等於該屬性 delta
    for a in body["attributes"]:
        contrib_sum = sum((Decimal(e["contribution"]) for e in a["events"]), Decimal("0.00"))
        assert contrib_sum == Decimal(a["delta"]), (a["code"], contrib_sum, a["delta"])

    # 驗證 stats.not_recorded（batting_sacrifices=complete，其餘預設未記錄）
    not_rec = set(body["stats"]["not_recorded"])
    assert {
        "batting.bb", "batting.hp", "batting.r", "batting.e",
        "batting.b2", "batting.rbi", "batting.sb",
        "pitching.bf", "pitching.h", "pitching.bb", "pitching.hp",
        "pitching.hr", "pitching.r", "pitching.er",
        "is_mvp",
    } <= not_rec
    assert "batting.h" not in not_rec and "batting.bb_hp" not in not_rec
    assert "batting.sh" not in not_rec and "batting.sf" not in not_rec
    assert "pitching.outs" not in not_rec and "pitching.so" not in not_rec
    assert body["stats"]["batting"]["bb_hp"] == 0

    # 驗證嚴格布林：字串 "yes"/"true" 回 422
    assert client.patch(
        f"/api/v1/life/characters/{char.id}/games/{g.id}",
        json={"pinned": "yes"},
        headers=headers_a,
    ).status_code == 422
    assert client.patch(
        f"/api/v1/life/characters/{char.id}/games/{g.id}",
        json={"seen": "true"},
        headers=headers_a,
    ).status_code == 422

    # 置頂並標記已讀
    p_resp = client.patch(
        f"/api/v1/life/characters/{char.id}/games/{g.id}",
        json={"pinned": True, "seen": True},
        headers=headers_a,
    )
    assert p_resp.status_code == 200, p_resp.text
    assert p_resp.headers.get("cache-control") == NO_STORE
    p_body = p_resp.json()
    assert p_body["pinned"] is True and p_body["seen"] is True and p_body["seen_at"] is not None
    seen_at_v1 = p_body["seen_at"]

    # G01 改判為 1 安（data_version=2）→ worker 重算 → 同 game_id 變為 44.47，置頂與已讀完整保留
    bl.h = 1
    g.data_version = 2
    db_session.flush()
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=20))

    r2 = client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a)
    assert r2.status_code == 200, r2.text
    body2 = r2.json()
    assert body2["game_id"] == g.id
    assert body2["data_version"] == 2
    assert body2["pinned"] is True
    assert body2["seen"] is True
    assert body2["seen_at"] == seen_at_v1
    con2 = {a["code"]: a for a in body2["attributes"]}["CON"]
    assert con2["before"] == "42.00"
    assert con2["delta"] == "2.47"
    assert con2["after"] == "44.47"


# ---------------------------------------------------------------------------
# 驗收 #4：重看不加點（多次 GET、PATCH pinned/seen 不增事件／批次／工作、不改屬性）
# ---------------------------------------------------------------------------

def test_reread_and_repatch_never_mutate_settlement_tables_or_attributes(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-readonly", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    g = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="RO-G1")
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=2, sh=1, r=1
    )
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 5, 18, 0))

    counts_before = _settlement_table_counts(db_session, w["league"].id)
    cstate_before = dict(db_session.get(LifeCharacterState, char.id).current_attributes)  # type: ignore[union-attr]
    headers_a = auth_headers(w["user_a"])

    # 多次 GET 與 PATCH pinned / seen
    for _ in range(5):
        assert client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).status_code == 200
        assert client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a).status_code == 200
    for payload in (
        {"pinned": True},
        {"pinned": True},
        {"seen": True},
        {"seen": True},
        {"pinned": False, "seen": False},
        {"pinned": True, "seen": True},
    ):
        resp = client.patch(f"/api/v1/life/characters/{char.id}/games/{g.id}", json=payload, headers=headers_a)
        assert resp.status_code == 200, resp.text

    db_session.expire_all()
    counts_after = _settlement_table_counts(db_session, w["league"].id)
    cstate_after = dict(db_session.get(LifeCharacterState, char.id).current_attributes)  # type: ignore[union-attr]
    assert counts_after == counts_before
    assert cstate_after == cstate_before


# ---------------------------------------------------------------------------
# 驗收 #5 & #6：未登入仍結算；GET /life/me 填入真實 latest_card 與 unread_count
# ---------------------------------------------------------------------------

def test_never_logged_in_player_settled_and_me_latest_card_unread_count(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-me")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    # 角色 A（已確認創角，但從未登入或打過任何 API）＋ 角色 B（草稿）
    char_a = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_b"].id,
        status="draft",
    )

    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="ME-G1")
    make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, r=1
    )
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 8), code="ME-G2")
    make_batting_stat_line(
        db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=2, r=1
    )

    # 球員完全未登入的情況下，worker 照常完成結算
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 8, 20, 0))

    # 草稿角色呼叫 /life/me：latest_card 仍為 null、unread_count 為 0
    me_b = client.get("/api/v1/life/me", headers=auth_headers(w["user_b"]))
    assert me_b.status_code == 200
    assert me_b.json()["latest_card"] is None
    assert me_b.json()["unread_count"] == 0

    # 球員 A 首次登入呼叫 /life/me：讀到最新一場（g2）與未讀數 2
    headers_a = auth_headers(w["user_a"])
    me_a = client.get("/api/v1/life/me", headers=headers_a)
    assert me_a.status_code == 200, me_a.text
    assert me_a.headers.get("cache-control") == NO_STORE
    me_body = me_a.json()
    _assert_no_forbidden_keys_or_other_player(me_body, forbidden_names=(w["player_b"].name,))
    assert me_body["unread_count"] == 2
    assert me_body["latest_card"]["game_id"] == g2.id
    assert me_body["latest_card"]["state"] == "ready"
    assert me_body["latest_card"]["seen"] is False

    # 將 g2 標記已讀後，未讀數降為 1
    assert client.patch(
        f"/api/v1/life/characters/{char_a.id}/games/{g2.id}",
        json={"seen": True},
        headers=headers_a,
    ).status_code == 200
    me_a2 = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me_a2["unread_count"] == 1
    assert me_a2["latest_card"]["game_id"] == g2.id
    assert me_a2["latest_card"]["seen"] is True


# ---------------------------------------------------------------------------
# 驗收 #7：倒序、穩定 cursor 分頁（翻頁期間新卡加入）、limit 檢核、pinned、void／revising
# ---------------------------------------------------------------------------

def test_list_ordering_stable_cursor_limits_pinned_void_and_revising(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-list")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 4, 10, 0),
    )

    # 建 5 場：4/02（創角前不成長）、4/05、4/06（同日先）、4/06（同日後）、4/08（之後作廢）、4/09（之後重開）
    g_pre = _make_game(db_session, world=w, game_date=date(2026, 4, 2), code="L-PRE")
    g_d1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="L-05")
    g_d2a = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="L-06A")
    g_d2b = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="L-06B")
    g_void = _make_game(db_session, world=w, game_date=date(2026, 4, 8), code="L-VOID")
    g_reop = _make_game(db_session, world=w, game_date=date(2026, 4, 9), code="L-REOP")
    for g in (g_pre, g_d1, g_d2a, g_d2b, g_void, g_reop):
        make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, r=1
        )

    t0 = _taipei_utc(2026, 4, 9, 18, 0)
    run_worker_once_in_session(db_session, now=t0)

    # 將 g_void 改 void、g_reop 改 reopened 再跑一輪 worker
    g_void.status = "void"
    g_reop.status = "reopened"
    db_session.flush()
    run_worker_once_in_session(db_session, now=t0 + timedelta(minutes=10))

    headers_a = auth_headers(w["user_a"])

    # limit 超過 50 與非法 cursor 回 422
    assert client.get(f"/api/v1/life/characters/{char.id}/games?limit=51", headers=headers_a).status_code == 422
    assert client.get(f"/api/v1/life/characters/{char.id}/games?limit=0", headers=headers_a).status_code == 422
    r_bad_cur = client.get(f"/api/v1/life/characters/{char.id}/games?cursor=!!!bad!!!", headers=headers_a)
    assert r_bad_cur.status_code == 422 and r_bad_cur.json()["code"] == "invalid_cursor"

    # 驗證 /me：void 與 reopened 不計入未讀數也不作為 latest_card（有效卡只有 g_d2b, g_d2a, g_d1, g_pre 共 4 張）
    me = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me["unread_count"] == 4
    assert me["latest_card"]["game_id"] == g_d2b.id

    # 穩定 cursor 分頁：先拿第 1 頁（limit=2）→ [g_reop, g_void]
    p1 = client.get(f"/api/v1/life/characters/{char.id}/games?limit=2", headers=headers_a)
    assert p1.status_code == 200
    p1_data = p1.json()
    assert [it["game_id"] for it in p1_data["items"]] == [g_reop.id, g_void.id]
    assert p1_data["items"][0]["state"] == "revising"
    assert p1_data["items"][0]["skip_growth_reason"] == "game_reopened"
    assert p1_data["items"][1]["state"] == "cancelled"
    assert p1_data["items"][1]["skip_growth_reason"] == "game_void"
    assert p1_data["has_more"] is True and p1_data["next_cursor"] is not None

    # 翻頁期間插入一場更新的比賽（4/12）並結算，不得影響第 2 頁之後的既有項目（不重複、不遺漏）
    g_new = _make_game(db_session, world=w, game_date=date(2026, 4, 12), code="L-NEW")
    make_batting_stat_line(
        db_session, game=g_new, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=2, r=1
    )
    run_worker_once_in_session(db_session, now=t0 + timedelta(minutes=20))

    p2 = client.get(
        f"/api/v1/life/characters/{char.id}/games?limit=2&cursor={p1_data['next_cursor']}",
        headers=headers_a,
    ).json()
    assert [it["game_id"] for it in p2["items"]] == [g_d2b.id, g_d2a.id]
    assert p2["has_more"] is True

    p3 = client.get(
        f"/api/v1/life/characters/{char.id}/games?limit=2&cursor={p2['next_cursor']}",
        headers=headers_a,
    ).json()
    assert [it["game_id"] for it in p3["items"]] == [g_d1.id, g_pre.id]
    assert p3["items"][1]["counts_for_growth"] is False
    assert p3["items"][1]["skip_growth_reason"] == "before_activation"
    assert p3["has_more"] is False and p3["next_cursor"] is None

    # 置頂篩選：只回置頂的卡片
    assert client.patch(
        f"/api/v1/life/characters/{char.id}/games/{g_d1.id}", json={"pinned": True}, headers=headers_a
    ).status_code == 200
    pinned_resp = client.get(f"/api/v1/life/characters/{char.id}/games?pinned=true", headers=headers_a).json()
    assert [it["game_id"] for it in pinned_resp["items"]] == [g_d1.id]


# ---------------------------------------------------------------------------
# 驗收 #8：結算尚未完成／重算中回 202 + retry_after_seconds + 正式成績（絕不 500）
# ---------------------------------------------------------------------------

def test_unsettled_and_recalculating_game_returns_202_with_official_stats(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-pending")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    g = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="PEND-G1", home_runs=4, away_runs=2)
    bl = make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=2, r=1
    )
    sr = (
        db_session.query(SeasonRoster)
        .filter(
            SeasonRoster.league_id == w["league"].id,
            SeasonRoster.season_id == w["season"].id,
            SeasonRoster.player_id == w["player_a"].id,
        )
        .one()
    )
    make_pitching_line(db_session, game=g, team=w["home"], roster=sr, seq=1, outs=3, bf=4, so=2)

    headers_a = auth_headers(w["user_a"])

    # 1. worker 尚未跑：列表回 200（pending），單張回 202 + Retry-After + 正式個人成績（二刀流投打皆有）
    lst = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a)
    assert lst.status_code == 200, lst.text
    assert len(lst.json()["items"]) == 1
    assert lst.json()["items"][0]["state"] == "pending"
    assert lst.json()["items"][0]["retry_after_seconds"] >= 3

    det = client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a)
    assert det.status_code == 202, det.text
    assert det.headers.get("cache-control") == NO_STORE
    assert int(det.headers["retry-after"]) >= 3
    d_body = det.json()
    assert d_body["state"] == "pending"
    assert d_body["retry_after_seconds"] >= 3
    assert d_body["attributes"] == []
    assert d_body["stats"]["is_two_way"] is True
    assert d_body["stats"]["batting"]["h"] == 2
    assert d_body["stats"]["pitching"]["so"] == 2
    assert d_body["score"]["team_result"] == "win"

    # 尚未建卡時 PATCH pinned 回 409 card_not_ready（不寫入任何結算表）
    p_early = client.patch(f"/api/v1/life/characters/{char.id}/games/{g.id}", json={"pinned": True}, headers=headers_a)
    assert p_early.status_code == 409 and p_early.json()["code"] == "card_not_ready"

    # 2. worker 跑完 → 200 ready；接著比賽改判 data_version+1 但 worker 尚未重算 → 再回 202 pending 且帶最新成績
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 5, 18, 0))
    assert client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a).status_code == 200

    bl.h = 3
    g.data_version = 2
    db_session.flush()
    det_recalc = client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a)
    assert det_recalc.status_code == 202
    assert det_recalc.json()["state"] == "pending"
    assert det_recalc.json()["data_version"] == 2
    assert det_recalc.json()["stats"]["batting"]["h"] == 3
    assert det_recalc.json()["attributes"] == []

    # 3. 比賽重開 → 202 revising
    g.status = "reopened"
    db_session.flush()
    det_rev = client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a)
    assert det_rev.status_code == 202
    assert det_rev.json()["state"] == "revising"
    assert det_rev.json()["skip_growth_reason"] == "game_reopened"


# ---------------------------------------------------------------------------
# 驗收 #9 & #12：P01 授權、三層開關、admin 不可代看、跨聯盟同帳號隔離、no-store
# ---------------------------------------------------------------------------

def test_p01_authorization_switches_admin_cross_league_and_no_store(db_session, client, monkeypatch):
    wa = _setup_world(db_session, slug="bl11a-auth-a", name="甲盟")
    wb = _setup_world(db_session, slug="bl11a-auth-b", name="乙盟")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[wa["league"].id, wb["league"].id])

    # 同一帳號 user_a 同時加入乙盟並綁定乙盟球員，驗證跨聯盟同帳號只看得到 token 所屬聯盟卡片
    db_session.add(LeagueMembership(user_id=wa["user_a"].id, league_id=wb["league"].id, role="user"))
    player_a_in_b = Player(
        league_id=wb["league"].id, team_id=wb["home"].id, name="甲員在乙盟", number=77, user_id=wa["user_a"].id
    )
    db_session.add(player_a_in_b)
    db_session.flush()

    char_a = _make_character(
        db_session, league_id=wa["league"].id, season_id=wa["season"].id, player_id=wa["player_a"].id
    )
    char_b_same_league = _make_character(
        db_session, league_id=wa["league"].id, season_id=wa["season"].id, player_id=wa["player_b"].id
    )
    char_a_in_b = _make_character(
        db_session, league_id=wb["league"].id, season_id=wb["season"].id, player_id=player_a_in_b.id
    )

    ga = _make_game(db_session, world=wa, game_date=date(2026, 4, 5), code="AUTH-A1")
    make_batting_stat_line(db_session, game=ga, season=wa["season"], team=wa["home"], player=wa["player_a"], ab=3, h=1)
    make_batting_stat_line(db_session, game=ga, season=wa["season"], team=wa["away"], player=wa["player_b"], ab=3, h=1)

    gb = _make_game(db_session, world=wb, game_date=date(2026, 4, 6), code="AUTH-B1")
    make_batting_stat_line(db_session, game=gb, season=wb["season"], team=wb["home"], player=player_a_in_b, ab=3, h=2)

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 6, 18, 0))

    headers_a = auth_headers(wa["user_a"])  # token 所屬聯盟為甲盟
    headers_admin = auth_headers(wa["admin"])
    sa = make_user(db_session, email="sa-bl11a@bl11a.invalid", role="super_admin", league_id=None)
    headers_sa = auth_headers(sa)

    endpoints_a = [
        ("get", f"/api/v1/life/characters/{char_a.id}/games", {}),
        ("get", f"/api/v1/life/characters/{char_a.id}/games/{ga.id}", {}),
        ("patch", f"/api/v1/life/characters/{char_a.id}/games/{ga.id}", {"json": {"pinned": True}}),
        ("patch", f"/api/v1/life/characters/{char_a.id}/preferences", {"json": {"hidden": True}}),
    ]

    # 1. 未登入 → 401 + no-store
    for method, path, kwargs in endpoints_a:
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 401 and resp.headers.get("cache-control") == NO_STORE

    # 2. super_admin → 403 + no-store（即使全域關閉也 403）
    for global_on in (True, False):
        _enable_life_env(monkeypatch, enabled=global_on, pilot_ids=[wa["league"].id, wb["league"].id])
        for method, path, kwargs in endpoints_a:
            resp = getattr(client, method)(path, headers=headers_sa, **kwargs)
            assert resp.status_code == 403 and resp.headers.get("cache-control") == NO_STORE
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[wa["league"].id, wb["league"].id])

    # 3. 統一 404 基準（與 BL06 完全相同：{"detail": "not found", "code": "not_found"}）
    expected_404 = {"detail": "not found", "code": "not_found"}

    # (a) 他人角色、(b) 跨聯盟自己角色、(c) 不存在角色、(d) 畸形／溢位 ID、(e) 聯盟 admin 試圖讀寫他人卡片
    for method, path, hdrs, kwargs in [
        ("get", f"/api/v1/life/characters/{char_b_same_league.id}/games", headers_a, {}),
        ("get", f"/api/v1/life/characters/{char_b_same_league.id}/games/{ga.id}", headers_a, {}),
        ("patch", f"/api/v1/life/characters/{char_b_same_league.id}/games/{ga.id}", headers_a, {"json": {"pinned": True}}),
        ("patch", f"/api/v1/life/characters/{char_b_same_league.id}/preferences", headers_a, {"json": {"hidden": True}}),
        ("get", f"/api/v1/life/characters/{char_a_in_b.id}/games", headers_a, {}),
        ("get", f"/api/v1/life/characters/{char_a.id}/games/{gb.id}", headers_a, {}),
        ("patch", f"/api/v1/life/characters/{char_a.id}/games/{gb.id}", headers_a, {"json": {"pinned": True}}),
        ("get", "/api/v1/life/characters/999999999/games", headers_a, {}),
        ("get", "/api/v1/life/characters/not-an-int/games", headers_a, {}),
        ("get", f"/api/v1/life/characters/{char_a.id}/games/not-an-int", headers_a, {}),
        ("get", f"/api/v1/life/characters/{char_a.id}/games", headers_admin, {}),
        ("get", f"/api/v1/life/characters/{char_a.id}/games/{ga.id}", headers_admin, {}),
        ("patch", f"/api/v1/life/characters/{char_a.id}/games/{ga.id}", headers_admin, {"json": {"seen": True}}),
        ("patch", f"/api/v1/life/characters/{char_a.id}/preferences", headers_admin, {"json": {"paused": True}}),
    ]:
        resp = getattr(client, method)(path, headers=hdrs, **kwargs)
        assert resp.status_code == 404, (method, path, resp.status_code, resp.text)
        assert resp.json() == expected_404
        assert resp.headers.get("cache-control") == NO_STORE

    # 4. 甲盟 token 查自己卡片只見甲盟場次，不混入乙盟
    own_list = client.get(f"/api/v1/life/characters/{char_a.id}/games", headers=headers_a)
    assert own_list.status_code == 200
    assert [it["game_id"] for it in own_list.json()["items"]] == [ga.id]

    # 5. 三層開關任一層關閉皆回同樣 404
    _enable_life_env(monkeypatch, enabled=False, pilot_ids=[wa["league"].id])
    for method, path, kwargs in endpoints_a:
        r_off = getattr(client, method)(path, headers=headers_a, **kwargs)
        assert r_off.status_code == 404 and r_off.json() == expected_404

    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[wb["league"].id])  # 甲盟不在試辦名單
    for method, path, kwargs in endpoints_a:
        r_np = getattr(client, method)(path, headers=headers_a, **kwargs)
        assert r_np.status_code == 404 and r_np.json() == expected_404

    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[wa["league"].id])
    wa["settings"].enabled = False
    db_session.flush()
    for method, path, kwargs in endpoints_a:
        r_lo = getattr(client, method)(path, headers=headers_a, **kwargs)
        assert r_lo.status_code == 404 and r_lo.json() == expected_404


# ---------------------------------------------------------------------------
# 驗收 #10：PATCH preferences（hidden/paused、version 樂觀鎖、草稿／封存、不影響結算）
# ---------------------------------------------------------------------------

def test_patch_preferences_active_draft_archived_version_and_settlement_unaffected(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-pref", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char_active = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id, status="active"
    )
    char_draft = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_b"].id, status="draft"
    )
    headers_a = auth_headers(w["user_a"])
    headers_b = auth_headers(w["user_b"])

    # 1. 空 body 與非嚴格布林 → 422
    assert client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences", json={}, headers=headers_a
    ).status_code == 422
    assert client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences", json={"hidden": "true"}, headers=headers_a
    ).status_code == 422
    assert client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences", json={"paused": 1}, headers=headers_a
    ).status_code == 422

    # 2. 草稿角色 → 409 character_not_active
    r_draft = client.patch(
        f"/api/v1/life/characters/{char_draft.id}/preferences", json={"hidden": True}, headers=headers_b
    )
    assert r_draft.status_code == 409 and r_draft.json()["code"] == "character_not_active"
    assert r_draft.headers.get("cache-control") == NO_STORE

    # 先結算一場，供後續驗證切換偏好不觸發任何結算寫入
    g = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="PAUSED-G1")
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )
    t_settle = _taipei_utc(2026, 4, 5, 18, 0)
    run_worker_once_in_session(db_session, now=t_settle)
    counts_before = _settlement_table_counts(db_session, w["league"].id)
    attrs_before = dict(db_session.get(LifeCharacterState, char_active.id).current_attributes)  # type: ignore[union-attr]
    assert attrs_before["CON"] == "45.51"

    # 3. 活躍角色：單獨設 hidden=true（不遞增 version，維持 1；帶了任意 version 也不報 422／409）
    r1 = client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences",
        json={"hidden": True, "version": 999},
        headers=headers_a,
    )
    assert r1.status_code == 200, r1.text
    b1 = r1.json()
    assert b1["hidden"] is True and b1["paused"] is False and b1["version"] == 1
    assert "試辦" in b1["paused_settlement_note"]

    # 4. 重複送與反覆切換 hidden / paused：後送覆蓋、重送冪等、version 始終維持 1
    assert client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences", json={"hidden": True}, headers=headers_a
    ).status_code == 200
    r2 = client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences", json={"paused": True}, headers=headers_a
    )
    assert r2.status_code == 200 and r2.json()["paused"] is True and r2.json()["version"] == 1
    assert client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences", json={"hidden": False}, headers=headers_a
    ).status_code == 200
    assert client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences", json={"hidden": True}, headers=headers_a
    ).status_code == 200

    # 5. 切換偏好多次後跑 worker：life_jobs、life_batches、life_events 列數與角色屬性完全不變！
    run_worker_once_in_session(db_session, now=t_settle + timedelta(minutes=10))
    db_session.expire_all()
    assert _settlement_table_counts(db_session, w["league"].id) == counts_before
    assert dict(db_session.get(LifeCharacterState, char_active.id).current_attributes) == attrs_before  # type: ignore[union-attr]

    # 6. 停玩期間有新完賽仍照常結算（試辦預設）
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 8), code="PAUSED-G2")
    make_batting_stat_line(
        db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, r=1
    )
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 8, 18, 0))
    cstate2 = db_session.get(LifeCharacterState, char_active.id)
    assert cstate2 is not None and Decimal(cstate2.current_attributes["CON"]) > Decimal("45.51")

    # 7. 封存角色（archived）：允許切換 hidden（且不遞增 version），不可變更 paused（409 character_archived）
    char_active.status = "archived"
    db_session.flush()
    r_arch_pause = client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences",
        json={"paused": False},
        headers=headers_a,
    )
    assert r_arch_pause.status_code == 409 and r_arch_pause.json()["code"] == "character_archived"

    r_arch_hide = client.patch(
        f"/api/v1/life/characters/{char_active.id}/preferences",
        json={"hidden": False},
        headers=headers_a,
    )
    assert r_arch_hide.status_code == 200
    assert r_arch_hide.json()["hidden"] is False and r_arch_hide.json()["version"] == 1


# ---------------------------------------------------------------------------
# 驗收 #11：與 worker 並發（兩獨立連線含鎖與語句逾時），置頂／已讀與偏好更新均不遺失
# ---------------------------------------------------------------------------

def test_concurrent_patch_card_and_preferences_with_worker_no_lost_updates(
    db_engine, migrated_schema, monkeypatch
):
    with _committed_multi_conn_world(
        db_engine,
        slug="bl11a-conc",
        capabilities={"batting_sacrifices": "complete"},
    ) as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        SF = info["session_factory"]
        t1 = _taipei_utc(2026, 4, 5, 18, 0)

        # 1. 首輪結算完成（42 → 45.51）
        run_worker_once(session_factory=SF, now=t1)

        # 2. 改判為 1 安（data_version=2），於 worker 重算「計算完成、提交前」用第二連線 API 置頂＋標已讀
        with SF() as s:
            bl = s.get(BattingLine, info["batting_line_id"])
            g = s.get(Game, info["game_id"])
            assert bl is not None and g is not None
            bl.h = 1
            g.data_version = 2
            s.commit()

        def _override_get_db():
            s = SF()
            try:
                yield s
            finally:
                s.close()

        fastapi_app.dependency_overrides[get_db] = _override_get_db
        try:
            with TestClient(fastapi_app) as tc:
                patch_called = {"card": False, "pref": False}

                def _hook_patch_card(_db: Session, _job: LifeJob) -> None:
                    if patch_called["card"]:
                        return
                    patch_called["card"] = True
                    resp = tc.patch(
                        f"/api/v1/life/characters/{info['character_id']}/games/{info['game_id']}",
                        json={"pinned": True, "seen": True},
                        headers=info["headers_a"],
                    )
                    assert resp.status_code == 200, resp.text

                run_worker_once(
                    session_factory=SF,
                    now=t1 + timedelta(minutes=15),
                    before_commit_hook=_hook_patch_card,
                )
                assert patch_called["card"] is True

                # 兩邊更新都必須保留：worker 的 44.47（v2）與使用者的 pinned=True、seen=True
                det = tc.get(
                    f"/api/v1/life/characters/{info['character_id']}/games/{info['game_id']}",
                    headers=info["headers_a"],
                )
                assert det.status_code == 200
                det_j = det.json()
                assert det_j["data_version"] == 2
                assert det_j["pinned"] is True
                assert det_j["seen"] is True
                assert {a["code"]: a for a in det_j["attributes"]}["CON"]["after"] == "44.47"

                # 3. 偏好更新與 worker 並發：worker 計算中途使用者於第二連線 PATCH preferences
                with SF() as s:
                    bl2 = s.get(BattingLine, info["batting_line_id"])
                    g2 = s.get(Game, info["game_id"])
                    assert bl2 is not None and g2 is not None
                    bl2.h = 2
                    g2.data_version = 3
                    s.commit()

                def _hook_patch_pref(_db: Session, _job: LifeJob) -> None:
                    if patch_called["pref"]:
                        return
                    patch_called["pref"] = True
                    resp = tc.patch(
                        f"/api/v1/life/characters/{info['character_id']}/preferences",
                        json={"hidden": True, "paused": True},
                        headers=info["headers_a"],
                    )
                    assert resp.status_code == 200, resp.text

                # 偏好切換不遞增 character.version，所以 worker 該批結果不應被丟棄，單輪直接完成！
                summary_pref = run_worker_once(
                    session_factory=SF,
                    now=t1 + timedelta(minutes=30),
                    before_commit_hook=_hook_patch_pref,
                )
                assert patch_called["pref"] is True
                assert all(r.outcome == "done" and r.batches_discarded == 0 for r in summary_pref.results)

                # 驗證：使用者的 hidden/paused（version 維持 1）與 worker 的 v3（CON=45.51）雙邊皆保留，且無 discarded 批次
                with SF() as s:
                    assert (
                        s.query(LifeBatch)
                        .filter(
                            LifeBatch.character_id == info["character_id"],
                            LifeBatch.state == "discarded",
                        )
                        .count()
                        == 0
                    )
                me = tc.get("/api/v1/life/me", headers=info["headers_a"]).json()
                assert me["character"]["hidden"] is True
                assert me["character"]["paused"] is True
                assert me["character"]["version"] == 1
                det3 = tc.get(
                    f"/api/v1/life/characters/{info['character_id']}/games/{info['game_id']}",
                    headers=info["headers_a"],
                ).json()
                assert det3["data_version"] == 3
                assert det3["pinned"] is True and det3["seen"] is True
                assert {a["code"]: a for a in det3["attributes"]}["CON"]["after"] == "45.51"
        finally:
            fastapi_app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# 驗收 #13：20 張卡片列表的查詢次數固定（不隨張數線性增加）
# ---------------------------------------------------------------------------

def test_list_20_cards_fixed_query_count(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-qcnt")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    base_date = date(2026, 4, 2)
    for i in range(25):
        g = _make_game(
            db_session, world=w, game_date=base_date + timedelta(days=i), code=f"Q-{i:02d}"
        )
        make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=(i % 3), r=1
        )
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 5, 1, 12, 0))

    headers_a = auth_headers(w["user_a"])
    bind = db_session.get_bind()

    def _count_queries(limit: int) -> tuple[int, int]:
        stmts: list[str] = []

        def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
            stmts.append(statement)

        event.listen(bind, "before_cursor_execute", _on_sql)
        try:
            r = client.get(f"/api/v1/life/characters/{char.id}/games?limit={limit}", headers=headers_a)
            assert r.status_code == 200, r.text
            return len(stmts), len(r.json()["items"])
        finally:
            event.remove(bind, "before_cursor_execute", _on_sql)

    q_1, n_1 = _count_queries(1)
    q_20, n_20 = _count_queries(20)
    assert n_1 == 1 and n_20 == 20
    assert q_20 == q_1, f"查詢次數不應隨卡片數增加：limit=1 ({q_1}) vs limit=20 ({q_20})"
    assert q_20 <= 8, f"單頁查詢次數過高：{q_20}"
    print(f"[bl11a-query-count] GET /games limit=1 -> {q_1} queries; limit=20 -> {q_20} queries")


# ---------------------------------------------------------------------------
# 審查 1 必修 #2 & 細節 #1：重開 → 再定稿 → worker 執行前，單張／列表／/me 全數判 pending 與即時成績
# ---------------------------------------------------------------------------

def test_reopen_then_refinalize_before_worker_is_pending_everywhere_and_recovers(
    db_session, client, monkeypatch
):
    w = _setup_world(db_session, slug="bl11a-refin", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 1, 10, 0),
    )
    g = _make_game(
        db_session, world=w, game_date=date(2026, 4, 5), code="REFIN-G1", home_runs=1, away_runs=3, data_version=1
    )
    bl = make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )
    headers_a = auth_headers(w["user_a"])
    t1 = _taipei_utc(2026, 4, 5, 18, 0)

    # 1. 首輪結算完成（v1, h=2, CON=45.51）
    run_worker_once_in_session(db_session, now=t1)
    assert client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a).status_code == 200

    # 2. 重開比賽並跑 worker → DB 卡片存成 state='revising'
    g.status = "reopened"
    db_session.flush()
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=5))
    db_card = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g.id)
    ).scalar_one()
    assert db_card.state == "revising"

    # 3. 修改成績為 1 安並重新定稿（data_version=2），但 worker 尚未執行！
    bl.h = 1
    g.status = "final"
    g.data_version = 2
    db_session.flush()

    # 單張卡：必回 202 + pending + 即時正式成績（h=1）+ 無 skip_growth_reason
    det = client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a)
    assert det.status_code == 202, det.text
    assert int(det.headers["retry-after"]) >= 3
    d_body = det.json()
    assert d_body["state"] == "pending"
    assert d_body["skip_growth_reason"] is None
    assert d_body["data_version"] == 2
    assert d_body["stats"]["batting"]["h"] == 1
    assert d_body["attributes"] == []

    # 列表：同場為 pending、無 skip_growth_reason
    lst = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert len(lst["items"]) == 1
    assert lst["items"][0]["state"] == "pending"
    assert lst["items"][0]["skip_growth_reason"] is None
    assert lst["items"][0]["data_version"] == 2

    # /me：已改判但尚未重算的卡片不計入 latest_card 與 unread_count
    me_pending = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me_pending["latest_card"] is None
    assert me_pending["unread_count"] == 0

    # 4. worker 執行後恢復 ready、CON=44.47，/me 亦恢復 latest_card 與 unread_count=1
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=15))
    det_ok = client.get(f"/api/v1/life/characters/{char.id}/games/{g.id}", headers=headers_a)
    assert det_ok.status_code == 200
    assert det_ok.json()["state"] == "ready"
    assert {a["code"]: a for a in det_ok.json()["attributes"]}["CON"]["after"] == "44.47"
    me_ok = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me_ok["latest_card"]["game_id"] == g.id
    assert me_ok["unread_count"] == 1


# ---------------------------------------------------------------------------
# 審查 1 必修 #3：PATCH 卡片與 PATCH preferences 等鎖逾時回 503 busy + Retry-After + no-store
# ---------------------------------------------------------------------------

def test_patch_card_and_preferences_lock_timeout_returns_503_busy(
    db_engine, migrated_schema, monkeypatch
):
    with _committed_multi_conn_world(db_engine, slug="bl11a-busy") as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        monkeypatch.setattr(life_cards, "_API_LOCK_TIMEOUT_MS", 200)
        SF = info["session_factory"]

        run_worker_once(session_factory=SF, now=_taipei_utc(2026, 4, 5, 18, 0))

        def _override_get_db():
            s = SF()
            try:
                yield s
            finally:
                s.close()

        fastapi_app.dependency_overrides[get_db] = _override_get_db
        try:
            with TestClient(fastapi_app) as tc:
                # 1. 第二條連線持卡片列鎖 → PATCH /games/{gid} 回 503 busy + Retry-After + no-store
                with SF() as blocker:
                    blocker.execute(
                        select(LifeGameResult)
                        .where(
                            LifeGameResult.character_id == info["character_id"],
                            LifeGameResult.game_id == info["game_id"],
                        )
                        .with_for_update()
                    ).scalar_one()

                    r_card = tc.patch(
                        f"/api/v1/life/characters/{info['character_id']}/games/{info['game_id']}",
                        json={"pinned": True},
                        headers=info["headers_a"],
                    )
                    assert r_card.status_code == 503, r_card.text
                    assert r_card.json()["code"] == "busy"
                    assert int(r_card.headers["retry-after"]) >= 1
                    assert r_card.headers.get("cache-control") == NO_STORE
                    blocker.rollback()

                # 2. 第二條連線持角色列鎖 → PATCH /preferences 回 503 busy + Retry-After + no-store
                with SF() as blocker:
                    blocker.execute(
                        select(LifeCharacter)
                        .where(LifeCharacter.id == info["character_id"])
                        .with_for_update()
                    ).scalar_one()

                    r_pref = tc.patch(
                        f"/api/v1/life/characters/{info['character_id']}/preferences",
                        json={"hidden": True},
                        headers=info["headers_a"],
                    )
                    assert r_pref.status_code == 503, r_pref.text
                    assert r_pref.json()["code"] == "busy"
                    assert int(r_pref.headers["retry-after"]) >= 1
                    assert r_pref.headers.get("cache-control") == NO_STORE
                    blocker.rollback()
        finally:
            fastapi_app.dependency_overrides.pop(get_db, None)


# ---------------------------------------------------------------------------
# 審查 1 必修 #4：雙重賽排序與 aggregation.py 一致，且能力開關讀規則集快照而非聯盟目前設定
# ---------------------------------------------------------------------------

def test_doubleheader_ordering_matches_engine_and_uses_bound_ruleset_snapshot(
    db_session, client, monkeypatch
):
    caps_on = {
        "reliable_start_time": "complete",
        "reliable_doubleheader_order": "complete",
    }
    w = _setup_world(db_session, slug="bl11a-dh", capabilities=caps_on)
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 1, 10, 0),
    )

    # 4/05：兩場時間皆非空且互異（g1 18:00 id 較小、g2 09:00 id 較大）→ 引擎 ASC [g2, g1]，列表 DESC [g1, g2]
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="DH-05-1800", start_time=time(18, 0))
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="DH-05-0900", start_time=time(9, 0))
    # 4/06：其中一場沒有開賽時間（g3 18:00、g4 None）→ 整組退回 game_id，引擎 ASC [g3, g4]，列表 DESC [g4, g3]
    g3 = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="DH-06-1800", start_time=time(18, 0))
    g4 = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="DH-06-NONE", start_time=None)
    # 4/07：兩場開賽時間相同（g5 14:00、g6 14:00）→ 整組退回 game_id，引擎 ASC [g5, g6]，列表 DESC [g6, g5]
    g5 = _make_game(db_session, world=w, game_date=date(2026, 4, 7), code="DH-07-1400A", start_time=time(14, 0))
    g6 = _make_game(db_session, world=w, game_date=date(2026, 4, 7), code="DH-07-1400B", start_time=time(14, 0))

    for g in (g1, g2, g3, g4, g5, g6):
        make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, r=1
        )

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 7, 20, 0))

    # 與 BL08 aggregation.py 實際排序比對（必須嚴格互為倒序）
    agg = aggregate_season_games(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        capabilities=LeagueCapabilities.from_mapping(caps_on),
    )
    engine_asc = [r.game_id for r in agg.records_for_player(w["player_a"].id)]
    expected_desc = list(reversed(engine_asc))
    assert expected_desc == [g6.id, g5.id, g4.id, g3.id, g1.id, g2.id]

    headers_a = auth_headers(w["user_a"])
    full_list = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert [it["game_id"] for it in full_list["items"]] == expected_desc

    # 驗證 cursor 逐頁翻（limit=2）順序完全一致且無遺漏
    paged_ids: list[int] = []
    cur: str | None = None
    for _ in range(5):
        qs = f"?limit=2&cursor={cur}" if cur else "?limit=2"
        page = client.get(f"/api/v1/life/characters/{char.id}/games{qs}", headers=headers_a).json()
        paged_ids.extend(it["game_id"] for it in page["items"])
        cur = page["next_cursor"]
        if not page["has_more"]:
            break
    assert paged_ids == expected_desc

    # /me 的 latest_card 也依相同規則取最新一場（g6）
    assert client.get("/api/v1/life/me", headers=headers_a).json()["latest_card"]["game_id"] == g6.id

    # 管理員事後關閉聯盟目前設定的時間開關：列表順序與 /me 仍照角色綁定的規則集快照，不得翻盤！
    w["settings"].capabilities = {
        "reliable_start_time": "not_recorded",
        "reliable_doubleheader_order": "not_recorded",
        "player_fielding_errors": "complete",
    }
    db_session.flush()
    after_list = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert [it["game_id"] for it in after_list["items"]] == expected_desc
    # 單張卡的 stats.not_recorded 同樣沿用綁定規則集快照（player_fielding_errors 仍是未記錄）
    det_g1 = client.get(f"/api/v1/life/characters/{char.id}/games/{g1.id}", headers=headers_a).json()
    assert "batting.e" in det_g1["stats"]["not_recorded"]


# ---------------------------------------------------------------------------
# 審查 1 第 10 項：新端點 GET /life/characters/{id}/state（草稿／未結算／已結算／授權）
# ---------------------------------------------------------------------------

def test_character_state_endpoint_draft_unsettled_settled_and_auth(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="bl11a-state", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char_a = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        status="active",
        activated_at=_taipei_utc(2026, 4, 1, 10, 0),
    )
    char_draft = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_b"].id,
        status="draft",
    )
    headers_a = auth_headers(w["user_a"])
    headers_b = auth_headers(w["user_b"])

    # 1. 草稿角色：initial/current/peaks 皆 None，已結算場數 0
    r_d = client.get(f"/api/v1/life/characters/{char_draft.id}/state", headers=headers_b)
    assert r_d.status_code == 200 and r_d.headers.get("cache-control") == NO_STORE
    assert r_d.json()["status"] == "draft"
    assert r_d.json()["current_attributes"] is None
    assert r_d.json()["settled_games_count"] == 0
    assert r_d.json()["last_settled_at"] is None

    # 2. 活躍但尚未有任何結算：回初始值（全字串）與 0
    r_0 = client.get(f"/api/v1/life/characters/{char_a.id}/state", headers=headers_a)
    assert r_0.status_code == 200
    s0 = r_0.json()
    assert s0["character_id"] == char_a.id
    assert s0["initial_attributes"]["CON"] == "42.00"
    assert s0["current_attributes"] == s0["initial_attributes"]
    assert s0["season_peaks"] == s0["initial_attributes"]
    assert s0["settled_games_count"] == 0
    assert s0["last_settled_at"] is None
    for v in s0["current_attributes"].values():
        assert isinstance(v, str)

    # 3. 結算一場（規格算例 42 → 45.51）→ 回目前值、高點、已結算場數 1 與最後結算時間
    g = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="ST-G1")
    make_batting_stat_line(
        db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 5, 18, 0))

    r_1 = client.get(f"/api/v1/life/characters/{char_a.id}/state", headers=headers_a)
    assert r_1.status_code == 200
    s1 = r_1.json()
    assert s1["initial_attributes"]["CON"] == "42.00"
    assert s1["current_attributes"]["CON"] == "45.51"
    assert s1["season_peaks"]["CON"] == "45.51"
    assert s1["settled_games_count"] == 1
    assert s1["last_settled_at"] is not None

    # 4. 授權檢查：未登入 401、他人與管理員 404（同格式）、super_admin 403
    assert client.get(f"/api/v1/life/characters/{char_a.id}/state").status_code == 401
    for hdrs in (headers_b, auth_headers(w["admin"])):
        r_404 = client.get(f"/api/v1/life/characters/{char_a.id}/state", headers=hdrs)
        assert r_404.status_code == 404
        assert r_404.json() == {"detail": "not found", "code": "not_found"}
        assert r_404.headers.get("cache-control") == NO_STORE

    sa = make_user(db_session, email="sa-state@bl11a.invalid", role="super_admin", league_id=None)
    assert client.get(f"/api/v1/life/characters/{char_a.id}/state", headers=auth_headers(sa)).status_code == 403


# ---------------------------------------------------------------------------
# 審查 2 必修 #1：stats.not_recorded 嚴格對齊 BL04 §4.1、batting.bb_hp 與規則集快照
# ---------------------------------------------------------------------------

def test_not_recorded_mapping_matches_bl04_defaults_switches_and_snapshot(
    db_session, client, monkeypatch
):
    # 1. 試辦預設開關聯盟：驗證全部未記錄欄位與 bb_hp 合計
    w_def = _setup_world(db_session, slug="bl11a-nr-def")
    # 2. 全開聯盟（開啟 pitching_bf_control、batting_bb_separate 等全部開關）：僅剩 BL04 未涵蓋之 4 欄
    all_on_caps = {
        "batting_core": "complete",
        "pitching_core": "complete",
        "batting_extra_base": "complete",
        "batting_rbi": "complete",
        "batting_steals": "complete",
        "batting_sacrifices": "complete",
        "batting_bb_separate": "complete",
        "player_fielding_errors": "complete",
        "outfield_appearance": "complete",
        "pitching_bf_control": "complete",
        "game_mvp": "complete",
    }
    w_all = _setup_world(db_session, slug="bl11a-nr-all", capabilities=all_on_caps)
    # 3. batting_core 關閉聯盟：bb_hp 應為 None 且列於 not_recorded
    w_nobat = _setup_world(db_session, slug="bl11a-nr-nobat", capabilities={"batting_core": "not_recorded"})

    _enable_life_env(
        monkeypatch,
        enabled=True,
        pilot_ids=[w_def["league"].id, w_all["league"].id, w_nobat["league"].id],
    )

    c_def = _make_character(
        db_session, league_id=w_def["league"].id, season_id=w_def["season"].id, player_id=w_def["player_a"].id
    )
    c_all = _make_character(
        db_session, league_id=w_all["league"].id, season_id=w_all["season"].id, player_id=w_all["player_a"].id
    )
    c_nobat = _make_character(
        db_session, league_id=w_nobat["league"].id, season_id=w_nobat["season"].id, player_id=w_nobat["player_a"].id
    )

    g_def = _make_game(db_session, world=w_def, game_date=date(2026, 4, 5), code="NR-DEF")
    make_batting_stat_line(
        db_session, game=g_def, season=w_def["season"], team=w_def["home"], player=w_def["player_a"],
        ab=2, h=1, bb=1, hp=2,
    )
    g_all = _make_game(db_session, world=w_all, game_date=date(2026, 4, 5), code="NR-ALL")
    make_batting_stat_line(
        db_session, game=g_all, season=w_all["season"], team=w_all["home"], player=w_all["player_a"],
        ab=2, h=1, bb=1, hp=2,
    )
    g_nobat = _make_game(db_session, world=w_nobat, game_date=date(2026, 4, 5), code="NR-NOBAT")
    make_batting_stat_line(
        db_session, game=g_nobat, season=w_nobat["season"], team=w_nobat["home"], player=w_nobat["player_a"],
        ab=2, h=1, bb=1, hp=2,
    )

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 5, 18, 0))

    # 1. 試辦預設：pitching.h/bb/hp/bf、batting.bb/hp/r、pitching.hr/r/er 皆在 not_recorded；bb_hp=3 且不在清單
    d_def = client.get(
        f"/api/v1/life/characters/{c_def.id}/games/{g_def.id}", headers=auth_headers(w_def["user_a"])
    ).json()
    nr_def = set(d_def["stats"]["not_recorded"])
    assert d_def["stats"]["batting"]["bb_hp"] == 3
    assert {
        "pitching.h", "pitching.bb", "pitching.hp", "pitching.bf",
        "batting.bb", "batting.hp",
        "batting.r", "pitching.hr", "pitching.r", "pitching.er",
        "batting.b2", "batting.b3", "batting.hr", "batting.rbi",
        "batting.sb", "batting.cs", "batting.sh", "batting.sf",
        "batting.e", "batting.position_codes", "is_mvp",
    } == nr_def
    for recorded_key in (
        "batting.pa", "batting.ab", "batting.h", "batting.bb_hp", "batting.so",
        "pitching.outs", "pitching.so",
    ):
        assert recorded_key not in nr_def

    # 2. 全開：相關欄位全數從 not_recorded 消失，僅剩 BL04 無開關涵蓋的 4 欄
    d_all = client.get(
        f"/api/v1/life/characters/{c_all.id}/games/{g_all.id}", headers=auth_headers(w_all["user_a"])
    ).json()
    assert set(d_all["stats"]["not_recorded"]) == {"batting.r", "pitching.hr", "pitching.r", "pitching.er"}
    assert d_all["stats"]["batting"]["bb_hp"] == 3

    # 3. batting_core 未開：bb_hp 為 None 且列入 not_recorded
    d_nobat = client.get(
        f"/api/v1/life/characters/{c_nobat.id}/games/{g_nobat.id}", headers=auth_headers(w_nobat["user_a"])
    ).json()
    assert d_nobat["stats"]["batting"]["bb_hp"] is None
    assert {"batting.bb_hp", "batting.bb", "batting.hp", "batting.pa", "batting.h"} <= set(
        d_nobat["stats"]["not_recorded"]
    )

    # 4. 事後修改聯盟設定不影響已結算角色的 not_recorded（讀規則集快照）
    w_def["settings"].capabilities = dict(all_on_caps)
    db_session.flush()
    d_def_after = client.get(
        f"/api/v1/life/characters/{c_def.id}/games/{g_def.id}", headers=auth_headers(w_def["user_a"])
    ).json()
    assert set(d_def_after["stats"]["not_recorded"]) == nr_def


# ---------------------------------------------------------------------------
# 審查 2 必修 #2：同日分組與 aggregation.py:947-958 完全一致（組合 E 與反方向非 final 場次）
# ---------------------------------------------------------------------------

def test_same_day_grouping_team_unplayed_and_non_final_matches_aggregation(
    db_session, client, monkeypatch
):
    caps_on = {
        "reliable_start_time": "complete",
        "reliable_doubleheader_order": "complete",
    }
    w = _setup_world(db_session, slug="bl11a-grp", capabilities=caps_on)
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 1, 10, 0),
    )

    # 組合 E（2026-04-06）：紅隊同日三場 final，本人只打前兩場（21:00 與 08:00），第三場本人沒出賽且無開賽時間
    g_e1 = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="E-2100", start_time=time(21, 0))
    g_e2 = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="E-0800", start_time=time(8, 0))
    g_e3_unplayed = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="E-UNPLAYED", start_time=None)
    make_batting_stat_line(db_session, game=g_e1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    make_batting_stat_line(db_session, game=g_e2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    # g_e3_unplayed 只有 player_b 出賽（紅隊有出賽，但本人沒出賽）
    make_batting_stat_line(db_session, game=g_e3_unplayed, season=w["season"], team=w["away"], player=w["player_b"], ab=3, h=1)

    # 反方向 1（2026-04-07）：兩場 final 都有互異時間（21:00 與 08:00），另有一場無時間但之後作廢（已有卡片）
    g_v1 = _make_game(db_session, world=w, game_date=date(2026, 4, 7), code="V-2100", start_time=time(21, 0))
    g_v2 = _make_game(db_session, world=w, game_date=date(2026, 4, 7), code="V-0800", start_time=time(8, 0))
    g_v3_void = _make_game(db_session, world=w, game_date=date(2026, 4, 7), code="V-VOID", start_time=None)
    for g in (g_v1, g_v2, g_v3_void):
        make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)

    # 反方向 2（2026-04-08）：兩場 final 都有互異時間（20:00 與 09:00），另有一場無時間但之後重開（已有卡片）
    g_r1 = _make_game(db_session, world=w, game_date=date(2026, 4, 8), code="R-2000", start_time=time(20, 0))
    g_r2 = _make_game(db_session, world=w, game_date=date(2026, 4, 8), code="R-0900", start_time=time(9, 0))
    g_r3_reop = _make_game(db_session, world=w, game_date=date(2026, 4, 8), code="R-REOP", start_time=None)
    for g in (g_r1, g_r2, g_r3_reop):
        make_batting_stat_line(db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)

    t0 = _taipei_utc(2026, 4, 8, 22, 0)
    run_worker_once_in_session(db_session, now=t0)

    # 將 g_v3_void 改 void、g_r3_reop 改 reopened 再跑 worker（卡片維持 cancelled／revising）
    g_v3_void.status = "void"
    g_r3_reop.status = "reopened"
    db_session.flush()
    run_worker_once_in_session(db_session, now=t0 + timedelta(minutes=10))

    # 直接呼叫 BL08 aggregate_season_games 取得引擎實際順序（不手寫預期順序）
    agg = aggregate_season_games(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        capabilities=LeagueCapabilities.from_mapping(caps_on),
    )
    engine_final_asc = [r.game_id for r in agg.records_for_player(w["player_a"].id)]
    engine_final_desc = list(reversed(engine_final_asc))

    headers_a = auth_headers(w["user_a"])
    full_items = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()["items"]
    all_ids = [it["game_id"] for it in full_items]

    # 本人沒出賽的 g_e3_unplayed 絕不可出現在列表，單張也回 404
    assert g_e3_unplayed.id not in all_ids
    assert client.get(
        f"/api/v1/life/characters/{char.id}/games/{g_e3_unplayed.id}", headers=headers_a
    ).status_code == 404

    # 列表中所有 ready（final）場次的順序必嚴格等於引擎的倒序
    list_final_desc = [it["game_id"] for it in full_items if it["state"] == "ready"]
    assert list_final_desc == engine_final_desc

    # /me 的 latest_card 必等於引擎最後一場（engine_final_asc[-1]）
    me = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me["latest_card"]["game_id"] == engine_final_asc[-1]

    # cursor 分頁（limit=2）逐頁翻完與整頁完全一致、無重複無遺漏
    paged_ids: list[int] = []
    cur: str | None = None
    for _ in range(10):
        qs = f"?limit=2&cursor={cur}" if cur else "?limit=2"
        page = client.get(f"/api/v1/life/characters/{char.id}/games{qs}", headers=headers_a).json()
        paged_ids.extend(it["game_id"] for it in page["items"])
        cur = page["next_cursor"]
        if not page["has_more"]:
            break
    assert paged_ids == all_ids

    # 驗證開啟時間分組 CTE 後查詢次數仍固定不隨 limit 增長
    bind = db_session.get_bind()

    def _qcnt(limit: int) -> int:
        stmts: list[str] = []

        def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
            stmts.append(statement)

        event.listen(bind, "before_cursor_execute", _on_sql)
        try:
            r = client.get(f"/api/v1/life/characters/{char.id}/games?limit={limit}", headers=headers_a)
            assert r.status_code == 200
            return len(stmts)
        finally:
            event.remove(bind, "before_cursor_execute", _on_sql)

    q1, q20 = _qcnt(1), _qcnt(20)
    assert q1 == q20 and q20 <= 8
    print(f"[bl11a-time-group-query-count] GET /games (use_time=True) limit=1 -> {q1}; limit=20 -> {q20}")
