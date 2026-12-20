"""BL14a：BL13a 補充細節（季中轉隊／同日兩隊 waiting_game、>20 筆 last_result）、
封季檢查與封季端點、封季後修訂與不凍結重播、歷代角色、年度球探報告版本、
SPEC §15.2 模板比對五點全測、S01 即時撤權與舊季修訂不改新季、多連線並發與固定查詢次數測試。

全部使用合成球隊與合成虛構名稱，絕不含真實球員資料。
"""
from __future__ import annotations

import threading
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, select, text
from sqlalchemy.orm import sessionmaker

from app.core import config as core_config
from app.core.security import hash_password
from app.db.session import get_db
from app.main import app
from app.life.challenge_engine import ChallengeStatus, ChallengeTarget
from app.life.models import (
    LifeAudit,
    LifeBadge,
    LifeChallengeChoice,
    LifeChallengeResult,
    LifeCharacter,
    LifeCharacterState,
    LifeGameResult,
    LifeJob,
    LifeLeagueSettings,
    LifeRefPlayer,
    LifeSeasonClosure,
    LifeSeasonSummary,
)
from app.life.r1_params import LineageCode
from app.life.rulesets import create_ruleset_version
from app.life.template_match import (
    ALGORITHM_VERSION,
    ALL_EVIDENCE_STAT_CODES,
    BATTER_EVIDENCE_STATS,
    PITCHER_EVIDENCE_STATS,
    POSITIONING_NOTICE_CODE,
    BatterSeasonMetrics,
    PeerSample,
    PitcherSeasonMetrics,
    RefPlayerCandidate,
    compute_average_rank_percentiles,
    compute_cosine_similarity,
    derive_original_style,
    match_player_template_side,
)
from app.life.worker import run_worker_once, run_worker_once_in_session
from app.models.game import Game, GameInning, GameLineup
from app.models.roster import Player, Season, SeasonRoster, Team
from app.models.tenancy import League, LeagueMembership, User
from tests.conftest import auth_headers, make_batting_stat_line, make_user
from tests.test_life_bl12 import assert_incremental_matches_full_replay

TAIPEI = ZoneInfo("Asia/Taipei")
_ALL_TIME_CAPS = {
    "reliable_start_time": "complete",
    "reliable_doubleheader_order": "complete",
}
_FULL_TEMPLATE_CAPS = {
    "batting_core": "complete",
    "batting_bb_separate": "complete",
    "batting_extra_base": "complete",
    "batting_steals": "complete",
    "pitching_core": "complete",
    "pitching_bf_control": "complete",
    "game_mvp": "complete",
}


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
    enabled: bool = True,
) -> dict[str, Any]:
    league = League(name=f"BL14-{slug}", slug=slug, status="active")
    db.add(league)
    db.flush()
    season = Season(league_id=league.id, year=2026, name="2026 春季", is_current=True)
    home = Team(league_id=league.id, name="合成紅隊", status="active")
    away = Team(league_id=league.id, name="合成藍隊", status="active")
    third = Team(league_id=league.id, name="合成綠隊", status="active")
    db.add_all([season, home, away, third])
    db.flush()

    settings = LifeLeagueSettings(
        league_id=league.id,
        enabled=enabled,
        timezone="Asia/Taipei",
        capabilities=dict(capabilities or {}),
    )
    db.add(settings)
    db.flush()

    def _mk_user_player(prefix: str, name: str, team: Team, number: int):
        u = User(
            league_id=league.id,
            email=f"{prefix}-{slug}@bl14.invalid",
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
    admin = User(
        league_id=league.id,
        email=f"adm-{slug}@bl14.invalid",
        password_hash=hash_password("pass1234"),
        display_name="合成管理員",
        role="admin",
        status="active",
    )
    db.add(admin)
    db.flush()
    db.add(LeagueMembership(user_id=admin.id, league_id=league.id, role="admin", status="active"))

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
        "admin": admin,
    }


def _make_character(
    db,
    *,
    league_id: int,
    season_id: int,
    player_id: int,
    status: str = "active",
    lineage: str = LineageCode.BATTER.value,
    initial_attributes: dict[str, int] | None = None,
    activated_at: datetime | None = None,
) -> LifeCharacter:
    c = LifeCharacter(
        league_id=league_id,
        season_id=season_id,
        player_id=player_id,
        status=status,
        version=1,
        origin_code="city",
        lineage_code=lineage,
        initial_attributes=dict(initial_attributes or _spec_city_attrs()) if status != "draft" else None,
        activated_at=(activated_at or _taipei_utc(2026, 4, 1, 10, 0)) if status != "draft" else None,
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
    season: Season | None = None,
    home_team: Team | None = None,
    away_team: Team | None = None,
    start_time: time | None = None,
    home_runs: int = 1,
    away_runs: int = 3,
    status: str = "final",
    data_version: int = 1,
    mvp_roster_id: int | None = None,
) -> Game:
    g = Game(
        league_id=world["league"].id,
        season_id=(season or world["season"]).id,
        code=code,
        game_date=game_date,
        start_time=start_time,
        home_team_id=(home_team or world["home"]).id,
        away_team_id=(away_team or world["away"]).id,
        status=status,
        data_version=data_version,
        mvp_roster_id=mvp_roster_id,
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
# A. BL13a 補充審查細節 1（季中轉隊／同日兩隊 waiting_game）與細節 2（>20 筆 last_result）
# ---------------------------------------------------------------------------

def test_part_a_waiting_game_midseason_transfer_and_25_skips_last_result(
    db_session, client, monkeypatch
) -> None:
    """細節 1：季中轉隊後舊隊有更早未定稿比賽，waiting_game 必指向新隊實際阻擋比賽與正確對手；細節 2：>20 筆略過後 last_result 仍找得到。"""
    w = _setup_world(db_session, slug="bl14-part-a", capabilities=dict(_ALL_TIME_CAPS))
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    create_ruleset_version(db_session, w["league"].id, "R1", effective_at=_taipei_utc(2026, 4, 1, 0, 0))
    char = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)

    # 舊隊紅隊先出賽一場（04-02）產生紅隊 SeasonRoster，隨後轉隊到綠隊
    g_old_team_done = _make_game(
        db_session, world=w, game_date=date(2026, 4, 2), start_time=time(10, 0), code="PA-OLD1"
    )
    make_batting_stat_line(
        db_session, game=g_old_team_done, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1
    )
    old_roster = db_session.execute(
        select(SeasonRoster).where(
            SeasonRoster.player_id == w["player_a"].id, SeasonRoster.team_id == w["home"].id
        )
    ).scalar_one()
    old_roster.status = "inactive"
    w["player_a"].team_id = w["third"].id
    db_session.flush()

    # 選擇 c0 於 04-02 前達成，再選 22 筆略過，驗證 >20 筆仍能找到 c0 為 last_result
    c0 = LifeChallengeChoice(
        league_id=w["league"].id,
        character_id=char.id,
        target_code=ChallengeTarget.HIT.value,
        selected_at=_taipei_utc(2026, 4, 2, 8, 0),
        idempotency_key="pa-c0",
    )
    db_session.add(c0)
    db_session.flush()
    for i in range(22):
        db_session.add(
            LifeChallengeChoice(
                league_id=w["league"].id,
                character_id=char.id,
                target_code=None,
                selected_at=_taipei_utc(2026, 4, 3, 8, i),
                idempotency_key=f"pa-skip-{i}",
            )
        )
    db_session.flush()

    # 04-10：轉隊後選新挑戰 c_wait（09:00）
    # - 舊隊（紅 vs 藍）13:00 scheduled（與本人新隊無關！）
    # - 新隊（綠 vs 紅）15:00 in_progress（實際阻擋比賽，對手是紅隊！）
    # - 新隊（綠 vs 藍）18:00 final（本人代表綠隊出賽）
    c_wait = LifeChallengeChoice(
        league_id=w["league"].id,
        character_id=char.id,
        target_code=ChallengeTarget.HIT.value,
        selected_at=_taipei_utc(2026, 4, 10, 9, 0),
        idempotency_key="pa-wait",
    )
    db_session.add(c_wait)
    _make_game(
        db_session,
        world=w,
        game_date=date(2026, 4, 10),
        start_time=time(13, 0),
        home_team=w["home"],
        away_team=w["away"],
        code="PA-RED-SCHED",
        status="scheduled",
    )
    g_green_inprog = _make_game(
        db_session,
        world=w,
        game_date=date(2026, 4, 10),
        start_time=time(15, 0),
        home_team=w["home"],  # 紅隊主場
        away_team=w["third"],  # 綠隊客場（本人代表綠隊，對手必為「合成紅隊」，即使兩隊都在本人名單上！）
        code="PA-GREEN-INPROG",
        status="in_progress",
    )
    g_green_final = _make_game(
        db_session,
        world=w,
        game_date=date(2026, 4, 10),
        start_time=time(18, 0),
        home_team=w["third"],
        away_team=w["away"],
        code="PA-GREEN-FINAL",
        status="final",
    )
    make_batting_stat_line(
        db_session, game=g_green_final, season=w["season"], team=w["third"], player=w["player_a"], ab=3, h=1
    )

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 10, 20, 0))

    headers = auth_headers(w["user_a"])
    ch_body = client.get(f"/api/v1/life/characters/{char.id}/challenge", headers=headers).json()
    assert ch_body["current"]["status"] == "waiting_previous"
    # 必須指向新隊實際阻擋的 15:00 比賽，對手為「合成紅隊」（絕非舊隊 13:00，也不會誤取客隊自己）
    assert ch_body["current"]["waiting_game"] == {
        "game_id": g_green_inprog.id,
        "game_date": "2026-04-10",
        "opponent": "合成紅隊",
    }
    # 細節 2：即使中間隔了 22 筆略過，last_result 仍正確回傳 c0（achieved @ g_old_team_done）
    assert ch_body["last_result"] is not None
    assert ch_body["last_result"]["choice_id"] == c0.id
    assert ch_body["last_result"]["status"] == "achieved"
    assert ch_body["last_result"]["game_id"] == g_old_team_done.id

    me_body = client.get("/api/v1/life/me", headers=headers).json()
    assert me_body["active_challenge"]["waiting_game"] == ch_body["current"]["waiting_game"]


# ---------------------------------------------------------------------------
# D. 純函式模板比對（SPEC §15.2 全部五點）
# ---------------------------------------------------------------------------

def test_template_match_pure_all_spec_15_2_rules() -> None:
    """SPEC §15.2 #1–#5：門檻、缺值、平均名次百分位、>=10 樣本與 >=3 共同維度、80/20、負成長按 0、
    零成長 100% 成績、餘弦與零向量、0.80 門檻獨特型、同分排序、前 5% 擴池、原創風格與球季事實。"""
    # 1. 平均名次百分位（含同值）與 <10 樣本回 None
    pcts_small = compute_average_rank_percentiles({i: float(i) for i in range(9)})
    assert all(v is None for v in pcts_small.values())

    # 10 個值：[1, 2, 2, 2, 3, 4, 5, 6, 7, 8]，值 2 的排名為 index 1,2,3 → 平均名次 2.0 → 2/9
    vals_10 = {0: 1.0, 1: 2.0, 2: 2.0, 3: 2.0, 4: 3.0, 5: 4.0, 6: 5.0, 7: 6.0, 8: 7.0, 9: 8.0}
    pcts_10 = compute_average_rank_percentiles(vals_10)
    assert pcts_10[0] == pytest.approx(0.0)
    assert pcts_10[1] == pytest.approx(2.0 / 9.0)
    assert pcts_10[2] == pytest.approx(2.0 / 9.0)
    assert pcts_10[9] == pytest.approx(1.0)

    # 2. 餘弦相似度與零向量不比
    assert compute_cosine_similarity([0.0, 0.0, 0.0], [1.0, 2.0, 3.0]) is None
    assert compute_cosine_similarity([1.0, 0.0, 0.0], [1.0, 0.0, 0.0]) == pytest.approx(1.0)

    # 3. 缺值（分母為 0）
    zero_bat = BatterSeasonMetrics(pa=0, ab=0, h=0, b2=0, b3=0, hr=0, so=0, bb=0, sb=0)
    assert all(v is None for v in zero_bat.dimensions().values())
    zero_pit = PitcherSeasonMetrics(outs=0, bf=0, so=0, bb=0, hp=0, h=0, appearances=0)
    assert all(v is None for v in zero_pit.dimensions().values())

    # 4. 樣本門檻（打者 19 PA → insufficient_sample；投手 29 outs → insufficient_sample）
    init_a = _spec_city_attrs()
    final_a = {**init_a, "CON": 50, "EYE": 45, "POW": 32}  # POW 負成長（應按 0）
    res_low_bat = match_player_template_side(
        side="batter",
        player_sample_id=999,
        player_batter=BatterSeasonMetrics(pa=19, ab=18, h=6, b2=1, b3=0, hr=0, so=2, bb=1, sb=1),
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=final_a,
        peers=[],
        ref_players=[],
    )
    assert res_low_bat.outcome == "insufficient_sample" and res_low_bat.sample_required == 20

    res_low_pit = match_player_template_side(
        side="pitcher",
        player_sample_id=999,
        player_batter=None,
        player_pitcher=PitcherSeasonMetrics(outs=29, bf=40, so=10, bb=3, hp=0, h=8, appearances=5),
        initial_attrs=init_a,
        final_attrs=final_a,
        peers=[],
        ref_players=[],
    )
    assert res_low_pit.outcome == "insufficient_sample" and res_low_pit.sample_required == 30

    # 5. 建立 12 名合成打者同儕 + 12 名合成基礎參照球員 + 1 名擴充池參照球員
    def _mk_bat(pa: int, h: int, hr: int, so: int, bb: int, sb: int, pos: tuple[str, ...] = ("SS",)):
        return BatterSeasonMetrics(pa=pa, ab=pa - bb, h=h, b2=0, b3=0, hr=hr, so=so, bb=bb, sb=sb, positions=pos)

    peers = [
        PeerSample(sample_id=i, batter=_mk_bat(40, 8 + i, i // 2, 12 - (i // 2), 2 + i, i % 5))
        for i in range(1, 13)
    ]
    # 兩名完全相同成績的參照球員（ref_id=101 守 CF、ref_id=102 守 SS）驗證同分依守位優先、再依 id
    base_refs = [
        RefPlayerCandidate(
            ref_id=100 + i,
            source="synth_base",
            pool_tier="base",
            data_season="2025",
            player_type="batter",
            batter=_mk_bat(40, 8 + i, i // 2, 12 - (i // 2), 2 + i, i % 5, pos=("CF",)),
            positions=("CF",),
        )
        for i in range(1, 11)
    ]
    # 插入與 ref_id=105 成績完全相同但守 SS 的 ref_id=120
    tie_ref = RefPlayerCandidate(
        ref_id=120,
        source="synth_base",
        pool_tier="base",
        data_season="2025",
        player_type="batter",
        batter=_mk_bat(40, 8 + 5, 5 // 2, 12 - (5 // 2), 2 + 5, 5 % 5, pos=("SS",)),
        positions=("SS",),
    )
    # 擴充池頂尖參照球員
    exp_ref = RefPlayerCandidate(
        ref_id=200,
        source="synth_expanded",
        pool_tier="expanded",
        data_season="2025",
        player_type="batter",
        batter=_mk_bat(40, 22, 10, 1, 14, 10, pos=("RF",)),
        positions=("RF",),
    )

    # 測試可重現性、同分守位優先、只回兩個最接近維度、零成長採 100% 成績
    player_mid = _mk_bat(40, 8 + 5, 5 // 2, 12 - (5 // 2), 2 + 5, 5 % 5, pos=("SS",))
    m1 = match_player_template_side(
        side="batter",
        player_sample_id=500,
        player_batter=player_mid,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=init_a,  # 零成長 → 100% 成績百分位
        peers=peers,
        ref_players=[*base_refs, tie_ref, exp_ref],
    )
    m2 = match_player_template_side(
        side="batter",
        player_sample_id=500,
        player_batter=player_mid,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=init_a,
        peers=peers,
        ref_players=[*base_refs, tie_ref, exp_ref],
    )
    assert m1 == m2  # 決定性可重現
    assert m1.outcome == "matched"
    assert m1.ref_player_id == 120  # 同分下守位 SS 重疊勝過 CF（ref_id=105）
    assert m1.pool_tier == "base"
    assert m1.algorithm_version == ALGORITHM_VERSION
    assert m1.ref_source == "synth_base"
    assert len(m1.closest_dimensions) == 2

    # 測試前 5% 觸發擴充池
    player_elite = _mk_bat(40, 22, 10, 1, 14, 10, pos=("RF",))
    m_elite = match_player_template_side(
        side="batter",
        player_sample_id=501,
        player_batter=player_elite,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=init_a,
        peers=peers,
        ref_players=[*base_refs, exp_ref],
    )
    assert m_elite.outcome == "matched" and m_elite.ref_player_id == 200 and m_elite.pool_tier == "expanded"

    # 測試 < 0.80 判為獨特型（unique）：玩家單一維度極端 [0,0,0,1]，與四維同向嚴格遞增參照池 [p,p,p,p] 夾角餘弦 = 0.50 < 0.80
    extreme_player = BatterSeasonMetrics(pa=40, ab=40, h=0, b2=0, b3=0, hr=0, so=40, bb=0, sb=30)
    mono_refs = [
        RefPlayerCandidate(
            ref_id=300 + i,
            source="synth_mono",
            pool_tier="base",
            data_season="2025",
            player_type="batter",
            batter=BatterSeasonMetrics(pa=40, ab=30, h=5 + i, b2=i, b3=0, hr=i, so=15 - i, bb=2 + i, sb=i),
        )
        for i in range(1, 11)
    ]
    m_uniq = match_player_template_side(
        side="batter",
        player_sample_id=502,
        player_batter=extreme_player,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=init_a,
        peers=peers,
        ref_players=mono_refs,
    )
    assert m_uniq.outcome == "unique" and m_uniq.ref_player_id is None
    assert m_uniq.style_code == "season_facts_only"

    # 帶正成長（SPD 成長 100%，其餘 0）時仍為 unique 且 style_code 反映 SPD
    m_uniq_grow = match_player_template_side(
        side="batter",
        player_sample_id=502,
        player_batter=extreme_player,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs={**init_a, "SPD": 45},
        peers=peers,
        ref_players=mono_refs,
    )
    assert m_uniq_grow.outcome == "unique" and m_uniq_grow.style_code == "growth_spd"

    # 測試 §15.2 #5 原創風格（雙成長、單成長、零成長回 season_facts_only）
    s_two = derive_original_style(initial_attrs=init_a, final_attrs=final_a, not_recorded=["batting.bb"])
    assert s_two.style_code == "growth_con_eye"
    assert s_two.top_growth_attributes == ("CON", "EYE")
    assert "batting.bb" not in s_two.evidence_stats and "batting.bb_hp" in s_two.evidence_stats

    s_one = derive_original_style(initial_attrs=init_a, final_attrs={**init_a, "CON": 44})
    assert s_one.style_code == "growth_con" and s_one.top_growth_attributes == ("CON",)

    s_zero = derive_original_style(initial_attrs=init_a, final_attrs=init_a)
    assert s_zero.style_code == "season_facts_only" and s_zero.top_growth_attributes == ()

    # 測試二刀流兩份（pitcher + batter 各獨立比對）與負成長按 0 計算
    def _mk_pit(outs: int, bf: int, so: int, bb: int, h: int, apps: int):
        return PitcherSeasonMetrics(outs=outs, bf=bf, so=so, bb=bb, hp=0, h=h, appearances=apps)

    pit_peers = [
        PeerSample(sample_id=1000 + i, pitcher=_mk_pit(30 + i * 3, 45 + i * 4, 8 + i, 4 + (i % 3), 8 + (i % 4), 5))
        for i in range(1, 13)
    ]
    pit_refs = [
        RefPlayerCandidate(
            ref_id=400 + i,
            source="synth_pit",
            pool_tier="base",
            data_season="2025",
            player_type="pitcher",
            pitcher=_mk_pit(30 + i * 3, 45 + i * 4, 8 + i, 4 + (i % 3), 8 + (i % 4), 5),
            positions=("P",),
        )
        for i in range(1, 11)
    ]
    neg_growth_attrs = {**init_a, "CON": 40, "CTL": 36, "ARM": 35}  # CON 負成長按 0
    m_pit = match_player_template_side(
        side="pitcher",
        player_sample_id=503,
        player_batter=None,
        player_pitcher=_mk_pit(45, 65, 13, 5, 9, 5),
        initial_attrs=init_a,
        final_attrs=neg_growth_attrs,
        peers=pit_peers,
        ref_players=pit_refs,
    )
    assert m_pit.side == "pitcher" and m_pit.outcome == "matched"
    assert m_pit.ref_player_id is not None and len(m_pit.closest_dimensions) == 2
    # 二刀流同時具備 batter 與 pitcher 兩份獨立結果
    assert m1.side == "batter" and m_pit.side == "pitcher"


# ---------------------------------------------------------------------------
# B + C + E. 封季前檢查、封季端點、創角鎖定、歷代角色、年度報告、舊季修訂不改新季
# ---------------------------------------------------------------------------

def test_season_close_flow_blockers_exceptions_summary_versions_and_new_season_isolation(
    db_session, client, monkeypatch
) -> None:
    """完整驗證：擋住項目 409、例外逐項確認 409/200、聯盟關閉仍可封季、封季鎖創角、
    挑戰由推導轉 archived、202→200 年度報告、舊季補登出 v2 且新季逐位不變、增量=全季重跑、查詢次數固定。"""
    w = _setup_world(db_session, slug="close-e2e", capabilities={"game_mvp": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])

    char_a = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
    draft_b = _make_character(
        db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_b"].id, status="draft"
    )
    # 角色甲選一筆未結算挑戰（之後封季時應由推導函式轉為 archived / season_archived）
    ch_open = LifeChallengeChoice(
        league_id=w["league"].id,
        character_id=char_a.id,
        target_code=ChallengeTarget.HIT.value,
        selected_at=_taipei_utc(2026, 4, 2, 8, 0),
        idempotency_key="cl-open-1",
    )
    db_session.add(ch_open)

    # 1 場已定稿比賽（尚未結算 → blocker: unsettled_final_games）＋ 1 場重開比賽（blocker: reopened_games）＋ 1 場未開打（exception: unfinished_games）
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="CL-G1", status="final")
    bl1 = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=2
    )
    g1.mvp_roster_id = db_session.get(GameLineup, bl1.lineup_id).roster_id
    g_reop = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="CL-REOP", status="reopened")
    _make_game(db_session, world=w, game_date=date(2026, 4, 20), code="CL-SCHED", status="scheduled")
    db_session.commit()  # 端點 409 會 rollback SAVEPOINT，先提交到外層測試交易

    adm_h = auth_headers(w["admin"])
    usr_h = auth_headers(w["user_a"])
    sid = w["season"].id

    # 未封季讀 summary → 409 season_not_closed
    r_pre_sum = client.get(f"/api/v1/life/characters/{char_a.id}/summary", headers=usr_h)
    assert r_pre_sum.status_code == 409 and r_pre_sum.json()["code"] == "season_not_closed"

    # 1. 封季前檢查：列出 blockers 與 exceptions，且不含任何球員姓名或私人內容
    r_chk1 = client.get(f"/api/v1/life/admin/seasons/{sid}/close-check", headers=adm_h)
    assert r_chk1.status_code == 200, r_chk1.text
    assert r_chk1.headers["cache-control"] == "private, no-store"
    assert w["player_a"].name not in r_chk1.text and w["player_b"].name not in r_chk1.text
    chk1 = r_chk1.json()
    assert chk1["can_close"] is False
    blocker_codes = {b["code"] for b in chk1["blockers"]}
    assert {"reopened_games", "unsettled_final_games", "lagging_characters"}.issubset(blocker_codes)
    exc_map = {e["code"]: e["count"] for e in chk1["exceptions"]}
    assert exc_map == {"unfinished_games": 1, "draft_characters": 1}

    # 有 blockers 時封季被擋（409 season_close_blocked）
    r_blk = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "嘗試強制封季", "accepted_exceptions": [{"code": "unfinished_games", "count": 1}, {"code": "draft_characters", "count": 1}]},
        headers={**adm_h, "Idempotency-Key": "close-blk-1"},
    )
    assert r_blk.status_code == 409 and r_blk.json()["code"] == "season_close_blocked"

    # 2. 解決 blockers：把 g_reop 作廢並跑一輪 worker 完成結算
    g_reop.status = "void"
    db_session.flush()
    t1 = _taipei_utc(2026, 4, 10, 12, 0)
    run_worker_once_in_session(db_session, now=t1)
    db_session.commit()

    # 驗證 close-check 查詢次數固定且 can_close=True
    bind = db_session.get_bind()
    stmts: list[str] = []

    def _on_sql(_conn, _cursor, statement, _params, _ctx, _execmany):
        if statement.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE")):
            stmts.append(statement)

    event.listen(bind, "before_cursor_execute", _on_sql)
    try:
        r_chk2 = client.get(f"/api/v1/life/admin/seasons/{sid}/close-check", headers=adm_h)
    finally:
        event.remove(bind, "before_cursor_execute", _on_sql)
    assert r_chk2.status_code == 200 and r_chk2.json()["can_close"] is True
    assert len(stmts) <= 8
    print(f"[bl14a-close-check-queries] GET /close-check -> {len(stmts)} queries")

    # 漏填 draft_characters 例外 → 409 close_check_stale
    r_stale = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "漏確認草稿", "accepted_exceptions": [{"code": "unfinished_games", "count": 1}]},
        headers={**adm_h, "Idempotency-Key": "close-stale-1"},
    )
    assert r_stale.status_code == 409 and r_stale.json()["code"] == "close_check_stale"

    # 聯盟開關關閉時管理端仍可封季（§10.1 / §12.5）
    w["settings"].enabled = False
    db_session.commit()
    close_payload = {
        "reason": "2026 春季正式結算封季",
        "accepted_exceptions": [
            {"code": "unfinished_games", "count": 1},
            {"code": "draft_characters", "count": 1},
        ],
    }
    r_close = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json=close_payload,
        headers={**adm_h, "Idempotency-Key": "close-ok-1"},
    )
    assert r_close.status_code == 200, r_close.text
    close_body = r_close.json()
    assert close_body["season_id"] == sid
    assert close_body["character_count"] == 1 and close_body["archived_draft_count"] == 1
    assert w["player_a"].name not in r_close.text

    # 同 Idempotency-Key 同內容重送 → 200 回同一筆；不同內容 → 409 idempotency_conflict；新 key 重封 → 409 season_already_closed
    assert client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json=close_payload,
        headers={**adm_h, "Idempotency-Key": "close-ok-1"},
    ).json()["closure_id"] == close_body["closure_id"]
    assert client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "不同原因", "accepted_exceptions": close_payload["accepted_exceptions"]},
        headers={**adm_h, "Idempotency-Key": "close-ok-1"},
    ).status_code == 409
    assert client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json=close_payload,
        headers={**adm_h, "Idempotency-Key": "close-ok-2"},
    ).status_code == 409

    # 稽核紀錄已寫入
    assert db_session.execute(
        select(LifeAudit).where(LifeAudit.league_id == w["league"].id, LifeAudit.action == "close_season")
    ).scalar_one_or_none() is not None

    # 恢復聯盟開關供玩家端與 worker 使用
    w["settings"].enabled = True
    db_session.commit()
    db_session.refresh(char_a)
    db_session.refresh(draft_b)
    assert char_a.status == "archived" and draft_b.status == "archived"

    # 3. 封季後限制：該季不可再創角（/me.can_create=False、POST /characters 409）；置頂仍可改；PUT challenge 409
    assert client.get("/api/v1/life/me", headers=usr_h).json()["player"]["can_create"] is False
    r_create_closed = client.post(
        "/api/v1/life/characters",
        json={"origin_code": "city", "lineage_code": "batter"},
        headers=usr_h,
    )
    assert r_create_closed.status_code == 409 and r_create_closed.json()["code"] == "season_closed"
    assert client.patch(
        f"/api/v1/life/characters/{char_a.id}/games/{g1.id}", json={"pinned": True}, headers=usr_h
    ).status_code == 200
    assert client.put(
        f"/api/v1/life/characters/{char_a.id}/challenge",
        json={"target_code": "hit"},
        headers={**usr_h, "Idempotency-Key": "arch-ch"},
    ).status_code == 409

    # 封存的草稿讀 summary → 409 character_not_confirmed
    assert client.get(
        f"/api/v1/life/characters/{draft_b.id}/summary", headers=auth_headers(w["user_b"])
    ).status_code == 409

    # 4. worker 尚未跑前讀 summary → 202 pending + Retry-After
    r_202 = client.get(f"/api/v1/life/characters/{char_a.id}/summary", headers=usr_h)
    assert r_202.status_code == 202 and r_202.json()["status"] == "pending"
    assert "retry-after" in {k.lower() for k in r_202.headers}

    # 跑一輪 worker（時間須不早於實際封季時間）：未結算挑戰由推導轉 archived / season_archived，且產生 v1 報告
    t2 = datetime.now(timezone.utc) + timedelta(minutes=1)
    run_worker_once_in_session(db_session, now=t2)

    ch_res = db_session.execute(
        select(LifeChallengeResult).where(LifeChallengeResult.choice_id == ch_open.id)
    ).scalar_one()
    assert ch_res.status == ChallengeStatus.ARCHIVED.value and ch_res.reason_code == "season_archived"

    r_sum1 = client.get(f"/api/v1/life/characters/{char_a.id}/summary", headers=usr_h)
    assert r_sum1.status_code == 200, r_sum1.text
    sum1 = r_sum1.json()
    assert sum1["status"] == "ready" and sum1["version"] == 1 and sum1["is_updated"] is False
    assert sum1["trigger_reason"] == "season_closed"
    assert sum1["highlights"]["mvp_observable"] is True
    assert sum1["highlights"]["mvp_games"] == [
        {"game_id": g1.id, "game_date": "2026-04-05", "opponent": w["away"].name}
    ]
    assert sum1["reality_stats"]["games_appeared"] == 1
    assert sum1["reality_stats"]["batting"]["h"] == 2
    assert "batting.sb" in sum1["reality_stats"]["not_recorded"]
    assert sum1["reality_stats"]["batting"]["sb"] is None
    assert sum1["style"]["positioning_notice_code"] == POSITIONING_NOTICE_CODE
    assert sum1["style"]["tracks"][0]["outcome"] == "insufficient_sample"

    # 重跑 worker 不產生重複版本
    run_worker_once_in_session(db_session, now=t2 + timedelta(minutes=5))
    assert db_session.execute(
        select(LifeSeasonSummary).where(LifeSeasonSummary.character_id == char_a.id)
    ).scalars().all().__len__() == 1

    # 增量重播 = 清空衍生表全季重跑（封季與報告歷史不被刪除！）
    assert_incremental_matches_full_replay(db_session, league_id=w["league"].id, now=t2, character_ids=[char_a.id])
    assert db_session.execute(select(LifeSeasonClosure).where(LifeSeasonClosure.season_id == sid)).scalar_one_or_none() is not None
    assert db_session.execute(select(LifeSeasonSummary).where(LifeSeasonSummary.character_id == char_a.id)).scalars().all().__len__() == 1

    # 5. 開新賽季（2026 秋季）並建立新角色、打一場球結算
    w["season"].is_current = False
    season2 = Season(league_id=w["league"].id, year=2026, name="2026 秋季", is_current=True)
    db_session.add(season2)
    db_session.flush()
    assert client.get("/api/v1/life/me", headers=usr_h).json()["player"]["can_create"] is True

    char_s2 = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=season2.id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 8, 1, 10, 0),
    )
    g_s2 = _make_game(db_session, world=w, season=season2, game_date=date(2026, 8, 5), code="S2-G1")
    make_batting_stat_line(
        db_session, game=g_s2, season=season2, team=w["home"], player=w["player_a"], ab=4, h=1
    )
    t3 = t2 + timedelta(hours=1)
    run_worker_once_in_session(db_session, now=t3)

    s2_state_before = dict(db_session.get(LifeCharacterState, char_s2.id).current_attributes)
    s2_cards_before = [
        (c.game_id, c.result_hash)
        for c in db_session.execute(
            select(LifeGameResult).where(LifeGameResult.character_id == char_s2.id)
        ).scalars().all()
    ]
    s2_badges_before = [
        (b.badge_code, b.game_id)
        for b in db_session.execute(
            select(LifeBadge).where(LifeBadge.character_id == char_s2.id, LifeBadge.superseded_at.is_(None))
        ).scalars().all()
    ]

    # 6. 封季後補登舊季比賽 → 舊季報告產生 v2（保留 v1），新季角色逐位不變！
    g1_backfill = _make_game(db_session, world=w, season=w["season"], game_date=date(2026, 4, 8), code="CL-G2-BACKFILL")
    make_batting_stat_line(
        db_session, game=g1_backfill, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=3
    )
    t4 = t3 + timedelta(hours=1)
    run_worker_once_in_session(db_session, now=t4)

    all_s1_summaries = db_session.execute(
        select(LifeSeasonSummary)
        .where(LifeSeasonSummary.character_id == char_a.id)
        .order_by(LifeSeasonSummary.version.asc())
    ).scalars().all()
    assert [s.version for s in all_s1_summaries] == [1, 2]
    assert all_s1_summaries[1].trigger_reason == "game_revised"

    sum2 = client.get(f"/api/v1/life/characters/{char_a.id}/summary", headers=usr_h).json()
    assert sum2["version"] == 2 and sum2["is_updated"] is True
    assert sum2["reality_stats"]["batting"]["h"] == 5  # 2 + 3

    # 新季角色屬性、卡片、徽章逐位不變
    db_session.expire_all()
    assert dict(db_session.get(LifeCharacterState, char_s2.id).current_attributes) == s2_state_before
    s2_cards_after = [
        (c.game_id, c.result_hash)
        for c in db_session.execute(
            select(LifeGameResult).where(LifeGameResult.character_id == char_s2.id)
        ).scalars().all()
    ]
    s2_badges_after = [
        (b.badge_code, b.game_id)
        for b in db_session.execute(
            select(LifeBadge).where(LifeBadge.character_id == char_s2.id, LifeBadge.superseded_at.is_(None))
        ).scalars().all()
    ]
    assert s2_cards_after == s2_cards_before
    assert s2_badges_after == s2_badges_before

    # 7. GET /life/characters 歷代角色列表（倒序，含兩個賽季狀態與報告版本）＋固定查詢次數
    stmts_hist: list[str] = []

    def _on_sql_hist(_conn, _cursor, statement, _params, _ctx, _execmany):
        if statement.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE")):
            stmts_hist.append(statement)

    event.listen(bind, "before_cursor_execute", _on_sql_hist)
    try:
        r_hist = client.get("/api/v1/life/characters", headers=usr_h)
    finally:
        event.remove(bind, "before_cursor_execute", _on_sql_hist)
    assert r_hist.status_code == 200 and r_hist.headers["cache-control"] == "private, no-store"
    assert len(stmts_hist) <= 8
    print(f"[bl14a-characters-queries] GET /characters -> {len(stmts_hist)} queries")

    stmts_sum: list[str] = []

    def _on_sql_sum(_conn, _cursor, statement, _params, _ctx, _execmany):
        if statement.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE")):
            stmts_sum.append(statement)

    event.listen(bind, "before_cursor_execute", _on_sql_sum)
    try:
        r_sum_q = client.get(f"/api/v1/life/characters/{char_a.id}/summary", headers=usr_h)
    finally:
        event.remove(bind, "before_cursor_execute", _on_sql_sum)
    assert r_sum_q.status_code == 200 and len(stmts_sum) <= 10
    print(f"[bl14a-summary-queries] GET /characters/{{id}}/summary -> {len(stmts_sum)} queries")

    hist_items = r_hist.json()["items"]
    assert [it["character_id"] for it in hist_items] == [char_s2.id, char_a.id]
    assert hist_items[0]["season_closed"] is False and hist_items[0]["has_summary"] is False
    assert hist_items[1]["season_closed"] is True and hist_items[1]["has_summary"] is True
    assert hist_items[1]["summary_version"] == 2


# ---------------------------------------------------------------------------
# E. S01（合成參照池可重現比對 ＋ 讀取當下撤下授權立即藏姓名 ＋ 重產換掉結果）＋ P01 授權
# ---------------------------------------------------------------------------

def test_s01_synthetic_ref_pool_revocation_and_p01_auth(db_session, client, monkeypatch) -> None:
    """S01：合成參照池（虛構姓名）可重現比對；撤下授權後舊報告立刻不顯示姓名但保留原創風格；重產後換掉結果；P01 授權完整驗證。"""
    w = _setup_world(db_session, slug="s01-ref", capabilities=dict(_FULL_TEMPLATE_CAPS))
    wb = _setup_world(db_session, slug="s01-other", capabilities=dict(_FULL_TEMPLATE_CAPS))
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id, wb["league"].id])

    # 建立 10 名同季合成打者角色（含 player_a）達到 MIN_COHORT_SIZE=10
    chars: list[LifeCharacter] = [
        _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
    ]
    players: list[Player] = [w["player_a"]]
    for i in range(2, 11):
        p = Player(league_id=w["league"].id, team_id=w["home"].id, name=f"合成同儕{i:02d}", number=20 + i)
        db_session.add(p)
        db_session.flush()
        players.append(p)
        chars.append(_make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=p.id))

    # 讓全部 10 名打者打滿 5 場 × 5 PA = 25 PA（>= 20 PA）
    for g_idx in range(5):
        g = _make_game(db_session, world=w, game_date=date(2026, 4, 2 + g_idx), code=f"S01-G{g_idx}")
        for p_idx, p in enumerate(players):
            h_cnt = min(4, 1 + ((p_idx + g_idx) % 3))
            make_batting_stat_line(
                db_session,
                game=g,
                season=w["season"],
                team=w["home"],
                player=p,
                bat_order=(p_idx % 9) + 1,
                sub_index=p_idx // 9,
                ab=4,
                bb=1,
                h=h_cnt,
                b2=(1 if p_idx % 2 == 0 and h_cnt >= 1 else 0),
                so=(p_idx % 3),
                sb=(1 if p_idx % 4 == 0 else 0),
            )

    t1 = _taipei_utc(2026, 4, 15, 12, 0)
    run_worker_once_in_session(db_session, now=t1)

    # 寫入 10 名虛構合成參照球員（僅測試用，絕不含真實球員）
    ref_objs: list[LifeRefPlayer] = []
    for i in range(1, 11):
        ref = LifeRefPlayer(
            source="synth_test_pool",
            pool_tier="base",
            display_name=f"合成範本{i:02d}",
            data_season="2025",
            player_type="batter",
            stats={
                "pa": 25,
                "ab": 20,
                "h": 5 + i,
                "b2": i % 4,
                "b3": 0,
                "hr": i % 3,
                "so": max(1, 10 - i),
                "bb": 5,
                "sb": i % 3,
            },
            positions=["SS"],
            allowed_uses=["personal_view"],
            enabled=True,
        )
        db_session.add(ref)
        ref_objs.append(ref)
    db_session.flush()

    # 封季並跑 worker 產生 v1 報告（應比對到某位「合成範本XX」）
    r_close = client.post(
        f"/api/v1/life/admin/seasons/{w['season'].id}/close",
        json={"reason": "S01 測試封季", "accepted_exceptions": []},
        headers={**auth_headers(w["admin"]), "Idempotency-Key": "s01-close"},
    )
    assert r_close.status_code == 200, r_close.text
    t2 = datetime.now(timezone.utc) + timedelta(minutes=1)
    run_worker_once_in_session(db_session, now=t2)

    headers_a = auth_headers(w["user_a"])
    s1 = client.get(f"/api/v1/life/characters/{chars[0].id}/summary", headers=headers_a).json()
    track1 = s1["style"]["tracks"][0]
    assert track1["outcome"] == "matched"
    assert track1["name_visible"] is True
    assert track1["display_name"].startswith("合成範本")
    assert "ref_player_id" not in track1  # 不外露內部 ref_player_id
    assert len(track1["closest_dimensions"]) == 2
    assert s1["style"]["positioning_notice_code"] == POSITIONING_NOTICE_CODE

    # 找出被命中的參照球員並立即撤下授權（taken_down_at）
    matched_name = track1["display_name"]
    matched_ref = next(r for r in ref_objs if r.display_name == matched_name)
    matched_ref.taken_down_at = datetime.now(timezone.utc)
    db_session.flush()

    # S01：不重跑 worker，讀取舊報告立刻不再顯示姓名，但保留原創風格描述！
    s1_revoked = client.get(f"/api/v1/life/characters/{chars[0].id}/summary", headers=headers_a).json()
    assert s1_revoked["version"] == 1
    track_rev = s1_revoked["style"]["tracks"][0]
    assert track_rev["display_name"] is None and track_rev["name_visible"] is False
    assert track_rev["outcome"] == "original_style"
    assert track_rev["style_code"].startswith("growth_")
    assert matched_name not in str(s1_revoked)

    # 之後重跑 reconcile（例如再重產）→ 產生 v2 報告換掉結果（且剩下 9 名參照樣本 <10 → 降級為 original_style）
    db_session.add(
        LifeJob(
            league_id=w["league"].id,
            season_id=w["season"].id,
            event_type="reconcile",
            data_version=0,
            source_fingerprint="s01-refresh",
            state="pending",
            attempts=0,
            next_run_at=t2 + timedelta(hours=2),
        )
    )
    db_session.flush()
    run_worker_once_in_session(db_session, now=t2 + timedelta(hours=2))
    s2 = client.get(f"/api/v1/life/characters/{chars[0].id}/summary", headers=headers_a).json()
    assert s2["version"] == 2 and s2["style"]["tracks"][0]["display_name"] is None

    # P01 授權矩陣：未登入 401、super_admin 403、他人／跨聯盟／admin 404
    sa = make_user(db_session, email="sa-bl14@bl14.invalid", role="super_admin", league_id=None)
    assert client.get("/api/v1/life/characters").status_code == 401
    assert client.get("/api/v1/life/characters", headers=auth_headers(sa)).status_code == 403
    sum_url = f"/api/v1/life/characters/{chars[0].id}/summary"
    assert client.get(sum_url).status_code == 401
    assert client.get(sum_url, headers=auth_headers(sa)).status_code == 403
    for u in (w["user_b"], w["admin"], wb["user_a"]):
        r = client.get(sum_url, headers=auth_headers(u))
        assert r.status_code == 404 and r.headers["cache-control"] == "private, no-store"

    # 管理端封季路由授權矩陣：未登入 401、super_admin 403、一般球員或跨聯盟 admin 404
    chk_url = f"/api/v1/life/admin/seasons/{w['season'].id}/close-check"
    cls_url = f"/api/v1/life/admin/seasons/{w['season'].id}/close"
    assert client.get(chk_url).status_code == 401
    assert client.get(chk_url, headers=auth_headers(sa)).status_code == 403
    assert client.get(chk_url, headers=auth_headers(w["user_a"])).status_code == 404
    assert client.get(chk_url, headers=auth_headers(wb["admin"])).status_code == 404
    assert client.post(cls_url, json={"reason": "x", "accepted_exceptions": []}).status_code == 401
    assert client.post(
        cls_url,
        json={"reason": "x", "accepted_exceptions": []},
        headers={**auth_headers(sa), "Idempotency-Key": "sa-cls"},
    ).status_code == 403
    assert client.post(
        cls_url,
        json={"reason": "x", "accepted_exceptions": []},
        headers={**auth_headers(w["user_a"]), "Idempotency-Key": "usr-cls"},
    ).status_code == 404
    assert client.post(
        cls_url,
        json={"reason": "x", "accepted_exceptions": []},
        headers={**auth_headers(wb["admin"]), "Idempotency-Key": "other-adm-cls"},
    ).status_code == 404


# ---------------------------------------------------------------------------
# E. 多連線並發：並發封季只成功一次、封季與重開並發一致、兩 worker 同時產報告只留 1 版
# ---------------------------------------------------------------------------

def _cleanup_bl14_league(db_engine, league_id: int) -> None:
    """清除獨立交易測試所寫入的測試聯盟（不影響同 session 其他測試）。"""
    tables = [
        "life_season_summaries",
        "life_season_closures",
        "life_badges",
        "life_challenge_results",
        "life_challenge_choices",
        "life_game_results",
        "life_events",
        "life_character_state",
        "life_batches",
        "life_game_sources",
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
        "teams",
        "seasons",
        "league_memberships",
        "users",
    ]
    with db_engine.begin() as conn:
        for tbl in tables:
            conn.execute(text(f"DELETE FROM {tbl} WHERE league_id = :lid"), {"lid": league_id})
        conn.execute(text("DELETE FROM leagues WHERE id = :lid"), {"lid": league_id})


def test_concurrency_close_season_vs_reopen_and_two_workers_summary(db_engine, monkeypatch) -> None:
    """多連線實測（全加 lock_timeout 與 statement_timeout，每請求獨立 session）：
    1. 封季與並發重開：第二條連線先鎖 Game 改 reopened → POST /close 等鎖釋放後必看到 reopened 回 409。
    2. 兩個並發 POST /close：嚴格只成功 1 次（200）、另 1 次回 409。
    3. 兩個獨立 worker 同時跑 run_worker_once：報告只留 1 個版本（version=1）。
    """
    SessionLocal = sessionmaker(bind=db_engine, future=True)

    with SessionLocal() as s:
        w = _setup_world(s, slug="conc-bl14")
        char = _make_character(s, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
        g1 = _make_game(s, world=w, game_date=date(2026, 4, 5), code="C14-G1", status="final")
        make_batting_stat_line(s, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
        league_id, season_id, char_id, g1_id = w["league"].id, w["season"].id, char.id, g1.id
        adm_headers = auth_headers(w["admin"])
        s.commit()

    def _override_get_db_per_request():
        sess = SessionLocal()
        try:
            sess.execute(text("SET LOCAL lock_timeout = '5000ms'"))
            sess.execute(text("SET LOCAL statement_timeout = '10000ms'"))
            yield sess
        finally:
            sess.close()

    prev_override = app.dependency_overrides.get(get_db)
    app.dependency_overrides[get_db] = _override_get_db_per_request

    try:
        _enable_life_env(monkeypatch, enabled=True, pilot_ids=[league_id])
        t0 = _taipei_utc(2026, 4, 6, 12, 0)
        run_worker_once(SessionLocal, now=t0, max_jobs=10, lock_timeout_ms=5000)

        # 1. 封季與重開並發：背景連線先持 Game FOR UPDATE、延遲 0.25s 改為 reopened 並 commit；
        #    同時間 POST /close 被 games FOR SHARE 擋住等待，commit 後立即看到 reopened → 回 409 season_close_blocked！
        locked_ready = threading.Event()

        def _reopen_in_flight() -> None:
            with SessionLocal() as s2:
                s2.execute(text("SET LOCAL lock_timeout = '5000ms'"))
                s2.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                g_row = s2.execute(select(Game).where(Game.id == g1_id).with_for_update()).scalar_one()
                locked_ready.set()
                import time as _t

                _t.sleep(0.25)
                g_row.status = "reopened"
                s2.commit()

        th_reop = threading.Thread(target=_reopen_in_flight)
        th_reop.start()
        assert locked_ready.wait(timeout=5)

        with TestClient(app) as tc_main:
            r_race_close = tc_main.post(
                f"/api/v1/life/admin/seasons/{season_id}/close",
                json={"reason": "與重開並發測試", "accepted_exceptions": []},
                headers={**adm_headers, "Idempotency-Key": "conc-close-reop"},
            )
        th_reop.join(timeout=10)
        assert r_race_close.status_code == 409 and r_race_close.json()["code"] == "season_close_blocked"

        # 還原 g1 為 final 並重跑結算
        with SessionLocal() as s:
            g_row = s.get(Game, g1_id)
            assert g_row is not None
            g_row.status = "final"
            s.commit()
        run_worker_once(SessionLocal, now=t0 + timedelta(minutes=10), max_jobs=10, lock_timeout_ms=5000)

        # 2. 兩個並發 POST /close（不同 Idempotency-Key）：嚴格只成功 1 次
        barrier_c = threading.Barrier(2, timeout=10)
        close_statuses: list[int] = []

        def _do_close(idx: int) -> None:
            with TestClient(app) as tc:
                barrier_c.wait()
                resp = tc.post(
                    f"/api/v1/life/admin/seasons/{season_id}/close",
                    json={"reason": f"並發封季-{idx}", "accepted_exceptions": []},
                    headers={**adm_headers, "Idempotency-Key": f"conc-close-{idx}"},
                )
                close_statuses.append(resp.status_code)

        tc1 = threading.Thread(target=_do_close, args=(1,))
        tc2 = threading.Thread(target=_do_close, args=(2,))
        tc1.start()
        tc2.start()
        tc1.join(timeout=15)
        tc2.join(timeout=15)
        assert sorted(close_statuses) == [200, 409], close_statuses

        # 3. 兩個獨立 worker 同時為已封季角色產生報告（時間不早於封季時間）→ 不報錯、只留 1 個版本（version=1）
        barrier_w = threading.Barrier(2, timeout=10)
        w_errors: list[Exception] = []
        t_after_close = datetime.now(timezone.utc) + timedelta(minutes=1)

        def _run_w() -> None:
            try:
                barrier_w.wait()
                run_worker_once(
                    SessionLocal,
                    now=t_after_close,
                    max_jobs=10,
                    lock_timeout_ms=5000,
                )
            except Exception as exc:
                w_errors.append(exc)

        tw1 = threading.Thread(target=_run_w)
        tw2 = threading.Thread(target=_run_w)
        tw1.start()
        tw2.start()
        tw1.join(timeout=20)
        tw2.join(timeout=20)
        assert not w_errors, w_errors

        with SessionLocal() as s:
            sums = s.execute(
                select(LifeSeasonSummary).where(LifeSeasonSummary.character_id == char_id)
            ).scalars().all()
            assert len(sums) == 1 and sums[0].version == 1
    finally:
        if prev_override is not None:
            app.dependency_overrides[get_db] = prev_override
        else:
            app.dependency_overrides.pop(get_db, None)
        _cleanup_bl14_league(db_engine, league_id)


# ---------------------------------------------------------------------------
# F. 審查修正補強測試：細節 1/2/3/8/12、獨立判斷 a、三種擋住、四種例外、冪等與新季隔離
# ---------------------------------------------------------------------------

def test_template_match_ref_percentiles_grouped_by_data_season() -> None:
    """細節 8（SPEC §15.2 #3）：參照球員百分位依「同一資料季、同一類型」各自計算，不跨季混算。"""
    init_a = _spec_city_attrs()

    def _mk_bat(h: int, hr: int, so: int, bb: int, sb: int, pos: tuple[str, ...] = ("CF",)):
        return BatterSeasonMetrics(pa=40, ab=40 - bb, h=h, b2=0, b3=0, hr=hr, so=so, bb=bb, sb=sb, positions=pos)

    # 12 名同季玩家：玩家在四維皆為第 1 名（全 1.0，但為避免擴池差異，僅用 base 池）
    peers = [
        PeerSample(sample_id=i, batter=_mk_bat(5 + i, i % 4, 15 - i, 2 + i, i))
        for i in range(1, 13)
    ]
    # 玩家本人：四維中上，接觸高、長打中、選球高、盜壘中
    player = _mk_bat(14, 2, 6, 11, 5, pos=("SS",))

    # 資料季 2024（低進攻年代，10 名 base 參照球員）：ref_id=1010 在 2024 季內四維皆為高分（同季百分位≈1.0）
    refs_2024 = [
        RefPlayerCandidate(
            ref_id=1000 + i,
            source="synth_hist",
            pool_tier="base",
            data_season="2024",
            player_type="batter",
            batter=_mk_bat(4 + i, i // 3, 20 - i, 1 + i, i // 2, pos=("SS",)),
            positions=("SS",),
        )
        for i in range(1, 11)
    ]
    # 資料季 2025（高進攻年代，10 名 base 參照球員）：所有數值全面高於 2024
    # 其中 ref_id=2001 在 2025 季內四維皆為最低（同季百分位=0.0），但原始數值仍比 2024 最高者高；
    # 若跨季混算，ref_id=1010 會被壓到中低百分位，與分季計算結果截然不同。
    refs_2025 = [
        RefPlayerCandidate(
            ref_id=2000 + i,
            source="synth_hist",
            pool_tier="base",
            data_season="2025",
            player_type="batter",
            batter=_mk_bat(20 + i, 5 + i, 10 - (i // 2), 12 + i, 10 + i, pos=("CF",)),
            positions=("CF",),
        )
        for i in range(1, 11)
    ]
    # 資料季 2023 僅 5 名（< 10）：該季所有維度百分位必為 None，絕不可被選中
    refs_2023_small = [
        RefPlayerCandidate(
            ref_id=3000 + i,
            source="synth_hist",
            pool_tier="base",
            data_season="2023",
            player_type="batter",
            batter=player,
            positions=("SS",),
        )
        for i in range(1, 6)
    ]

    # 1. 只有 5 名的 2023 季不可被選中
    res_only_small = match_player_template_side(
        side="batter",
        player_sample_id=900,
        player_batter=player,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=init_a,
        peers=peers,
        ref_players=refs_2023_small,
    )
    assert res_only_small.outcome == "season_facts_only" and res_only_small.ref_player_id is None

    # 2. 驗證 2024 的頂級樣本 ref_id=1010 在合併 2024+2025 後仍保有 2024 同季的完整高百分位（不會被 2025 稀釋）
    player_top = _mk_bat(17, 3, 2, 14, 12, pos=("SS",))
    res_2024_only = match_player_template_side(
        side="batter",
        player_sample_id=901,
        player_batter=player_top,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=init_a,
        peers=peers,
        ref_players=refs_2024,
    )
    res_multi = match_player_template_side(
        side="batter",
        player_sample_id=901,
        player_batter=player_top,
        player_pitcher=None,
        initial_attrs=init_a,
        final_attrs=init_a,
        peers=peers,
        ref_players=[*refs_2024, *refs_2025, *refs_2023_small],
    )
    assert res_2024_only.outcome == "matched" and res_2024_only.ref_player_id == 1010
    # 合併 2025（守 CF）與 2024（ref_id=1010 守 SS）後，因各自同季計算百分位，ref_id=1010 同分守位重疊 SS 仍勝出且相似度完全相同！
    assert res_multi.outcome == "matched"
    assert res_multi.ref_player_id == 1010
    assert res_multi.ref_data_season == "2024"
    assert res_multi.similarity == res_2024_only.similarity


def test_season_close_each_blocker_and_unscanned_void_cancelled(
    db_session, client, monkeypatch
) -> None:
    """分別驗證封季三類主要擋住條件（reopened_games、open_jobs、lagging_characters）
    與細節 1（已定稿改作廢 void 或取消 cancelled 尚未掃描時皆須擋住封季，未追蹤的 scheduled→void 不誤擋）。"""
    w = _setup_world(db_session, slug="close-blockers")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])
    adm_h = auth_headers(w["admin"])
    sid = w["season"].id

    char_a = _make_character(db_session, league_id=w["league"].id, season_id=sid, player_id=w["player_a"].id)
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="BLK-G1", status="final")
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 6), code="BLK-G2", status="final")
    # 從未定稿追蹤過的比賽直接設 void → 不應誤擋
    _make_game(db_session, world=w, game_date=date(2026, 4, 7), code="BLK-NEVER-FINAL", status="void")
    make_batting_stat_line(db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    make_batting_stat_line(db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=3, h=1)
    db_session.commit()

    # 先跑 worker 結算完成，確認目前 can_close=True
    t1 = _taipei_utc(2026, 4, 8, 12, 0)
    run_worker_once_in_session(db_session, now=t1)
    db_session.commit()
    chk_clean = client.get(f"/api/v1/life/admin/seasons/{sid}/close-check", headers=adm_h).json()
    assert chk_clean["can_close"] is True and chk_clean["blockers"] == []

    # 1. 單獨觸發 reopened_games
    g1.status = "reopened"
    db_session.commit()
    r_reop = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "測重開擋住", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "blk-reop"},
    )
    assert r_reop.status_code == 409 and r_reop.json()["code"] == "season_close_blocked"
    assert [b["code"] for b in r_reop.json()["check"]["blockers"]] == ["reopened_games"]
    g1.status = "final"
    db_session.commit()

    # 2. 單獨觸發 open_jobs（pending / running）
    j_open = LifeJob(
        league_id=w["league"].id,
        season_id=sid,
        event_type="reconcile",
        data_version=0,
        source_fingerprint="blk-open-job",
        state="running",
        attempts=1,
        next_run_at=t1,
    )
    db_session.add(j_open)
    db_session.commit()
    r_job = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "測執行中工作擋住", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "blk-open"},
    )
    assert r_job.status_code == 409 and r_job.json()["code"] == "season_close_blocked"
    assert [b["code"] for b in r_job.json()["check"]["blockers"]] == ["open_jobs"]
    j_open.state = "done"
    db_session.commit()

    # 3. 單獨觸發 lagging_characters
    char_a.version += 1
    db_session.commit()
    r_lag = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "測角色落後擋住", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "blk-lag"},
    )
    assert r_lag.status_code == 409 and r_lag.json()["code"] == "season_close_blocked"
    assert [b["code"] for b in r_lag.json()["check"]["blockers"]] == ["lagging_characters"]
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=5))
    db_session.commit()

    # 4. 細節 1：已結算的比賽改 void 或 cancelled 但尚未掃描 → 必被 unsettled_final_games 擋住！
    g1.status = "void"
    g1.data_version += 1
    g2.status = "cancelled"
    g2.data_version += 1
    db_session.commit()
    r_vc = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "測作廢與取消未掃描擋住", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "blk-vc"},
    )
    assert r_vc.status_code == 409 and r_vc.json()["code"] == "season_close_blocked"
    vc_blockers = {b["code"]: b["ids"] for b in r_vc.json()["check"]["blockers"]}
    assert "unsettled_final_games" in vc_blockers
    assert set(vc_blockers["unsettled_final_games"]) == {g1.id, g2.id}

    # worker 掃描並同步作廢／取消後解除擋住
    run_worker_once_in_session(db_session, now=t1 + timedelta(minutes=10))
    db_session.commit()
    chk_after = client.get(f"/api/v1/life/admin/seasons/{sid}/close-check", headers=adm_h).json()
    assert chk_after["can_close"] is True and chk_after["blockers"] == []


def test_season_close_all_four_exceptions_unfinished_details_and_closed_reason(
    db_session, client, monkeypatch
) -> None:
    """驗證四種例外（unfinished_games、failed_jobs、needs_review_jobs、draft_characters）逐項確認、
    獨立判斷 a（close-check 附未完成比賽公開賽程明細與已封季後之 closed_reason，且草稿不含姓名）。"""
    w = _setup_world(db_session, slug="close-excs")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])
    adm_h = auth_headers(w["admin"])
    sid = w["season"].id

    _make_character(db_session, league_id=w["league"].id, season_id=sid, player_id=w["player_b"].id, status="draft")
    g_sched = _make_game(
        db_session, world=w, game_date=date(2026, 4, 21), code="EXC-S", status="scheduled", data_version=0
    )
    g_post = _make_game(
        db_session, world=w, game_date=date(2026, 4, 20), code="EXC-P", status="postponed", data_version=0
    )
    t1 = _taipei_utc(2026, 4, 15, 12, 0)
    db_session.add_all(
        [
            LifeJob(
                league_id=w["league"].id,
                season_id=sid,
                event_type="reconcile",
                data_version=0,
                source_fingerprint="exc-fail",
                state="failed",
                attempts=3,
                last_error_code="db_transient",
                next_run_at=t1,
            ),
            LifeJob(
                league_id=w["league"].id,
                season_id=sid,
                event_type="reconcile",
                data_version=0,
                source_fingerprint="exc-review",
                state="needs_review",
                attempts=1,
                last_error_code="data_incomplete",
                next_run_at=t1,
            ),
        ]
    )
    db_session.commit()

    r_chk = client.get(f"/api/v1/life/admin/seasons/{sid}/close-check", headers=adm_h)
    assert r_chk.status_code == 200
    assert w["player_b"].name not in r_chk.text  # 草稿不可含球員姓名
    chk = r_chk.json()
    assert chk["can_close"] is True
    assert chk["already_closed"] is False and chk["closed_reason"] is None
    assert {e["code"]: e["count"] for e in chk["exceptions"]} == {
        "unfinished_games": 2,
        "failed_jobs": 1,
        "needs_review_jobs": 1,
        "draft_characters": 1,
    }
    # 獨立判斷 a：未完成比賽公開賽程明細（依 game_date, game_id 排序，含 data_version）
    assert chk["unfinished_games"] == [
        {
            "game_id": g_post.id,
            "game_date": "2026-04-20",
            "home_team_name": w["home"].name,
            "away_team_name": w["away"].name,
            "status": "postponed",
            "data_version": 0,
        },
        {
            "game_id": g_sched.id,
            "game_date": "2026-04-21",
            "home_team_name": w["home"].name,
            "away_team_name": w["away"].name,
            "status": "scheduled",
            "data_version": 0,
        },
    ]

    # T42 修正 1：已輸入部分計分資料（data_version > 0）但尚未定稿的比賽，close-check 帶出 data_version 供前端顯示「進行中」
    g_sched.data_version = 2
    db_session.commit()
    r_chk_dv = client.get(f"/api/v1/life/admin/seasons/{sid}/close-check", headers=adm_h)
    assert r_chk_dv.status_code == 200
    assert r_chk_dv.json()["unfinished_games"][1]["data_version"] == 2
    g_sched.data_version = 0
    db_session.commit()

    # 例外清單為空、少一項、數量不對 → 皆回 409 close_check_stale
    for idx, bad_excs in enumerate(
        [
            [],
            [
                {"code": "unfinished_games", "count": 2},
                {"code": "failed_jobs", "count": 1},
                {"code": "needs_review_jobs", "count": 1},
            ],
            [
                {"code": "unfinished_games", "count": 1},
                {"code": "failed_jobs", "count": 1},
                {"code": "needs_review_jobs", "count": 1},
                {"code": "draft_characters", "count": 1},
            ],
        ]
    ):
        r_bad = client.post(
            f"/api/v1/life/admin/seasons/{sid}/close",
            json={"reason": "例外不符", "accepted_exceptions": bad_excs},
            headers={**adm_h, "Idempotency-Key": f"exc-bad-{idx}"},
        )
        assert r_bad.status_code == 409 and r_bad.json()["code"] == "close_check_stale"

    # 四項例外全數精準確認 → 200 封季成功
    close_reason = "春季雨延兩場決定提前封季"
    r_ok = client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={
            "reason": close_reason,
            "accepted_exceptions": [
                {"code": "unfinished_games", "count": 2},
                {"code": "failed_jobs", "count": 1},
                {"code": "needs_review_jobs", "count": 1},
                {"code": "draft_characters", "count": 1},
            ],
        },
        headers={**adm_h, "Idempotency-Key": "exc-ok"},
    )
    assert r_ok.status_code == 200, r_ok.text

    # 獨立判斷 a：已封季後再查 close-check，回傳 already_closed=True、closed_at 與 closed_reason
    chk_closed = client.get(f"/api/v1/life/admin/seasons/{sid}/close-check", headers=adm_h).json()
    assert chk_closed["already_closed"] is True
    assert chk_closed["can_close"] is False
    assert chk_closed["closed_at"] is not None
    assert chk_closed["closed_reason"] == close_reason


def test_season_close_idempotency_validation_and_unbound_characters(
    db_session, client, monkeypatch
) -> None:
    """驗證封季輸入檢核（422、200 字元鍵上限）、冪等重送／衝突／已封季、以及未綁定玩家 GET /characters 回 200 空清單。"""
    w = _setup_world(db_session, slug="close-idem")
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])
    adm_h = auth_headers(w["admin"])
    sid = w["season"].id

    # 細節 12：未綁定球員帳號查 GET /life/characters 回 200 {"items": []}
    unbound = make_user(db_session, email="unbound-bl14@bl14.invalid", role="user", league_id=w["league"].id)
    db_session.commit()
    r_unbound = client.get("/api/v1/life/characters", headers=auth_headers(unbound))
    assert r_unbound.status_code == 200 and r_unbound.json() == {"items": []}

    # 缺 Idempotency-Key、201 字元鍵、空白原因、未知代碼、count=0 → 皆回 422
    url = f"/api/v1/life/admin/seasons/{sid}/close"
    assert client.post(url, json={"reason": "ok", "accepted_exceptions": []}, headers=adm_h).status_code == 422
    assert client.post(
        url,
        json={"reason": "ok", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "k" * 201},
    ).status_code == 422
    assert client.post(
        url,
        json={"reason": "   ", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "k-blank"},
    ).status_code == 422
    assert client.post(
        url,
        json={"reason": "ok", "accepted_exceptions": [{"code": "unknown_code", "count": 1}]},
        headers={**adm_h, "Idempotency-Key": "k-unk"},
    ).status_code == 422
    assert client.post(
        url,
        json={"reason": "ok", "accepted_exceptions": [{"code": "draft_characters", "count": 0}]},
        headers={**adm_h, "Idempotency-Key": "k-zero"},
    ).status_code == 422

    # 129 字元鍵（<= 200）可正常封季
    long_key = "k" * 129
    r1 = client.post(
        url,
        json={"reason": "正常封季", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": long_key},
    )
    assert r1.status_code == 200, r1.text
    # 同鍵同內容重送 → 200 同 closure_id
    r2 = client.post(
        url,
        json={"reason": "正常封季", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": long_key},
    )
    assert r2.status_code == 200 and r2.json()["closure_id"] == r1.json()["closure_id"]
    # 同鍵不同內容 → 409 idempotency_conflict
    r3 = client.post(
        url,
        json={"reason": "改了原因", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": long_key},
    )
    assert r3.status_code == 409 and r3.json()["code"] == "idempotency_conflict"
    # 新鍵重封 → 409 season_already_closed
    r4 = client.post(
        url,
        json={"reason": "正常封季", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "k-new-after-close"},
    )
    assert r4.status_code == 409 and r4.json()["code"] == "season_already_closed"


def test_summary_no_duplicate_version_on_data_version_bump_and_full_replay_and_opponents(
    db_session, client, monkeypatch
) -> None:
    """細節 2（只改 data_version 不產新報告版）、細節 3（清空衍生表後全季重跑含徽章不多出報告版，
    報告以比賽日為準不含 awarded_at）與獨立判斷 a（曲線／重要場次／徽章／MVP 附本人出賽對手隊名）。"""
    w = _setup_world(
        db_session,
        slug="sum-nodup",
        capabilities={**_ALL_TIME_CAPS, "game_mvp": "complete"},
    )
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])
    adm_h = auth_headers(w["admin"])
    usr_h = auth_headers(w["user_a"])
    sid = w["season"].id

    char_a = _make_character(db_session, league_id=w["league"].id, season_id=sid, player_id=w["player_a"].id)
    # 賽前選挑戰 → 達成拿挑戰章＋首安里程碑章＋MVP
    db_session.add(
        LifeChallengeChoice(
            league_id=w["league"].id,
            character_id=char_a.id,
            target_code=ChallengeTarget.HIT.value,
            selected_at=_taipei_utc(2026, 4, 4, 10, 0),
            idempotency_key="nodup-ch-1",
        )
    )
    g1 = _make_game(
        db_session, world=w, game_date=date(2026, 4, 5), start_time=time(14, 0), code="ND-G1", status="final"
    )
    bl1 = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=2
    )
    g1.mvp_roster_id = db_session.get(GameLineup, bl1.lineup_id).roster_id
    db_session.commit()

    t1 = _taipei_utc(2026, 4, 6, 12, 0)
    run_worker_once_in_session(db_session, now=t1)
    db_session.commit()

    # 封季並跑 worker 產生 v1 報告
    assert client.post(
        f"/api/v1/life/admin/seasons/{sid}/close",
        json={"reason": "驗證報告版本不重複", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "nodup-close"},
    ).status_code == 200
    t2 = datetime.now(timezone.utc) + timedelta(minutes=1)
    run_worker_once_in_session(db_session, now=t2)

    s1_row = db_session.execute(
        select(LifeSeasonSummary).where(LifeSeasonSummary.character_id == char_a.id)
    ).scalar_one()
    assert s1_row.version == 1
    # 細節 3：報告內容 JSON 不含 awarded_at
    for b in s1_row.content["highlights"]["milestone_badges"] + s1_row.content["highlights"]["challenge_badges"]:
        assert "awarded_at" not in b and b["game_date"] == "2026-04-05"

    # 獨立判斷 a：API 回應曲線、重要場次、MVP、里程碑與挑戰章皆帶正確對手隊名
    s1_api = client.get(f"/api/v1/life/characters/{char_a.id}/summary", headers=usr_h).json()
    assert s1_api["curve"][0]["opponent"] == w["away"].name
    assert s1_api["highlights"]["top_growth_games"][0]["opponent"] == w["away"].name
    assert s1_api["highlights"]["mvp_games"][0]["opponent"] == w["away"].name
    assert s1_api["highlights"]["milestone_badges"][0]["opponent"] == w["away"].name
    assert s1_api["highlights"]["milestone_badges"][0]["awarded_at"] is None
    assert s1_api["highlights"]["challenge_badges"][0]["opponent"] == w["away"].name
    assert s1_api["highlights"]["challenge_badges"][0]["awarded_at"] is None

    # 細節 2：只遞增比賽 data_version（成績完全不變）→ worker 重算後不得產生新報告版本！
    g1.data_version += 1
    db_session.flush()
    run_worker_once_in_session(db_session, now=t2 + timedelta(minutes=5))
    vers_after_bump = db_session.execute(
        select(LifeSeasonSummary.version).where(LifeSeasonSummary.character_id == char_a.id)
    ).scalars().all()
    assert vers_after_bump == [1]

    # 細節 3：清空 8 張衍生表後在更晚的時間全季重跑（新徽章 awarded_at 不同）→ 仍不得多出報告版本！
    assert_incremental_matches_full_replay(
        db_session,
        league_id=w["league"].id,
        now=t2 + timedelta(hours=3),
        character_ids=[char_a.id],
    )
    vers_after_replay = db_session.execute(
        select(LifeSeasonSummary.version).where(LifeSeasonSummary.character_id == char_a.id)
    ).scalars().all()
    assert vers_after_replay == [1]


def test_post_close_revisions_do_not_affect_new_season_explicit(
    db_session, client, monkeypatch
) -> None:
    """獨立驗證：舊季封季後依序改判、作廢、補登，舊季報告遞增版本，新季角色屬性／卡片／徽章／挑戰逐位不變。"""
    w = _setup_world(db_session, slug="post-close-iso", capabilities=dict(_ALL_TIME_CAPS))
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])
    adm_h = auth_headers(w["admin"])

    char_s1 = _make_character(db_session, league_id=w["league"].id, season_id=w["season"].id, player_id=w["player_a"].id)
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), start_time=time(14, 0), code="ISO-S1-1")
    bl1 = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=2
    )
    g2 = _make_game(db_session, world=w, game_date=date(2026, 4, 6), start_time=time(14, 0), code="ISO-S1-2")
    make_batting_stat_line(
        db_session, game=g2, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=1
    )
    db_session.commit()

    t1 = _taipei_utc(2026, 4, 7, 12, 0)
    run_worker_once_in_session(db_session, now=t1)
    db_session.commit()

    assert client.post(
        f"/api/v1/life/admin/seasons/{w['season'].id}/close",
        json={"reason": "舊季封季", "accepted_exceptions": []},
        headers={**adm_h, "Idempotency-Key": "iso-close"},
    ).status_code == 200
    t2 = datetime.now(timezone.utc) + timedelta(minutes=1)
    run_worker_once_in_session(db_session, now=t2)

    # 開新季並建立新角色＋選挑戰＋完賽結算
    w["season"].is_current = False
    season2 = Season(league_id=w["league"].id, year=2026, name="2026 秋季隔離測試", is_current=True)
    db_session.add(season2)
    db_session.flush()
    char_s2 = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=season2.id,
        player_id=w["player_a"].id,
        activated_at=_taipei_utc(2026, 8, 1, 9, 0),
    )
    db_session.add(
        LifeChallengeChoice(
            league_id=w["league"].id,
            character_id=char_s2.id,
            target_code=ChallengeTarget.HIT.value,
            selected_at=_taipei_utc(2026, 8, 2, 9, 0),
            idempotency_key="iso-s2-ch",
        )
    )
    g_s2 = _make_game(
        db_session, world=w, season=season2, game_date=date(2026, 8, 5), start_time=time(14, 0), code="ISO-S2-1"
    )
    make_batting_stat_line(
        db_session, game=g_s2, season=season2, team=w["home"], player=w["player_a"], ab=4, h=2
    )
    t3 = t2 + timedelta(hours=1)
    run_worker_once_in_session(db_session, now=t3)

    def _s2_snapshot() -> dict[str, Any]:
        db_session.expire_all()
        st = db_session.get(LifeCharacterState, char_s2.id)
        cards = [
            (c.game_id, c.result_hash)
            for c in db_session.execute(
                select(LifeGameResult).where(LifeGameResult.character_id == char_s2.id).order_by(LifeGameResult.game_id)
            ).scalars().all()
        ]
        badges = [
            (b.badge_code, b.game_id)
            for b in db_session.execute(
                select(LifeBadge)
                .where(LifeBadge.character_id == char_s2.id, LifeBadge.superseded_at.is_(None))
                .order_by(LifeBadge.badge_code)
            ).scalars().all()
        ]
        chs = [
            (r.choice_id, r.status, r.game_id, r.result_hash)
            for r in db_session.execute(
                select(LifeChallengeResult)
                .where(LifeChallengeResult.character_id == char_s2.id)
                .order_by(LifeChallengeResult.choice_id)
            ).scalars().all()
        ]
        return {"attrs": dict(st.current_attributes), "cards": cards, "badges": badges, "challenges": chs}

    snap_before = _s2_snapshot()

    # 動作 1：舊季改判 g1（2 安改 3 安）→ 舊季 v2，新季不變
    bl1.h = 3
    g1.data_version += 1
    db_session.flush()
    run_worker_once_in_session(db_session, now=t3 + timedelta(minutes=10))
    assert _s2_snapshot() == snap_before

    # 動作 2：舊季作廢 g2 → 舊季 v3，新季不變
    g2.status = "void"
    g2.data_version += 1
    db_session.flush()
    run_worker_once_in_session(db_session, now=t3 + timedelta(minutes=20))
    assert _s2_snapshot() == snap_before

    # 動作 3：舊季補登 g3 → 舊季 v4，新季不變
    g3 = _make_game(db_session, world=w, game_date=date(2026, 4, 8), start_time=time(14, 0), code="ISO-S1-3")
    make_batting_stat_line(
        db_session, game=g3, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=1
    )
    db_session.flush()
    run_worker_once_in_session(db_session, now=t3 + timedelta(minutes=30))
    assert _s2_snapshot() == snap_before

    s1_vers = db_session.execute(
        select(LifeSeasonSummary.version)
        .where(LifeSeasonSummary.character_id == char_s1.id)
        .order_by(LifeSeasonSummary.version.asc())
    ).scalars().all()
    assert s1_vers == [1, 2, 3, 4]


def test_evidence_stats_by_side_pure_batter_sta_outfielder_arm_def_and_zero_pitching(
    db_session, client, monkeypatch
) -> None:
    """BL14a 審查 1 補充小修：
    1. 純打者 STA 成長：只列 games_appeared（及有記錄且 >0 的 batting.sh/sf），絕不出現 pitching.outs。
    2. 外野手 ARM 成長：打者 track 絕不出現 pitching.so 或 batting.position_codes；無對應數字依據時回空陣列。
    3. DEF 成長：絕不以失誤 batting.e 作為守備成長依據。
    4. 零投球場次：即使在投手 track（pitching_appearances=0），也不列任何 pitching.* 或 pitching_appearances。
    5. 實際有投球之投手 track：STA 列 pitching.outs、pitching_appearances，ARM 列 pitching.so，不列打擊欄位。
    6. 端到端驗證純打者完賽封季後的 GET /summary 回應 evidence_stats 不含 pitching.*。
    """
    init_a = _spec_city_attrs()

    # 白名單覆蓋檢查：BATTER_EVIDENCE_STATS 與 PITCHER_EVIDENCE_STATS 的所有代碼皆在 ALL_EVIDENCE_STAT_CODES 中
    import app.life.template_match as tm_mod

    assert not hasattr(tm_mod, "ATTR_EVIDENCE_STATS")
    all_configured = {
        code
        for mapping in (BATTER_EVIDENCE_STATS, PITCHER_EVIDENCE_STATS)
        for codes in mapping.values()
        for code in codes
    }
    assert all_configured == set(ALL_EVIDENCE_STAT_CODES)
    assert "pitching.bb" not in all_configured and "pitching.h" not in all_configured
    assert PITCHER_EVIDENCE_STATS["CTL"] == ("pitching.bf",)

    # 1a. 純打者 STA + CON 成長（零投球，試辦預設開關未記犧牲打）
    batter_obs_default = {
        "games_appeared": 5,
        "pitching_appearances": 0,
        "batting.pa": 20,
        "batting.ab": 18,
        "batting.h": 7,
        "batting.sh": None,
        "batting.sf": None,
        "pitching.outs": 0,
        "pitching.so": 0,
    }
    res_bat_sta = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "STA": 36, "CON": 46},
        side="batter",
        not_recorded=("batting.sh", "batting.sf"),
        observed_values=batter_obs_default,
    )
    assert res_bat_sta.style_code == "growth_sta_con"
    assert res_bat_sta.evidence_stats == ("games_appeared", "batting.h", "batting.ab")
    assert all(not k.startswith("pitching.") and k != "pitching_appearances" for k in res_bat_sta.evidence_stats)

    # 1b. 純打者 STA 成長（開啟犧牲打，sh=2、sf=0 → 只列 games_appeared 與 batting.sh，不列 0 值的 batting.sf）
    res_bat_sac = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "STA": 35},
        side="batter",
        not_recorded=(),
        observed_values={**batter_obs_default, "batting.sh": 2, "batting.sf": 0},
    )
    assert res_bat_sac.style_code == "growth_sta"
    assert res_bat_sac.evidence_stats == ("games_appeared", "batting.sh")

    # 2. 外野手 ARM 成長（打者 track、零投球）→ 絕不列 pitching.so 或 batting.position_codes
    res_of_arm_only = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "ARM": 34},
        side="batter",
        not_recorded=(),
        observed_values={**batter_obs_default, "pitching.so": 5},
    )
    assert res_of_arm_only.style_code == "growth_arm"
    assert res_of_arm_only.evidence_stats == ()

    res_of_arm_con = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "ARM": 35, "CON": 45},
        side="batter",
        not_recorded=(),
        observed_values=batter_obs_default,
    )
    assert res_of_arm_con.style_code == "growth_arm_con"
    assert res_of_arm_con.evidence_stats == ("batting.h", "batting.ab")

    # 3. DEF 成長（即使有記個人失誤且 e=3，絕不以失誤佐證守備成長）
    res_def = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "DEF": 35},
        side="batter",
        not_recorded=(),
        observed_values={**batter_obs_default, "batting.e": 3},
    )
    assert res_def.style_code == "growth_def"
    assert res_def.evidence_stats == ()

    # 4. 零投球場次：即使在投手 track（pitching_appearances == 0），所有投球欄位皆不列
    res_zero_pit = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "STA": 35, "ARM": 33},
        side="pitcher",
        not_recorded=(),
        observed_values={
            "games_appeared": 3,
            "pitching_appearances": 0,
            "pitching.outs": 0,
            "pitching.so": 0,
            "batting.pa": 10,
            "batting.h": 4,
        },
    )
    assert res_zero_pit.style_code == "growth_sta_arm"
    assert res_zero_pit.evidence_stats == ()

    # 5. 實際有投球之投手 track：STA + ARM 列出 pitching.outs、pitching_appearances、pitching.so（不含打擊欄位）
    res_pit = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "STA": 38, "ARM": 35},
        side="pitcher",
        not_recorded=(),
        observed_values={
            "games_appeared": 4,
            "pitching_appearances": 4,
            "pitching.outs": 21,
            "pitching.so": 9,
            "batting.pa": 12,
            "batting.h": 4,
        },
    )
    assert res_pit.style_code == "growth_sta_arm"
    assert res_pit.evidence_stats == ("pitching.outs", "pitching_appearances", "pitching.so")

    # 5b. 投手 CTL 成長：只列 pitching.bf（絕不列語意相反的 pitching.bb / pitching.h）；若 pitching.bf 未記錄則為空
    res_pit_ctl = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "CTL": 36},
        side="pitcher",
        not_recorded=(),
        observed_values={
            "pitching_appearances": 4,
            "pitching.bf": 45,
            "pitching.bb": 6,
            "pitching.h": 9,
        },
    )
    assert res_pit_ctl.style_code == "growth_ctl"
    assert res_pit_ctl.evidence_stats == ("pitching.bf",)

    res_pit_ctl_unrec = derive_original_style(
        initial_attrs=init_a,
        final_attrs={**init_a, "CTL": 36},
        side="pitcher",
        not_recorded=("pitching.bf",),
        observed_values={
            "pitching_appearances": 4,
            "pitching.bf": None,
            "pitching.bb": 6,
            "pitching.h": 9,
        },
    )
    assert res_pit_ctl_unrec.style_code == "growth_ctl"
    assert res_pit_ctl_unrec.evidence_stats == ()

    # 6. 端到端實測：純打者（試辦預設＋開啟 MVP）完賽封季，GET /summary 裡 STA 成長不帶 pitching.outs
    w = _setup_world(db_session, slug="ev-pure-batter", capabilities={"game_mvp": "complete"})
    _enable_life_env(monkeypatch, enabled=True, pilot_ids=[w["league"].id])
    char_a = _make_character(
        db_session,
        league_id=w["league"].id,
        season_id=w["season"].id,
        player_id=w["player_a"].id,
        lineage=LineageCode.BATTER.value,
    )
    g1 = _make_game(db_session, world=w, game_date=date(2026, 4, 5), code="EV-G1", status="final")
    bl1 = make_batting_stat_line(
        db_session, game=g1, season=w["season"], team=w["home"], player=w["player_a"], ab=4, h=2
    )
    g1.mvp_roster_id = db_session.get(GameLineup, bl1.lineup_id).roster_id
    db_session.commit()

    run_worker_once_in_session(db_session, now=_taipei_utc(2026, 4, 6, 12, 0))
    db_session.commit()
    assert client.post(
        f"/api/v1/life/admin/seasons/{w['season'].id}/close",
        json={"reason": "純打者依據測試封季", "accepted_exceptions": []},
        headers={**auth_headers(w["admin"]), "Idempotency-Key": "ev-close-1"},
    ).status_code == 200
    run_worker_once_in_session(db_session, now=datetime.now(timezone.utc) + timedelta(minutes=1))

    body = client.get(f"/api/v1/life/characters/{char_a.id}/summary", headers=auth_headers(w["user_a"])).json()
    track = body["style"]["tracks"][0]
    assert track["side"] == "batter"
    assert "STA" in track["top_growth_attributes"]
    assert "games_appeared" in track["evidence_stats"]
    assert all(not k.startswith("pitching.") and k != "pitching_appearances" for k in track["evidence_stats"])
