"""野球人生 R1 計算引擎（BL09 · SPEC §2.2–§2.5、§3.2–§3.5、§15.1；設計文件 §4）。

純函式計算模組：
- 不讀寫資料庫，不 import `app.life.models` 或 `app.life.api`。
- 全部使用 `Decimal` 計算；事件明細不先捨入，每場每項屬性套上限後以
  `ROUND_HALF_UP` 四捨五入至小數第二位，再更新本季高點。
- 相同輸入必得逐位元相同的決定性輸出（不依賴 dict 順序、系統現在時間或亂數）。
- 引擎僅輸出機器代碼與數字，不含任何貶損或文案字串（文案由前端負責）。
"""
from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from app.life.r1_params import (
    ALL_ATTRIBUTES,
    BATTING_GROUP_ATTRIBUTES,
    DEFAULT_R1_PARAMS,
    FIELDER_GROUP_ATTRIBUTES,
    PITCHING_GROUP_ATTRIBUTES,
    AttributeCode,
    LineageCode,
    R1Params,
)

if TYPE_CHECKING:
    from app.life.aggregation import AppearanceStatus, PlayerGameAggregate, TeamResult

_QUANT_2DP = Decimal("0.01")
_ZERO = Decimal("0.00")


class EventCode(StrEnum):
    """§15.1 事件來源代碼。"""

    APPEARANCE = "appearance"
    TEAM_WIN = "team_win"
    HIT = "hit"
    EXTRA_BASE_HIT = "extra_base_hit"
    RBI = "rbi"
    WALK_OR_HBP = "walk_or_hbp"
    STOLEN_BASE = "stolen_base"
    FIELDING_ZERO_ERROR = "fielding_zero_error"
    PITCHING_SO = "pitching_so"
    OUTFIELD_APPEARANCE = "outfield_appearance"
    PITCHING_CONTROL = "pitching_control"
    PITCHING_OUTS = "pitching_outs"
    SACRIFICE = "sacrifice"
    THREE_HIT_GAME = "three_hit_game"
    MVP = "mvp"
    ABSENCE_ADJUSTMENT = "absence_adjustment"


class EventSkipReason(StrEnum):
    """事件被跳過的原因代碼（前端據此呈現中性提示，例如「本聯盟未記錄」）。"""

    LEAGUE_NOT_RECORDED = "league_not_recorded"


class GrowthSkipReason(StrEnum):
    """整場未產生屬性成長的原因代碼。"""

    BEFORE_ACTIVATION = "before_activation"
    APPEARANCE_UNKNOWN = "appearance_unknown"
    ABSENCE_BELOW_THRESHOLD = "absence_below_threshold"
    ABSENCE_CAPABILITY_DISABLED = "absence_capability_disabled"


class RookiePhase(StrEnum):
    """素人出身流派三等分階段代碼。"""

    EARLY = "early"
    MIDDLE = "middle"
    LATE = "late"
    FALLBACK_FLAT = "fallback_flat"


def _q2(val: Decimal) -> Decimal:
    return val.quantize(_QUANT_2DP, rounding=ROUND_HALF_UP)


def _normalize_attrs(
    raw: Mapping[AttributeCode | str, Decimal | int | str],
) -> dict[AttributeCode, Decimal]:
    result: dict[AttributeCode, Decimal] = {}
    for k, v in raw.items():
        code = k if isinstance(k, AttributeCode) else AttributeCode(str(k))
        if isinstance(v, (bool, float)):
            raise TypeError(
                f"初始屬性不可為 {type(v).__name__}（欄位 {code.value}），請傳入 Decimal、int 或 str"
            )
        if not isinstance(v, (Decimal, int, str)):
            raise TypeError(f"無法轉為 Decimal（欄位 {code.value}）：{type(v).__name__}")
        result[code] = _q2(v if isinstance(v, Decimal) else Decimal(str(v)))
    missing = [a.value for a in ALL_ATTRIBUTES if a not in result]
    if missing:
        raise ValueError(f"初始屬性缺少欄位：{missing}")
    return result


@dataclass(frozen=True)
class CharacterSnapshot:
    """引擎輸入之不可變角色快照（由呼叫端／BL10 自角色資料組裝）。"""

    lineage: LineageCode
    initial_attributes: tuple[tuple[AttributeCode, Decimal], ...]
    activated_at: datetime
    league_timezone: str = "Asia/Taipei"

    @classmethod
    def create(
        cls,
        *,
        lineage: LineageCode | str,
        initial_attributes: Mapping[AttributeCode | str, Decimal | int | str],
        activated_at: datetime,
        league_timezone: str = "Asia/Taipei",
    ) -> CharacterSnapshot:
        if activated_at.tzinfo is None:
            raise ValueError("activated_at 必須包含時區資訊（UTC）")
        lin = lineage if isinstance(lineage, LineageCode) else LineageCode(str(lineage))
        norm = _normalize_attrs(initial_attributes)
        ordered = tuple((attr, norm[attr]) for attr in ALL_ATTRIBUTES)
        return cls(
            lineage=lin,
            initial_attributes=ordered,
            activated_at=activated_at,
            league_timezone=league_timezone,
        )

    def initial_map(self) -> dict[AttributeCode, Decimal]:
        return dict(self.initial_attributes)


@dataclass(frozen=True)
class EventContribution:
    """單一已觸發來源事件對某項屬性的基礎貢獻（不先捨入）。"""

    code: EventCode
    count: int
    base_value: Decimal

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "code": self.code.value,
            "count": self.count,
            "base_value": str(self.base_value),
        }


@dataclass(frozen=True)
class SkippedEventDetail:
    """因能力開關非 complete 而跳過的事件標記（不視為失敗）。"""

    code: EventCode
    reason: EventSkipReason

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "code": self.code.value,
            "reason": self.reason.value,
        }


@dataclass(frozen=True)
class AttributeGameDetail:
    """單場單項屬性的完整計算明細與前後值。"""

    attribute: AttributeCode
    pre_value: Decimal
    post_value: Decimal
    season_peak: Decimal
    base_gain: Decimal
    events: tuple[EventContribution, ...]
    skipped_events: tuple[SkippedEventDetail, ...]
    observable: bool
    consistency_hit: bool
    consistency_window_size: int
    consistency_window_hits: int
    consistency_threshold: int
    consistency_mult: Decimal
    lineage_weight: Decimal
    item_mult: Decimal
    diminishing_mult: Decimal
    unrounded_delta: Decimal
    actual_delta: Decimal
    cap_value: Decimal
    was_capped: bool
    floor_value: Decimal
    was_floored: bool
    absence_adjustment_applied: bool

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "attribute": self.attribute.value,
            "pre_value": str(self.pre_value),
            "post_value": str(self.post_value),
            "season_peak": str(self.season_peak),
            "base_gain": str(self.base_gain),
            "events": [e.to_json_dict() for e in self.events],
            "skipped_events": [s.to_json_dict() for s in self.skipped_events],
            "observable": self.observable,
            "consistency_hit": self.consistency_hit,
            "consistency_window_size": self.consistency_window_size,
            "consistency_window_hits": self.consistency_window_hits,
            "consistency_threshold": self.consistency_threshold,
            "consistency_mult": str(self.consistency_mult),
            "lineage_weight": str(self.lineage_weight),
            "item_mult": str(self.item_mult),
            "diminishing_mult": str(self.diminishing_mult),
            "unrounded_delta": str(self.unrounded_delta),
            "actual_delta": str(self.actual_delta),
            "cap_value": str(self.cap_value),
            "was_capped": self.was_capped,
            "floor_value": str(self.floor_value),
            "was_floored": self.was_floored,
            "absence_adjustment_applied": self.absence_adjustment_applied,
        }


@dataclass(frozen=True)
class TrendCandidate:
    """§15.1 趨勢試算候選（僅試算，絕不改動任何正式屬性值）。"""

    attribute: AttributeCode
    prior_window_size: int
    recent_window_size: int
    prior_hit_rate: Decimal
    recent_hit_rate: Decimal
    drop_ratio: Decimal
    simulated_delta: Decimal
    trial_only: bool = True

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "attribute": self.attribute.value,
            "prior_window_size": self.prior_window_size,
            "recent_window_size": self.recent_window_size,
            "prior_hit_rate": str(self.prior_hit_rate),
            "recent_hit_rate": str(self.recent_hit_rate),
            "drop_ratio": str(self.drop_ratio),
            "simulated_delta": str(self.simulated_delta),
            "trial_only": self.trial_only,
        }


@dataclass(frozen=True)
class GameGrowthResult:
    """單場對單一角色的計算輸出（含不計成長場次，供賽後卡片顯示）。"""

    game_id: int
    game_code: str | None
    game_date: date
    data_version: int
    ruleset_code: str
    params_version: str
    counts_for_growth: bool
    skip_growth_reason: GrowthSkipReason | None
    appearance_status: AppearanceStatus
    team_result: TeamResult
    ordering_reliable: bool
    rookie_phase: RookiePhase | None
    consecutive_absences_after: int
    attributes: tuple[AttributeGameDetail, ...]
    trend_candidates: tuple[TrendCandidate, ...]

    def detail(self, attr: AttributeCode | str) -> AttributeGameDetail:
        code = attr if isinstance(attr, AttributeCode) else AttributeCode(str(attr))
        for item in self.attributes:
            if item.attribute is code:
                return item
        raise KeyError(f"找不到屬性明細：{attr!r}")

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "game_id": self.game_id,
            "game_code": self.game_code,
            "game_date": self.game_date.isoformat(),
            "data_version": self.data_version,
            "ruleset_code": self.ruleset_code,
            "params_version": self.params_version,
            "counts_for_growth": self.counts_for_growth,
            "skip_growth_reason": (
                self.skip_growth_reason.value if self.skip_growth_reason is not None else None
            ),
            "appearance_status": str(self.appearance_status),
            "team_result": str(self.team_result),
            "ordering_reliable": self.ordering_reliable,
            "rookie_phase": self.rookie_phase.value if self.rookie_phase is not None else None,
            "consecutive_absences_after": self.consecutive_absences_after,
            "attributes": [a.to_json_dict() for a in self.attributes],
            "trend_candidates": [t.to_json_dict() for t in self.trend_candidates],
        }


@dataclass(frozen=True)
class CharacterSeasonSimulation:
    """整個賽季序列的決定性 R1 計算結果。"""

    ruleset_code: str
    params_version: str
    params: R1Params
    lineage: LineageCode
    cap_value: Decimal
    initial_attributes: tuple[tuple[AttributeCode, Decimal], ...]
    final_attributes: tuple[tuple[AttributeCode, Decimal], ...]
    season_peaks: tuple[tuple[AttributeCode, Decimal], ...]
    games: tuple[GameGrowthResult, ...]

    def final_map(self) -> dict[AttributeCode, Decimal]:
        return dict(self.final_attributes)

    def peak_map(self) -> dict[AttributeCode, Decimal]:
        return dict(self.season_peaks)

    def to_json_dict(self) -> dict[str, Any]:
        return {
            "ruleset_code": self.ruleset_code,
            "params_version": self.params_version,
            "params": self.params.to_json_dict(),
            "lineage": self.lineage.value,
            "cap_value": str(self.cap_value),
            "initial_attributes": {k.value: str(v) for k, v in self.initial_attributes},
            "final_attributes": {k.value: str(v) for k, v in self.final_attributes},
            "season_peaks": {k.value: str(v) for k, v in self.season_peaks},
            "games": [g.to_json_dict() for g in self.games],
        }

    def to_json_str(self) -> str:
        return json.dumps(self.to_json_dict(), ensure_ascii=False, sort_keys=True)


# ---------------------------------------------------------------------------
# 純計算輔助函式
# ---------------------------------------------------------------------------

def _is_after_activation(
    rec: PlayerGameAggregate,
    character: CharacterSnapshot,
) -> bool:
    """判定該場是否於確認創角之後開賽（設計文件 §4.2、SPEC §14 時間基準）。"""
    tz = ZoneInfo(character.league_timezone)
    activated_local = character.activated_at.astimezone(tz)
    if rec.start_time_reliable and rec.start_time is not None:
        game_start_local = datetime.combine(rec.game_date, rec.start_time, tzinfo=tz)
        return game_start_local > activated_local
    # 無可信開賽時分時只比聯盟時區日期：晚於創角日才計，同日與之前不計
    return rec.game_date > activated_local.date()


def _diminishing_mult(pre_value: Decimal, params: R1Params) -> Decimal:
    if pre_value >= params.tier_high_min:
        return params.diminishing_high
    if pre_value >= params.tier_mid_min:
        return params.diminishing_mid
    return params.diminishing_low


def _consistency_threshold(pre_value: Decimal, params: R1Params) -> int:
    if pre_value >= params.tier_high_min:
        return params.consistency_threshold_high
    if pre_value >= params.tier_mid_min:
        return params.consistency_threshold_mid
    return params.consistency_threshold_low


def _rookie_phase_and_weight(
    *,
    game_date: date,
    season_thirds_observable: bool,
    season_start_date: date | None,
    season_end_date: date | None,
    params: R1Params,
) -> tuple[RookiePhase, Decimal]:
    if (
        not season_thirds_observable
        or season_start_date is None
        or season_end_date is None
        or season_end_date < season_start_date
    ):
        return RookiePhase.FALLBACK_FLAT, params.neutral_weight
    total_days = (season_end_date - season_start_date).days + 1
    elapsed = (game_date - season_start_date).days
    if elapsed * 3 < total_days:
        return RookiePhase.EARLY, params.rookie_early_weight
    if elapsed * 3 >= total_days * 2:
        return RookiePhase.LATE, params.rookie_late_weight
    return RookiePhase.MIDDLE, params.rookie_middle_weight


def _lineage_weight(
    *,
    lineage: LineageCode,
    attr: AttributeCode,
    rookie_weight: Decimal,
    params: R1Params,
) -> Decimal:
    if lineage is LineageCode.PITCHER:
        if attr in PITCHING_GROUP_ATTRIBUTES:
            return params.pitcher_favored_weight
        if attr in BATTING_GROUP_ATTRIBUTES:
            return params.pitcher_batting_weight
        return params.neutral_weight
    if lineage is LineageCode.BATTER:
        if attr in BATTING_GROUP_ATTRIBUTES:
            return params.batter_favored_weight
        if attr in PITCHING_GROUP_ATTRIBUTES:
            return params.batter_pitching_weight
        return params.neutral_weight
    if lineage is LineageCode.FIELDER:
        if attr in FIELDER_GROUP_ATTRIBUTES:
            return params.fielder_favored_weight
        return params.fielder_other_weight
    if lineage is LineageCode.ROOKIE:
        return rookie_weight
    # TWO_WAY
    return params.neutral_weight


def _has_pitched_in_game(rec: PlayerGameAggregate) -> bool:
    """本人本場是否實際有投球紀錄（與 BL08 投球出賽口徑一致）。"""
    pit = rec.pitching
    if pit.pitching_line_count == 0:
        return False
    return (
        pit.outs > 0
        or pit.bf > 0
        or (pit.h + pit.bb + pit.hp + pit.so + pit.r + pit.er + pit.wp + pit.np > 0)
    )


def _has_outfield_position(rec: PlayerGameAggregate, params: R1Params) -> bool:
    outfield_set = set(params.outfield_position_codes)
    return any(code in outfield_set for code in rec.batting.position_codes)


def _has_fielding_position_evidence(rec: PlayerGameAggregate, params: R1Params) -> bool:
    non_fielding = set(params.non_fielding_position_codes)
    if any(code not in non_fielding for code in rec.batting.position_codes):
        return True
    return rec.pitching.pitching_line_count > 0 and (
        rec.pitching.outs > 0 or rec.pitching.bf > 0
    )


def _evaluate_appeared_events(
    rec: PlayerGameAggregate,
    params: R1Params,
) -> tuple[
    dict[AttributeCode, list[EventContribution]],
    dict[AttributeCode, list[SkippedEventDetail]],
    dict[AttributeCode, bool],
    dict[AttributeCode, bool],
]:
    """依 §15.1 事件表計算本場已出賽球員的各屬性來源事件、跳過標記、可觀測性與專項命中。"""
    events_by_attr: dict[AttributeCode, list[EventContribution]] = {a: [] for a in ALL_ATTRIBUTES}
    skipped_by_attr: dict[AttributeCode, list[SkippedEventDetail]] = {a: [] for a in ALL_ATTRIBUTES}
    specific_hit: dict[AttributeCode, bool] = {a: False for a in ALL_ATTRIBUTES}

    obs = rec.observability
    bat = rec.batting
    pit = rec.pitching

    # 1. 正式出賽（八項各 0.30，STA 再加 0.80；STA 依 §15.1 另將正式出賽視為專項命中）
    if obs.appearance:
        for attr in ALL_ATTRIBUTES:
            val = (
                params.appearance_all_gain + params.appearance_sta_extra
                if attr is AttributeCode.STA
                else params.appearance_all_gain
            )
            events_by_attr[attr].append(EventContribution(EventCode.APPEARANCE, 1, val))
        specific_hit[AttributeCode.STA] = True
    else:
        for attr in ALL_ATTRIBUTES:
            skipped_by_attr[attr].append(
                SkippedEventDetail(EventCode.APPEARANCE, EventSkipReason.LEAGUE_NOT_RECORDED)
            )

    # 2. 出賽且球隊勝（只有 TeamResult.WIN 才給；和局、敗、未知皆不給）
    if obs.team_win:
        if rec.team_result == "win":
            for attr in ALL_ATTRIBUTES:
                val = (
                    params.team_win_all_gain + params.team_win_sta_extra
                    if attr is AttributeCode.STA
                    else params.team_win_all_gain
                )
                events_by_attr[attr].append(EventContribution(EventCode.TEAM_WIN, 1, val))
    else:
        for attr in ALL_ATTRIBUTES:
            skipped_by_attr[attr].append(
                SkippedEventDetail(EventCode.TEAM_WIN, EventSkipReason.LEAGUE_NOT_RECORDED)
            )

    # 3. 安打（CON 0.80/支，上限 3）
    if obs.hit:
        hit_cnt = min(bat.h, params.hit_cap)
        if hit_cnt > 0:
            events_by_attr[AttributeCode.CON].append(
                EventContribution(EventCode.HIT, hit_cnt, params.hit_gain * hit_cnt)
            )
            specific_hit[AttributeCode.CON] = True
    else:
        skipped_by_attr[AttributeCode.CON].append(
            SkippedEventDetail(EventCode.HIT, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 4. 二壘打、三壘打、全壘打（POW 0.80/1.00/1.50，取最高 2 筆，另計安打）
    if obs.extra_base_hit:
        xbh_pool = (
            [params.home_run_gain] * bat.hr
            + [params.triple_gain] * bat.b3
            + [params.double_gain] * bat.b2
        )
        if xbh_pool:
            xbh_pool.sort(reverse=True)
            top = xbh_pool[: params.extra_base_cap]
            events_by_attr[AttributeCode.POW].append(
                EventContribution(
                    EventCode.EXTRA_BASE_HIT,
                    len(top),
                    sum(top, Decimal("0")),
                )
            )
            specific_hit[AttributeCode.POW] = True
    else:
        skipped_by_attr[AttributeCode.POW].append(
            SkippedEventDetail(EventCode.EXTRA_BASE_HIT, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 5. 打點（POW 0.80，有打點計 1 次）
    if obs.rbi:
        if bat.rbi > 0 and params.rbi_cap > 0:
            events_by_attr[AttributeCode.POW].append(
                EventContribution(EventCode.RBI, 1, params.rbi_gain)
            )
            specific_hit[AttributeCode.POW] = True
    else:
        skipped_by_attr[AttributeCode.POW].append(
            SkippedEventDetail(EventCode.RBI, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 6. 保送或觸身（EYE 0.80/次，合計上限 2）
    if obs.walk_or_hbp:
        eye_cnt = min(bat.bb + bat.hp, params.walk_or_hbp_cap)
        if eye_cnt > 0:
            events_by_attr[AttributeCode.EYE].append(
                EventContribution(
                    EventCode.WALK_OR_HBP,
                    eye_cnt,
                    params.walk_or_hbp_gain * eye_cnt,
                )
            )
            specific_hit[AttributeCode.EYE] = True
    else:
        skipped_by_attr[AttributeCode.EYE].append(
            SkippedEventDetail(EventCode.WALK_OR_HBP, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 7. 盜壘成功（SPD 1.00/次，上限 2）
    if obs.stolen_base:
        sb_cnt = min(bat.sb, params.stolen_base_cap)
        if sb_cnt > 0:
            events_by_attr[AttributeCode.SPD].append(
                EventContribution(
                    EventCode.STOLEN_BASE,
                    sb_cnt,
                    params.stolen_base_gain * sb_cnt,
                )
            )
            specific_hit[AttributeCode.SPD] = True
    else:
        skipped_by_attr[AttributeCode.SPD].append(
            SkippedEventDetail(EventCode.STOLEN_BASE, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 8. 確認守備且個人零失誤（DEF 0.80，上限 1）
    if obs.fielding_zero_error:
        if (
            params.fielding_zero_error_cap > 0
            and _has_fielding_position_evidence(rec, params)
            and bat.e == 0
        ):
            events_by_attr[AttributeCode.DEF].append(
                EventContribution(
                    EventCode.FIELDING_ZERO_ERROR,
                    1,
                    params.fielding_zero_error_gain,
                )
            )
            specific_hit[AttributeCode.DEF] = True
    else:
        skipped_by_attr[AttributeCode.DEF].append(
            SkippedEventDetail(EventCode.FIELDING_ZERO_ERROR, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 9a. 奪三振（ARM 0.80/K，上限 3）
    if obs.pitching_so:
        so_cnt = min(pit.so, params.pitching_so_cap)
        if so_cnt > 0:
            events_by_attr[AttributeCode.ARM].append(
                EventContribution(
                    EventCode.PITCHING_SO,
                    so_cnt,
                    params.pitching_so_gain * so_cnt,
                )
            )
            specific_hit[AttributeCode.ARM] = True
    else:
        skipped_by_attr[AttributeCode.ARM].append(
            SkippedEventDetail(EventCode.PITCHING_SO, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 9b. 外野出場（ARM 0.80，上限 1）
    if obs.outfield_appearance:
        outfield_set = set(params.outfield_position_codes)
        if (
            params.outfield_appearance_cap > 0
            and any(code in outfield_set for code in bat.position_codes)
        ):
            events_by_attr[AttributeCode.ARM].append(
                EventContribution(
                    EventCode.OUTFIELD_APPEARANCE,
                    1,
                    params.outfield_appearance_gain,
                )
            )
            specific_hit[AttributeCode.ARM] = True
    else:
        skipped_by_attr[AttributeCode.ARM].append(
            SkippedEventDetail(EventCode.OUTFIELD_APPEARANCE, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 10. 控球達標（面對 >= 3 人、四死球 = 0、被安打 <= 1 → CTL 1.00，上限 1）
    if obs.pitching_control:
        if (
            pit.bf >= params.pitching_control_min_bf
            and (pit.bb + pit.hp) == 0
            and pit.h <= params.pitching_control_max_h
        ):
            events_by_attr[AttributeCode.CTL].append(
                EventContribution(
                    EventCode.PITCHING_CONTROL,
                    1,
                    params.pitching_control_gain,
                )
            )
            specific_hit[AttributeCode.CTL] = True
    else:
        skipped_by_attr[AttributeCode.CTL].append(
            SkippedEventDetail(EventCode.PITCHING_CONTROL, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 11. 投球取得出局數（STA 每滿 3 出局 0.80，上限 3）
    if obs.pitching_outs:
        out_units = min(pit.outs // params.pitching_outs_unit, params.pitching_outs_cap)
        if out_units > 0:
            events_by_attr[AttributeCode.STA].append(
                EventContribution(
                    EventCode.PITCHING_OUTS,
                    out_units,
                    params.pitching_outs_gain * out_units,
                )
            )
            specific_hit[AttributeCode.STA] = True
    else:
        skipped_by_attr[AttributeCode.STA].append(
            SkippedEventDetail(EventCode.PITCHING_OUTS, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 12. 犧牲觸擊或高飛犧牲打（CON、STA 各 0.80/次，合計上限 2；球隊輸球照給）
    if obs.sacrifice:
        sac_cnt = min(bat.sh + bat.sf, params.sacrifice_cap)
        if sac_cnt > 0:
            sac_val = params.sacrifice_gain * sac_cnt
            events_by_attr[AttributeCode.CON].append(
                EventContribution(EventCode.SACRIFICE, sac_cnt, sac_val)
            )
            events_by_attr[AttributeCode.STA].append(
                EventContribution(EventCode.SACRIFICE, sac_cnt, sac_val)
            )
            specific_hit[AttributeCode.CON] = True
            specific_hit[AttributeCode.STA] = True
    else:
        skipped_by_attr[AttributeCode.CON].append(
            SkippedEventDetail(EventCode.SACRIFICE, EventSkipReason.LEAGUE_NOT_RECORDED)
        )
        skipped_by_attr[AttributeCode.STA].append(
            SkippedEventDetail(EventCode.SACRIFICE, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 13a. 單場 >= 3 安（猛打賞：CON 2.00，上限 1）
    if obs.three_hit_game:
        if bat.h >= params.three_hit_game_min_h:
            events_by_attr[AttributeCode.CON].append(
                EventContribution(EventCode.THREE_HIT_GAME, 1, params.three_hit_game_gain)
            )
            specific_hit[AttributeCode.CON] = True
    else:
        skipped_by_attr[AttributeCode.CON].append(
            SkippedEventDetail(EventCode.THREE_HIT_GAME, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 13b. 正式 MVP（STA 2.00，上限 1；依 §15.1 排除於一致性專項命中外）
    if obs.mvp:
        if rec.is_mvp:
            events_by_attr[AttributeCode.STA].append(
                EventContribution(EventCode.MVP, 1, params.mvp_gain)
            )
    else:
        skipped_by_attr[AttributeCode.STA].append(
            SkippedEventDetail(EventCode.MVP, EventSkipReason.LEAGUE_NOT_RECORDED)
        )

    # 各屬性在本場是否具有專項觀測機會（設計文件 §4.2 2026-12-19 修訂）：
    # 除了聯盟能力開關，亦須看本人本場是否具有對應機會：
    # - CON / POW / EYE：須本場有打席（pa > 0）
    # - ARM：須本場有投球（且 pitching_so 可觀測），或守外野且 outfield_appearance 可觀測
    # - CTL：須本場有投球（且 pitching_control 可觀測）
    # - SPD / DEF：維持以聯盟能力開關判定
    # - STA：不變
    has_pa = bat.pa > 0
    has_pitched = _has_pitched_in_game(rec)
    has_outfield = _has_outfield_position(rec, params)
    observable_by_attr: dict[AttributeCode, bool] = {
        AttributeCode.POW: (obs.extra_base_hit or obs.rbi) and has_pa,
        AttributeCode.CON: (obs.hit or obs.sacrifice or obs.three_hit_game) and has_pa,
        AttributeCode.EYE: obs.walk_or_hbp and has_pa,
        AttributeCode.SPD: obs.stolen_base,
        AttributeCode.DEF: obs.fielding_zero_error,
        AttributeCode.ARM: (obs.pitching_so and has_pitched) or (obs.outfield_appearance and has_outfield),
        AttributeCode.CTL: obs.pitching_control and has_pitched,
        AttributeCode.STA: obs.appearance or obs.pitching_outs or obs.sacrifice,
    }

    return events_by_attr, skipped_by_attr, observable_by_attr, specific_hit


def _compute_consistency_mult(
    *,
    observable: bool,
    window_size: int,
    window_hits: int,
    threshold: int,
    params: R1Params,
) -> Decimal:
    """依 §15.1：少於 5 場、門檻為 0 或本場無觀測機會時為 1；其餘先比兩倍門檻再比門檻。"""
    if not observable or threshold == 0 or window_size < params.consistency_window_size:
        return params.consistency_mult_met
    if window_hits >= threshold * 2:
        return params.consistency_mult_double
    if window_hits >= threshold:
        return params.consistency_mult_met
    return params.consistency_mult_below


def _build_no_change_details(
    *,
    current: Mapping[AttributeCode, Decimal],
    peaks: Mapping[AttributeCode, Decimal],
    initial: Mapping[AttributeCode, Decimal],
    cap: Decimal,
    params: R1Params,
    skipped_events_by_attr: Mapping[AttributeCode, Sequence[SkippedEventDetail]] | None = None,
) -> tuple[AttributeGameDetail, ...]:
    details: list[AttributeGameDetail] = []
    for attr in ALL_ATTRIBUTES:
        val = current[attr]
        peak = peaks[attr]
        floor_val = max(initial[attr], _q2(peak * params.floor_peak_ratio))
        skipped = tuple(skipped_events_by_attr.get(attr, ())) if skipped_events_by_attr else ()
        details.append(
            AttributeGameDetail(
                attribute=attr,
                pre_value=val,
                post_value=val,
                season_peak=peak,
                base_gain=_ZERO,
                events=(),
                skipped_events=skipped,
                observable=False,
                consistency_hit=False,
                consistency_window_size=0,
                consistency_window_hits=0,
                consistency_threshold=_consistency_threshold(val, params),
                consistency_mult=params.consistency_mult_met,
                lineage_weight=params.neutral_weight,
                item_mult=params.item_mult_default,
                diminishing_mult=_diminishing_mult(val, params),
                unrounded_delta=_ZERO,
                actual_delta=_ZERO,
                cap_value=cap,
                was_capped=False,
                floor_value=floor_val,
                was_floored=False,
                absence_adjustment_applied=False,
            )
        )
    return tuple(details)


def simulate_character_season(
    character: CharacterSnapshot,
    records: Sequence[PlayerGameAggregate],
    *,
    params: R1Params = DEFAULT_R1_PARAMS,
    params_by_game: Mapping[int, R1Params] | None = None,
    season_start_date: date | None = None,
    season_end_date: date | None = None,
    enable_trend_trial: bool = False,
) -> CharacterSeasonSimulation:
    """依序計算角色於整個賽季（或指定場次序列）的 R1 屬性成長明細與前後值。

    Args:
        character: 不可變角色快照（流派、初始八項屬性、創角確認時間與聯盟時區）。
        records: BL08 輸出的單一球員每場聚合結果序列；函式內部仍會以 `(sort_key, game_id)`
            做決定性排序以確保相同輸入必得逐位元相同輸出。
        params: 預設 R1 數值參數，預設為 `DEFAULT_R1_PARAMS`。
        params_by_game: 選填，BL12 逐場規則集參數對照（game_id -> R1Params）；缺鍵時退回 `params`。
            跨場狀態（目前值、本季高點、一致性觀察窗、連續缺賽）照常延續，每場倍率與門檻依該場版本判定。
        season_start_date: 選填，開季凍結賽季起始日（僅素人出身且 `season_thirds` 可觀測時生效）。
        season_end_date: 選填，開季凍結賽季結束日。
        enable_trend_trial: 是否執行 §15.1 趨勢試算（只輸出候選，絕不改動任何屬性數值）。
    """
    if records:
        leagues = {r.league_id for r in records}
        seasons = {r.season_id for r in records}
        players = {r.player_id for r in records}
        if len(leagues) > 1 or len(seasons) > 1 or len(players) > 1:
            raise ValueError(
                "records 必須屬於同一個聯盟、賽季與球員，"
                f"實際收到 leagues={sorted(leagues)} seasons={sorted(seasons)} players={sorted(players)}"
            )

    initial = character.initial_map()
    current: dict[AttributeCode, Decimal] = dict(initial)
    peaks: dict[AttributeCode, Decimal] = dict(initial)
    cap = params.cap_two_way if character.lineage is LineageCode.TWO_WAY else params.cap_standard

    # 每項屬性的可觀測出賽專項命中歷史（僅納入計入成長且該屬性可觀測的已出賽場次）
    obs_history: dict[AttributeCode, list[bool]] = {a: [] for a in ALL_ATTRIBUTES}
    last_trend_trigger_idx: dict[AttributeCode, int | None] = {a: None for a in ALL_ATTRIBUTES}
    consecutive_absences = 0

    ordered_records = sorted(records, key=lambda r: (r.sort_key, r.game_id))
    game_results: list[GameGrowthResult] = []

    for rec in ordered_records:
        game_params = (
            params_by_game.get(rec.game_id, params)
            if params_by_game is not None
            else params
        )
        game_cap = (
            game_params.cap_two_way
            if character.lineage is LineageCode.TWO_WAY
            else game_params.cap_standard
        )

        rookie_phase: RookiePhase | None = None
        rookie_weight = game_params.neutral_weight
        if character.lineage is LineageCode.ROOKIE:
            rookie_phase, rookie_weight = _rookie_phase_and_weight(
                game_date=rec.game_date,
                season_thirds_observable=rec.observability.season_thirds,
                season_start_date=season_start_date,
                season_end_date=season_end_date,
                params=game_params,
            )

        # 1. 創角生效前（含無可信開賽時間時的創角當天）不計成長，仍輸出明細供卡片顯示
        if not _is_after_activation(rec, character):
            game_results.append(
                GameGrowthResult(
                    game_id=rec.game_id,
                    game_code=rec.game_code,
                    game_date=rec.game_date,
                    data_version=rec.data_version,
                    ruleset_code=game_params.ruleset_code,
                    params_version=game_params.params_version,
                    counts_for_growth=False,
                    skip_growth_reason=GrowthSkipReason.BEFORE_ACTIVATION,
                    appearance_status=rec.appearance_status,
                    team_result=rec.team_result,
                    ordering_reliable=rec.ordering_reliable,
                    rookie_phase=rookie_phase,
                    consecutive_absences_after=consecutive_absences,
                    attributes=_build_no_change_details(
                        current=current,
                        peaks=peaks,
                        initial=initial,
                        cap=game_cap,
                        params=game_params,
                    ),
                    trend_candidates=(),
                )
            )
            continue

        # 2. 未知出賽：不成長、不累計缺賽、中斷缺賽連續性
        if rec.appearance_status == "unknown":
            consecutive_absences = 0
            game_results.append(
                GameGrowthResult(
                    game_id=rec.game_id,
                    game_code=rec.game_code,
                    game_date=rec.game_date,
                    data_version=rec.data_version,
                    ruleset_code=game_params.ruleset_code,
                    params_version=game_params.params_version,
                    counts_for_growth=False,
                    skip_growth_reason=GrowthSkipReason.APPEARANCE_UNKNOWN,
                    appearance_status=rec.appearance_status,
                    team_result=rec.team_result,
                    ordering_reliable=rec.ordering_reliable,
                    rookie_phase=rookie_phase,
                    consecutive_absences_after=consecutive_absences,
                    attributes=_build_no_change_details(
                        current=current,
                        peaks=peaks,
                        initial=initial,
                        cap=game_cap,
                        params=game_params,
                    ),
                    trend_candidates=(),
                )
            )
            continue

        # 3. 確定缺賽：僅在 absence 能力開關為 complete 時累計；連續第 3 場起套固定減量與地板
        if rec.appearance_status == "absent_verified":
            if not rec.observability.absence:
                consecutive_absences = 0
                skipped_abs = {
                    a: [
                        SkippedEventDetail(
                            EventCode.ABSENCE_ADJUSTMENT,
                            EventSkipReason.LEAGUE_NOT_RECORDED,
                        )
                    ]
                    for a in ALL_ATTRIBUTES
                }
                game_results.append(
                    GameGrowthResult(
                        game_id=rec.game_id,
                        game_code=rec.game_code,
                        game_date=rec.game_date,
                        data_version=rec.data_version,
                        ruleset_code=game_params.ruleset_code,
                        params_version=game_params.params_version,
                        counts_for_growth=False,
                        skip_growth_reason=GrowthSkipReason.ABSENCE_CAPABILITY_DISABLED,
                        appearance_status=rec.appearance_status,
                        team_result=rec.team_result,
                        ordering_reliable=rec.ordering_reliable,
                        rookie_phase=rookie_phase,
                        consecutive_absences_after=consecutive_absences,
                        attributes=_build_no_change_details(
                            current=current,
                            peaks=peaks,
                            initial=initial,
                            cap=game_cap,
                            params=game_params,
                            skipped_events_by_attr=skipped_abs,
                        ),
                        trend_candidates=(),
                    )
                )
                continue

            consecutive_absences += 1
            if consecutive_absences < game_params.absence_decay_start_streak:
                game_results.append(
                    GameGrowthResult(
                        game_id=rec.game_id,
                        game_code=rec.game_code,
                        game_date=rec.game_date,
                        data_version=rec.data_version,
                        ruleset_code=game_params.ruleset_code,
                        params_version=game_params.params_version,
                        counts_for_growth=False,
                        skip_growth_reason=GrowthSkipReason.ABSENCE_BELOW_THRESHOLD,
                        appearance_status=rec.appearance_status,
                        team_result=rec.team_result,
                        ordering_reliable=rec.ordering_reliable,
                        rookie_phase=rookie_phase,
                        consecutive_absences_after=consecutive_absences,
                        attributes=_build_no_change_details(
                            current=current,
                            peaks=peaks,
                            initial=initial,
                            cap=game_cap,
                            params=game_params,
                        ),
                        trend_candidates=(),
                    )
                )
                continue

            # 連續第 3 場起缺賽狀態調整（不乘成長係數、不穿越地板 max(初始值, 高點 * 0.85)）
            pre_frozen = dict(current)
            attr_details: list[AttributeGameDetail] = []
            for attr in ALL_ATTRIBUTES:
                pre_val = pre_frozen[attr]
                peak = peaks[attr]
                floor_val = max(initial[attr], _q2(peak * game_params.floor_peak_ratio))
                penalty = (
                    game_params.absence_decay_sta
                    if attr is AttributeCode.STA
                    else game_params.absence_decay_other
                )
                unrounded_delta = -penalty
                raw_after = pre_val + unrounded_delta
                was_floored = raw_after < floor_val
                post_val = _q2(max(raw_after, floor_val))
                actual_delta = post_val - pre_val
                current[attr] = post_val

                attr_details.append(
                    AttributeGameDetail(
                        attribute=attr,
                        pre_value=pre_val,
                        post_value=post_val,
                        season_peak=peak,
                        base_gain=unrounded_delta,
                        events=(EventContribution(EventCode.ABSENCE_ADJUSTMENT, 1, unrounded_delta),),
                        skipped_events=(),
                        observable=False,
                        consistency_hit=False,
                        consistency_window_size=0,
                        consistency_window_hits=0,
                        consistency_threshold=_consistency_threshold(pre_val, game_params),
                        consistency_mult=game_params.neutral_weight,
                        lineage_weight=game_params.neutral_weight,
                        item_mult=game_params.item_mult_default,
                        diminishing_mult=game_params.neutral_weight,
                        unrounded_delta=unrounded_delta,
                        actual_delta=actual_delta,
                        cap_value=game_cap,
                        was_capped=False,
                        floor_value=floor_val,
                        was_floored=was_floored,
                        absence_adjustment_applied=True,
                    )
                )

            game_results.append(
                GameGrowthResult(
                    game_id=rec.game_id,
                    game_code=rec.game_code,
                    game_date=rec.game_date,
                    data_version=rec.data_version,
                    ruleset_code=game_params.ruleset_code,
                    params_version=game_params.params_version,
                    counts_for_growth=True,
                    skip_growth_reason=None,
                    appearance_status=rec.appearance_status,
                    team_result=rec.team_result,
                    ordering_reliable=rec.ordering_reliable,
                    rookie_phase=rookie_phase,
                    consecutive_absences_after=consecutive_absences,
                    attributes=tuple(attr_details),
                    trend_candidates=(),
                )
            )
            continue

        # 4. 正式出賽（APPEARED）：回歸清零缺賽計數，凍結賽前八項值並依 §15.1 結算
        consecutive_absences = 0
        pre_frozen = dict(current)
        events_by_attr, skipped_by_attr, observable_by_attr, specific_hit = (
            _evaluate_appeared_events(rec, game_params)
        )

        attr_details = []
        trend_candidates: list[TrendCandidate] = []

        for attr in ALL_ATTRIBUTES:
            pre_val = pre_frozen[attr]
            peak = peaks[attr]
            floor_val = max(initial[attr], _q2(peak * game_params.floor_peak_ratio))
            is_obs = observable_by_attr[attr]
            is_hit = specific_hit[attr]

            # 只有該屬性本場具觀測機會時才進入近五場一致性觀察窗（§15.1）
            if is_obs:
                obs_history[attr].append(is_hit)
                recent_window = obs_history[attr][-game_params.consistency_window_size :]
                win_size = len(recent_window)
                win_hits = sum(1 for h in recent_window if h)
            else:
                recent_window = obs_history[attr][-game_params.consistency_window_size :]
                win_size = len(recent_window)
                win_hits = sum(1 for h in recent_window if h)

            threshold = _consistency_threshold(pre_val, game_params)
            c_mult = _compute_consistency_mult(
                observable=is_obs,
                window_size=win_size,
                window_hits=win_hits,
                threshold=threshold,
                params=game_params,
            )
            l_weight = _lineage_weight(
                lineage=character.lineage,
                attr=attr,
                rookie_weight=rookie_weight,
                params=game_params,
            )
            i_mult = game_params.item_mult_default
            d_mult = _diminishing_mult(pre_val, game_params)

            ev_list = tuple(events_by_attr[attr])
            base_gain = sum((e.base_value for e in ev_list), Decimal("0"))
            unrounded_delta = base_gain * c_mult * l_weight * i_mult * d_mult
            raw_after = pre_val + unrounded_delta
            # BL13a（BL12 審查重要 1）：上限只擋增加，絕不砍掉玩家已取得的成長
            effective_cap = max(game_cap, pre_val)
            was_capped = raw_after > effective_cap
            capped_after = min(raw_after, effective_cap)
            post_val = _q2(capped_after)
            actual_delta = post_val - pre_val
            new_peak = max(peak, post_val)

            current[attr] = post_val
            peaks[attr] = new_peak

            attr_details.append(
                AttributeGameDetail(
                    attribute=attr,
                    pre_value=pre_val,
                    post_value=post_val,
                    season_peak=new_peak,
                    base_gain=base_gain,
                    events=ev_list,
                    skipped_events=tuple(skipped_by_attr[attr]),
                    observable=is_obs,
                    consistency_hit=is_hit,
                    consistency_window_size=win_size,
                    consistency_window_hits=win_hits,
                    consistency_threshold=threshold,
                    consistency_mult=c_mult,
                    lineage_weight=l_weight,
                    item_mult=i_mult,
                    diminishing_mult=d_mult,
                    unrounded_delta=unrounded_delta,
                    actual_delta=actual_delta,
                    cap_value=game_cap,
                    was_capped=was_capped,
                    floor_value=floor_val,
                    was_floored=False,
                    absence_adjustment_applied=False,
                )
            )

            # §15.1 趨勢試算（不重疊前 10 場 vs 近 5 場，前期 >= 40%、降幅 >= 30pp，每 5 場最多一次；不改屬性值）
            if enable_trend_trial and is_obs:
                hist = obs_history[attr]
                needed = game_params.trend_prior_window + game_params.trend_recent_window
                cur_idx = len(hist) - 1
                last_idx = last_trend_trigger_idx[attr]
                cooldown_ok = (
                    last_idx is None or (cur_idx - last_idx) >= game_params.trend_cooldown_games
                )
                if len(hist) >= needed and cooldown_ok:
                    recent_slice = hist[-game_params.trend_recent_window :]
                    prior_slice = hist[-needed : -game_params.trend_recent_window]
                    prior_rate = Decimal(sum(1 for x in prior_slice if x)) / Decimal(
                        game_params.trend_prior_window
                    )
                    recent_rate = Decimal(sum(1 for x in recent_slice if x)) / Decimal(
                        game_params.trend_recent_window
                    )
                    drop = prior_rate - recent_rate
                    if (
                        prior_rate >= game_params.trend_min_prior_rate
                        and drop >= game_params.trend_min_drop
                    ):
                        last_trend_trigger_idx[attr] = cur_idx
                        trend_candidates.append(
                            TrendCandidate(
                                attribute=attr,
                                prior_window_size=game_params.trend_prior_window,
                                recent_window_size=game_params.trend_recent_window,
                                prior_hit_rate=prior_rate,
                                recent_hit_rate=recent_rate,
                                drop_ratio=drop,
                                simulated_delta=game_params.trend_simulated_delta,
                                trial_only=True,
                            )
                        )

        game_results.append(
            GameGrowthResult(
                game_id=rec.game_id,
                game_code=rec.game_code,
                game_date=rec.game_date,
                data_version=rec.data_version,
                ruleset_code=game_params.ruleset_code,
                params_version=game_params.params_version,
                counts_for_growth=True,
                skip_growth_reason=None,
                appearance_status=rec.appearance_status,
                team_result=rec.team_result,
                ordering_reliable=rec.ordering_reliable,
                rookie_phase=rookie_phase,
                consecutive_absences_after=consecutive_absences,
                attributes=tuple(attr_details),
                trend_candidates=tuple(trend_candidates),
            )
        )

    return CharacterSeasonSimulation(
        ruleset_code=params.ruleset_code,
        params_version=params.params_version,
        params=params,
        lineage=character.lineage,
        cap_value=cap,
        initial_attributes=character.initial_attributes,
        final_attributes=tuple((a, current[a]) for a in ALL_ATTRIBUTES),
        season_peaks=tuple((a, peaks[a]) for a in ALL_ATTRIBUTES),
        games=tuple(game_results),
    )
