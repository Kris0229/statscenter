from pydantic import BaseModel

from app.schemas.game import GameOut


class ValidateCheck(BaseModel):
    name: str
    ok: bool
    detail: str


class ValidateResult(BaseModel):
    ok: bool
    checks: list[ValidateCheck]


class FinalizeResponse(BaseModel):
    needs_confirmation: bool
    checks: list[ValidateCheck]
    game: GameOut | None
