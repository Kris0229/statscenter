"""BL09 R1 計算引擎測試（SPEC §2.2–§2.5、§3.2–§3.5、§13.1、§15.1、§17.1 G01–G03；設計文件 §4）。

全部為純記憶體計算測試（僅 BL04 整合測試可透過聚合層與 fixtures/life/bl04_dataset.json 驗證），
嚴格覆蓋 BL09 全部 15 項驗收條件：
1. §13.1／§15.1／§17.1 G01 規格算例：CON 42 → 45.51，改判 1 安後 42 → 44.47；重算兩次逐位元相同。
2. §15.1 事件表每一列與單場上限（含長打取最高兩筆且另計安打）。
3. §17.1 G02 階梯邊界（59.99 / 60 / 79.99 / 80）與跨階於下一場生效。
4. 上限（二刀流 85、其餘 99）與截斷標示。
5. 一致性五場觀察窗（含 SPD 82：0–1 → 0.3、2–3 → 1.0、4–5 → 1.5；STA 出賽即命中；不可觀測 DEF 維持 1.0）。
6. 犧牲打獎勵 CON／STA、不降他項、輸球照給。
7. §17.1 G03 缺賽退化與地板（兩場不扣、三場起扣、未知中斷、回歸清零、42/60/51.20 → 51.00、開關關閉永不扣）。
8. 趨勢試算（只輸出候選，開關前後屬性完全一致）。
9. 創角生效時間（同日與之前不計成長但輸出明細、隔日起計；有可信開賽時間時比時分）。
10. 能力開關非 complete 時跳過事件並標示 `league_not_recorded`，不視為失敗。
11. 成長明細完整性、規則代碼 `R1`、參數版本與 JSON 序列化／反序列化。
12. 輸出僅含代碼與數字、不含任何貶損文案；引擎不 import models/api。
13. 驗證 `fixtures/life/bl04_dataset.json` 中由 BL08 標記為留待 BL09 的全部成長旗標，
    並明列仍留待 BL05／BL13／BL14 之旗標。
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app.life.aggregation import (
    AppearanceBasis,
    AppearanceStatus,
    BattingAggregate,
    GameSortKey,
    OfficialScore,
    PitchingAggregate,
    PlayerGameAggregate,
    TeamResult,
    aggregate_season_games,
)
from app.life.capabilities import (
    DEFAULT_PILOT_CAPABILITIES,
    CapabilityState,
    LeagueCapabilities,
)
from app.life.engine import (
    CharacterSnapshot,
    EventCode,
    EventSkipReason,
    GrowthSkipReason,
    RookiePhase,
    simulate_character_season,
)
from app.life.r1_params import (
    ALL_ATTRIBUTES,
    DEFAULT_R1_PARAMS,
    R1_PARAMS_VERSION,
    R1_RULESET_CODE,
    AttributeCode,
    LineageCode,
    R1Params,
)
from app.models import Player, Position, Season, Team
from tests.conftest import auth_headers, make_league, make_user
from tests.test_life_aggregation import _seed_game_via_api

REPO_ROOT = Path(__file__).resolve().parents[2]
FIXTURE_DATASET_PATH = REPO_ROOT / "fixtures" / "life" / "bl04_dataset.json"

ALL_COMPLETE_CAPABILITIES = LeagueCapabilities(
    batting_core=CapabilityState.COMPLETE,
    pitching_core=CapabilityState.COMPLETE,
    official_score_innings=CapabilityState.COMPLETE,
    batting_extra_base=CapabilityState.COMPLETE,
    batting_rbi=CapabilityState.COMPLETE,
    batting_steals=CapabilityState.COMPLETE,
    batting_sacrifices=CapabilityState.COMPLETE,
    batting_bb_separate=CapabilityState.COMPLETE,
    player_fielding_errors=CapabilityState.COMPLETE,
    outfield_appearance=CapabilityState.COMPLETE,
    pitching_bf_control=CapabilityState.COMPLETE,
    game_mvp=CapabilityState.COMPLETE,
    reliable_start_time=CapabilityState.COMPLETE,
    reliable_doubleheader_order=CapabilityState.COMPLETE,
    game_available_roster=CapabilityState.COMPLETE,
    season_frozen_dates=CapabilityState.COMPLETE,
    accept_indirect_pinch_run=CapabilityState.COMPLETE,
)

# ---------------------------------------------------------------------------
# BL04 dataset.json 中仍留待 BL05 / BL13 / BL14 / 核心驗證的旗標（BL09 不驗）
# ---------------------------------------------------------------------------
STILL_DEFERRED_BEYOND_BL09: dict[str, set[str]] = {
    "BL04-A1": {"validation_ok", "error_check_skipped"},  # 核心完賽驗證
    "BL04-A2": {"validation_ok"},  # 核心完賽驗證
    "BL04-A3": {"validation_ok", "forced_finalized"},  # 核心完賽驗證
    "BL04-B1": {
        "finalized_at_usable_as_start_time",  # BL08/BL13 時間基準政策（引擎只讀 game_date/start_time）
        "challenge_auto_award_allowed",  # BL13 挑戰授章
    },
    "BL04-B2": {"challenge_auto_award_allowed"},  # BL13 挑戰授章
    "BL04-C1": {
        "challenge_auto_award_allowed",  # BL13 挑戰授章
        "duplicate_challenge_award_prevented",  # BL13 雙重賽不重發挑戰章
    },
    "BL04-C2": {"challenge_auto_award_allowed"},  # BL13 挑戰授章
    "BL04-D1": {"single_character_retained"},  # BL05 同季同人單一角色持久化
    "BL04-F1": {"validation_ok"},  # 核心完賽驗證
    "BL04-H1": {
        "season_has_start_end_dates",  # 核心 Season schema
        "season_has_close_status",  # 核心 Season schema
        "season_close_blocked_by_pending_game",  # BL14 封季檢核
    },
}


# ---------------------------------------------------------------------------
# 測試建構輔助
# ---------------------------------------------------------------------------

def _spec_city_batter_initial() -> dict[AttributeCode, Decimal]:
    """§13.1 算例初始值（城市球場 + 骰子 6/4/3/2/1 → CON/POW/EYE/SPD/STA），合計 266。"""
    attrs = {
        AttributeCode.POW: Decimal("34"),
        AttributeCode.CON: Decimal("42"),
        AttributeCode.EYE: Decimal("37"),
        AttributeCode.SPD: Decimal("32"),
        AttributeCode.DEF: Decimal("30"),
        AttributeCode.ARM: Decimal("30"),
        AttributeCode.CTL: Decimal("30"),
        AttributeCode.STA: Decimal("31"),
    }
    assert sum(attrs.values()) == Decimal("266")
    return attrs


def _uniform_attrs(val: str | int | Decimal = "30", **overrides: str | int | Decimal) -> dict[AttributeCode, Decimal]:
    base = {a: Decimal(str(val)) for a in ALL_ATTRIBUTES}
    for k, v in overrides.items():
        base[AttributeCode(k)] = Decimal(str(v))
    return base


def _make_record(
    *,
    game_id: int,
    game_date: date,
    start_time: time | None = None,
    team_result: TeamResult = TeamResult.LOSS,
    appearance_status: AppearanceStatus = AppearanceStatus.APPEARED,
    appearance_basis: AppearanceBasis = AppearanceBasis.BATTING_PA,
    batting: BattingAggregate | None = None,
    pitching: PitchingAggregate | None = None,
    is_mvp: bool = False,
    capabilities: LeagueCapabilities = ALL_COMPLETE_CAPABILITIES,
    ordering_reliable: bool = True,
    start_time_reliable: bool | None = None,
    game_code: str | None = None,
    league_id: int = 1,
    season_id: int = 1,
    player_id: int = 100,
) -> PlayerGameAggregate:
    obs = capabilities.observability()
    eff_start_reliable = (
        (capabilities.reliable_start_time is CapabilityState.COMPLETE and start_time is not None)
        if start_time_reliable is None
        else start_time_reliable
    )
    eff_time = start_time if (eff_start_reliable and ordering_reliable) else None
    bat = batting if batting is not None else BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3)
    pit = pitching if pitching is not None else PitchingAggregate()
    if team_result is TeamResult.WIN:
        score = OfficialScore(home_runs=3, away_runs=1, winner_team_id=10, is_tie=False, has_innings=True)
    elif team_result is TeamResult.LOSS:
        score = OfficialScore(home_runs=1, away_runs=3, winner_team_id=20, is_tie=False, has_innings=True)
    elif team_result is TeamResult.TIE:
        score = OfficialScore(home_runs=2, away_runs=2, winner_team_id=None, is_tie=True, has_innings=True)
    else:
        score = OfficialScore(home_runs=0, away_runs=0, winner_team_id=None, is_tie=False, has_innings=False)

    return PlayerGameAggregate(
        league_id=league_id,
        season_id=season_id,
        game_id=game_id,
        game_code=game_code or f"G-{game_id}",
        game_date=game_date,
        start_time=start_time,
        data_version=1,
        player_id=player_id,
        team_id=10,
        opponent_team_id=20,
        official_score=score,
        team_result=team_result,
        appearance_status=appearance_status,
        appearance_basis=appearance_basis,
        is_two_way=(bat.pa > 0 and pit.outs > 0),
        has_indirect_pinch_run_evidence=False,
        batting=bat,
        pitching=pit,
        is_mvp=is_mvp,
        sort_key=GameSortKey(game_date, game_id, eff_time),
        ordering_reliable=ordering_reliable,
        start_time_reliable=eff_start_reliable,
        observability=obs,
    )


def _activated(y: int = 2026, m: int = 4, d: int = 1, hh: int = 0, mm: int = 0) -> datetime:
    """回傳指定台北時間的 UTC aware datetime。"""
    return datetime(y, m, d, hh, mm, tzinfo=timezone(timedelta(hours=8))).astimezone(timezone.utc)


# ---------------------------------------------------------------------------
# 驗收條件 #1：§13.1 / §15.1 / §17.1 G01 規格算例與決定性
# ---------------------------------------------------------------------------

def test_g01_spec_worked_example_and_determinism():
    char = CharacterSnapshot.create(
        lineage=LineageCode.BATTER,
        initial_attributes=_spec_city_batter_initial(),
        activated_at=_activated(2026, 4, 1, 10, 0),
    )
    caps = DEFAULT_PILOT_CAPABILITIES.with_overrides(batting_sacrifices="complete")

    # 首戰輸球、2 安、1 次犧牲觸擊 → CON 42 → 45.51
    rec_2h = _make_record(
        game_id=1,
        game_date=date(2026, 4, 5),
        team_result=TeamResult.LOSS,
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=4, ab=3, sh=1, h=2),
        capabilities=caps,
    )
    sim_a = simulate_character_season(char, [rec_2h])
    sim_b = simulate_character_season(char, [rec_2h])

    # 同一輸入重算兩次，輸出逐位元相同
    assert sim_a == sim_b
    assert sim_a.to_json_str() == sim_b.to_json_str()

    con = sim_a.games[0].detail(AttributeCode.CON)
    assert con.pre_value == Decimal("42.00")
    assert con.base_gain == Decimal("2.70")
    assert con.lineage_weight == Decimal("1.3")
    assert con.consistency_mult == Decimal("1.0")
    assert con.item_mult == Decimal("1.0")
    assert con.diminishing_mult == Decimal("1.0")
    assert con.unrounded_delta == Decimal("3.510")
    assert con.actual_delta == Decimal("3.51")
    assert con.post_value == Decimal("45.51")
    assert con.season_peak == Decimal("45.51")
    assert sim_a.final_map()[AttributeCode.CON] == Decimal("45.51")

    # 同一場改判為 1 安後從 42 重算 → 44.47
    rec_1h = _make_record(
        game_id=1,
        game_date=date(2026, 4, 5),
        team_result=TeamResult.LOSS,
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=4, ab=3, sh=1, h=1),
        capabilities=caps,
    )
    sim_revised = simulate_character_season(char, [rec_1h])
    con_rev = sim_revised.games[0].detail(AttributeCode.CON)
    assert con_rev.pre_value == Decimal("42.00")
    assert con_rev.base_gain == Decimal("1.90")
    assert con_rev.post_value == Decimal("44.47")
    assert con_rev.actual_delta == Decimal("2.47")


# ---------------------------------------------------------------------------
# 驗收條件 #2：§15.1 事件表每一列與單場次數上限
# ---------------------------------------------------------------------------

def test_all_section_15_1_events_and_per_game_caps():
    # 使用 TWO_WAY（全屬性權重 1.0、初始 30 < 60 遞減 1.0、一致性 1.0），便於直接精算每一列基礎值
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("30"),
        activated_at=_activated(2026, 4, 1),
    )
    # 單場塞滿超過上限的數據：
    # - 球隊勝（+0.05 全項、STA +0.25）+ 出賽（+0.30 全項、STA +1.10）
    # - 5 安（安打上限 3 → 2.40；猛打賞 >=3 安 → +2.00）
    # - 長打：1 HR (1.50)、1 3B (1.00)、2 2B (0.80×2) → 取最高 2 筆 1.50+1.00 = 2.50（另計安打）
    # - 4 RBI → 上限 1 → 0.80
    # - 2 BB + 2 HP = 4 → 合計上限 2 → 1.60
    # - 4 SB → 上限 2 → 2.00
    # - 守 CF 且 e=0 → DEF 0.80（上限 1），外野出場 ARM 0.80（上限 1）
    # - 投球 5 SO → 上限 3 → ARM 2.40；outs=15 (5 局) → 每 3 出局 0.80 上限 3 → STA 2.40
    # - 投球 bf=15, bb=0, hp=0, h=1 → CTL 1.00（上限 1）
    # - 犧牲打 sh=2, sf=2 (共 4) → 合計上限 2 → CON 1.60、STA 1.60
    # - 正式 MVP → STA 2.00（上限 1）
    rec = _make_record(
        game_id=1,
        game_date=date(2026, 4, 10),
        start_time=time(10, 0),
        team_result=TeamResult.WIN,
        batting=BattingAggregate(
            lineup_row_count=1,
            batting_line_count=1,
            pa=13,
            ab=5,
            bb=2,
            hp=2,
            sh=2,
            sf=2,
            r=4,
            h=5,
            b2=2,
            b3=1,
            hr=1,
            rbi=4,
            sb=4,
            e=0,
            position_codes=("CF",),
        ),
        pitching=PitchingAggregate(
            pitching_line_count=1,
            outs=15,
            bf=15,
            ab=15,
            h=1,
            bb=0,
            hp=0,
            so=5,
        ),
        is_mvp=True,
        capabilities=ALL_COMPLETE_CAPABILITIES,
    )

    sim = simulate_character_season(char, [rec])
    g = sim.games[0]

    # POW: appearance 0.30 + win 0.05 + top2 XBH (1.50+1.00=2.50) + rbi 0.80 = 3.65
    pow_d = g.detail(AttributeCode.POW)
    assert pow_d.base_gain == Decimal("3.65")
    assert {e.code: (e.count, e.base_value) for e in pow_d.events} == {
        EventCode.APPEARANCE: (1, Decimal("0.30")),
        EventCode.TEAM_WIN: (1, Decimal("0.05")),
        EventCode.EXTRA_BASE_HIT: (2, Decimal("2.50")),
        EventCode.RBI: (1, Decimal("0.80")),
    }

    # CON: appearance 0.30 + win 0.05 + hit(3) 2.40 + sacrifice(2) 1.60 + three_hit 2.00 = 6.35
    con_d = g.detail(AttributeCode.CON)
    assert con_d.base_gain == Decimal("6.35")
    assert {e.code: (e.count, e.base_value) for e in con_d.events} == {
        EventCode.APPEARANCE: (1, Decimal("0.30")),
        EventCode.TEAM_WIN: (1, Decimal("0.05")),
        EventCode.HIT: (3, Decimal("2.40")),
        EventCode.SACRIFICE: (2, Decimal("1.60")),
        EventCode.THREE_HIT_GAME: (1, Decimal("2.00")),
    }

    # EYE: appearance 0.30 + win 0.05 + walk_or_hbp(2) 1.60 = 1.95
    eye_d = g.detail(AttributeCode.EYE)
    assert eye_d.base_gain == Decimal("1.95")
    assert {e.code: (e.count, e.base_value) for e in eye_d.events}[EventCode.WALK_OR_HBP] == (
        2,
        Decimal("1.60"),
    )

    # SPD: appearance 0.30 + win 0.05 + stolen_base(2) 2.00 = 2.35
    spd_d = g.detail(AttributeCode.SPD)
    assert spd_d.base_gain == Decimal("2.35")
    assert {e.code: (e.count, e.base_value) for e in spd_d.events}[EventCode.STOLEN_BASE] == (
        2,
        Decimal("2.00"),
    )

    # DEF: appearance 0.30 + win 0.05 + fielding_zero_error(1) 0.80 = 1.15
    def_d = g.detail(AttributeCode.DEF)
    assert def_d.base_gain == Decimal("1.15")
    assert {e.code: (e.count, e.base_value) for e in def_d.events}[EventCode.FIELDING_ZERO_ERROR] == (
        1,
        Decimal("0.80"),
    )

    # ARM: appearance 0.30 + win 0.05 + pitching_so(3) 2.40 + outfield(1) 0.80 = 3.55
    arm_d = g.detail(AttributeCode.ARM)
    assert arm_d.base_gain == Decimal("3.55")
    arm_ev = {e.code: (e.count, e.base_value) for e in arm_d.events}
    assert arm_ev[EventCode.PITCHING_SO] == (3, Decimal("2.40"))
    assert arm_ev[EventCode.OUTFIELD_APPEARANCE] == (1, Decimal("0.80"))

    # CTL: appearance 0.30 + win 0.05 + pitching_control(1) 1.00 = 1.35
    ctl_d = g.detail(AttributeCode.CTL)
    assert ctl_d.base_gain == Decimal("1.35")
    assert {e.code: (e.count, e.base_value) for e in ctl_d.events}[EventCode.PITCHING_CONTROL] == (
        1,
        Decimal("1.00"),
    )

    # STA: appearance 1.10 + win 0.25 + pitching_outs(3) 2.40 + sacrifice(2) 1.60 + mvp 2.00 = 7.35
    sta_d = g.detail(AttributeCode.STA)
    assert sta_d.base_gain == Decimal("7.35")
    sta_ev = {e.code: (e.count, e.base_value) for e in sta_d.events}
    assert sta_ev[EventCode.APPEARANCE] == (1, Decimal("1.10"))
    assert sta_ev[EventCode.TEAM_WIN] == (1, Decimal("0.25"))
    assert sta_ev[EventCode.PITCHING_OUTS] == (3, Decimal("2.40"))
    assert sta_ev[EventCode.SACRIFICE] == (2, Decimal("1.60"))
    assert sta_ev[EventCode.MVP] == (1, Decimal("2.00"))


def test_team_result_tie_and_unknown_do_not_award_win_bonus():
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("30"),
        activated_at=_activated(2026, 4, 1),
    )
    recs = [
        _make_record(game_id=1, game_date=date(2026, 4, 2), team_result=TeamResult.TIE),
        _make_record(game_id=2, game_date=date(2026, 4, 3), team_result=TeamResult.UNKNOWN),
    ]
    sim = simulate_character_season(char, recs)
    for g in sim.games:
        for attr in ALL_ATTRIBUTES:
            codes = {e.code for e in g.detail(attr).events}
            assert EventCode.TEAM_WIN not in codes


def test_pitching_control_and_fielding_edge_conditions():
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("30"),
        activated_at=_activated(2026, 4, 1),
    )
    # 1) bf=2 (<3) 不達 CTL；DH 守位不算確認守備不達 DEF；outs=2 (<3) 不達投球出局單位
    rec1 = _make_record(
        game_id=1,
        game_date=date(2026, 4, 2),
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, e=0, position_codes=("DH",)),
        pitching=PitchingAggregate(pitching_line_count=0),
        capabilities=ALL_COMPLETE_CAPABILITIES,
    )
    # 2) bf=3, h=2 (>1) 不達 CTL；有失誤 e=1 不達 DEF
    rec2 = _make_record(
        game_id=2,
        game_date=date(2026, 4, 3),
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, e=1, position_codes=("SS",)),
        pitching=PitchingAggregate(pitching_line_count=1, outs=2, bf=3, h=2, bb=0, hp=0),
        capabilities=ALL_COMPLETE_CAPABILITIES,
    )
    # 3) bf=3, h=0, hp=1 (四死球 > 0) 不達 CTL
    rec3 = _make_record(
        game_id=3,
        game_date=date(2026, 4, 4),
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, e=0, position_codes=("SS",)),
        pitching=PitchingAggregate(pitching_line_count=1, outs=3, bf=3, h=0, bb=0, hp=1),
        capabilities=ALL_COMPLETE_CAPABILITIES,
    )
    sim = simulate_character_season(char, [rec1, rec2, rec3])
    assert EventCode.FIELDING_ZERO_ERROR not in {e.code for e in sim.games[0].detail(AttributeCode.DEF).events}
    assert EventCode.FIELDING_ZERO_ERROR not in {e.code for e in sim.games[1].detail(AttributeCode.DEF).events}
    assert EventCode.PITCHING_CONTROL not in {e.code for e in sim.games[1].detail(AttributeCode.CTL).events}
    assert EventCode.PITCHING_OUTS not in {e.code for e in sim.games[1].detail(AttributeCode.STA).events}
    assert EventCode.PITCHING_CONTROL not in {e.code for e in sim.games[2].detail(AttributeCode.CTL).events}
    assert EventCode.FIELDING_ZERO_ERROR in {e.code for e in sim.games[2].detail(AttributeCode.DEF).events}
    assert EventCode.PITCHING_OUTS in {e.code for e in sim.games[2].detail(AttributeCode.STA).events}


# ---------------------------------------------------------------------------
# 驗收條件 #3 & #4：§17.1 G02 階梯邊界（59.99 / 60 / 79.99 / 80）與上限（85 / 99）
# ---------------------------------------------------------------------------

def test_g02_tier_boundaries_and_next_game_transition():
    # 一次測 59.99、60.00、79.99、80.00 四個精確邊界
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs(
            "30",
            POW="59.99",
            CON="60.00",
            EYE="79.99",
            SPD="80.00",
        ),
        activated_at=_activated(2026, 4, 1),
    )
    # 第 1 場：四項皆無專項事件，僅出賽 0.30（<5 場一致性皆 1.0）
    # POW 59.99 用舊階 1.0 → 59.99 + 0.30 = 60.29（跨越 60！）
    # CON 60.00 用中階 0.6 → 60.00 + 0.18 = 60.18
    # EYE 79.99 用中階 0.6 → 79.99 + 0.18 = 80.17（跨越 80！）
    # SPD 80.00 用高階 0.3 → 80.00 + 0.09 = 80.09
    g1 = _make_record(game_id=1, game_date=date(2026, 4, 2))
    # 第 2 場：POW 賽前 60.29 改用中階 0.6；EYE 賽前 80.17 改用高階 0.3
    g2 = _make_record(game_id=2, game_date=date(2026, 4, 3))

    sim = simulate_character_season(char, [g1, g2])

    d1_pow = sim.games[0].detail(AttributeCode.POW)
    assert d1_pow.diminishing_mult == Decimal("1.0")
    assert d1_pow.consistency_threshold == 0
    assert d1_pow.post_value == Decimal("60.29")

    d1_con = sim.games[0].detail(AttributeCode.CON)
    assert d1_con.diminishing_mult == Decimal("0.6")
    assert d1_con.consistency_threshold == 1
    assert d1_con.post_value == Decimal("60.18")

    d1_eye = sim.games[0].detail(AttributeCode.EYE)
    assert d1_eye.diminishing_mult == Decimal("0.6")
    assert d1_eye.consistency_threshold == 1
    assert d1_eye.post_value == Decimal("80.17")

    d1_spd = sim.games[0].detail(AttributeCode.SPD)
    assert d1_spd.diminishing_mult == Decimal("0.3")
    assert d1_spd.consistency_threshold == 2
    assert d1_spd.post_value == Decimal("80.09")

    # 下一場才換階
    d2_pow = sim.games[1].detail(AttributeCode.POW)
    assert d2_pow.pre_value == Decimal("60.29")
    assert d2_pow.diminishing_mult == Decimal("0.6")
    assert d2_pow.consistency_threshold == 1
    assert d2_pow.actual_delta == Decimal("0.18")
    assert d2_pow.post_value == Decimal("60.47")

    d2_eye = sim.games[1].detail(AttributeCode.EYE)
    assert d2_eye.pre_value == Decimal("80.17")
    assert d2_eye.diminishing_mult == Decimal("0.3")
    assert d2_eye.consistency_threshold == 2
    assert d2_eye.actual_delta == Decimal("0.09")
    assert d2_eye.post_value == Decimal("80.26")


def test_g02_caps_two_way_85_and_standard_99_with_truncation_flag():
    # 二刀流上限 85
    two_way = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("84.80"),
        activated_at=_activated(2026, 4, 1),
    )
    # 單場 3 安（CON base = 0.30 + 2.40 + 2.00 = 4.70，× 0.3 = 1.41，超過 85）
    rec = _make_record(
        game_id=1,
        game_date=date(2026, 4, 2),
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, h=3),
    )
    sim_tw = simulate_character_season(two_way, [rec])
    con_tw = sim_tw.games[0].detail(AttributeCode.CON)
    assert con_tw.cap_value == Decimal("85.00")
    assert con_tw.unrounded_delta == Decimal("1.410")
    assert con_tw.was_capped is True
    assert con_tw.post_value == Decimal("85.00")
    assert con_tw.actual_delta == Decimal("0.20")
    assert len(con_tw.events) == 3  # 明細仍完整保留

    # 一般流派（打者世家）上限 99
    batter = CharacterSnapshot.create(
        lineage=LineageCode.BATTER,
        initial_attributes=_uniform_attrs("98.50"),
        activated_at=_activated(2026, 4, 1),
    )
    sim_bat = simulate_character_season(batter, [rec])
    con_bat = sim_bat.games[0].detail(AttributeCode.CON)
    assert con_bat.cap_value == Decimal("99.00")
    assert con_bat.unrounded_delta == Decimal("4.70") * Decimal("1.3") * Decimal("0.3")
    assert con_bat.was_capped is True
    assert con_bat.post_value == Decimal("99.00")
    assert con_bat.actual_delta == Decimal("0.50")
    assert len(con_bat.events) == 3


# ---------------------------------------------------------------------------
# 驗收條件 #5：一致性五場觀察窗（SPD 82 規格例、STA 出賽命中、DEF 不可觀測保護）
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("sb_flags", "expected_mult"),
    [
        ([0, 0, 0, 0, 0], Decimal("0.3")),  # 0 場命中
        ([1, 0, 0, 0, 0], Decimal("0.3")),  # 1 場命中
        ([1, 1, 0, 0, 0], Decimal("1.0")),  # 2 場命中
        ([1, 1, 1, 0, 0], Decimal("1.0")),  # 3 場命中
        ([1, 1, 1, 1, 0], Decimal("1.5")),  # 4 場命中
        ([1, 1, 1, 1, 1], Decimal("1.5")),  # 5 場命中
    ],
)
def test_consistency_window_spd_82_spec_example(sb_flags: list[int], expected_mult: Decimal):
    """§15.1 規格例：SPD 82，五場中 0–1 場命中 0.3、2–3 場 1.0、4–5 場 1.5。"""
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("30", SPD="82.00"),
        activated_at=_activated(2026, 4, 1),
    )
    recs = [
        _make_record(
            game_id=idx + 1,
            game_date=date(2026, 4, 2 + idx),
            batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, sb=sb),
            capabilities=ALL_COMPLETE_CAPABILITIES,
        )
        for idx, sb in enumerate(sb_flags)
    ]
    sim = simulate_character_season(char, recs)
    # 前 4 場（少於 5 場）倍率必為 1.0
    for idx in range(4):
        assert sim.games[idx].detail(AttributeCode.SPD).consistency_mult == Decimal("1.0")
    # 第 5 場依總命中場數套用對應倍率
    d5 = sim.games[4].detail(AttributeCode.SPD)
    assert d5.consistency_window_size == 5
    assert d5.consistency_window_hits == sum(sb_flags)
    assert d5.consistency_threshold == 2
    assert d5.consistency_mult == expected_mult


def test_consistency_sta_appearance_counts_as_hit_and_unobservable_def_stays_one():
    """STA 正式出賽即視為命中（連 5 場達 2×門檻 → 1.5）；預設不可觀測 DEF 連 6 場仍維持 1.0。"""
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("30", STA="81.00", DEF="81.00"),
        activated_at=_activated(2026, 4, 1),
    )
    recs = [
        _make_record(
            game_id=idx + 1,
            game_date=date(2026, 4, 2 + idx),
            batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, e=0, position_codes=("SS",)),
            capabilities=DEFAULT_PILOT_CAPABILITIES,  # DEF 預設不可觀測
        )
        for idx in range(6)
    ]
    sim = simulate_character_season(char, recs)

    # STA 雖無投球也無犧牲打，但正式出賽本身計為 STA 專項命中 → 第 5 場 5/5 命中 → 1.5
    assert sim.games[4].detail(AttributeCode.STA).consistency_window_hits == 5
    assert sim.games[4].detail(AttributeCode.STA).consistency_mult == Decimal("1.5")

    # DEF 在預設能力下不可觀測 → 全部 6 場不進觀察窗、倍率固定 1.0，絕不跌到 0.3
    for g in sim.games:
        d_def = g.detail(AttributeCode.DEF)
        assert d_def.observable is False
        assert d_def.consistency_window_size == 0
        assert d_def.consistency_mult == Decimal("1.0")


def test_consistency_personal_observation_opportunity_non_pitcher_and_pitcher_only():
    """設計文件 §4.2（2026-12-19 修訂）：觀測機會須同時看本人當場有無機會。

    1. ARM 65 的中外野手從不投球（試辦預設 outfield_appearance=undetermined）：連打 6 場 ARM 不入觀察窗，維持 1.0。
    2. 只投球不打擊（pa=0）的投手（CON 65、EYE 65、POW 65）：連投 6 場 CON/EYE/POW 不入觀察窗，維持 1.0。
    3. 從不投球的打者（CTL 65，即使 pitching_bf_control=complete）：連打 6 場 CTL 不入觀察窗，維持 1.0。
    """
    # 1) ARM 65 中外野手從不投球（試辦預設）
    cf_char = CharacterSnapshot.create(
        lineage=LineageCode.FIELDER,
        initial_attributes=_uniform_attrs("30", ARM="65.00"),
        activated_at=_activated(2026, 4, 1),
    )
    cf_recs = [
        _make_record(
            game_id=i + 1,
            game_date=date(2026, 4, 2 + i),
            batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, h=1, position_codes=("CF",)),
            pitching=PitchingAggregate(),
            capabilities=DEFAULT_PILOT_CAPABILITIES,
        )
        for i in range(6)
    ]
    sim_cf = simulate_character_season(cf_char, cf_recs)
    for g in sim_cf.games:
        d_arm = g.detail(AttributeCode.ARM)
        assert d_arm.observable is False
        assert d_arm.consistency_window_size == 0
        assert d_arm.consistency_mult == Decimal("1.0")

    # 若聯盟開啟 outfield_appearance=complete，中外野手守 CF 具 ARM 觀測機會且命中
    cf_recs_of_on = [
        _make_record(
            game_id=i + 1,
            game_date=date(2026, 4, 2 + i),
            batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, h=1, position_codes=("CF",)),
            pitching=PitchingAggregate(),
            capabilities=DEFAULT_PILOT_CAPABILITIES.with_overrides(outfield_appearance="complete"),
        )
        for i in range(6)
    ]
    sim_cf_of = simulate_character_season(cf_char, cf_recs_of_on)
    assert sim_cf_of.games[4].detail(AttributeCode.ARM).observable is True
    assert sim_cf_of.games[4].detail(AttributeCode.ARM).consistency_window_hits == 5
    assert sim_cf_of.games[4].detail(AttributeCode.ARM).consistency_mult == Decimal("1.5")

    # 2) 只投球不打擊的投手（pa=0）：CON / EYE / POW 均不入觀察窗，維持 1.0
    pit_char = CharacterSnapshot.create(
        lineage=LineageCode.PITCHER,
        initial_attributes=_uniform_attrs("30", CON="65.00", EYE="65.00", POW="65.00"),
        activated_at=_activated(2026, 4, 1),
    )
    pit_recs = [
        _make_record(
            game_id=i + 1,
            game_date=date(2026, 4, 2 + i),
            appearance_basis=AppearanceBasis.PITCHING,
            batting=BattingAggregate(),  # pa == 0
            pitching=PitchingAggregate(pitching_line_count=1, outs=3, bf=3, ab=3, h=0, so=1),
            capabilities=ALL_COMPLETE_CAPABILITIES,
        )
        for i in range(6)
    ]
    sim_pit = simulate_character_season(pit_char, pit_recs)
    for g in sim_pit.games:
        for attr in (AttributeCode.CON, AttributeCode.EYE, AttributeCode.POW):
            d = g.detail(attr)
            assert d.observable is False
            assert d.consistency_window_size == 0
            assert d.consistency_mult == Decimal("1.0")
        assert g.detail(AttributeCode.ARM).observable is True
        assert g.detail(AttributeCode.CTL).observable is True

    # 3) 不投球的打者（CTL 65，即使開啟 pitching_bf_control）：CTL 不入觀察窗，維持 1.0
    bat_char = CharacterSnapshot.create(
        lineage=LineageCode.BATTER,
        initial_attributes=_uniform_attrs("30", CTL="65.00"),
        activated_at=_activated(2026, 4, 1),
    )
    bat_recs = [
        _make_record(
            game_id=i + 1,
            game_date=date(2026, 4, 2 + i),
            batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, h=1, position_codes=("SS",)),
            pitching=PitchingAggregate(),
            capabilities=ALL_COMPLETE_CAPABILITIES,
        )
        for i in range(6)
    ]
    sim_bat = simulate_character_season(bat_char, bat_recs)
    for g in sim_bat.games:
        assert g.detail(AttributeCode.CTL).observable is False
        assert g.detail(AttributeCode.CTL).consistency_window_size == 0
        assert g.detail(AttributeCode.CTL).consistency_mult == Decimal("1.0")


def test_engine_input_validation_rejects_float_and_mixed_player_or_season():
    """BL09 審查細節 2 & 3：拒絕 float 初始屬性；拒絕跨球員／跨賽季／跨聯盟混合 records。"""
    attrs_with_float: dict[Any, Any] = dict(_uniform_attrs("30"))
    attrs_with_float[AttributeCode.CON] = 42.5
    with pytest.raises(TypeError, match="float"):
        CharacterSnapshot.create(
            lineage=LineageCode.BATTER,
            initial_attributes=attrs_with_float,
            activated_at=_activated(2026, 4, 1),
        )

    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("30"),
        activated_at=_activated(2026, 4, 1),
    )
    rec_base = _make_record(game_id=1, game_date=date(2026, 4, 2))
    # 不同球員
    rec_other_player = PlayerGameAggregate(**{**rec_base.__dict__, "game_id": 2, "player_id": 999})
    with pytest.raises(ValueError, match="同一個聯盟、賽季與球員"):
        simulate_character_season(char, [rec_base, rec_other_player])
    # 不同賽季
    rec_other_season = PlayerGameAggregate(**{**rec_base.__dict__, "game_id": 3, "season_id": 2})
    with pytest.raises(ValueError, match="同一個聯盟、賽季與球員"):
        simulate_character_season(char, [rec_base, rec_other_season])
    # 不同聯盟
    rec_other_league = PlayerGameAggregate(**{**rec_base.__dict__, "game_id": 4, "league_id": 2})
    with pytest.raises(ValueError, match="同一個聯盟、賽季與球員"):
        simulate_character_season(char, [rec_base, rec_other_league])


# ---------------------------------------------------------------------------
# 驗收條件 #6：犧牲打獎勵 CON & STA、不降他項、輸球照給
# ---------------------------------------------------------------------------

def test_sacrifice_rewards_con_and_sta_on_loss_without_penalizing_others():
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("40"),
        activated_at=_activated(2026, 4, 1),
    )
    caps = DEFAULT_PILOT_CAPABILITIES.with_overrides(batting_sacrifices="complete")
    rec_no_sac = _make_record(
        game_id=1,
        game_date=date(2026, 4, 5),
        team_result=TeamResult.LOSS,
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, h=0),
        capabilities=caps,
    )
    rec_with_sac = _make_record(
        game_id=1,
        game_date=date(2026, 4, 5),
        team_result=TeamResult.LOSS,
        batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=1, sh=1, sf=1, h=0),
        capabilities=caps,
    )
    sim_no = simulate_character_season(char, [rec_no_sac])
    sim_yes = simulate_character_season(char, [rec_with_sac])

    # CON 與 STA 各增加 2 × 0.80 = 1.60
    assert sim_yes.games[0].detail(AttributeCode.CON).actual_delta - sim_no.games[0].detail(AttributeCode.CON).actual_delta == Decimal("1.60")
    assert sim_yes.games[0].detail(AttributeCode.STA).actual_delta - sim_no.games[0].detail(AttributeCode.STA).actual_delta == Decimal("1.60")
    # 其他 6 項完全不受影響（絕不因犧牲打降低）
    for attr in ALL_ATTRIBUTES:
        if attr in (AttributeCode.CON, AttributeCode.STA):
            continue
        assert sim_yes.games[0].detail(attr).post_value == sim_no.games[0].detail(attr).post_value
        assert sim_yes.games[0].detail(attr).actual_delta >= Decimal("0.00")


# ---------------------------------------------------------------------------
# 驗收條件 #7：§17.1 G03 缺賽退化、未知中斷、回歸清零與 42/60/51.20 → 51 地板
# ---------------------------------------------------------------------------

def test_g03_absence_decay_unknown_breaks_streak_return_resets_and_spec_floor():
    """涵蓋 G03 完整流程與 §15.1 規格例「初始 42、高點 60、目前 51.20 的 CON 下限 51，扣 0.50 後為 51」。"""
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("42"),
        activated_at=_activated(2026, 4, 1),
    )
    caps = ALL_COMPLETE_CAPABILITIES
    day = date(2026, 4, 2)
    gid = 1
    recs: list[PlayerGameAggregate] = []

    def add_appeared(h: int = 0) -> None:
        nonlocal day, gid
        recs.append(
            _make_record(
                game_id=gid,
                game_date=day,
                team_result=TeamResult.LOSS,
                batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=3, ab=3, h=h),
                capabilities=caps,
            )
        )
        day += timedelta(days=1)
        gid += 1

    def add_absent() -> None:
        nonlocal day, gid
        recs.append(
            _make_record(
                game_id=gid,
                game_date=day,
                appearance_status=AppearanceStatus.ABSENT_VERIFIED,
                appearance_basis=AppearanceBasis.VERIFIED_ABSENCE,
                batting=BattingAggregate(),
                capabilities=caps,
            )
        )
        day += timedelta(days=1)
        gid += 1

    def add_unknown() -> None:
        nonlocal day, gid
        recs.append(
            _make_record(
                game_id=gid,
                game_date=day,
                appearance_status=AppearanceStatus.UNKNOWN,
                appearance_basis=AppearanceBasis.LINEUP_OR_ZERO_ONLY,
                batting=BattingAggregate(lineup_row_count=1, batting_line_count=1, pa=0),
                capabilities=caps,
            )
        )
        day += timedelta(days=1)
        gid += 1

    # 1) 讓 CON 從 42.00 精準成長到 60.00（+18.00）：
    #    3 場 3 安 (3×4.70=14.10) + 1 場 2 安 (1.90) + 1 場 1 安 (1.10) + 3 場 0 安 (3×0.30=0.90) = 18.00
    for h in (3, 3, 3, 2, 1, 0, 0, 0):
        add_appeared(h=h)
    idx_peak = len(recs) - 1

    # 2) G03 核心流程：缺賽 2 場（不扣）→ 未知場（中斷計數）→ 再缺賽 2 場（仍不扣）→ 第 3 場缺賽（開扣）
    add_absent()  # streak 1
    add_absent()  # streak 2
    idx_abs_2 = len(recs) - 1
    add_unknown()  # 中斷 → streak 0
    idx_unknown = len(recs) - 1
    add_absent()  # streak 1
    add_absent()  # streak 2
    add_absent()  # streak 3 → 開扣（STA -1.00，其餘 -0.50）
    idx_abs_3 = len(recs) - 1

    # 3) 繼續缺賽 17 場至觸及地板 51.00，再回歸出賽 4 場 0 安（+0.30×4 = +1.20 → 52.20），
    #    再連缺 5 場：第 3 場 51.70、第 4 場 51.20、第 5 場 51.20 - 0.50 → 地板 51.00！
    for _ in range(17):
        add_absent()
    idx_floor_first = len(recs) - 1
    for _ in range(4):
        add_appeared(h=0)
    idx_return = idx_floor_first + 1
    for _ in range(5):
        add_absent()
    idx_spec_51_20 = len(recs) - 1

    sim = simulate_character_season(char, recs)

    # 確認達到高點 60.00
    assert sim.games[idx_peak].detail(AttributeCode.CON).post_value == Decimal("60.00")
    assert sim.games[idx_peak].detail(AttributeCode.CON).season_peak == Decimal("60.00")

    # 前兩場缺賽不扣
    assert sim.games[idx_abs_2].consecutive_absences_after == 2
    assert sim.games[idx_abs_2].skip_growth_reason is GrowthSkipReason.ABSENCE_BELOW_THRESHOLD
    assert sim.games[idx_abs_2].detail(AttributeCode.CON).actual_delta == Decimal("0.00")

    # 未知場不扣且中斷缺賽連續計數
    assert sim.games[idx_unknown].consecutive_absences_after == 0
    assert sim.games[idx_unknown].skip_growth_reason is GrowthSkipReason.APPEARANCE_UNKNOWN
    assert sim.games[idx_unknown].detail(AttributeCode.CON).actual_delta == Decimal("0.00")

    # 中斷後第 3 場缺賽起扣：STA -1.00，CON -0.50
    assert sim.games[idx_abs_3].consecutive_absences_after == 3
    assert sim.games[idx_abs_3].detail(AttributeCode.CON).actual_delta == Decimal("-0.50")
    assert sim.games[idx_abs_3].detail(AttributeCode.CON).post_value == Decimal("59.50")
    assert sim.games[idx_abs_3].detail(AttributeCode.STA).actual_delta == Decimal("-1.00")
    assert sim.games[idx_abs_3].detail(AttributeCode.CON).absence_adjustment_applied is True

    # 回歸出賽清零連續缺賽並正常成長（不補回歷史減量）
    assert sim.games[idx_return].consecutive_absences_after == 0
    assert sim.games[idx_return].detail(AttributeCode.CON).pre_value == Decimal("51.00")
    assert sim.games[idx_return].detail(AttributeCode.CON).actual_delta == Decimal("0.30")
    assert sim.games[idx_return].detail(AttributeCode.CON).post_value == Decimal("51.30")

    # 精確驗證 §15.1 規格例：初始 42、高點 60、目前 51.20，下限 51.00，扣 0.50 後為 51.00
    d_spec = sim.games[idx_spec_51_20].detail(AttributeCode.CON)
    assert d_spec.season_peak == Decimal("60.00")
    assert d_spec.pre_value == Decimal("51.20")
    assert d_spec.floor_value == Decimal("51.00")
    assert d_spec.unrounded_delta == Decimal("-0.50")
    assert d_spec.was_floored is True
    assert d_spec.post_value == Decimal("51.00")
    assert d_spec.actual_delta == Decimal("-0.20")


def test_absence_decay_never_triggers_when_capability_disabled():
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("50"),
        activated_at=_activated(2026, 4, 1),
    )
    recs = [
        _make_record(
            game_id=idx + 1,
            game_date=date(2026, 4, 2 + idx),
            appearance_status=AppearanceStatus.ABSENT_VERIFIED,
            appearance_basis=AppearanceBasis.VERIFIED_ABSENCE,
            batting=BattingAggregate(),
            capabilities=DEFAULT_PILOT_CAPABILITIES,  # game_available_roster=not_recorded
        )
        for idx in range(6)
    ]
    sim = simulate_character_season(char, recs)
    for g in sim.games:
        assert g.skip_growth_reason is GrowthSkipReason.ABSENCE_CAPABILITY_DISABLED
        assert g.consecutive_absences_after == 0
        for attr in ALL_ATTRIBUTES:
            d = g.detail(attr)
            assert d.actual_delta == Decimal("0.00")
            assert d.absence_adjustment_applied is False
            assert any(
                s.code is EventCode.ABSENCE_ADJUSTMENT and s.reason is EventSkipReason.LEAGUE_NOT_RECORDED
                for s in d.skipped_events
            )
    assert sim.final_map() == char.initial_map()


# ---------------------------------------------------------------------------
# 驗收條件 #8：趨勢試算只輸出候選、絕不改任何屬性數值
# ---------------------------------------------------------------------------

def test_trend_trial_emits_candidates_with_cooldown_and_never_modifies_attributes():
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("40"),
        activated_at=_activated(2026, 4, 1),
    )
    # 21 場：前 10 場每場都有盜壘（SPD 前期命中率 100% >= 40%），
    # 後 11 場全部 0 盜壘（近 5 場命中率 0%，降幅 100pp >= 30pp）。
    # 第 15 場（idx=14）首次觸發，冷卻 5 場後於第 20 場（idx=19）再次觸發。
    recs = [
        _make_record(
            game_id=i + 1,
            game_date=date(2026, 4, 2) + timedelta(days=i),
            batting=BattingAggregate(
                lineup_row_count=1,
                batting_line_count=1,
                pa=3,
                ab=3,
                sb=(1 if i < 10 else 0),
            ),
            capabilities=ALL_COMPLETE_CAPABILITIES,
        )
        for i in range(21)
    ]

    sim_off = simulate_character_season(char, recs, enable_trend_trial=False)
    sim_on = simulate_character_season(char, recs, enable_trend_trial=True)

    # 開關趨勢前後，所有場次、所有屬性前後值與高點 100% 完全相同
    assert sim_on.final_attributes == sim_off.final_attributes
    assert sim_on.season_peaks == sim_off.season_peaks
    for g_off, g_on in zip(sim_off.games, sim_on.games, strict=True):
        assert g_off.trend_candidates == ()
        assert g_on.attributes == g_off.attributes

    # 驗證候選確實於 idx=14（第 15 場）與 idx=19（第 20 場）觸發（每 5 場最多一次）
    spd_trigger_indices = [
        idx
        for idx, g in enumerate(sim_on.games)
        if any(tc.attribute is AttributeCode.SPD for tc in g.trend_candidates)
    ]
    assert spd_trigger_indices == [14, 19]
    cand = next(tc for tc in sim_on.games[14].trend_candidates if tc.attribute is AttributeCode.SPD)
    assert cand.trial_only is True
    assert cand.prior_hit_rate == Decimal("1")
    assert cand.recent_hit_rate == Decimal("0")
    assert cand.drop_ratio == Decimal("1")
    assert cand.simulated_delta == Decimal("-0.50")


# ---------------------------------------------------------------------------
# 驗收條件 #9：創角生效時間與流派權重（含素人三等分與降級）
# ---------------------------------------------------------------------------

def test_character_activation_date_and_start_time_eligibility():
    # 台北時間 2026-04-10 12:00 確認創角
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("35"),
        activated_at=_activated(2026, 4, 10, 12, 0),
        league_timezone="Asia/Taipei",
    )
    # A) reliable_start_time 關閉：創角前日與當日都不計成長但仍產出明細；隔日起計入
    recs_date_only = [
        _make_record(game_id=1, game_date=date(2026, 4, 9), capabilities=DEFAULT_PILOT_CAPABILITIES),
        _make_record(game_id=2, game_date=date(2026, 4, 10), capabilities=DEFAULT_PILOT_CAPABILITIES),
        _make_record(game_id=3, game_date=date(2026, 4, 11), capabilities=DEFAULT_PILOT_CAPABILITIES),
    ]
    sim_date = simulate_character_season(char, recs_date_only)
    assert len(sim_date.games) == 3
    assert sim_date.games[0].counts_for_growth is False
    assert sim_date.games[0].skip_growth_reason is GrowthSkipReason.BEFORE_ACTIVATION
    assert sim_date.games[0].detail(AttributeCode.CON).actual_delta == Decimal("0.00")
    assert sim_date.games[1].counts_for_growth is False
    assert sim_date.games[1].skip_growth_reason is GrowthSkipReason.BEFORE_ACTIVATION
    assert sim_date.games[1].detail(AttributeCode.CON).actual_delta == Decimal("0.00")
    assert sim_date.games[2].counts_for_growth is True
    assert sim_date.games[2].detail(AttributeCode.CON).actual_delta == Decimal("0.30")

    # B) reliable_start_time 開啟：同日 11:00 不計，同日 13:30 計入
    recs_with_time = [
        _make_record(
            game_id=1,
            game_date=date(2026, 4, 10),
            start_time=time(11, 0),
            capabilities=ALL_COMPLETE_CAPABILITIES,
        ),
        _make_record(
            game_id=2,
            game_date=date(2026, 4, 10),
            start_time=time(13, 30),
            capabilities=ALL_COMPLETE_CAPABILITIES,
        ),
    ]
    sim_time = simulate_character_season(char, recs_with_time)
    assert sim_time.games[0].counts_for_growth is False
    assert sim_time.games[1].counts_for_growth is True
    assert sim_time.games[1].detail(AttributeCode.CON).actual_delta == Decimal("0.30")


def test_all_lineages_and_rookie_season_thirds():
    # 投手世家、野手世家權重
    rec = _make_record(game_id=1, game_date=date(2026, 4, 10), capabilities=ALL_COMPLETE_CAPABILITIES)
    pitcher_sim = simulate_character_season(
        CharacterSnapshot.create(lineage=LineageCode.PITCHER, initial_attributes=_uniform_attrs("30"), activated_at=_activated(2026, 4, 1)),
        [rec],
    )
    assert pitcher_sim.games[0].detail(AttributeCode.ARM).lineage_weight == Decimal("1.3")
    assert pitcher_sim.games[0].detail(AttributeCode.CON).lineage_weight == Decimal("0.8")
    assert pitcher_sim.games[0].detail(AttributeCode.SPD).lineage_weight == Decimal("1.0")
    assert pitcher_sim.games[0].detail(AttributeCode.DEF).lineage_weight == Decimal("1.0")

    fielder_sim = simulate_character_season(
        CharacterSnapshot.create(lineage=LineageCode.FIELDER, initial_attributes=_uniform_attrs("30"), activated_at=_activated(2026, 4, 1)),
        [rec],
    )
    assert fielder_sim.games[0].detail(AttributeCode.DEF).lineage_weight == Decimal("1.3")
    assert fielder_sim.games[0].detail(AttributeCode.SPD).lineage_weight == Decimal("1.3")
    assert fielder_sim.games[0].detail(AttributeCode.ARM).lineage_weight == Decimal("1.3")
    assert fielder_sim.games[0].detail(AttributeCode.CON).lineage_weight == Decimal("0.9")

    # 素人出身：有凍結日期（90 天三等分：4/1–4/30 早段 0.7、5/1–5/30 中段 1.0、5/31–6/29 後段 1.5）
    rookie = CharacterSnapshot.create(
        lineage=LineageCode.ROOKIE,
        initial_attributes=_uniform_attrs("30"),
        activated_at=_activated(2026, 3, 25),
    )
    recs_rookie = [
        _make_record(game_id=1, game_date=date(2026, 4, 10), capabilities=ALL_COMPLETE_CAPABILITIES),
        _make_record(game_id=2, game_date=date(2026, 5, 15), capabilities=ALL_COMPLETE_CAPABILITIES),
        _make_record(game_id=3, game_date=date(2026, 6, 15), capabilities=ALL_COMPLETE_CAPABILITIES),
    ]
    sim_thirds = simulate_character_season(
        rookie,
        recs_rookie,
        season_start_date=date(2026, 4, 1),
        season_end_date=date(2026, 6, 29),
    )
    assert sim_thirds.games[0].rookie_phase is RookiePhase.EARLY
    assert sim_thirds.games[0].detail(AttributeCode.CON).lineage_weight == Decimal("0.7")
    assert sim_thirds.games[1].rookie_phase is RookiePhase.MIDDLE
    assert sim_thirds.games[1].detail(AttributeCode.CON).lineage_weight == Decimal("1.0")
    assert sim_thirds.games[2].rookie_phase is RookiePhase.LATE
    assert sim_thirds.games[2].detail(AttributeCode.CON).lineage_weight == Decimal("1.5")

    # 素人出身降級（無凍結日期或 season_frozen_dates 未開啟）→ 全季 1.0
    recs_flat = [
        _make_record(game_id=1, game_date=date(2026, 4, 10), capabilities=DEFAULT_PILOT_CAPABILITIES),
        _make_record(game_id=2, game_date=date(2026, 6, 15), capabilities=DEFAULT_PILOT_CAPABILITIES),
    ]
    sim_flat = simulate_character_season(rookie, recs_flat)
    for g in sim_flat.games:
        assert g.rookie_phase is RookiePhase.FALLBACK_FLAT
        assert g.detail(AttributeCode.CON).lineage_weight == Decimal("1.0")


# ---------------------------------------------------------------------------
# 驗收條件 #10, #11, #12：能力開關跳過標記、參數 JSON 序列化、無貶損文案、無 models/api 依賴
# ---------------------------------------------------------------------------

def test_capability_switches_skip_events_and_params_json_and_neutral_codes():
    # 參數序列化與反序列化 round-trip
    raw_json = DEFAULT_R1_PARAMS.to_json_str()
    parsed = json.loads(raw_json)
    assert parsed["ruleset_code"] == R1_RULESET_CODE == "R1"
    assert parsed["params_version"] == R1_PARAMS_VERSION == "r1.v1"
    restored = R1Params.from_json_dict(parsed)
    assert restored == DEFAULT_R1_PARAMS
    with pytest.raises(ValueError):
        R1Params.from_json_dict({"unknown_param": "1"})

    # 預設能力下跳過的事件必標記 league_not_recorded，不視為失敗
    char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("40"),
        activated_at=_activated(2026, 4, 1),
    )
    rec = _make_record(
        game_id=1,
        game_date=date(2026, 4, 5),
        batting=BattingAggregate(
            lineup_row_count=1, batting_line_count=1, pa=4, ab=4, h=2, b2=1, rbi=2, sb=1, e=0, position_codes=("CF",)
        ),
        pitching=PitchingAggregate(pitching_line_count=1, outs=3, bf=3, h=0, bb=0, hp=0, so=2),
        is_mvp=True,
        capabilities=DEFAULT_PILOT_CAPABILITIES,
    )
    sim = simulate_character_season(char, [rec])
    g = sim.games[0]
    assert g.ruleset_code == "R1"
    assert g.params_version == R1_PARAMS_VERSION

    # POW（extra_base_hit / rbi）、SPD（stolen_base）、DEF（fielding_zero_error）、
    # ARM（outfield_appearance）、CTL（pitching_control）、STA（sacrifice / mvp）皆應標為 league_not_recorded
    assert {s.code for s in g.detail(AttributeCode.POW).skipped_events} == {
        EventCode.EXTRA_BASE_HIT,
        EventCode.RBI,
    }
    assert {s.code for s in g.detail(AttributeCode.SPD).skipped_events} == {EventCode.STOLEN_BASE}
    assert {s.code for s in g.detail(AttributeCode.DEF).skipped_events} == {EventCode.FIELDING_ZERO_ERROR}
    assert {s.code for s in g.detail(AttributeCode.ARM).skipped_events} == {EventCode.OUTFIELD_APPEARANCE}
    assert {s.code for s in g.detail(AttributeCode.CTL).skipped_events} == {EventCode.PITCHING_CONTROL}
    assert {s.code for s in g.detail(AttributeCode.STA).skipped_events} == {EventCode.SACRIFICE, EventCode.MVP}
    for attr in ALL_ATTRIBUTES:
        for s in g.detail(attr).skipped_events:
            assert s.reason is EventSkipReason.LEAGUE_NOT_RECORDED

    # 輸出不含貶損字眼（僅機器代碼與數字）
    serialized = sim.to_json_str().lower()
    for forbidden in ("退化", "能力下降", "低潮", "懲罰", "表現差", "slump", "penalty", "degrad", "fail"):
        assert forbidden not in serialized


def test_engine_does_not_import_models_or_api():
    """設計文件 §4.1：引擎不讀寫資料庫，不可 import app.life.models 或 app.life.api。"""
    backend_dir = REPO_ROOT / "backend"
    env = {
        **os.environ,
        "PYTHONPATH": str(backend_dir),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    env.pop("DATABASE_URL", None)
    with tempfile.TemporaryDirectory(prefix="bl09-import-check-") as work_dir:
        proc = subprocess.run(
            [
                sys.executable,
                "-c",
                (
                    "import sys; "
                    "import app.life.engine, app.life.r1_params; "
                    "assert 'app.life.models' not in sys.modules, 'models imported'; "
                    "assert 'app.life.api' not in sys.modules, 'api imported'; "
                    "assert 'sqlalchemy' not in sys.modules, 'sqlalchemy imported'"
                ),
            ],
            cwd=work_dir,
            env=env,
            capture_output=True,
            text=True,
        )
    assert proc.returncode == 0, f"stdout={proc.stdout!r}\nstderr={proc.stderr!r}"


# ---------------------------------------------------------------------------
# 驗收條件 #13：驗證 fixtures/life/bl04_dataset.json 中由 BL08 留待 BL09 的成長旗標
# ---------------------------------------------------------------------------

def test_bl04_dataset_growth_flags_deferred_from_bl08(db_session, client):
    """以真實 BL08 聚合結果接 BL09 引擎，驗證 BL04 資料集所有屬於 BL09 的 expected 旗標。"""
    dataset = json.loads(FIXTURE_DATASET_PATH.read_text(encoding="utf-8"))
    cases_by_id = {c["case_id"]: c for c in dataset["cases"]}

    league = make_league(
        db_session,
        name=dataset["league"]["name"],
        slug="bl09-bl04-synth",
        sport=dataset["league"]["sport"],
    )
    admin = make_user(
        db_session,
        email="bl09-admin@bl04.invalid",
        role="admin",
        league_id=league.id,
        display_name="BL09 測試管理員",
    )
    season = Season(
        league_id=league.id,
        year=dataset["season"]["year"],
        name=dataset["season"]["name"],
        innings_per_game=dataset["season"]["innings_per_game"],
        is_current=True,
    )
    db_session.add(season)
    db_session.flush()

    team_ids: dict[str, int] = {}
    for t in dataset["teams"]:
        team = Team(league_id=league.id, name=t["name"])
        db_session.add(team)
        db_session.flush()
        team_ids[t["team_key"]] = team.id

    player_ids: dict[str, int] = {}
    player_numbers: dict[str, int] = {}
    for p in dataset["players"]:
        player = Player(
            league_id=league.id,
            team_id=team_ids[p["team_key"]],
            name=p["name"],
            number=p["number"],
            positions=p["positions"],
        )
        db_session.add(player)
        db_session.flush()
        player_ids[p["player_key"]] = player.id
        player_numbers[p["player_key"]] = p["number"]

    pos_ids = {
        pos.code: pos.id
        for pos in db_session.query(Position).filter(Position.league_id == league.id).all()
    }
    headers = auth_headers(admin)

    def seed_and_aggregate(case_id: str, **agg_kwargs: Any):
        c = cases_by_id[case_id]
        caps = LeagueCapabilities.from_mapping(dataset["capability_profiles"][c["capability_profile"]])
        gid = _seed_game_via_api(
            client,
            headers=headers,
            season_id=season.id,
            team_ids=team_ids,
            pos_ids=pos_ids,
            player_numbers=player_numbers,
            g_spec=c["game"],
            sub=c,
            idem_suffix=f"bl09-{case_id}",
        )
        res = aggregate_season_games(
            db_session,
            league_id=league.id,
            season_id=season.id,
            capabilities=caps,
            game_ids=[gid],
            **agg_kwargs,
        )
        return gid, c["expected"], res

    base_char = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("40"),
        activated_at=_activated(2026, 4, 1),
    )

    # 1) BL04-A1：def_zero_error_awarded == False
    _, exp_a1, res_a1 = seed_and_aggregate("BL04-A1")
    sim_a1 = simulate_character_season(base_char, res_a1.records_for_player(player_ids["P_RED_01"]))
    def_a1 = sim_a1.games[0].detail(AttributeCode.DEF)
    assert exp_a1["players"][0]["def_zero_error_awarded"] is False
    assert EventCode.FIELDING_ZERO_ERROR not in {e.code for e in def_a1.events}
    assert any(s.code is EventCode.FIELDING_ZERO_ERROR for s in def_a1.skipped_events)

    # 2) BL04-A2：ctl_control_awarded == False
    _, exp_a2, res_a2 = seed_and_aggregate("BL04-A2")
    sim_a2 = simulate_character_season(base_char, res_a2.records_for_player(player_ids["P_RED_01"]))
    ctl_a2 = sim_a2.games[0].detail(AttributeCode.CTL)
    assert exp_a2["players"][0]["ctl_control_awarded"] is False
    assert EventCode.PITCHING_CONTROL not in {e.code for e in ctl_a2.events}
    assert any(s.code is EventCode.PITCHING_CONTROL for s in ctl_a2.skipped_events)

    # 3) BL04-B1：midseason_signup_effective_policy == next_calendar_day_asia_taipei
    _, exp_b1, res_b1 = seed_and_aggregate("BL04-B1")
    assert exp_b1["midseason_signup_effective_policy"] == "next_calendar_day_asia_taipei"
    char_b1_same_day = CharacterSnapshot.create(
        lineage=LineageCode.TWO_WAY,
        initial_attributes=_uniform_attrs("40"),
        activated_at=_activated(2026, 4, 12, 8, 0),  # 同日創角（start_time=NULL）
    )
    sim_b1 = simulate_character_season(char_b1_same_day, res_b1.records_for_player(player_ids["P_RED_02"]))
    assert sim_b1.games[0].counts_for_growth is False
    assert sim_b1.games[0].skip_growth_reason is GrowthSkipReason.BEFORE_ACTIVATION

    # 4) BL04-B2：和局 team_win_awarded == False
    _, exp_b2, res_b2 = seed_and_aggregate("BL04-B2")
    assert exp_b2["team_win_awarded"] is False
    sim_b2 = simulate_character_season(base_char, res_b2.records_for_player(player_ids["P_RED_02"]))
    for attr in ALL_ATTRIBUTES:
        assert EventCode.TEAM_WIN not in {e.code for e in sim_b2.games[0].detail(attr).events}

    # 5) BL04-E1：UNKNOWN 不發出場／外野 ARM／DEF 零失誤，不算缺賽且中斷缺賽連續計數
    _, exp_e1, res_e1 = seed_and_aggregate("BL04-E1")
    e1_p_exp = exp_e1["players"][0]
    e1_rec = res_e1.records_for_player(player_ids["P_RED_03"])[0]
    # 在 E1 前塞兩場同球員的已確認缺賽，驗證 E1 確實中斷缺賽連續性且不扣分
    def _pre_absences_for(pid: int) -> list[PlayerGameAggregate]:
        return [
            _make_record(
                game_id=9001,
                game_date=date(2026, 5, 3),
                appearance_status=AppearanceStatus.ABSENT_VERIFIED,
                appearance_basis=AppearanceBasis.VERIFIED_ABSENCE,
                batting=BattingAggregate(),
                capabilities=ALL_COMPLETE_CAPABILITIES,
                league_id=league.id,
                season_id=season.id,
                player_id=pid,
            ),
            _make_record(
                game_id=9002,
                game_date=date(2026, 5, 4),
                appearance_status=AppearanceStatus.ABSENT_VERIFIED,
                appearance_basis=AppearanceBasis.VERIFIED_ABSENCE,
                batting=BattingAggregate(),
                capabilities=ALL_COMPLETE_CAPABILITIES,
                league_id=league.id,
                season_id=season.id,
                player_id=pid,
            ),
        ]

    sim_e1 = simulate_character_season(base_char, [*_pre_absences_for(e1_rec.player_id), e1_rec])
    g_e1 = sim_e1.games[-1]
    assert e1_p_exp["appearance_gain_awarded"] is False and g_e1.counts_for_growth is False
    assert e1_p_exp["outfield_arm_awarded"] is False and g_e1.detail(AttributeCode.ARM).actual_delta == Decimal("0.00")
    assert e1_p_exp["def_zero_error_awarded"] is False and g_e1.detail(AttributeCode.DEF).actual_delta == Decimal("0.00")
    assert e1_p_exp["counts_as_absence"] is False and e1_p_exp["breaks_absence_streak"] is True
    assert g_e1.consecutive_absences_after == 0

    # 6) BL04-G1：無可出賽名單能力下，未出賽球員不計缺賽、不觸發退化且中斷缺賽連續計數
    gid_g1 = _seed_game_via_api(
        client,
        headers=headers,
        season_id=season.id,
        team_ids=team_ids,
        pos_ids=pos_ids,
        player_numbers=player_numbers,
        g_spec=cases_by_id["BL04-G1"]["game"],
        sub=cases_by_id["BL04-G1"],
        idem_suffix="bl09-BL04-G1",
    )
    caps_g1 = LeagueCapabilities.from_mapping(
        dataset["capability_profiles"][cases_by_id["BL04-G1"]["capability_profile"]]
    )
    res_g1 = aggregate_season_games(
        db_session,
        league_id=league.id,
        season_id=season.id,
        capabilities=caps_g1,
        game_ids=[gid_g1],
        available_rosters_by_game={
            gid_g1: {
                team_ids["TEAM_RED"]: [player_ids["P_RED_04"]],
                team_ids["TEAM_BLUE"]: [player_ids["P_BLUE_04"]],
            }
        },
    )
    for ul in cases_by_id["BL04-G1"]["expected"]["unlisted_players"]:
        ul_rec = res_g1.records_for_player(player_ids[ul["player_key"]])[0]
        sim_ul = simulate_character_season(base_char, [*_pre_absences_for(ul_rec.player_id), ul_rec])
        g_ul = sim_ul.games[-1]
        assert ul["counts_as_absence"] is False and g_ul.consecutive_absences_after == 0
        assert ul["absence_decay_triggered"] is False
        assert ul["breaks_absence_streak"] is True
        assert all(g_ul.detail(a).actual_delta == Decimal("0.00") for a in ALL_ATTRIBUTES)

    # 7) BL04-H1：素人出身無開季凍結日期時降級 fallback_flat、權重 1.0
    exp_h1 = cases_by_id["BL04-H1"]["expected"]
    rookie_char = CharacterSnapshot.create(
        lineage=LineageCode.ROOKIE,
        initial_attributes=_uniform_attrs("40"),
        activated_at=_activated(2026, 4, 1),
    )
    # 使用 A1 場次（同為 default_conservative 且無凍結日期）驗證素人降級
    sim_h1 = simulate_character_season(
        rookie_char,
        res_a1.records_for_player(player_ids["P_RED_01"]),
        season_start_date=dataset["season"]["start_date"],
        season_end_date=dataset["season"]["end_date"],
    )
    assert sim_h1.games[0].rookie_phase is RookiePhase.FALLBACK_FLAT
    assert sim_h1.games[0].rookie_phase.value == exp_h1["rookie_lineage_phase"]
    assert sim_h1.games[0].detail(AttributeCode.CON).lineage_weight == Decimal(str(exp_h1["rookie_lineage_weight"]))

    # 確認仍留待 BL05 / BL13 / BL14 的旗標均已明列
    assert "challenge_auto_award_allowed" in STILL_DEFERRED_BEYOND_BL09["BL04-B1"]
    assert "season_close_blocked_by_pending_game" in STILL_DEFERRED_BEYOND_BL09["BL04-H1"]
