"""野球人生里程碑、挑戰與徽章 API 的 Pydantic schema（BL13a，設計文件 §11.5）。

嚴格限制：
- 不含其他球員任何資料。
- 不含 roll_log、batch_id、job_id、result_hash 等內部欄位。
- 所有對前端的狀態與原因碼皆為明確代碼值域，不含貶損文案。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

ChallengeTargetLiteral = Literal[
    "plate_appearance",
    "hit",
    "walk",
    "strikeout",
    "appearance",
]

ChallengeStatusLiteral = Literal[
    "selected",
    "achieved",
    "not_achieved",
    "superseded",
    "waiting_previous",
    "personal_goal_only",
    "archived",
]

BadgeKindLiteral = Literal["milestone", "challenge"]


class CardChallengeOut(BaseModel):
    """賽後卡片摘要與詳情上的當場挑戰結算結果。"""

    choice_id: int
    target_code: ChallengeTargetLiteral
    status: ChallengeStatusLiteral
    reason_code: str | None = None


class TargetAvailabilityOut(BaseModel):
    """每個挑戰目標在本聯盟目前設定下是否可自動判定。"""

    target_code: ChallengeTargetLiteral
    can_auto_judge: bool
    reason_code: str | None = None


class WaitingGameOut(BaseModel):
    """挑戰處於 waiting_previous 時，正在等待定稿的較早同隊比賽摘要（僅限本人所屬球隊）。"""

    game_id: int
    game_date: str
    opponent: str | None = None


class ChallengeCurrentOut(BaseModel):
    """目前進行中（尚未結算）的挑戰選擇。"""

    choice_id: int
    target_code: ChallengeTargetLiteral
    status: ChallengeStatusLiteral
    reason_code: str | None = None
    selected_at: datetime
    effective_after: datetime
    game_id: int | None = None
    waiting_game: WaitingGameOut | None = None


class ChallengeHistoryItemOut(BaseModel):
    """最近的挑戰選擇與結算紀錄。"""

    choice_id: int
    target_code: ChallengeTargetLiteral | None
    status: ChallengeStatusLiteral
    reason_code: str | None = None
    selected_at: datetime
    game_id: int | None = None
    game_date: str | None = None


class ChallengeStateOut(BaseModel):
    """GET /life/characters/{id}/challenge 回應。"""

    character_id: int
    character_status: str
    personal_goal_only: bool
    personal_goal_reason: str | None = None
    current: ChallengeCurrentOut | None = None
    last_result: ChallengeHistoryItemOut | None = None
    available_targets: list[TargetAvailabilityOut]
    recent_results: list[ChallengeHistoryItemOut]


class PutChallengeIn(BaseModel):
    """PUT /life/characters/{id}/challenge 請求：target_code 為五種目標之一，或 null 表示略過。"""

    model_config = ConfigDict(extra="forbid")

    target_code: ChallengeTargetLiteral | None


class PutChallengeOut(BaseModel):
    """PUT /life/characters/{id}/challenge 回應。"""

    choice_id: int
    target_code: ChallengeTargetLiteral | None
    status: ChallengeStatusLiteral
    reason_code: str | None = None
    selected_at: datetime
    effective_after: datetime


class BadgeItemOut(BaseModel):
    """收藏室中的單枚有效徽章。"""

    badge_code: str
    scope_key: str
    kind: BadgeKindLiteral
    game_id: int
    game_date: str | None = None
    awarded_at: datetime


class MilestoneProgressOut(BaseModel):
    """單種季里程碑的目前進度。資料不可用時 current/remaining 為 null，observable=false。"""

    code: str
    current: int | None
    target: int
    remaining: int | None
    achieved: bool
    game_id: int | None = None
    game_date: str | None = None
    observable: bool
    reason_code: str | None = None


class BadgesOut(BaseModel):
    """GET /life/characters/{id}/badges 回應。"""

    character_id: int
    character_status: str
    badges: list[BadgeItemOut]
    milestones: list[MilestoneProgressOut]


class MeChallengeSummaryOut(BaseModel):
    """GET /life/me 的進行中挑戰摘要。"""

    choice_id: int
    target_code: ChallengeTargetLiteral
    status: ChallengeStatusLiteral
    reason_code: str | None = None
    selected_at: datetime
    waiting_game: WaitingGameOut | None = None
