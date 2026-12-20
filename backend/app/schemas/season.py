from decimal import Decimal

from pydantic import BaseModel, Field, field_validator


class SeasonCreate(BaseModel):
    year: int = Field(ge=1900, le=2100)
    name: str = Field(min_length=1, max_length=100)
    innings_per_game: int = Field(default=7, ge=1, le=20)
    pa_qualifier_factor: Decimal = Field(
        default=Decimal("2.00"), ge=Decimal("0"), le=Decimal("99.99"), max_digits=4, decimal_places=2,
    )
    ip_qualifier_factor: Decimal = Field(
        default=Decimal("1.00"), ge=Decimal("0"), le=Decimal("99.99"), max_digits=4, decimal_places=2,
    )
    is_current: bool = False

    @field_validator("name")
    @classmethod
    def _strip_non_blank_name(cls, value: str) -> str:
        trimmed = value.strip()
        if not trimmed:
            raise ValueError("請輸入賽季名稱。")
        return trimmed


class SeasonUpdate(BaseModel):
    """Editable after creation: innings per game and the two leaderboard
    qualifier factors. Same bounds as SeasonCreate; omitted fields stay."""

    innings_per_game: int | None = Field(default=None, ge=1, le=20)
    pa_qualifier_factor: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("99.99"), max_digits=4, decimal_places=2,
    )
    ip_qualifier_factor: Decimal | None = Field(
        default=None, ge=Decimal("0"), le=Decimal("99.99"), max_digits=4, decimal_places=2,
    )


class SeasonOut(BaseModel):
    id: int
    year: int
    name: str
    innings_per_game: int
    pa_qualifier_factor: Decimal
    ip_qualifier_factor: Decimal
    is_current: bool

    model_config = {"from_attributes": True}
