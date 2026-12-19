"""野球人生賽後卡片、角色現值與個人偏好 API 的 Pydantic schema（BL11a，設計文件 §8）。

所有衍生屬性數值、貢獻值與係數一律以字串輸出（例如 "45.51"），不使用浮點數。
不包含其他球員資料、roll_log，或內部 batch_id／job_id／result_hash。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, StrictBool, model_validator

from app.life.schemas_challenges import CardChallengeOut

# 規格 §13.3、§16.1：停玩期間的試辦預設結算說明（中性語彙）
PAUSED_SETTLEMENT_NOTE = "試辦期間停玩只暫停互動提示，仍會依正式出賽紀錄結算；隨時可恢復。"

CardState = Literal["ready", "pending", "revising", "cancelled", "needs_review"]
RevisionReason = Literal[
    "game_revised",
    "game_reopened",
    "game_void",
    "removed_from_game",
    "upstream_replayed",
    "ruleset_changed",
]


class CardTeamOut(BaseModel):
    id: int
    name: str


class CardScoreOut(BaseModel):
    home_runs: int
    away_runs: int
    team_runs: int
    opponent_runs: int
    has_innings: bool
    is_tie: bool
    team_result: str


class CardBattingStatsOut(BaseModel):
    pa: int = 0
    ab: int = 0
    h: int = 0
    b2: int = 0
    b3: int = 0
    hr: int = 0
    r: int = 0
    rbi: int = 0
    bb: int = 0
    hp: int = 0
    bb_hp: int | None = None  # 保送＋觸身合計（batting_core 開啟時有值，供 batting_bb_separate 未開時呈現）
    so: int = 0
    sb: int = 0
    cs: int = 0
    sh: int = 0
    sf: int = 0
    e: int = 0
    position_codes: list[str] = []


class CardPitchingStatsOut(BaseModel):
    outs: int = 0
    bf: int = 0
    h: int = 0
    hr: int = 0
    bb: int = 0
    hp: int = 0
    so: int = 0
    r: int = 0
    er: int = 0


class CardStatsOut(BaseModel):
    appearance_status: str
    is_two_way: bool
    is_mvp: bool
    batting: CardBattingStatsOut
    pitching: CardPitchingStatsOut
    not_recorded: list[str] = []  # 依規則集快照能力開關列出本聯盟未記錄的成績欄位


class CardRevisionOut(BaseModel):
    """修訂前後差額與上一版成績快照（SPEC §3.6、設計文件 §9.2 #8、§11.2）；未曾修訂的卡片為 null。"""

    revised_at: datetime
    reason: RevisionReason
    previous_data_version: int
    previous_after_attrs: dict[str, str]
    after_diffs: dict[str, str]
    previous_stats: CardStatsOut | None = None


class CardEventSourceOut(BaseModel):
    code: str
    count: int
    base_value: str  # 單次基礎值乘上次數後、乘各項係數前的合計（字串）
    contribution: str  # 乘完所有倍率並套上限後的實際貢獻值（取自有效 life_events，合計等於該屬性 delta）


class CardSkippedEventOut(BaseModel):
    code: str
    reason: str


class CardAttributeHighlightOut(BaseModel):
    code: str
    before: str
    delta: str
    after: str


class CardAttributeChangeOut(BaseModel):
    code: str
    before: str
    delta: str
    after: str
    season_peak: str
    observable: bool
    events: list[CardEventSourceOut]
    skipped_events: list[CardSkippedEventOut]
    consistency_mult: str
    lineage_weight: str
    diminishing_mult: str
    was_capped: bool
    was_floored: bool
    absence_adjustment_applied: bool


class CardSummaryOut(BaseModel):
    """賽後卡片摘要（用於列表與 GET /life/me 的 latest_card）。"""

    game_id: int
    game_code: str | None
    game_date: str
    team: CardTeamOut | None
    opponent: CardTeamOut | None
    score: CardScoreOut | None
    state: CardState
    data_version: int
    counts_for_growth: bool
    skip_growth_reason: str | None
    pinned: bool
    seen: bool
    seen_at: datetime | None
    ruleset: str | None
    ruleset_version: int | None = None
    revised: bool = False
    revised_at: datetime | None = None
    retry_after_seconds: int | None = None
    attribute_changes: list[CardAttributeHighlightOut] = []
    badges: list[str] = []  # BL13a 該場有效徽章代碼清單
    challenge: CardChallengeOut | None = None  # BL13a 該場結算挑戰摘要


class CardListOut(BaseModel):
    items: list[CardSummaryOut]
    next_cursor: str | None
    has_more: bool


class CardDetailOut(BaseModel):
    """單場賽後回顧卡完整內容（含正式個人紀錄、八項屬性前後值與來源事件）。"""

    game_id: int
    game_code: str | None
    game_date: str
    team: CardTeamOut | None
    opponent: CardTeamOut | None
    score: CardScoreOut | None
    state: CardState
    data_version: int
    counts_for_growth: bool
    skip_growth_reason: str | None
    stats: CardStatsOut | None
    attributes: list[CardAttributeChangeOut]
    pinned: bool
    seen: bool
    seen_at: datetime | None
    ruleset: str | None
    ruleset_version: int | None = None
    params_version: str | None
    revision: CardRevisionOut | None = None
    retry_after_seconds: int | None = None
    badges: list[str] = []  # BL13a 該場有效徽章代碼清單
    challenge: CardChallengeOut | None = None  # BL13a 該場結算挑戰摘要


class CharacterStateOut(BaseModel):
    """GET /life/characters/{id}/state：角色目前八項屬性、本季高點、初始值與已結算場數。"""

    character_id: int
    status: str
    initial_attributes: dict[str, str] | None
    current_attributes: dict[str, str] | None
    season_peaks: dict[str, str] | None
    settled_games_count: int
    last_settled_at: datetime | None


class PatchGameCardIn(BaseModel):
    """PATCH /life/characters/{id}/games/{game_id}：只改個人置頂與已讀（嚴格布林）。"""

    model_config = ConfigDict(extra="forbid")

    pinned: StrictBool | None = None
    seen: StrictBool | None = None

    @model_validator(mode="after")
    def _require_at_least_one_field(self) -> PatchGameCardIn:
        if self.pinned is None and self.seen is None:
            raise ValueError("must provide at least one of 'pinned' or 'seen'")
        return self


class PatchGameCardOut(BaseModel):
    game_id: int
    pinned: bool
    seen: bool
    seen_at: datetime | None
    state: CardState
    data_version: int


class PatchPreferencesIn(BaseModel):
    """PATCH /life/characters/{id}/preferences：直接設定隱藏與停玩（嚴格布林）。

    不遞增角色 version、不需要也不檢查 version；請求若帶 version 直接忽略不報 422。
    """

    model_config = ConfigDict(extra="forbid")

    hidden: StrictBool | None = None
    paused: StrictBool | None = None
    version: int | None = None  # 向後相容：忽略不檢查

    @model_validator(mode="after")
    def _require_at_least_one_pref(self) -> PatchPreferencesIn:
        if self.hidden is None and self.paused is None:
            raise ValueError("must provide at least one of 'hidden' or 'paused'")
        return self


class PreferencesOut(BaseModel):
    character_id: int
    status: str
    version: int
    hidden: bool
    paused: bool
    paused_settlement_note: str = PAUSED_SETTLEMENT_NOTE
    updated_at: datetime
