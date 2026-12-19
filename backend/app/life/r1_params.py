"""野球人生 R1 試算規則參數與版本定義（SPEC §3.5、§15.1；設計文件 §4）。

本模組為純資料定義，不碰資料庫，不 import models.py 或 api.py。
所有數值參數使用 Decimal，並支援決定性 JSON 序列化／反序列化，供 BL10 寫入 `life_rulesets.params`。
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass, fields
from decimal import Decimal
from enum import StrEnum
from typing import Any

R1_RULESET_CODE = "R1"
R1_PARAMS_VERSION = "r1.v1"


class AttributeCode(StrEnum):
    """八項角色屬性標準順序（SPEC §2.2、§13.1）。"""

    POW = "POW"
    CON = "CON"
    EYE = "EYE"
    SPD = "SPD"
    DEF = "DEF"
    ARM = "ARM"
    CTL = "CTL"
    STA = "STA"


ALL_ATTRIBUTES: tuple[AttributeCode, ...] = (
    AttributeCode.POW,
    AttributeCode.CON,
    AttributeCode.EYE,
    AttributeCode.SPD,
    AttributeCode.DEF,
    AttributeCode.ARM,
    AttributeCode.CTL,
    AttributeCode.STA,
)

BATTING_GROUP_ATTRIBUTES: frozenset[AttributeCode] = frozenset(
    {AttributeCode.POW, AttributeCode.CON, AttributeCode.EYE}
)
PITCHING_GROUP_ATTRIBUTES: frozenset[AttributeCode] = frozenset(
    {AttributeCode.ARM, AttributeCode.CTL, AttributeCode.STA}
)
FIELDER_GROUP_ATTRIBUTES: frozenset[AttributeCode] = frozenset(
    {AttributeCode.DEF, AttributeCode.SPD, AttributeCode.ARM}
)


class LineageCode(StrEnum):
    """五種流派代碼（SPEC §2.4、§15.1；設計文件 §4.2）。"""

    PITCHER = "pitcher"  # 投手世家
    BATTER = "batter"  # 打者世家
    FIELDER = "fielder"  # 野手世家
    ROOKIE = "rookie"  # 素人出身
    TWO_WAY = "two_way"  # 二刀流


def _to_decimal(val: Decimal | str | int) -> Decimal:
    if isinstance(val, Decimal):
        return val
    if isinstance(val, (str, int)):
        return Decimal(str(val))
    raise TypeError(f"無法轉為 Decimal：{val!r}")


@dataclass(frozen=True)
class R1Params:
    """R1 試算組全數不可變數值參數（對齊 SPEC §3.5、§15.1）。"""

    ruleset_code: str = R1_RULESET_CODE
    params_version: str = R1_PARAMS_VERSION

    # --- §15.1 每場事件基礎值與單場上限 ---
    appearance_all_gain: Decimal = Decimal("0.30")
    appearance_sta_extra: Decimal = Decimal("0.80")
    team_win_all_gain: Decimal = Decimal("0.05")
    team_win_sta_extra: Decimal = Decimal("0.20")

    hit_gain: Decimal = Decimal("0.80")
    hit_cap: int = 3

    double_gain: Decimal = Decimal("0.80")
    triple_gain: Decimal = Decimal("1.00")
    home_run_gain: Decimal = Decimal("1.50")
    extra_base_cap: int = 2

    rbi_gain: Decimal = Decimal("0.80")
    rbi_cap: int = 1

    walk_or_hbp_gain: Decimal = Decimal("0.80")
    walk_or_hbp_cap: int = 2

    stolen_base_gain: Decimal = Decimal("1.00")
    stolen_base_cap: int = 2

    fielding_zero_error_gain: Decimal = Decimal("0.80")
    fielding_zero_error_cap: int = 1
    non_fielding_position_codes: tuple[str, ...] = ("DH", "EH")

    pitching_so_gain: Decimal = Decimal("0.80")
    pitching_so_cap: int = 3

    outfield_appearance_gain: Decimal = Decimal("0.80")
    outfield_appearance_cap: int = 1
    outfield_position_codes: tuple[str, ...] = ("LF", "CF", "RF")

    pitching_control_gain: Decimal = Decimal("1.00")
    pitching_control_min_bf: int = 3
    pitching_control_max_h: int = 1

    pitching_outs_gain: Decimal = Decimal("0.80")
    pitching_outs_unit: int = 3
    pitching_outs_cap: int = 3

    sacrifice_gain: Decimal = Decimal("0.80")
    sacrifice_cap: int = 2

    three_hit_game_gain: Decimal = Decimal("2.00")
    three_hit_game_min_h: int = 3

    mvp_gain: Decimal = Decimal("2.00")

    # --- §3.5 階梯與遞減係數 ---
    tier_mid_min: Decimal = Decimal("60")
    tier_high_min: Decimal = Decimal("80")
    diminishing_low: Decimal = Decimal("1.0")
    diminishing_mid: Decimal = Decimal("0.6")
    diminishing_high: Decimal = Decimal("0.3")

    # --- §3.5 / §15.1 一致性觀察窗與係數 ---
    consistency_window_size: int = 5
    consistency_threshold_low: int = 0
    consistency_threshold_mid: int = 1
    consistency_threshold_high: int = 2
    consistency_mult_below: Decimal = Decimal("0.3")
    consistency_mult_met: Decimal = Decimal("1.0")
    consistency_mult_double: Decimal = Decimal("1.5")

    # --- §2.4 / §15.1 流派權重 ---
    pitcher_favored_weight: Decimal = Decimal("1.3")
    pitcher_batting_weight: Decimal = Decimal("0.8")
    batter_favored_weight: Decimal = Decimal("1.3")
    batter_pitching_weight: Decimal = Decimal("0.8")
    fielder_favored_weight: Decimal = Decimal("1.3")
    fielder_other_weight: Decimal = Decimal("0.9")
    rookie_early_weight: Decimal = Decimal("0.7")
    rookie_middle_weight: Decimal = Decimal("1.0")
    rookie_late_weight: Decimal = Decimal("1.5")
    neutral_weight: Decimal = Decimal("1.0")

    # --- 上限與道具倍率（M1 固定 1.0） ---
    cap_standard: Decimal = Decimal("99.00")
    cap_two_way: Decimal = Decimal("85.00")
    item_mult_default: Decimal = Decimal("1.0")

    # --- §3.4 / §3.5 / §15.1 缺賽退化與地板 ---
    absence_decay_start_streak: int = 3
    absence_decay_sta: Decimal = Decimal("1.00")
    absence_decay_other: Decimal = Decimal("0.50")
    floor_peak_ratio: Decimal = Decimal("0.85")

    # --- §15.1 趨勢試算（不寫入正式值） ---
    trend_prior_window: int = 10
    trend_recent_window: int = 5
    trend_min_prior_rate: Decimal = Decimal("0.40")
    trend_min_drop: Decimal = Decimal("0.30")
    trend_cooldown_games: int = 5
    trend_simulated_delta: Decimal = Decimal("-0.50")

    def to_json_dict(self) -> dict[str, Any]:
        """轉成可決定性 JSON 序列化的字典（Decimal 以精確字串表示）。"""
        out: dict[str, Any] = {}
        for f in fields(self):
            val = getattr(self, f.name)
            if isinstance(val, Decimal):
                out[f.name] = str(val)
            elif isinstance(val, tuple):
                out[f.name] = list(val)
            else:
                out[f.name] = val
        return out

    def to_json_str(self) -> str:
        return json.dumps(self.to_json_dict(), ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json_dict(cls, raw: Mapping[str, Any]) -> R1Params:
        """從 JSON 字典還原不可變 R1Params（缺省鍵回退至預設值，未知鍵報錯）。"""
        valid_names = {f.name for f in fields(cls)}
        unknown = set(raw) - valid_names
        if unknown:
            raise ValueError(f"未知的 R1 參數鍵：{sorted(unknown)}")
        default_inst = cls()
        kwargs: dict[str, Any] = {}
        for f in fields(cls):
            default_val = getattr(default_inst, f.name)
            if f.name not in raw:
                kwargs[f.name] = default_val
                continue
            incoming = raw[f.name]
            if isinstance(default_val, Decimal):
                kwargs[f.name] = _to_decimal(incoming)
            elif isinstance(default_val, tuple):
                kwargs[f.name] = tuple(str(x) for x in incoming)
            elif isinstance(default_val, int):
                kwargs[f.name] = int(incoming)
            else:
                kwargs[f.name] = str(incoming)
        return cls(**kwargs)


DEFAULT_R1_PARAMS: R1Params = R1Params()
