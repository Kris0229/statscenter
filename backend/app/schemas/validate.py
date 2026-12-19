from dataclasses import asdict
from typing import Literal

from pydantic import BaseModel

from app.schemas.game import GameOut


class CheckTotal(BaseModel):
    """One side of a cross-team comparison, and where its cells live:
    `side` + `role` (which grid) + `fields` (which columns) locate it."""

    side: Literal["home", "away"]
    team_id: int
    team_name: str
    role: Literal["batting", "pitching", "innings"]
    fields: list[str]
    value: int


class CheckComparison(BaseModel):
    """One team's batters vs the opposing team's pitchers (plus, for runs,
    that team's line-score total). `difference` = batting - pitching; it only
    says the two totals differ, not which entry is wrong."""

    stat: Literal["h", "r", "so", "bb_hp"]
    ok: bool
    batting: CheckTotal
    pitching: CheckTotal
    difference: int
    innings: CheckTotal | None = None
    innings_difference: int | None = None


class ValidateCheck(BaseModel):
    name: str
    ok: bool
    detail: str
    # Structured form of `detail` for the four cross-team checks (BL03);
    # empty for the advisory per-player-errors check. Additive: older
    # clients that read only name/ok/detail are unaffected.
    comparisons: list[CheckComparison] = []

    @classmethod
    def from_check(cls, check: object) -> "ValidateCheck":
        """Builds the response item from a `game_validation.CheckResult`."""
        return cls.model_validate(asdict(check))  # type: ignore[arg-type]


class ValidateResult(BaseModel):
    ok: bool
    checks: list[ValidateCheck]


class FinalizeResponse(BaseModel):
    needs_confirmation: bool
    checks: list[ValidateCheck]
    game: GameOut | None
