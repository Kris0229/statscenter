"""聯盟資料能力開關與事件可觀測性定義（SPEC §14、BL04 §4.1）。

此模組為純記憶體設定物件，不寫入資料庫；持久化與後台設定留待 BL05。
所有待 Kris 拍板的未決項目皆採最保守預設值（關閉或無法判定）。
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from enum import StrEnum


class CapabilityState(StrEnum):
    """聯盟對單一資料來源／欄位的記錄能力三態（SPEC §14）。"""

    COMPLETE = "complete"
    NOT_RECORDED = "not_recorded"
    UNDETERMINED = "undetermined"


def _coerce_state(value: str | CapabilityState, *, key: str) -> CapabilityState:
    if isinstance(value, CapabilityState):
        return value
    if isinstance(value, str):
        try:
            return CapabilityState(value)
        except ValueError as exc:
            raise ValueError(f"無效的能力狀態 {value!r}（欄位 {key!r}）") from exc
    raise TypeError(f"能力狀態必須為 CapabilityState 或 str（欄位 {key!r}），收到 {type(value).__name__}")


@dataclass(frozen=True)
class EventObservability:
    """每類 §15.1／§3.1.3 事件在目前能力設定下是否可觀測（供 BL09 區分未記錄與真零）。"""

    appearance: bool
    team_win: bool
    hit: bool
    extra_base_hit: bool
    rbi: bool
    walk_or_hbp: bool
    walk_only: bool
    stolen_base: bool
    fielding_zero_error: bool
    pitching_so: bool
    outfield_appearance: bool
    pitching_control: bool
    pitching_outs: bool
    sacrifice: bool
    three_hit_game: bool
    mvp: bool
    absence: bool
    indirect_pinch_run: bool
    season_thirds: bool
    start_time: bool
    doubleheader_order: bool

    def as_dict(self) -> dict[str, bool]:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def is_observable(self, event_key: str) -> bool:
        if not hasattr(self, event_key):
            raise KeyError(f"未知的事件可觀測性鍵：{event_key!r}")
        return bool(getattr(self, event_key))


@dataclass(frozen=True)
class LeagueCapabilities:
    """不可變聯盟資料能力設定，預設值對齊 BL04 §4.1 試辦保守表。"""

    # 具跨隊核對之核心欄位（試辦前仍需向聯盟確認，見 BL04 §5 #3）
    batting_core: CapabilityState = CapabilityState.COMPLETE
    pitching_core: CapabilityState = CapabilityState.COMPLETE
    official_score_innings: CapabilityState = CapabilityState.COMPLETE

    # 選填／無跨隊核對欄位：預設無法判定，由聯盟確認完整記錄後才改為 COMPLETE
    batting_extra_base: CapabilityState = CapabilityState.UNDETERMINED
    batting_rbi: CapabilityState = CapabilityState.UNDETERMINED
    batting_steals: CapabilityState = CapabilityState.UNDETERMINED
    batting_sacrifices: CapabilityState = CapabilityState.UNDETERMINED
    batting_bb_separate: CapabilityState = CapabilityState.UNDETERMINED
    player_fielding_errors: CapabilityState = CapabilityState.UNDETERMINED
    outfield_appearance: CapabilityState = CapabilityState.UNDETERMINED
    pitching_bf_control: CapabilityState = CapabilityState.UNDETERMINED
    game_mvp: CapabilityState = CapabilityState.UNDETERMINED

    # 系統目前未記錄之來源：預設未記錄
    reliable_start_time: CapabilityState = CapabilityState.NOT_RECORDED
    reliable_doubleheader_order: CapabilityState = CapabilityState.NOT_RECORDED
    game_available_roster: CapabilityState = CapabilityState.NOT_RECORDED
    season_frozen_dates: CapabilityState = CapabilityState.NOT_RECORDED

    # 待 Kris 決定之政策開關：預設最保守（關閉／無法判定）
    accept_indirect_pinch_run: CapabilityState = CapabilityState.UNDETERMINED

    def __post_init__(self) -> None:
        for f in fields(self):
            val = getattr(self, f.name)
            coerced = _coerce_state(val, key=f.name)
            if coerced is not val:
                object.__setattr__(self, f.name, coerced)

    def is_complete(self, key: str) -> bool:
        if key not in _VALID_CAPABILITY_KEYS:
            raise KeyError(f"未知的能力開關鍵：{key!r}")
        return getattr(self, key) is CapabilityState.COMPLETE

    def with_overrides(
        self,
        overrides: Mapping[str, str | CapabilityState] | None = None,
        /,
        **kwargs: str | CapabilityState,
    ) -> LeagueCapabilities:
        """回傳套用覆寫後的新不可變設定（支援按場次覆寫，SPEC §14）。"""
        merged: dict[str, str | CapabilityState] = {}
        if overrides is not None:
            merged.update(overrides)
        merged.update(kwargs)
        if not merged:
            return self
        unknown = set(merged) - _VALID_CAPABILITY_KEYS
        if unknown:
            raise ValueError(f"未知的能力開關鍵：{sorted(unknown)}")
        data = {f.name: getattr(self, f.name) for f in fields(self)}
        for k, v in merged.items():
            data[k] = _coerce_state(v, key=k)
        return LeagueCapabilities(**data)

    @classmethod
    def from_mapping(cls, raw: Mapping[str, str | CapabilityState]) -> LeagueCapabilities:
        """以試辦預設為底，套用字典建立不可變設定。"""
        return DEFAULT_PILOT_CAPABILITIES.with_overrides(raw)

    def to_dict(self) -> dict[str, str]:
        return {f.name: getattr(self, f.name).value for f in fields(self)}

    def observability(self) -> EventObservability:
        """將聯盟能力狀態轉換為每類事件的布林可觀測標記（供 BL09 使用）。"""
        bat_core = self.batting_core is CapabilityState.COMPLETE
        pit_core = self.pitching_core is CapabilityState.COMPLETE
        return EventObservability(
            appearance=bat_core or pit_core,
            team_win=self.official_score_innings is CapabilityState.COMPLETE,
            hit=bat_core,
            extra_base_hit=self.batting_extra_base is CapabilityState.COMPLETE,
            rbi=self.batting_rbi is CapabilityState.COMPLETE,
            walk_or_hbp=bat_core,
            walk_only=bat_core and self.batting_bb_separate is CapabilityState.COMPLETE,
            stolen_base=self.batting_steals is CapabilityState.COMPLETE,
            fielding_zero_error=self.player_fielding_errors is CapabilityState.COMPLETE,
            pitching_so=pit_core,
            outfield_appearance=self.outfield_appearance is CapabilityState.COMPLETE,
            pitching_control=self.pitching_bf_control is CapabilityState.COMPLETE,
            pitching_outs=pit_core,
            sacrifice=self.batting_sacrifices is CapabilityState.COMPLETE,
            three_hit_game=bat_core,
            mvp=self.game_mvp is CapabilityState.COMPLETE,
            absence=self.game_available_roster is CapabilityState.COMPLETE,
            indirect_pinch_run=self.accept_indirect_pinch_run is CapabilityState.COMPLETE,
            season_thirds=self.season_frozen_dates is CapabilityState.COMPLETE,
            start_time=self.reliable_start_time is CapabilityState.COMPLETE,
            doubleheader_order=self.reliable_doubleheader_order is CapabilityState.COMPLETE,
        )


_VALID_CAPABILITY_KEYS: frozenset[str] = frozenset(f.name for f in fields(LeagueCapabilities))

DEFAULT_PILOT_CAPABILITIES: LeagueCapabilities = LeagueCapabilities()
