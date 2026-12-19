"""BL12：規則版本逐場生效（§9.1 含三項反例）與修訂重播完整情境（§9.2 #1–#8）。

包含共用比對輔助函式 `assert_incremental_matches_full_replay`：
在每個情境下驗證「增量重播結果」與「清空六張衍生表後全季重跑」逐欄相同
（目前屬性、本季高點、每張有效卡前後值／規則版本／明細／雜湊、有效事件），
並驗證每張有效卡的有效事件合計精確等於卡片屬性增量。
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import delete, event, select, text
from sqlalchemy.orm import sessionmaker

from app.core import config as core_config
from app.core.security import hash_password
from app.life.aggregation import aggregate_season_games
from app.life.capabilities import DEFAULT_PILOT_CAPABILITIES, LeagueCapabilities
from app.life.engine import CharacterSnapshot, simulate_character_season
from app.life.models import (
    EVENT_ATTR_CODES,
    LifeBadge,
    LifeBatch,
    LifeChallengeResult,
    LifeCharacter,
    LifeCharacterState,
    LifeEvent,
    LifeGameResult,
    LifeGameSource,
    LifeJob,
    LifeLeagueSettings,
)
from app.life.r1_params import DEFAULT_R1_PARAMS, LineageCode, R1Params
from app.life.rulesets import create_ruleset_version, list_ruleset_versions, resolve_game_ruleset
from app.life.settlement import (
    _strip_revision_meta,
    claim_next_job,
    execute_claimed_job,
    scan_pending_work,
)
from app.life.worker import run_worker_once, run_worker_once_in_session
from app.models.game import Game, GameInning, GameLineup
from app.models.roster import Player, Season, SeasonRoster, Team
from app.models.tenancy import League, LeagueMembership, User
from tests.conftest import auth_headers, make_batting_line, make_batting_stat_line, make_lineup

TAIPEI = ZoneInfo("Asia/Taipei")


def _taipei_utc(y: int, m: int, d: int, hh: int = 0, mm: int = 0, ss: int = 0) -> datetime:
    return datetime(y, m, d, hh, mm, ss, tzinfo=TAIPEI).astimezone(timezone.utc)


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


def _enable_life_env(monkeypatch, *, enabled: bool, pilot_ids: list[int]) -> None:
    monkeypatch.setenv("LIFE_ENABLED", "true" if enabled else "false")
    monkeypatch.setenv("LIFE_PILOT_LEAGUE_IDS", ",".join(str(i) for i in pilot_ids))
    core_config.get_settings.cache_clear()


def _setup_world(
    db,
    *,
    slug: str,
    capabilities: dict[str, str] | None = None,
    tz: str = "Asia/Taipei",
) -> dict[str, Any]:
    league = League(name=f"BL12-{slug}", slug=slug, status="active")
    db.add(league)
    db.flush()
    season = Season(league_id=league.id, year=2026, name="2026", is_current=True)
    home = Team(league_id=league.id, name="合成紅隊", status="active")
    away = Team(league_id=league.id, name="合成藍隊", status="active")
    third = Team(league_id=league.id, name="合成綠隊", status="active")
    db.add_all([season, home, away, third])
    db.flush()

    settings = LifeLeagueSettings(
        league_id=league.id,
        enabled=True,
        timezone=tz,
        capabilities=dict(capabilities or {}),
    )
    db.add(settings)
    db.flush()

    def _mk_user_player(email_prefix: str, name: str, team: Team, number: int):
        u = User(
            league_id=league.id,
            email=f"{email_prefix}-{slug}@bl12.invalid",
            password_hash=hash_password("pass1234"),
            display_name=name,
            role="user",
            status="active",
        )
        db.add(u)
        db.flush()
        db.add(LeagueMembership(user_id=u.id, league_id=league.id, role="user", status="active"))
        p = Player(league_id=league.id, team_id=team.id, name=name, number=number, user_id=u.id)
        db.add(p)
        db.flush()
        return u, p

    user_a, player_a = _mk_user_player("pa", "合成甲", home, 1)
    user_b, player_b = _mk_user_player("pb", "合成乙", home, 2)
    user_c, player_c = _mk_user_player("pc", "合成丙", away, 3)

    return {
        "league": league,
        "season": season,
        "home": home,
        "away": away,
        "third": third,
        "settings": settings,
        "user_a": user_a,
        "player_a": player_a,
        "user_b": user_b,
        "player_b": player_b,
        "user_c": user_c,
        "player_c": player_c,
    }


def _make_character(
    db,
    *,
    league_id: int,
    season_id: int,
    player_id: int,
    lineage: str = LineageCode.BATTER.value,
    initial_attributes: dict[str, str] | None = None,
    activated_at: datetime | None = None,
) -> LifeCharacter:
    c = LifeCharacter(
        league_id=league_id,
        season_id=season_id,
        player_id=player_id,
        status="active",
        version=1,
        origin_code="city",
        lineage_code=lineage,
        initial_attributes=dict(initial_attributes or _spec_city_attrs()),
        activated_at=activated_at or _taipei_utc(2026, 4, 1, 10, 0),
    )
    db.add(c)
    db.flush()
    return c


def _make_game(
    db,
    *,
    world: dict[str, Any],
    game_date: date,
    code: str,
    start_time: time | None = None,
    home_team: Team | None = None,
    away_team: Team | None = None,
    home_runs: int = 1,
    away_runs: int = 3,
    status: str = "final",
    data_version: int = 1,
) -> Game:
    g = Game(
        league_id=world["league"].id,
        season_id=world["season"].id,
        code=code,
        game_date=game_date,
        start_time=start_time,
        home_team_id=(home_team or world["home"]).id,
        away_team_id=(away_team or world["away"]).id,
        status=status,
        data_version=data_version,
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


# ---------------------------------------------------------------------------
# 共用比對輔助函式（§9.2 #7）：增量重播 vs 清空衍生表全季重跑 + 有效事件合計不變量
# ---------------------------------------------------------------------------

def _snapshot_derived_state(db, *, league_id: int, character_ids: list[int]) -> dict[int, dict[str, Any]]:
    snap: dict[int, dict[str, Any]] = {}
    for cid in sorted(character_ids):
        st = db.get(LifeCharacterState, cid)
        cards = db.execute(
            select(LifeGameResult)
            .where(
                LifeGameResult.league_id == league_id,
                LifeGameResult.character_id == cid,
            )
            .order_by(LifeGameResult.game_id.asc())
        ).scalars().all()

        ready_cards: dict[int, dict[str, Any]] = {}
        non_ready_gids: set[int] = set()
        for c in cards:
            if c.state == "ready":
                ready_cards[c.game_id] = {
                    "data_version": c.data_version,
                    "ruleset_id": c.ruleset_id,
                    "counts_for_growth": c.counts_for_growth,
                    "skip_growth_reason": c.skip_growth_reason,
                    "stat_snapshot": c.stat_snapshot,
                    "before_attrs": c.before_attrs,
                    "after_attrs": c.after_attrs,
                    "detail": _strip_revision_meta(c.detail),
                    "result_hash": c.result_hash,
                }
            else:
                non_ready_gids.add(c.game_id)
                assert c.counts_for_growth is False, f"非 ready 卡片不應計成長：{c.game_id} ({c.state})"

        active_events_rows = db.execute(
            select(LifeEvent)
            .where(
                LifeEvent.league_id == league_id,
                LifeEvent.character_id == cid,
                LifeEvent.superseded_at.is_(None),
            )
            .order_by(LifeEvent.game_id.asc(), LifeEvent.event_seq.asc())
        ).scalars().all()

        events_by_gid: dict[int, list[tuple[int, str, str, Decimal, str]]] = {}
        for ev in active_events_rows:
            events_by_gid.setdefault(ev.game_id, []).append(
                (ev.event_seq, ev.attr_code, ev.source_code, Decimal(str(ev.delta)), ev.params_version)
            )

        # 不變量 1：非 ready 卡片（revising / cancelled）必無任何有效事件
        for gid in non_ready_gids:
            assert events_by_gid.get(gid, []) == [], f"非 ready 場次 {gid} 仍有未取代事件"

        # 不變量 2：每張 ready 卡的有效事件合計必精確等於卡片的屬性增量
        for gid, cinfo in ready_cards.items():
            sums = {a: Decimal("0.00") for a in EVENT_ATTR_CODES}
            for _seq, attr_code, _src, delta, _pver in events_by_gid.get(gid, []):
                sums[attr_code] += delta
            for attr_code in EVENT_ATTR_CODES:
                expected_delta = Decimal(cinfo["after_attrs"][attr_code]) - Decimal(
                    cinfo["before_attrs"][attr_code]
                )
                assert sums[attr_code] == expected_delta, (
                    f"character={cid} game={gid} attr={attr_code}: "
                    f"sum(active events)={sums[attr_code]} != card delta={expected_delta}"
                )

        active_badges = [
            (b.badge_code, b.scope_key, b.game_id, b.data_version)
            for b in db.execute(
                select(LifeBadge)
                .where(
                    LifeBadge.league_id == league_id,
                    LifeBadge.character_id == cid,
                    LifeBadge.superseded_at.is_(None),
                )
                .order_by(LifeBadge.badge_code.asc(), LifeBadge.scope_key.asc())
            ).scalars().all()
        ]

        challenge_results = [
            (cr.choice_id, cr.status, cr.game_id, cr.reason_code, cr.result_hash)
            for cr in db.execute(
                select(LifeChallengeResult)
                .where(
                    LifeChallengeResult.league_id == league_id,
                    LifeChallengeResult.character_id == cid,
                )
                .order_by(LifeChallengeResult.choice_id.asc())
            ).scalars().all()
        ]

        snap[cid] = {
            "current_attributes": (dict(st.current_attributes) if st is not None else None),
            "season_peaks": (dict(st.season_peaks) if st is not None else None),
            "ready_cards": ready_cards,
            "active_events": events_by_gid,
            "active_badges": active_badges,
            "challenge_results": challenge_results,
        }
    return snap


def assert_incremental_matches_full_replay(
    db,
    *,
    league_id: int,
    now: datetime,
    character_ids: list[int],
) -> None:
    """驗證增量重播結果與清空衍生表後全季重跑逐欄相同（§9.2 #7、§11.1），不破壞外部交易狀態。

    注意：life_challenge_choices 是玩家輸入資料，絕不刪除。
    """
    inc_snap = _snapshot_derived_state(db, league_id=league_id, character_ids=character_ids)

    sp = db.begin_nested()
    try:
        # 清空所有衍生與工作表（依外鍵相依順序；保留輸入表 life_challenge_choices）
        db.execute(delete(LifeBadge).where(LifeBadge.league_id == league_id))
        db.execute(delete(LifeChallengeResult).where(LifeChallengeResult.league_id == league_id))
        db.execute(delete(LifeEvent).where(LifeEvent.league_id == league_id))
        db.execute(delete(LifeGameResult).where(LifeGameResult.league_id == league_id))
        db.execute(delete(LifeCharacterState).where(LifeCharacterState.league_id == league_id))
        db.execute(delete(LifeGameSource).where(LifeGameSource.league_id == league_id))
        db.execute(delete(LifeBatch).where(LifeBatch.league_id == league_id))
        db.execute(delete(LifeJob).where(LifeJob.league_id == league_id))
        db.flush()

        # 完整從空衍生表重跑整季
        run_worker_once_in_session(db, now=now)
        db.expire_all()
        full_snap = _snapshot_derived_state(db, league_id=league_id, character_ids=character_ids)
    finally:
        sp.rollback()

    assert inc_snap == full_snap, (
        f"增量重播與清空全季重跑不一致：\nincremental={inc_snap}\nfull={full_snap}"
    )


# ---------------------------------------------------------------------------
# A. 規則版本逐場生效（§9.1 含單調生效時間、早於 v1、跨版改判、三項反例）
# ---------------------------------------------------------------------------

def test_ruleset_monotonic_effective_at_and_early_game_uses_v1(db_session, monkeypatch):
    w = _setup_world(db_session, slug="mono-v1", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    t_v1 = _taipei_utc(2026, 4, 10, 12, 0)
    rs1 = create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        effective_at=t_v1,
    )
    assert rs1.version == 1

    # 不可回溯指定早於最新一版的生效時間
    with pytest.raises(ValueError, match="earlier than the latest version"):
        create_ruleset_version(
            db_session,
            w["league"].id,
            "R1",
            params=DEFAULT_R1_PARAMS.to_json_dict(),
            effective_at=t_v1 - timedelta(seconds=1),
        )

    # 早於 v1 生效時間的比賽（4/05）仍歸 v1，規格算例 CON 42 -> 45.51 -> 44.47 逐位不變
    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 1, 8, 0),
    )
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="EARLY-G1")
    bl = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 11, 10, 0))
    st = db_session.get(LifeCharacterState, char.id)
    assert st is not None and st.current_attributes["CON"] == "45.51"
    card = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g1.id)
    ).scalar_one()
    assert card.ruleset_id == rs1.id
    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 11, 10, 5), character_ids=[char.id]
    )

    # 改判為 1 安 → 44.47
    bl.h = 1
    g1.data_version += 1
    db_session.flush()
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 11, 10, 10))
    db_session.refresh(st)
    assert st.current_attributes["CON"] == "44.47"
    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 11, 10, 15), character_ids=[char.id]
    )


def test_mid_season_v2_enables_steals_old_vs_new_games_and_revisions(db_session, client, monkeypatch):
    w = _setup_world(db_session, slug="mid-v2", capabilities={})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    rs1 = create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        effective_at=_taipei_utc(2026, 4, 1, 0, 0),
    )
    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.TWO_WAY.value,
        activated_at=_taipei_utc(2026, 4, 1, 8, 0),
    )

    # 舊比賽（4/05）：有 2 盜壘，但在 v1（batting_steals=undetermined）不應計盜壘
    g_old = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="V1-OLD")
    bl_old = make_batting_stat_line(
        db_session, game=g_old, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, sb=2, r=1
    )
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 6, 10, 0))

    headers_a = auth_headers(w["user_a"])
    d_old_1 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_old.id}", headers=headers_a).json()
    assert d_old_1["ruleset_version"] == 1
    assert "batting.sb" in d_old_1["stats"]["not_recorded"]
    spd_old = {a["code"]: a for a in d_old_1["attributes"]}["SPD"]
    # 僅出賽 +0.30（32.00 -> 32.30），無盜壘成長
    assert spd_old["after"] == "32.30"
    assert any(sk["code"] == "stolen_base" for sk in spd_old["skipped_events"])

    # 季中 4/10 12:00 開啟 batting_steals 並建立 v2
    w["settings"].capabilities = {"batting_steals": "complete"}
    db_session.flush()
    rs2 = create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        effective_at=_taipei_utc(2026, 4, 10, 12, 0),
    )
    assert rs2.version == 2

    # 新比賽（4/15）：同樣 2 盜壘，套用 v2 → SPD +0.30 + 2.00 = +2.30（32.30 -> 34.60）
    g_new = _make_game(db_session, world=w, game_date=date(2026, 4, 15), code="V2-NEW")
    bl_new = make_batting_stat_line(
        db_session, game=g_new, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, sb=2, r=1
    )
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 16, 10, 0))

    d_old_2 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_old.id}", headers=headers_a).json()
    d_new_1 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_new.id}", headers=headers_a).json()
    assert d_old_2["ruleset_version"] == 1
    assert "batting.sb" in d_old_2["stats"]["not_recorded"]
    assert {a["code"]: a for a in d_old_2["attributes"]}["SPD"]["after"] == "32.30"
    assert d_new_1["ruleset_version"] == 2
    assert "batting.sb" not in d_new_1["stats"]["not_recorded"]
    assert {a["code"]: a for a in d_new_1["attributes"]}["SPD"]["after"] == "34.60"

    # 改判舊比賽（4/05 改 2 安，仍 2 盜壘）：仍用 v1（盜壘照舊不計，CON 增加）
    bl_old.h = 2
    g_old.data_version += 1
    db_session.flush()
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 17, 10, 0))

    d_old_3 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_old.id}", headers=headers_a).json()
    assert d_old_3["ruleset_version"] == 1
    assert "batting.sb" in d_old_3["stats"]["not_recorded"]
    assert {a["code"]: a for a in d_old_3["attributes"]}["SPD"]["after"] == "32.30"
    assert {a["code"]: a for a in d_old_3["attributes"]}["CON"]["after"] == "43.90"

    # 改判新比賽（4/15 改 1 盜壘）：仍用 v2（SPD 只加 1 次盜壘：32.30 + 0.30 + 1.00 = 33.60）
    bl_new.sb = 1
    g_new.data_version += 1
    db_session.flush()
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 18, 10, 0))

    d_new_2 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_new.id}", headers=headers_a).json()
    assert d_new_2["ruleset_version"] == 2
    assert "batting.sb" not in d_new_2["stats"]["not_recorded"]
    assert {a["code"]: a for a in d_new_2["attributes"]}["SPD"]["after"] == "33.60"

    # 卡片的 ruleset_id 各自綁定舊版與新版
    c_old = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g_old.id)
    ).scalar_one()
    c_new = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char.id, LifeGameResult.game_id == g_new.id)
    ).scalar_one()
    assert c_old.ruleset_id == rs1.id and c_new.ruleset_id == rs2.id

    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 18, 11, 0), character_ids=[char.id]
    )


def test_engine_per_game_params_carries_cross_game_state(db_session, monkeypatch):
    """引擎與結算逐場帶入不同參數版本（hit_gain 0.80 -> 1.20），跨場屬性與高點連續延續。"""
    w = _setup_world(db_session, slug="per-game-params", capabilities={})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    p1 = DEFAULT_R1_PARAMS
    p2 = R1Params.from_json_dict({**p1.to_json_dict(), "params_version": "r1.v2", "hit_gain": "1.20"})
    create_ruleset_version(
        db_session, w["league"].id, "R1", params=p1.to_json_dict(), effective_at=_taipei_utc(2026, 4, 1)
    )
    create_ruleset_version(
        db_session, w["league"].id, "R1", params=p2.to_json_dict(), effective_at=_taipei_utc(2026, 4, 10)
    )

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.TWO_WAY.value,
        activated_at=_taipei_utc(2026, 4, 1, 8, 0),
    )
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="P-G1")
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 12), code="P-G2")
    make_batting_stat_line(db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    make_batting_stat_line(db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)

    # 純引擎驗證
    agg = aggregate_season_games(
        db_session, league_id=w["league"].id, season_id=w["season"].id, capabilities=DEFAULT_PILOT_CAPABILITIES
    )
    snap = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_spec_city_attrs(),
        activated_at=_taipei_utc(2026, 4, 1, 8, 0),
    )
    sim = simulate_character_season(
        snap,
        agg.records_for_player(w["player_a"].id),
        params=p2,
        params_by_game={g1.id: p1, g2.id: p2},
    )
    # G1 (v1): CON 42.00 + 0.30 + 0.80 = 43.10; G2 (v2): 43.10 + 0.30 + 1.20 = 44.60
    assert sim.games[0].params_version == "r1.v1" and sim.games[0].detail("CON").post_value == Decimal("43.10")
    assert sim.games[1].params_version == "r1.v2" and sim.games[1].detail("CON").pre_value == Decimal("43.10")
    assert sim.games[1].detail("CON").post_value == Decimal("44.60")

    # 結算層驗證 + 事件 params_version 各自對應
    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 13, 10, 0))
    st = db_session.get(LifeCharacterState, char.id)
    assert st is not None and st.current_attributes["CON"] == "44.60"
    ev_versions = {
        gid: {pv for (pv,) in db_session.execute(
            select(LifeEvent.params_version).where(
                LifeEvent.character_id == char.id,
                LifeEvent.game_id == gid,
                LifeEvent.superseded_at.is_(None),
            )
        ).all()}
        for gid in (g1.id, g2.id)
    }
    assert ev_versions == {g1.id: {"r1.v1"}, g2.id: {"r1.v2"}}
    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 13, 11, 0), character_ids=[char.id]
    )


def test_same_day_ruleset_boundary_with_reliable_start_time(db_session, client, monkeypatch):
    """同日有新舊版交界（兩版皆開可信開賽時間與雙重賽順序）：上午歸 v1、下午歸 v2，排序依開賽時間。"""
    base_caps = {"reliable_start_time": "complete", "reliable_doubleheader_order": "complete"}
    w = _setup_world(db_session, slug="same-day-split", capabilities=base_caps)
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    rs1 = create_ruleset_version(
        db_session, w["league"].id, "R1", params=DEFAULT_R1_PARAMS.to_json_dict(), effective_at=_taipei_utc(2026, 4, 1)
    )
    w["settings"].capabilities = {**base_caps, "batting_steals": "complete"}
    db_session.flush()
    rs2 = create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        effective_at=_taipei_utc(2026, 4, 10, 12, 0),
    )

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.TWO_WAY.value,
        activated_at=_taipei_utc(2026, 4, 1, 8, 0),
    )
    # 刻意讓下午場 id 較小、上午場 id 較大，驗證依開賽時間排成 [09:00, 15:00]
    g_pm = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(15, 0), code="DH-PM")
    g_am = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(9, 0), code="DH-AM")
    make_batting_stat_line(db_session, game=g_pm, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, sb=1)
    make_batting_stat_line(db_session, game=g_am, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, sb=1)

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 10, 20, 0))

    headers_a = auth_headers(w["user_a"])
    lst = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert [it["game_id"] for it in lst["items"]] == [g_pm.id, g_am.id]
    assert [it["ruleset_version"] for it in lst["items"]] == [2, 1]

    d_am = client.get(f"/api/v1/life/characters/{char.id}/games/{g_am.id}", headers=headers_a).json()
    d_pm = client.get(f"/api/v1/life/characters/{char.id}/games/{g_pm.id}", headers=headers_a).json()
    assert "batting.sb" in d_am["stats"]["not_recorded"]
    assert "batting.sb" not in d_pm["stats"]["not_recorded"]
    # AM (v1): SPD 32.00 -> 32.30; PM (v2): SPD 32.30 + 0.30 + 1.00 = 33.60
    assert {a["code"]: a for a in d_am["attributes"]}["SPD"]["after"] == "32.30"
    assert {a["code"]: a for a in d_pm["attributes"]}["SPD"]["before"] == "32.30"
    assert {a["code"]: a for a in d_pm["attributes"]}["SPD"]["after"] == "33.60"

    c_am = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == g_am.id)).scalar_one()
    c_pm = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == g_pm.id)).scalar_one()
    assert c_am.ruleset_id == rs1.id and c_pm.ruleset_id == rs2.id

    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 10, 21, 0), character_ids=[char.id]
    )


def test_counterexample_a_same_day_doubleheader_switch_flipped(db_session, client, monkeypatch):
    """§9.1 反例 A：reliable_start_time 維持開、同日中午把 reliable_doubleheader_order 由關改開，
    整組同日分組必退回 (game_date, game_id) 且列表、/me 與聚合層完全一致。"""
    w = _setup_world(
        db_session,
        slug="ce-a",
        capabilities={"reliable_start_time": "complete", "reliable_doubleheader_order": "undetermined"},
    )
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    rs1 = create_ruleset_version(
        db_session, w["league"].id, "R1", params=DEFAULT_R1_PARAMS.to_json_dict(), effective_at=_taipei_utc(2026, 4, 1)
    )
    w["settings"].capabilities = {"reliable_start_time": "complete", "reliable_doubleheader_order": "complete"}
    db_session.flush()
    rs2 = create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        effective_at=_taipei_utc(2026, 4, 10, 12, 0),
    )

    char = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    # 故意讓 15:00 的 id 較小、09:00 的 id 較大
    g_pm = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(15, 0), code="CEA-PM")
    g_am = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(9, 0), code="CEA-AM")
    assert g_pm.id < g_am.id
    make_batting_stat_line(db_session, game=g_pm, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    make_batting_stat_line(db_session, game=g_am, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=2)

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 10, 20, 0))

    versions = list_ruleset_versions(db_session, w["league"].id)
    overrides = {
        g.id: resolve_game_ruleset(
            game_date=g.game_date, start_time=g.start_time, versions=versions, league_timezone="Asia/Taipei"
        ).capabilities
        for g in (g_pm, g_am)
    }
    agg = aggregate_season_games(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        capabilities=LeagueCapabilities.from_mapping(rs2.capabilities),
        game_capability_overrides=overrides,
    )
    recs = agg.records_for_player(w["player_a"].id)
    # 兩場歸屬不同版本（AM=v1, PM=v2），同日有版本未開雙重賽順序 → 退回 game_id（g_pm 先、g_am 後），ordering_reliable=False
    assert [r.game_id for r in recs] == [g_pm.id, g_am.id]
    assert all(r.ordering_reliable is False for r in recs)

    headers_a = auth_headers(w["user_a"])
    lst = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert [it["game_id"] for it in lst["items"]] == [r.game_id for r in reversed(recs)]
    me = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me["latest_card"]["game_id"] == recs[-1].game_id

    c_am = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == g_am.id)).scalar_one()
    c_pm = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == g_pm.id)).scalar_one()
    assert c_am.ruleset_id == rs1.id and c_pm.ruleset_id == rs2.id

    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 10, 21, 0), character_ids=[char.id]
    )


def test_counterexample_b_same_day_reliable_start_time_turned_off(db_session, client, monkeypatch):
    """§9.1 反例 B：同日中午把 reliable_start_time 由開改關，09:00 歸 v1（開）、15:00 歸 v2（關），
    整組同日分組退回 (game_date, game_id) 且列表、/me 與聚合層完全一致。"""
    w = _setup_world(
        db_session,
        slug="ce-b",
        capabilities={"reliable_start_time": "complete", "reliable_doubleheader_order": "complete"},
    )
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    rs1 = create_ruleset_version(
        db_session, w["league"].id, "R1", params=DEFAULT_R1_PARAMS.to_json_dict(), effective_at=_taipei_utc(2026, 4, 1)
    )
    w["settings"].capabilities = {"reliable_start_time": "undetermined", "reliable_doubleheader_order": "complete"}
    db_session.flush()
    rs2 = create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        effective_at=_taipei_utc(2026, 4, 10, 12, 0),
    )

    char = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    g_pm = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(15, 0), code="CEB-PM")
    g_am = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(9, 0), code="CEB-AM")
    assert g_pm.id < g_am.id
    make_batting_stat_line(db_session, game=g_pm, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    make_batting_stat_line(db_session, game=g_am, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 10, 20, 0))

    versions = list_ruleset_versions(db_session, w["league"].id)
    overrides = {
        g.id: resolve_game_ruleset(
            game_date=g.game_date, start_time=g.start_time, versions=versions, league_timezone="Asia/Taipei"
        ).capabilities
        for g in (g_pm, g_am)
    }
    agg = aggregate_season_games(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        capabilities=LeagueCapabilities.from_mapping(rs2.capabilities),
        game_capability_overrides=overrides,
    )
    recs = agg.records_for_player(w["player_a"].id)
    assert [r.game_id for r in recs] == [g_pm.id, g_am.id]
    assert all(r.ordering_reliable is False for r in recs)

    headers_a = auth_headers(w["user_a"])
    lst = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert [it["game_id"] for it in lst["items"]] == [r.game_id for r in reversed(recs)]
    me = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me["latest_card"]["game_id"] == recs[-1].game_id

    c_am = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == g_am.id)).scalar_one()
    c_pm = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == g_pm.id)).scalar_one()
    assert c_am.ruleset_id == rs1.id and c_pm.ruleset_id == rs2.id

    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 10, 21, 0), character_ids=[char.id]
    )


def test_counterexample_c_same_day_reliable_start_time_turned_on_afternoon_stays_old_version(
    db_session, client, monkeypatch
):
    """§9.1 反例 C：同日中午把 reliable_start_time 由關改開（並開雙重賽與盜壘）：
    - 當天（4/10）00:00 的當日版仍是 v1（開關關），故當天上午與下午（15:00）全部仍歸 v1，不計盜壘且依 game_id 排。
    - 隔天（4/11）00:00 的當日版為 v2（開關開），故隔天兩場歸 v2，計盜壘且依開賽時間排。"""
    w = _setup_world(db_session, slug="ce-c", capabilities={})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    rs1 = create_ruleset_version(
        db_session, w["league"].id, "R1", params=DEFAULT_R1_PARAMS.to_json_dict(), effective_at=_taipei_utc(2026, 4, 1)
    )
    w["settings"].capabilities = {
        "reliable_start_time": "complete",
        "reliable_doubleheader_order": "complete",
        "batting_steals": "complete",
    }
    db_session.flush()
    rs2 = create_ruleset_version(
        db_session,
        w["league"].id,
        "R1",
        params=DEFAULT_R1_PARAMS.to_json_dict(),
        effective_at=_taipei_utc(2026, 4, 10, 12, 0),
    )

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.TWO_WAY.value,
    )
    # 4/10：15:00 id 較小、09:00 id 較大（兩場都應歸 v1，依 game_id 排）
    g10_pm = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(15, 0), code="CEC-10PM")
    g10_am = _make_game(db_session, world=w, game_date=date(2026, 4, 10), start_time=time(9, 0), code="CEC-10AM")
    # 4/11：15:00 id 較小、09:00 id 較大（兩場都應歸 v2，依 start_time 排成 09:00 -> 15:00）
    g11_pm = _make_game(db_session, world=w, game_date=date(2026, 4, 11), start_time=time(15, 0), code="CEC-11PM")
    g11_am = _make_game(db_session, world=w, game_date=date(2026, 4, 11), start_time=time(9, 0), code="CEC-11AM")
    for g in (g10_pm, g10_am, g11_pm, g11_am):
        make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1, sb=1
        )

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 12, 10, 0))

    cards = {
        c.game_id: c
        for c in db_session.execute(
            select(LifeGameResult).where(LifeGameResult.character_id == char.id)
        ).scalars().all()
    }
    # 4/10 上午與下午皆歸 v1；4/11 兩場皆歸 v2
    assert cards[g10_am.id].ruleset_id == rs1.id
    assert cards[g10_pm.id].ruleset_id == rs1.id
    assert cards[g11_am.id].ruleset_id == rs2.id
    assert cards[g11_pm.id].ruleset_id == rs2.id

    versions = list_ruleset_versions(db_session, w["league"].id)
    overrides = {
        g.id: resolve_game_ruleset(
            game_date=g.game_date, start_time=g.start_time, versions=versions, league_timezone="Asia/Taipei"
        ).capabilities
        for g in (g10_pm, g10_am, g11_pm, g11_am)
    }
    agg = aggregate_season_games(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        capabilities=LeagueCapabilities.from_mapping(rs2.capabilities),
        game_capability_overrides=overrides,
    )
    recs = agg.records_for_player(w["player_a"].id)
    # 4/10 依 game_id: g10_pm -> g10_am；4/11 依時間: g11_am (09:00) -> g11_pm (15:00)
    assert [r.game_id for r in recs] == [g10_pm.id, g10_am.id, g11_am.id, g11_pm.id]

    headers_a = auth_headers(w["user_a"])
    lst = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert [it["game_id"] for it in lst["items"]] == [r.game_id for r in reversed(recs)]
    me = client.get("/api/v1/life/me", headers=headers_a).json()
    assert me["latest_card"]["game_id"] == g11_pm.id

    # 4/10 下午不計盜壘，4/11 計盜壘
    d_10pm = client.get(f"/api/v1/life/characters/{char.id}/games/{g10_pm.id}", headers=headers_a).json()
    d_11am = client.get(f"/api/v1/life/characters/{char.id}/games/{g11_am.id}", headers=headers_a).json()
    assert d_10pm["ruleset_version"] == 1 and "batting.sb" in d_10pm["stats"]["not_recorded"]
    assert d_11am["ruleset_version"] == 2 and "batting.sb" not in d_11am["stats"]["not_recorded"]

    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=_taipei_utc(2026, 4, 12, 11, 0), character_ids=[char.id]
    )


# ---------------------------------------------------------------------------
# B. 修訂重播完整情境（§9.2 #1–#8）
# ---------------------------------------------------------------------------

def test_scenario_1_reopen_refinalize_void_cascades_consistency_and_peaks(db_session, client, monkeypatch):
    """§9.2 #1：重開 → 修訂中、再定稿 → 重算、作廢 → 已取消移除貢獻，後續近五場一致性與高點一併重算。"""
    w = _setup_world(db_session, slug="sc1-cascade", capabilities={})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    # 設 CON 初始 58.00，讓第 1 場跨過 60.00 進入中階（啟動近 5 場一致性與 0.6 遞減）
    high_con = {**_spec_city_attrs(), "CON": 58}
    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.TWO_WAY.value,
        initial_attributes=high_con,
    )
    games: list[Game] = []
    bls = []
    for idx, hits in enumerate((3, 0, 0, 0, 0), start=1):
        g = _make_game(db_session, world=w, game_date=date(2026, 4, 1 + idx), code=f"SC1-G{idx}")
        bl = make_batting_stat_line(
            db_session, game=g, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=hits
        )
        games.append(g)
        bls.append(bl)

    t0 = _taipei_utc(2026, 4, 10, 10, 0)
    run_worker_once_in_session(db_session, now=t0)
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t0, character_ids=[char.id])

    # 置頂與已讀第 1、2 場，確認歷經重開／作廢皆保留
    headers_a = auth_headers(w["user_a"])
    for g in (games[0], games[1]):
        r_p = client.patch(
            f"/api/v1/life/characters/{char.id}/games/{g.id}",
            json={"pinned": True, "seen": True},
            headers=headers_a,
        )
        assert r_p.status_code == 200
    seen_g1_orig = db_session.execute(
        select(LifeGameResult.seen_at).where(LifeGameResult.game_id == games[0].id)
    ).scalar_one()
    seen_g2_orig = db_session.execute(
        select(LifeGameResult.seen_at).where(LifeGameResult.game_id == games[1].id)
    ).scalar_one()

    # 1a. 重開第 1 場 → revising，保留重開前快照，後續場次在無第 1 場下重算（CON 未跨 60）
    g1_after_before_reopen = db_session.execute(
        select(LifeGameResult.after_attrs).where(LifeGameResult.game_id == games[0].id)
    ).scalar_one()["CON"]
    games[0].status = "reopened"
    db_session.flush()
    t1 = t0 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t1)

    c1 = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == games[0].id)).scalar_one()
    assert c1.state == "revising" and c1.skip_growth_reason == "game_reopened"
    assert c1.after_attrs["CON"] == g1_after_before_reopen  # 重開期間保留上次快照供參照
    assert c1.pinned is True and c1.seen_at == seen_g1_orig
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t1, character_ids=[char.id])

    # 1b. 再定稿第 1 場（改為 1 安）→ 重算整季，diff 應對照重開前 ready 值（g1_after_before_reopen）
    bls[0].h = 1
    games[0].status = "final"
    games[0].data_version += 1
    db_session.flush()
    t2 = t1 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t2)

    d1 = client.get(f"/api/v1/life/characters/{char.id}/games/{games[0].id}", headers=headers_a).json()
    assert d1["state"] == "ready" and d1["pinned"] is True
    assert d1["revision"] is not None
    assert d1["revision"]["reason"] == "game_revised"
    assert d1["revision"]["previous_after_attrs"]["CON"] == g1_after_before_reopen
    expected_diff = Decimal(
        {a["code"]: a for a in d1["attributes"]}["CON"]["after"]
    ) - Decimal(g1_after_before_reopen)
    assert Decimal(d1["revision"]["after_diffs"]["CON"]) == expected_diff
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t2, character_ids=[char.id])

    # 1c. 作廢第 2 場 → cancelled (game_void)，移除該場貢獻，後續場次近 5 場窗口與高點重算
    games[1].status = "void"
    db_session.flush()
    t3 = t2 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t3)

    c2 = db_session.execute(select(LifeGameResult).where(LifeGameResult.game_id == games[1].id)).scalar_one()
    assert c2.state == "cancelled" and c2.skip_growth_reason == "game_void"
    assert c2.pinned is True and c2.seen_at == seen_g2_orig
    c2_hash_after_void = c2.result_hash
    c2_rev_at_after_void = c2.revision["revised_at"]
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t3, character_ids=[char.id])

    # 1d. 後續新增第 6 場 → 已作廢的第 2 場雜湊與修訂時間不會被不必要改寫
    g6 = _make_game(db_session, world=w, game_date=date(2026, 4, 15), code="SC1-G6")
    make_batting_stat_line(db_session, game=g6, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    t4 = t3 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t4)
    db_session.refresh(c2)
    assert c2.result_hash == c2_hash_after_void
    assert c2.revision["revised_at"] == c2_rev_at_after_void
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t4, character_ids=[char.id])


def test_scenario_2_roster_change_remove_and_add_union_replay(db_session, client, monkeypatch):
    """§9.2 #2：改名單（移出甲、加入乙），新舊名單聯集都要重算；甲卡轉 cancelled+removed_from_game 保留收藏。"""
    w = _setup_world(db_session, slug="sc2-roster", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char_a = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    char_b = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_b"].id
    )

    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="SC2-G1")
    bl_a = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )
    lineup_a_id = bl_a.lineup_id

    t0 = _taipei_utc(2026, 4, 6, 10, 0)
    run_worker_once_in_session(db_session, now=t0)
    headers_a = auth_headers(w["user_a"])
    client.patch(
        f"/api/v1/life/characters/{char_a.id}/games/{g1.id}",
        json={"pinned": True, "seen": True},
        headers=headers_a,
    )
    seen_a_before = db_session.execute(
        select(LifeGameResult.seen_at).where(LifeGameResult.character_id == char_a.id, LifeGameResult.game_id == g1.id)
    ).scalar_one()

    # 改名單：將甲移出打線、改由乙上場，data_version +1
    db_session.delete(bl_a)
    db_session.flush()
    db_session.delete(db_session.get(GameLineup, lineup_a_id))
    db_session.flush()
    make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_b"], ab=3, sh=1, h=2, r=1
    )
    g1.data_version += 1
    db_session.flush()

    t1 = t0 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t1)

    # 甲：卡片轉 cancelled + removed_from_game，保留 pinned 與 seen_at，舊事件全部 superseded，CON 回到 42.00
    st_a = db_session.get(LifeCharacterState, char_a.id)
    assert st_a is not None and st_a.current_attributes["CON"] == "42.00"
    card_a = db_session.execute(
        select(LifeGameResult).where(LifeGameResult.character_id == char_a.id, LifeGameResult.game_id == g1.id)
    ).scalar_one()
    assert card_a.state == "cancelled" and card_a.skip_growth_reason == "removed_from_game"
    assert card_a.pinned is True and card_a.seen_at == seen_a_before
    superseded_a = db_session.execute(
        select(LifeEvent).where(
            LifeEvent.character_id == char_a.id,
            LifeEvent.game_id == g1.id,
            LifeEvent.superseded_at.is_not(None),
        )
    ).scalars().all()
    assert len(superseded_a) > 0

    det_a = client.get(f"/api/v1/life/characters/{char_a.id}/games/{g1.id}", headers=headers_a).json()
    assert det_a["state"] == "cancelled" and det_a["skip_growth_reason"] == "removed_from_game"
    assert det_a["revision"] is not None
    assert det_a["revision"]["reason"] == "removed_from_game"
    assert det_a["revision"]["previous_after_attrs"]["CON"] == "45.51"
    assert det_a["revision"]["after_diffs"]["CON"] == "-3.51"

    # 乙：產生新卡且 CON = 45.51
    st_b = db_session.get(LifeCharacterState, char_b.id)
    assert st_b is not None and st_b.current_attributes["CON"] == "45.51"

    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=t1, character_ids=[char_a.id, char_b.id]
    )


def test_scenario_3_backfill_older_game_and_d02_reverse_doubleheader(db_session, client, monkeypatch):
    """§9.2 #3 & D02：補登較早比賽、同日雙重賽反序定稿（先結算下午場、後補上午場），全部依正確順序重播。"""
    caps = {"reliable_start_time": "complete", "reliable_doubleheader_order": "complete"}
    w = _setup_world(db_session, slug="sc3-d02", capabilities=caps)
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.TWO_WAY.value,
    )

    # 先結算 4/12 15:00（雙重賽第 2 場）
    g_dh2 = _make_game(db_session, world=w, game_date=date(2026, 4, 12), start_time=time(15, 0), code="D02-PM")
    make_batting_stat_line(db_session, game=g_dh2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    t0 = _taipei_utc(2026, 4, 12, 18, 0)
    run_worker_once_in_session(db_session, now=t0)
    assert db_session.get(LifeCharacterState, char.id).current_attributes["CON"] == "43.10"  # type: ignore[union-attr]

    # 後補 4/12 09:00（同日雙重賽第 1 場）與更早的 4/05 舊場次
    g_dh1 = _make_game(db_session, world=w, game_date=date(2026, 4, 12), start_time=time(9, 0), code="D02-AM")
    g_old = _make_game(db_session, world=w, game_date=date(2026, 4, 5), start_time=time(10, 0), code="BACKFILL-OLD")
    make_batting_stat_line(db_session, game=g_dh1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=2)
    make_batting_stat_line(db_session, game=g_old, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)

    t1 = t0 + timedelta(hours=1)
    run_worker_once_in_session(db_session, now=t1)

    # 應依序重播：g_old (42->43.10) -> g_dh1 (43.10->45.00) -> g_dh2 (45.00->46.10)
    headers_a = auth_headers(w["user_a"])
    lst = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert [it["game_id"] for it in lst["items"]] == [g_dh2.id, g_dh1.id, g_old.id]

    d_dh2 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_dh2.id}", headers=headers_a).json()
    con_dh2 = {a["code"]: a for a in d_dh2["attributes"]}["CON"]
    assert con_dh2["before"] == "45.00" and con_dh2["after"] == "46.10"
    assert d_dh2["revision"] is not None and d_dh2["revision"]["reason"] == "upstream_replayed"
    assert d_dh2["revision"]["previous_after_attrs"]["CON"] == "43.10"
    assert d_dh2["revision"]["after_diffs"]["CON"] == "3.00"

    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t1, character_ids=[char.id])


def test_scenario_4_transfer_same_day_two_teams_and_ghost_binding(db_session, client, monkeypatch):
    """§9.2 #4：季中轉隊、同日為兩隊出賽、幽靈球員後來被綁定（改判與 reconcile 兩條路徑）。"""
    caps = {"reliable_start_time": "complete", "reliable_doubleheader_order": "complete"}
    w = _setup_world(db_session, slug="sc4-xfer-ghost", capabilities=caps)
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char_a = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.TWO_WAY.value,
    )
    char_c = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_c"].id,
        lineage=LineageCode.TWO_WAY.value,
    )

    # 1. 甲先在紅隊出賽（4/05），接著季中轉隊到綠隊（紅隊 roster 改 inactive、建綠隊 active roster），
    #    並於 4/10 同日分別代表紅隊（09:00）與綠隊（15:00）出賽！
    r_home = SeasonRoster(
        league_id=w["league"].id,
        season_id=w["season"].id,
        team_id=w["home"].id,
        player_id=w["player_a"].id,
        number=1,
        status="inactive",
    )
    r_third = SeasonRoster(
        league_id=w["league"].id,
        season_id=w["season"].id,
        team_id=w["third"].id,
        player_id=w["player_a"].id,
        number=11,
        status="active",
    )
    db_session.add_all([r_home, r_third])
    db_session.flush()

    g1 = _make_game(
        db_session, world=w, game_date=date(2026, 4, 5), start_time=time(10, 0), code="XFER-G1",
        home_team=w["home"], away_team=w["away"],
    )
    g2_am = _make_game(
        db_session, world=w, game_date=date(2026, 4, 10), start_time=time(9, 0), code="XFER-G2AM",
        home_team=w["home"], away_team=w["away"],
    )
    g2_pm = _make_game(
        db_session, world=w, game_date=date(2026, 4, 10), start_time=time(15, 0), code="XFER-G2PM",
        home_team=w["third"], away_team=w["away"],
    )
    make_batting_line(
        db_session, lineup=make_lineup(db_session, game=g1, team=w["home"], roster=r_home), ab=3, h=1
    )
    make_batting_line(
        db_session, lineup=make_lineup(db_session, game=g2_am, team=w["home"], roster=r_home), ab=3, h=1
    )
    make_batting_line(
        db_session, lineup=make_lineup(db_session, game=g2_pm, team=w["third"], roster=r_third), ab=3, h=2
    )

    # 2. 兩筆幽靈球員列（初始無 roster_id），分別走「改判綁定」與「reconcile 補綁」歸給丙
    g_ghost_rev = _make_game(db_session, world=w, game_date=date(2026, 4, 12), start_time=time(10, 0), code="GHOST-REV")
    g_ghost_rec = _make_game(db_session, world=w, game_date=date(2026, 4, 13), start_time=time(10, 0), code="GHOST-REC")
    lu_g1 = GameLineup(
        league_id=w["league"].id,
        game_id=g_ghost_rev.id,
        team_id=w["away"].id,
        roster_id=None,
        ghost_no="99",
        bat_order=1,
        sub_index=0,
    )
    lu_g2 = GameLineup(
        league_id=w["league"].id,
        game_id=g_ghost_rec.id,
        team_id=w["away"].id,
        roster_id=None,
        ghost_no="88",
        bat_order=1,
        sub_index=0,
    )
    db_session.add_all([lu_g1, lu_g2])
    db_session.flush()
    bl_g1 = make_batting_line(db_session, lineup=lu_g1, ab=3, h=2)
    bl_g2 = make_batting_line(db_session, lineup=lu_g2, ab=3, h=1)

    t0 = _taipei_utc(2026, 4, 14, 10, 0)
    run_worker_once_in_session(db_session, now=t0)

    # 轉隊＋同日兩隊都歸到同一個 char_a 且保留各自隊伍；幽靈列不歸給 char_c
    headers_a = auth_headers(w["user_a"])
    lst_a = client.get(f"/api/v1/life/characters/{char_a.id}/games", headers=headers_a).json()
    assert [(it["game_id"], it["team"]["id"]) for it in lst_a["items"]] == [
        (g2_pm.id, w["third"].id),
        (g2_am.id, w["home"].id),
        (g1.id, w["home"].id),
    ]
    assert db_session.query(LifeGameResult).filter(LifeGameResult.character_id == char_c.id).count() == 0

    # 3. 綁定幽靈列到丙的 SeasonRoster：第一場走改判（data_version+1），第二場直接改 lineup 不動 data_version 靠 reconcile 補
    r_c = SeasonRoster(
        league_id=w["league"].id,
        season_id=w["season"].id,
        team_id=w["away"].id,
        player_id=w["player_c"].id,
        number=3,
        status="active",
    )
    db_session.add(r_c)
    db_session.flush()

    lu1 = db_session.get(GameLineup, bl_g1.lineup_id)
    lu2 = db_session.get(GameLineup, bl_g2.lineup_id)
    assert lu1 is not None and lu2 is not None
    lu1.roster_id = r_c.id
    lu1.ghost_no = None
    lu1.number_snapshot = r_c.number
    g_ghost_rev.data_version += 1
    lu2.roster_id = r_c.id
    lu2.ghost_no = None  # 刻意不遞增 data_version，測 reconcile 補漏
    lu2.number_snapshot = r_c.number
    db_session.flush()

    # 推進超過 1 小時讓 reconcile 觸發
    t1 = t0 + timedelta(hours=2)
    run_worker_once_in_session(db_session, now=t1, reconcile_interval_seconds=3600)

    cards_c = db_session.execute(
        select(LifeGameResult)
        .where(LifeGameResult.character_id == char_c.id)
        .order_by(LifeGameResult.game_id.asc())
    ).scalars().all()
    assert {c.game_id for c in cards_c} == {g_ghost_rev.id, g_ghost_rec.id}
    assert_incremental_matches_full_replay(
        db_session, league_id=w["league"].id, now=t1, character_ids=[char_a.id, char_c.id]
    )


def test_scenario_5_pre_activation_game_revised_still_skips_growth(db_session, client, monkeypatch):
    """§9.2 #5：創角前比賽有卡但不計屬性；改判後 stat_snapshot 與 data_version 更新，仍不計屬性。"""
    w = _setup_world(db_session, slug="sc5-preact", capabilities={})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 4, 10, 12, 0),
    )
    g_pre = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="PRE-G1")
    bl = make_batting_stat_line(
        db_session, game=g_pre, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )

    t0 = _taipei_utc(2026, 4, 11, 10, 0)
    run_worker_once_in_session(db_session, now=t0)

    headers_a = auth_headers(w["user_a"])
    d1 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_pre.id}", headers=headers_a).json()
    assert d1["counts_for_growth"] is False and d1["skip_growth_reason"] == "before_activation"
    assert d1["stats"]["batting"]["h"] == 1
    assert d1["revision"] is None

    # 改判為 3 安（猛打賞）→ 仍不計屬性
    bl.h = 3
    g_pre.data_version += 1
    db_session.flush()
    t1 = t0 + timedelta(minutes=10)
    run_worker_once_in_session(db_session, now=t1)

    d2 = client.get(f"/api/v1/life/characters/{char.id}/games/{g_pre.id}", headers=headers_a).json()
    assert d2["counts_for_growth"] is False and d2["skip_growth_reason"] == "before_activation"
    assert d2["stats"]["batting"]["h"] == 3 and d2["data_version"] == 2
    assert {a["code"]: a for a in d2["attributes"]}["CON"]["after"] == "42.00"
    assert d2["revision"] is not None
    assert d2["revision"]["reason"] == "game_revised"
    assert d2["revision"]["after_diffs"]["CON"] == "0.00"

    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t1, character_ids=[char.id])


@contextmanager
def _committed_multi_conn_world(db_engine, *, slug: str):
    """建立獨立已提交測試資料與帶 lock/statement timeout 的 SessionFactory，結束時徹底清理該聯盟。"""
    SF = sessionmaker(bind=db_engine, autoflush=False, autocommit=False)

    @event.listens_for(SF, "after_begin")
    def _set_timeouts(_session, _tx, connection):
        connection.execute(text("SET LOCAL lock_timeout = '3000ms'"))
        connection.execute(text("SET LOCAL statement_timeout = '10000ms'"))

    league_id: int | None = None
    try:
        with SF() as s:
            w = _setup_world(s, slug=slug, capabilities={"batting_sacrifices": "complete"})
            league_id = w["league"].id
            char_a = _make_character(
                s, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
            )
            g1 = _make_game(s, world=w, game_date=date(2026, 4, 5), code=f"{slug}-G1", data_version=2)
            bl = make_batting_stat_line(
                s, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
            )
            s.commit()
            info = {
                "session_factory": SF,
                "league_id": league_id,
                "season_id": w["season"].id,
                "home_id": w["home"].id,
                "away_id": w["away"].id,
                "player_a_id": w["player_a"].id,
                "user_a_id": w["user_a"].id,
                "char_a_id": char_a.id,
                "game_id": g1.id,
                "bl_id": bl.id,
                "lineup_id": bl.lineup_id,
            }
        yield info
    finally:
        if league_id is not None:
            with db_engine.begin() as conn:
                for tbl in (
                    "life_badges",
                    "life_challenge_results",
                    "life_challenge_choices",
                    "life_events",
                    "life_game_results",
                    "life_character_state",
                    "life_game_sources",
                    "life_batches",
                    "life_jobs",
                    "life_audit",
                    "life_characters",
                    "life_rulesets",
                    "life_league_settings",
                    "batting_lines",
                    "pitching_lines",
                    "game_lineups",
                    "game_innings",
                    "games",
                    "season_rosters",
                    "players",
                    "league_memberships",
                    "users",
                    "teams",
                    "seasons",
                ):
                    conn.execute(text(f"DELETE FROM {tbl} WHERE league_id = :lid"), {"lid": league_id})
                conn.execute(text("DELETE FROM leagues WHERE id = :lid"), {"lid": league_id})


def test_scenario_6_d03_stale_worker_concurrent_workers_and_prefs(
    db_engine, migrated_schema, monkeypatch
):
    """§9.2 #6 & D03：
    (a) 舊工作晚回來不得覆蓋已移出名單的新批次；
    (b) 兩個掃描程序並發處理同一角色不丟例外且結果正確；
    (c) 改判同時切換 pinned 與 preferences 雙方結果皆保留。"""
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app as fastapi_app

    with _committed_multi_conn_world(db_engine, slug="sc6-d03") as info:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[info["league_id"]])
        SF = info["session_factory"]
        t0 = _taipei_utc(2026, 4, 5, 18, 0)

        # 先掃描建立 v2 工作並由 Worker 1 領取
        with SF() as s_scan:
            scan_pending_work(s_scan, now=t0)
            s_scan.commit()

        # Worker 1 計算完 v2（甲在名單內，CON 45.51），提交前觸發 hook：
        # 另一條連線移出甲（v3），並由 Worker 2 先完成 v3 結算！
        def _hook_remove_player_and_settle_v3(_db, _job):
            with SF() as s2:
                from app.models.game import BattingLine

                s2.execute(delete(BattingLine).where(BattingLine.id == info["bl_id"]))
                s2.execute(delete(GameLineup).where(GameLineup.id == info["lineup_id"]))
                g = s2.get(Game, info["game_id"])
                assert g is not None
                g.data_version = 3
                s2.commit()
            # Worker 2 立即結算 v3
            run_worker_once(session_factory=SF, now=t0 + timedelta(minutes=2))

        with SF() as s_w1:
            job1 = claim_next_job(s_w1, now=t0)
            assert job1 is not None
            res1 = execute_claimed_job(
                s_w1, job1, now=t0 + timedelta(minutes=1), before_commit_hook=_hook_remove_player_and_settle_v3
            )
            s_w1.commit()
            assert res1.outcome == "discarded_stale"
            assert res1.batches_discarded == 1

        # 驗證 v2 的舊工作沒有覆蓋 v3（甲無卡片或 CON 為 42.00，絕不是 45.51）
        with SF() as s_chk:
            st = s_chk.get(LifeCharacterState, info["char_a_id"])
            assert st is None or st.current_attributes["CON"] == "42.00"
            discarded_cnt = (
                s_chk.query(LifeBatch)
                .filter(LifeBatch.character_id == info["char_a_id"], LifeBatch.state == "discarded")
                .count()
            )
            assert discarded_cnt == 1

        # (b) 加回甲並新開第 2 場，讓兩個 worker 並發執行掃描與結算同一角色
        with SF() as s_add:
            g2 = Game(
                league_id=info["league_id"],
                season_id=info["season_id"],
                code="sc6-G2",
                game_date=date(2026, 4, 6),
                home_team_id=info["home_id"],
                away_team_id=info["away_id"],
                status="final",
                data_version=1,
            )
            s_add.add(g2)
            s_add.flush()
            s_add.add(
                GameInning(
                    league_id=info["league_id"], game_id=g2.id, inning_no=1, away_runs=3, home_runs=1
                )
            )
            season = s_add.get(Season, info["season_id"])
            home = s_add.get(Team, info["home_id"])
            pa = s_add.get(Player, info["player_a_id"])
            bl2 = make_batting_stat_line(s_add, game=g2, season=season, team=home, player=pa, ab=3, sh=1, h=2, r=1)
            g2_id, bl2_id = g2.id, bl2.id
            s_add.commit()

        barrier = threading.Barrier(2)
        errors: list[BaseException] = []

        def _worker_thread():
            try:
                barrier.wait(timeout=5)
                run_worker_once(session_factory=SF, now=t0 + timedelta(minutes=10))
            except BaseException as exc:  # pragma: no cover
                errors.append(exc)

        t_a = threading.Thread(target=_worker_thread)
        t_b = threading.Thread(target=_worker_thread)
        t_a.start()
        t_b.start()
        t_a.join(timeout=20)
        t_b.join(timeout=20)
        assert not errors, f"並發 worker 拋出例外：{errors}"

        with SF() as s_after:
            # 再補跑一輪收斂任何被重排的工作
            run_worker_once_in_session(s_after, now=t0 + timedelta(minutes=12))
            s_after.commit()

        with SF() as s_chk2:
            st2 = s_chk2.get(LifeCharacterState, info["char_a_id"])
            assert st2 is not None and st2.current_attributes["CON"] == "45.51"
            active_batches = (
                s_chk2.query(LifeBatch)
                .filter(LifeBatch.character_id == info["char_a_id"], LifeBatch.state == "active")
                .count()
            )
            assert active_batches == 1

        # (c) 改判進行中同時透過 API 送 PATCH pinned 與 PATCH preferences：兩邊皆保留、不作廢結算批次
        with SF() as s_rev:
            from app.models.game import BattingLine

            bl2_row = s_rev.get(BattingLine, bl2_id)
            g2_row = s_rev.get(Game, g2_id)
            assert bl2_row is not None and g2_row is not None
            bl2_row.h = 1
            g2_row.data_version = 2
            s_rev.commit()

        def _override_db():
            sess = SF()
            try:
                yield sess
            finally:
                sess.close()

        fastapi_app.dependency_overrides[get_db] = _override_db
        try:
            with SF() as s_u:
                u_a = s_u.get(User, info["user_a_id"])
                assert u_a is not None
                headers_a = auth_headers(u_a)

            def _hook_user_patches(_db, _job):
                with TestClient(fastapi_app) as tc:
                    rp1 = tc.patch(
                        f"/api/v1/life/characters/{info['char_a_id']}/games/{g2_id}",
                        json={"pinned": True, "seen": True},
                        headers=headers_a,
                    )
                    rp2 = tc.patch(
                        f"/api/v1/life/characters/{info['char_a_id']}/preferences",
                        json={"hidden": True, "paused": True},
                        headers=headers_a,
                    )
                    assert rp1.status_code == 200 and rp2.status_code == 200

            with SF() as s_scan2:
                scan_pending_work(s_scan2, now=t0 + timedelta(minutes=20))
                s_scan2.commit()
            with SF() as s_w:
                job_rev = claim_next_job(s_w, now=t0 + timedelta(minutes=20))
                assert job_rev is not None
                res_rev = execute_claimed_job(
                    s_w, job_rev, now=t0 + timedelta(minutes=20), before_commit_hook=_hook_user_patches
                )
                s_w.commit()
                assert res_rev.outcome == "done"

            with SF() as s_final:
                c_final = s_final.get(LifeCharacter, info["char_a_id"])
                st_final = s_final.get(LifeCharacterState, info["char_a_id"])
                card_final = s_final.execute(
                    select(LifeGameResult).where(
                        LifeGameResult.character_id == info["char_a_id"],
                        LifeGameResult.game_id == g2_id,
                    )
                ).scalar_one()
                assert c_final is not None and c_final.hidden is True and c_final.paused is True
                assert st_final is not None and st_final.current_attributes["CON"] == "44.47"
                assert card_final.pinned is True and card_final.seen_at is not None
        finally:
            fastapi_app.dependency_overrides.pop(get_db, None)


def test_scenario_8_revision_diff_api_fields_and_idempotent_rerun(db_session, client, monkeypatch):
    """§9.2 #8：驗證卡片 API 回傳修訂前後差額、修訂時間與理由，且冪等重跑不覆寫修訂時間。"""
    w = _setup_world(db_session, slug="sc8-diff", capabilities={"batting_sacrifices": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id
    )
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="SC8-G1")
    bl1 = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, sh=1, h=2, r=1
    )
    headers_a = auth_headers(w["user_a"])

    t0 = _taipei_utc(2026, 4, 5, 18, 0)
    run_worker_once_in_session(db_session, now=t0)

    # 首次結算：未曾修訂
    d0 = client.get(f"/api/v1/life/characters/{char.id}/games/{g1.id}", headers=headers_a).json()
    l0 = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert d0["revision"] is None
    assert l0["items"][0]["revised"] is False and l0["items"][0]["revised_at"] is None

    # 改判 2 安 -> 1 安（45.51 -> 44.47，差額 -1.04）
    bl1.h = 1
    g1.data_version += 1
    db_session.flush()
    t1 = t0 + timedelta(minutes=15)
    run_worker_once_in_session(db_session, now=t1)

    d1 = client.get(f"/api/v1/life/characters/{char.id}/games/{g1.id}", headers=headers_a).json()
    l1 = client.get(f"/api/v1/life/characters/{char.id}/games", headers=headers_a).json()
    assert l1["items"][0]["revised"] is True and l1["items"][0]["revised_at"] is not None
    rev1 = d1["revision"]
    assert rev1 is not None
    assert rev1["reason"] == "game_revised"
    assert rev1["previous_data_version"] == 1
    assert rev1["previous_after_attrs"]["CON"] == "45.51"
    assert rev1["after_diffs"]["CON"] == "-1.04"
    assert rev1["after_diffs"]["POW"] == "0.00"
    rev1_at = rev1["revised_at"]

    # 來源未變再跑一次 worker：冪等，revised_at 與差額保持原樣
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=30))
    d1_again = client.get(f"/api/v1/life/characters/{char.id}/games/{g1.id}", headers=headers_a).json()
    assert d1_again["revision"]["revised_at"] == rev1_at
    assert d1_again["revision"]["after_diffs"]["CON"] == "-1.04"
