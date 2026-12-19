"""野球人生 API 的 Pydantic schema（BL05，設計文件 §2.3、§2.4）。"""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.life.creation import OriginCode
from app.life.r1_params import LineageCode
from app.life.schemas_cards import CardSummaryOut
from app.life.schemas_challenges import MeChallengeSummaryOut, MilestoneProgressOut
from app.life.schemas_admin import ChangeOut

# 規格 §13.1：無綁定時的引導文字。
UNBOUND_MESSAGE = "尚未連結球員，請聯絡聯盟管理員"


class MeDisabledOut(BaseModel):
    """聯盟開關關閉：只有 enabled，不帶其他欄位。"""

    enabled: Literal[False] = False


class UnboundBinding(BaseModel):
    state: Literal["unbound"] = "unbound"
    message: str = UNBOUND_MESSAGE


class MeUnboundOut(BaseModel):
    """已開啟、未綁定球員：只有引導，不帶球員或角色。"""

    enabled: Literal[True] = True
    binding: UnboundBinding = UnboundBinding()


class BoundBinding(BaseModel):
    state: Literal["bound"] = "bound"


class MePlayerOut(BaseModel):
    id: int
    name: str
    team_name: str | None
    can_create: bool  # 球員與球隊都在隊、聯盟有目前賽季：可以建立或繼續創角（目前賽季）


class MeSeasonOut(BaseModel):
    id: int
    name: str
    year: int


class DraftPlacementOut(BaseModel):
    die: int  # 目前這組骰子的第幾顆（1–5）
    attribute: str


class DraftOut(BaseModel):
    """草稿狀態（設計 §6.2）：重整或換裝置回到同一份。不含 roll_log 原文，
    也不含被放棄的第一組骰子。"""

    origin_code: str | None
    lineage_code: str | None
    locked: bool  # 已擲骰：出身與流派鎖定
    dice: list[int] | None  # 目前這組；尚未擲骰為 null
    rerolls_remaining: int
    allocation: list[DraftPlacementOut]
    dice_totals: dict[str, int]  # 各屬性由骰子得到的合計（上限 12）
    preview: dict[str, int]  # 八項預覽 = 30 + 出身 + 已配骰子
    total: int
    can_confirm: bool


class MeCharacterOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    status: str
    version: int
    origin_code: str | None
    lineage_code: str | None
    initial_attributes: dict | None
    activated_at: datetime | None
    hidden: bool
    paused: bool
    draft: DraftOut | None = None  # 只有 status=draft 時有內容
    total: int | None = None  # 只有 status=active 時有內容：八項初始值合計
    top_attributes: list[str] | None = None  # 只有 status=active 時有內容：最高兩項，同分照標準順序（與 confirm 相同）


class MeBoundOut(BaseModel):
    enabled: Literal[True] = True
    binding: BoundBinding = BoundBinding()
    player: MePlayerOut
    season: MeSeasonOut | None
    character: MeCharacterOut | None
    capabilities: dict[str, str]
    latest_card: CardSummaryOut | None = None  # BL11a 接上
    unread_count: int = 0  # BL11a 接上
    active_challenge: MeChallengeSummaryOut | None = None  # BL13a 接上
    next_milestone: MilestoneProgressOut | None = None  # BL13a 接上


class LeagueSettingsIn(BaseModel):
    """PUT /life/admin/settings。省略的欄位不變；capabilities 給的是完整的
    覆寫表（只列與預設值不同的鍵也可以），會取代原本存的覆寫。"""

    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    timezone: str | None = None
    capabilities: dict[str, str] | None = None


class LeagueSettingsOut(BaseModel):
    """只有聯盟層設定；不含任何球員或角色資料。"""

    league_id: int
    enabled: bool
    timezone: str
    capabilities: dict[str, str]  # 合併預設值後的完整能力開關
    capability_overrides: dict[str, str]  # 實際存的、與預設值不同的部分
    pilot_allowed: bool  # 是否在試辦名單 LIFE_PILOT_LEAGUE_IDS 內；不在時 enabled 也視同關閉
    updated_at: datetime | None
    updated_by: int | None


class LeagueSettingsPutOut(LeagueSettingsOut):
    """PUT 的回應：既有欄位不變，另加「已儲存但尚未生效」（設計 §10.5）。"""

    settings_pending: bool  # 目前的能力設定與生效中的規則版本不同
    pending_changes: list[ChangeOut]  # 與生效版本不同的能力開關（key 為 capabilities.<名稱>）


# --- 創角（BL06，設計 §6.3） ------------------------------------------------------


class CreateCharacterIn(BaseModel):
    """不收 season_id（只能在目前賽季建立）、player_id、user_id；送了會被忽略。"""

    origin_code: OriginCode
    lineage_code: LineageCode


class RollIn(BaseModel):
    version: int
    reroll: bool = False


class AllocationItemIn(BaseModel):
    die: int  # 1–5
    attribute: str  # AttributeCode；在 creation.parse_allocation 檢查並說明原因


class AllocationIn(BaseModel):
    version: int
    allocation: list[AllocationItemIn] = Field(max_length=10)


class ConfirmIn(BaseModel):
    version: int


class ConfirmOut(BaseModel):
    character: MeCharacterOut
    initial_attributes: dict[str, int]
    total: int
    top_attributes: list[str]  # 最高的兩項
    activated_at: datetime  # 伺服器時間；之後開賽的場次才計入屬性
    locked_for_season: bool = True  # 出身、流派、初始值本季不可再改
