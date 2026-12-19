"""野球人生歷代角色與年度球探報告 API 的 Pydantic schema（BL14a，設計 §12.3–§12.5）。

嚴格限制：
- 所有屬性數值一律以字串輸出（例如 "45.51"）。
- 不含其他球員資料、roll_log、ref_player_id 內部鍵、batch_id 或 job_id。
- 模板姓名在讀取當下檢查授權後才填入；未授權或已下架時 display_name 必為 null。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel

SummaryStatus = Literal["ready", "pending"]


class CharacterHistoryItemOut(BaseModel):
    """GET /life/characters 單筆歷代角色摘要。"""

    character_id: int
    season_id: int
    season_name: str
    season_year: int
    is_current_season: bool
    status: str
    is_confirmed: bool
    origin_code: str | None
    lineage_code: str | None
    activated_at: datetime | None
    season_closed: bool
    season_closed_at: datetime | None
    has_summary: bool
    summary_version: int | None
    summary_generated_at: datetime | None


class CharacterHistoryListOut(BaseModel):
    """GET /life/characters 回應。"""

    items: list[CharacterHistoryItemOut]


class SummaryAttributesOut(BaseModel):
    initial: dict[str, str]
    final: dict[str, str]
    season_peaks: dict[str, str]
    deltas: dict[str, str]


class SummaryCurvePointOut(BaseModel):
    game_id: int
    game_date: str
    opponent: str | None = None
    data_version: int
    counts_for_growth: bool
    after_attrs: dict[str, str]


class SummaryBadgeHighlightOut(BaseModel):
    badge_code: str
    game_id: int
    game_date: str | None
    opponent: str | None = None
    awarded_at: str | None = None


class SummaryTopGameOut(BaseModel):
    game_id: int
    game_date: str
    opponent: str | None = None
    total_delta: str
    top_attr: str | None
    top_attr_delta: str


class SummaryMvpGameOut(BaseModel):
    game_id: int
    game_date: str
    opponent: str | None = None


class SummaryHighlightsOut(BaseModel):
    milestone_badges: list[SummaryBadgeHighlightOut]
    challenge_badges: list[SummaryBadgeHighlightOut]
    top_growth_games: list[SummaryTopGameOut]
    mvp_games: list[SummaryMvpGameOut]
    mvp_observable: bool


class SummaryBattingTotalsOut(BaseModel):
    pa: int | None = None
    ab: int | None = None
    h: int | None = None
    b2: int | None = None
    b3: int | None = None
    hr: int | None = None
    r: int | None = None
    rbi: int | None = None
    bb: int | None = None
    hp: int | None = None
    bb_hp: int | None = None
    so: int | None = None
    sb: int | None = None
    cs: int | None = None
    sh: int | None = None
    sf: int | None = None
    e: int | None = None


class SummaryPitchingTotalsOut(BaseModel):
    outs: int | None = None
    bf: int | None = None
    h: int | None = None
    hr: int | None = None
    bb: int | None = None
    hp: int | None = None
    so: int | None = None
    r: int | None = None
    er: int | None = None


class SummaryRealityStatsOut(BaseModel):
    games_appeared: int
    games_settled: int
    pitching_appearances: int
    batting: SummaryBattingTotalsOut
    pitching: SummaryPitchingTotalsOut
    not_recorded: list[str]


class SummaryTemplateTrackOut(BaseModel):
    """單一面向（打者或投手）的模板比對與風格結果；不包含 ref_player_id 或強弱排名。"""

    side: Literal["batter", "pitcher"]
    outcome: Literal[
        "matched",
        "unique",
        "insufficient_sample",
        "original_style",
        "season_facts_only",
    ]
    sample_actual: int
    sample_required: int
    sample_unit: Literal["pa", "outs"]
    cohort_size: int
    ref_pool_size: int
    display_name: str | None = None
    name_visible: bool = False
    ref_source: str | None = None
    ref_data_season: str | None = None
    pool_tier: str | None = None
    similarity: str | None = None
    closest_dimensions: list[str] = []
    style_code: str
    top_growth_attributes: list[str] = []
    evidence_stats: list[str] = []


class SummaryStyleOut(BaseModel):
    algorithm_version: str
    positioning_notice_code: str
    tracks: list[SummaryTemplateTrackOut]


class SeasonSummaryOut(BaseModel):
    """GET /life/characters/{id}/summary 回應（200 ready 或 202 pending）。"""

    character_id: int
    season_id: int
    season_name: str
    season_year: int
    status: SummaryStatus
    version: int | None = None
    is_updated: bool = False
    generated_at: datetime | None = None
    trigger_reason: str | None = None
    algorithm_version: str | None = None
    sample_size: int | None = None
    retry_after_seconds: int | None = None
    attributes: SummaryAttributesOut | None = None
    curve: list[SummaryCurvePointOut] = []
    highlights: SummaryHighlightsOut | None = None
    reality_stats: SummaryRealityStatsOut | None = None
    style: SummaryStyleOut | None = None
