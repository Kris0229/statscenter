"""創角純邏輯（BL06，設計文件 §6；規格 §2.3、§2.5、§13.1）。

不碰資料庫，可單獨測試：出身加成、擲骰、配點檢查、預覽與初始值、草稿紀錄
（`life_characters.roll_log`）的讀寫。

roll_log 結構（schema 1）::

    {
      "schema": 1,
      "rolls": [{"dice": [6, 4, 3, 2, 1], "rolled_at": "2026-12-19T06:00:00+00:00"}, ...],  # 最多 2 組
      "reroll_key": "…",                     # 重擲時的 Idempotency-Key；沒重擲過就沒有這個鍵
      "allocation": [{"die": 1, "attribute": "CON"}, ...],  # 依 die 排序；die 是目前那組的 1–5 號
      "confirmed_at": "2026-12-19T06:05:00+00:00"           # 確認後才有
    }

目前這組骰子是 rolls 的最後一組；被放棄的第一組只留在紀錄裡，不對外輸出。
"""
import secrets
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from app.life.r1_params import ALL_ATTRIBUTES, AttributeCode

BASE_VALUE = 30
DICE_PER_SET = 5
DIE_SIDES = 6
MAX_DICE_PER_ATTRIBUTE = 12
MAX_ROLL_SETS = 2  # 第一擲 + 一次整組重擲
ROLL_LOG_SCHEMA = 1


class OriginCode(StrEnum):
    """出身地代碼（設計 §6.1；加成照規格 §2.3）。"""

    HARBOR = "harbor"  # 海線漁港，力量型
    MOUNTAIN = "mountain"  # 山線部落，速度型
    CITY = "city"  # 城市球場，技巧型
    CAMPUS = "campus"  # 校園球隊，均衡型
    TOWN = "town"  # 鄉鎮球場，韌性型


A = AttributeCode
ORIGIN_BONUSES: dict[OriginCode, dict[AttributeCode, int]] = {
    OriginCode.HARBOR: {A.POW: 6, A.ARM: 4},
    OriginCode.MOUNTAIN: {A.SPD: 6, A.DEF: 4},
    OriginCode.CITY: {A.CON: 6, A.EYE: 4},
    OriginCode.CAMPUS: {code: 2 for code in ALL_ATTRIBUTES},
    OriginCode.TOWN: {A.STA: 6, A.CTL: 4},
}

DiceSource = Callable[[], int]


def secure_die() -> int:
    """One fair d6 from the OS CSPRNG."""
    return secrets.randbelow(DIE_SIDES) + 1


# Tests replace this module attribute to fix the dice; production never does.
dice_source: DiceSource = secure_die


def roll_set(source: DiceSource | None = None) -> list[int]:
    draw = source or dice_source
    dice = [draw() for _ in range(DICE_PER_SET)]
    if any(not isinstance(d, int) or not 1 <= d <= DIE_SIDES for d in dice):
        raise ValueError(f"dice source returned an invalid die: {dice}")
    return dice


class AllocationError(ValueError):
    """An allocation the rules don't allow. `code` is the API error code."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class Placement:
    die: int  # 1-based position in the current set
    attribute: AttributeCode


def parse_allocation(dice: list[int], raw: Iterable[tuple[int, str]]) -> list[Placement]:
    """Validates (die number, attribute code) pairs against the current set.

    Partial allocations are fine. Each die at most once, whole (no splitting:
    one die goes to exactly one attribute), and no attribute may get more
    than 12 from dice. Returns the placements sorted by die number.
    """
    placements: dict[int, Placement] = {}
    for die, attribute in raw:
        if isinstance(die, bool) or not isinstance(die, int) or not 1 <= die <= len(dice):
            raise AllocationError("invalid_die", f"骰子序號 {die!r} 無效，只能是 1–{len(dice)}")
        try:
            code = AttributeCode(attribute)
        except ValueError:
            raise AllocationError("invalid_attribute", f"屬性代碼 {attribute!r} 無效") from None
        if die in placements:
            raise AllocationError("die_used_twice", f"第 {die} 顆骰子只能用一次，不可拆分")
        placements[die] = Placement(die, code)
    for code, total in dice_totals(dice, placements.values()).items():
        if total > MAX_DICE_PER_ATTRIBUTE:
            raise AllocationError(
                "attribute_dice_cap",
                f"{code.value} 由骰子得到的點數合計 {total}，超過單項上限 {MAX_DICE_PER_ATTRIBUTE}；請把骰子移到其他屬性",
            )
    return sorted(placements.values(), key=lambda p: p.die)


def dice_totals(dice: list[int], placements: Iterable[Placement]) -> dict[AttributeCode, int]:
    totals = {code: 0 for code in ALL_ATTRIBUTES}
    for p in placements:
        totals[p.attribute] += dice[p.die - 1]
    return totals


def preview(origin: OriginCode | None, dice: list[int] | None, placements: Iterable[Placement]) -> dict[str, int]:
    """八項 = 30 + 出身 + 已配的骰子，依標準順序。"""
    bonus = ORIGIN_BONUSES.get(origin, {}) if origin else {}
    from_dice = dice_totals(dice, placements) if dice else {code: 0 for code in ALL_ATTRIBUTES}
    return {code.value: BASE_VALUE + bonus.get(code, 0) + from_dice[code] for code in ALL_ATTRIBUTES}


def is_complete(dice: list[int] | None, placements: list[Placement]) -> bool:
    return dice is not None and len(placements) == len(dice) == DICE_PER_SET


def top_two(attributes: Mapping[str, int]) -> list[str]:
    """最高的兩項；同分時依標準順序（POW、CON、EYE、SPD、DEF、ARM、CTL、STA）。"""
    order = [code.value for code in ALL_ATTRIBUTES]
    return sorted(order, key=lambda c: (-attributes[c], order.index(c)))[:2]


# --- roll_log ------------------------------------------------------------------


def empty_log() -> dict:
    return {"schema": ROLL_LOG_SCHEMA, "rolls": [], "allocation": []}


@dataclass(frozen=True)
class DraftState:
    rolls: list[list[int]]
    allocation: list[Placement]
    reroll_key: str | None

    @property
    def dice(self) -> list[int] | None:
        return self.rolls[-1] if self.rolls else None

    @property
    def rolled(self) -> bool:
        return bool(self.rolls)

    @property
    def rerolls_remaining(self) -> int:
        return MAX_ROLL_SETS - max(len(self.rolls), 1)


def read_log(log: Mapping | None) -> DraftState:
    log = log or {}
    rolls = [list(r["dice"]) for r in log.get("rolls", [])]
    allocation = [Placement(int(p["die"]), AttributeCode(p["attribute"])) for p in log.get("allocation", [])]
    return DraftState(rolls=rolls, allocation=allocation, reroll_key=log.get("reroll_key"))


def with_roll(log: Mapping | None, dice: list[int], at: datetime, reroll_key: str | None = None) -> dict:
    """Adds a set (first roll or the one reroll) and clears the allocation."""
    new = {**empty_log(), **(log or {})}
    if len(new["rolls"]) >= MAX_ROLL_SETS:
        raise ValueError("a character never gets more than two sets of dice")
    new["rolls"] = [*new["rolls"], {"dice": list(dice), "rolled_at": at.isoformat()}]
    new["allocation"] = []
    if reroll_key is not None:
        new["reroll_key"] = reroll_key
    return new


def with_allocation(log: Mapping, placements: list[Placement]) -> dict:
    return {**log, "allocation": [{"die": p.die, "attribute": p.attribute.value} for p in placements]}


def with_confirmation(log: Mapping, at: datetime) -> dict:
    return {**log, "confirmed_at": at.isoformat()}
