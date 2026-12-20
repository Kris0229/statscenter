"""野球人生管理端點的 Pydantic schema（BL15，設計文件 §10）。

回應只含識別碼、狀態、原因碼、時間與計數（設計 §10.1）：沒有卡片內容、屬性數值、
置頂、已讀、骰子或球員姓名。規則試算的輸入與輸出是假想資料，不對應任何角色。
"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.life.r1_params import AttributeCode, LineageCode

REASON_MAX = 500
TRIAL_COUNT_MAX = 99
TRIAL_OUTS_MAX = 60
TRIAL_ATTR_MIN = 0
TRIAL_ATTR_MAX = 99
TRIAL_POSITION_CODES = ("P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH", "EH")


class ReasonIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=REASON_MAX)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("請填寫原因")
        return value


# --- 總覽 ------------------------------------------------------------------------


class RulesetRefOut(BaseModel):
    id: int
    code: str
    version: int
    effective_at: datetime


class ChangeOut(BaseModel):
    """一個能力開關或參數在兩個版本（或設定與版本）之間的差異。"""

    key: str
    before: str | None
    after: str | None


class QueueMetricsOut(BaseModel):
    jobs_by_state: dict[str, int]
    oldest_pending_wait_seconds: int | None  # 已到期、還沒被領取的待辦工作中，等最久的秒數
    last_job_finished_at: datetime | None  # 最近一次工作處理完成（done／failed／needs_review）的時間


class OverviewOut(BaseModel):
    league_id: int
    enabled: bool
    pilot_allowed: bool
    active: bool  # 三層開關都通過：掃描程序會處理這個聯盟
    ruleset: RulesetRefOut | None
    settings_pending: bool  # 目前的能力設定與生效版本不同：已儲存、尚未生效
    pending_changes: list[ChangeOut]
    active_characters: int
    queue: QueueMetricsOut
    # 代碼：scan_possibly_stopped、oldest_pending_over_threshold、jobs_failed、jobs_needs_review、settings_pending
    warnings: list[str]
    oldest_pending_threshold_seconds: int
    # 聯盟生效時，已定稿超過 10 分鐘仍未被掃描的比賽數（設計 §10.5）；未生效時為 0
    unscanned_final_games: int
    timezone: str
    # 已有規則集版本時，聯盟時區不可再改（設計 §11.7）
    timezone_locked: bool


# --- 工作 ------------------------------------------------------------------------


class JobOut(BaseModel):
    id: int
    event_type: str
    season_id: int | None
    game_id: int | None
    game_date: str | None
    character_id: int | None
    data_version: int
    state: str
    attempts: int
    last_error_code: str | None
    next_run_at: datetime
    created_at: datetime
    updated_at: datetime
    retryable: bool


class JobListOut(BaseModel):
    items: list[JobOut]
    next_cursor: str | None


class JobRetryOut(BaseModel):
    job_id: int
    state: str
    attempts: int
    next_run_at: datetime


# --- 規則集 ----------------------------------------------------------------------


class RulesetOut(BaseModel):
    id: int
    code: str
    version: int
    effective_at: datetime
    created_at: datetime
    created_by: int | None
    created_by_you: bool
    is_current: bool
    capability_changes: list[ChangeOut]  # 與前一版相比；第 1 版是空的
    param_changes: list[ChangeOut]


class RulesetListOut(BaseModel):
    items: list[RulesetOut]
    settings_pending: bool
    pending_changes: list[ChangeOut]


# --- 稽核 ------------------------------------------------------------------------


class AuditOut(BaseModel):
    id: int
    occurred_at: datetime
    actor_id: int | None
    actor_is_you: bool
    action: str
    entity: str
    entity_id: int | None
    reason: str | None
    changes: list[ChangeOut]


class AuditListOut(BaseModel):
    items: list[AuditOut]
    next_cursor: str | None


# --- 規則試算 --------------------------------------------------------------------

_Count = Field(default=0, ge=0, le=TRIAL_COUNT_MAX)


class TrialBattingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pa: int = _Count
    ab: int = _Count
    h: int = _Count
    b2: int = _Count
    b3: int = _Count
    hr: int = _Count
    rbi: int = _Count
    bb: int = _Count
    hp: int = _Count
    sh: int = _Count
    sf: int = _Count
    so: int = _Count
    sb: int = _Count
    cs: int = _Count
    r: int = _Count
    e: int = _Count
    position_codes: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("position_codes")
    @classmethod
    def _known_positions(cls, value: list[str]) -> list[str]:
        unknown = [code for code in value if code not in TRIAL_POSITION_CODES]
        if unknown:
            raise ValueError(f"不認得的守備位置：{unknown}")
        return value

    @model_validator(mode="after")
    def _consistent(self) -> "TrialBattingIn":
        if self.ab + self.bb + self.hp + self.sh + self.sf > self.pa:
            raise ValueError("打數、四壞、觸身、犧牲觸擊與高飛的合計不可超過打席")
        if self.h > self.ab:
            raise ValueError("安打不可超過打數")
        if self.b2 + self.b3 + self.hr > self.h:
            raise ValueError("長打不可超過安打")
        if self.so > self.ab:
            raise ValueError("三振不可超過打數")
        return self


class TrialPitchingIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    outs: int = Field(default=0, ge=0, le=TRIAL_OUTS_MAX)
    bf: int = _Count
    h: int = _Count
    hr: int = _Count
    bb: int = _Count
    hp: int = _Count
    so: int = _Count
    r: int = _Count
    er: int = _Count

    @model_validator(mode="after")
    def _consistent(self) -> "TrialPitchingIn":
        if self.er > self.r:
            raise ValueError("自責分不可超過失分")
        if self.hr > self.h:
            raise ValueError("被全壘打不可超過被安打")
        return self


class TrialIn(BaseModel):
    """假想的單場成績與起始屬性。不指定起始屬性時八項都用 TRIAL_DEFAULT_ATTRIBUTE。"""

    model_config = ConfigDict(extra="forbid")

    lineage: LineageCode
    initial_attributes: dict[AttributeCode, int] | None = None
    team_result: Literal["win", "loss", "tie", "unknown"] = "unknown"
    is_mvp: bool = False
    batting: TrialBattingIn = Field(default_factory=TrialBattingIn)
    pitching: TrialPitchingIn = Field(default_factory=TrialPitchingIn)

    @field_validator("initial_attributes")
    @classmethod
    def _all_eight_in_range(cls, value: dict[AttributeCode, int] | None) -> dict[AttributeCode, int] | None:
        if value is None:
            return None
        missing = [a.value for a in AttributeCode if a not in value]
        if missing:
            raise ValueError(f"起始屬性缺少：{missing}")
        bad = [k.value for k, v in value.items() if not TRIAL_ATTR_MIN <= v <= TRIAL_ATTR_MAX]
        if bad:
            raise ValueError(f"起始屬性必須介於 {TRIAL_ATTR_MIN} 與 {TRIAL_ATTR_MAX}：{bad}")
        return value

    @model_validator(mode="after")
    def _appeared(self) -> "TrialIn":
        p = self.pitching
        if self.batting.pa == 0 and not any((p.outs, p.bf, p.h, p.hr, p.bb, p.hp, p.so, p.r, p.er)):
            raise ValueError("請至少輸入打席或投球紀錄")
        return self


class TrialEventOut(BaseModel):
    code: str
    count: int
    base_value: str


class TrialAttributeOut(BaseModel):
    code: str
    before: str
    delta: str
    after: str
    events: list[TrialEventOut]
    skipped_events: list[str]  # 本聯盟未記錄而不計入的事件代碼


class TrialSideOut(BaseModel):
    """依某一組能力開關（生效版本或目前設定）算出的結果。"""

    source: Literal["effective", "draft"]
    ruleset_version: int | None  # 生效版本；目前設定這一側是 null
    capabilities: dict[str, str]
    attributes: list[TrialAttributeOut]


class TrialOut(BaseModel):
    initial_attributes: dict[str, int]
    effective: TrialSideOut | None  # 聯盟還沒有任何規則集版本時是 null
    draft: TrialSideOut
    differs: list[str]  # 兩側增量不同的屬性代碼


# --- 封季檢查與封季（BL14a，設計 §12.1、§12.5） ------------------------------------

CloseBlockerCode = Literal[
    "reopened_games",
    "open_jobs",
    "unsettled_final_games",
    "lagging_characters",
]
CloseExceptionCode = Literal[
    "unfinished_games",
    "failed_jobs",
    "needs_review_jobs",
    "draft_characters",
]


class CloseCheckItemOut(BaseModel):
    """封季檢查單一項目：只含代碼、計數與最多 50 筆識別碼，不含私人內容。"""

    code: str
    count: int
    ids: list[int]


class CloseCharacterCountsOut(BaseModel):
    active: int
    draft: int
    archived: int


class CloseUnfinishedGameOut(BaseModel):
    """未完成比賽的公開賽程摘要（僅含比賽日、主客隊名、狀態與資料版本，不含私人內容）。"""

    game_id: int
    game_date: str
    home_team_name: str
    away_team_name: str
    status: str
    data_version: int = 0


class SeasonCloseCheckOut(BaseModel):
    season_id: int
    season_name: str
    season_year: int
    already_closed: bool
    closed_at: datetime | None
    closed_reason: str | None = None
    can_close: bool
    character_counts: CloseCharacterCountsOut
    blockers: list[CloseCheckItemOut]
    exceptions: list[CloseCheckItemOut]
    unfinished_games: list[CloseUnfinishedGameOut] = []


class AcceptedExceptionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: CloseExceptionCode
    count: int = Field(ge=1)


class CloseSeasonIn(BaseModel):
    """POST /life/admin/seasons/{season_id}/close 請求（必填原因＋逐項確認例外清單）。"""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(max_length=REASON_MAX)
    accepted_exceptions: list[AcceptedExceptionIn] = Field(default_factory=list, max_length=10)

    @field_validator("reason")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("請填寫封季原因")
        return value

    @model_validator(mode="after")
    def _unique_exception_codes(self) -> "CloseSeasonIn":
        codes = [e.code for e in self.accepted_exceptions]
        if len(codes) != len(set(codes)):
            raise ValueError("accepted_exceptions 不可包含重複的項目代碼")
        return self


class AcceptedExceptionOut(BaseModel):
    code: str
    count: int


class CloseSeasonOut(BaseModel):
    """POST /life/admin/seasons/{season_id}/close 回應（只含識別碼與計數，不含私人內容）。"""

    closure_id: int
    season_id: int
    closed_at: datetime
    character_count: int
    archived_draft_count: int
    accepted_exceptions: list[AcceptedExceptionOut]
