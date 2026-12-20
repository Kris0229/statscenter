from datetime import date, datetime, time

from pydantic import BaseModel
from app.schemas.enum_fields import GameStatus


class GameOut(BaseModel):
    id: int
    season_id: int
    game_date: date
    start_time: time | None
    venue: str | None
    game_type: str
    home_team_id: int
    away_team_id: int
    status: str
    data_version: int
    ended_early: bool
    end_reason: str | None
    mvp_roster_id: int | None
    reopen_reason: str | None
    code: str | None
    finalized_at: datetime | None

    model_config = {"from_attributes": True}


class GameListOut(GameOut):
    home_score: int | None = None
    away_score: int | None = None


class GameCreate(BaseModel):
    season_id: int
    game_date: date
    start_time: time | None = None
    venue: str | None = None
    game_type: str = "regular"
    home_team_id: int
    away_team_id: int
    code: str | None = None


class GameUpdate(BaseModel):
    status: GameStatus | None = None  # not 'final' (rejected in the endpoint) — use /finalize
    venue: str | None = None
    start_time: time | None = None
    game_type: str | None = None
    code: str | None = None
    mvp_roster_id: int | None = None


class ReopenRequest(BaseModel):
    reason: str
    data_version: int


class VoidRequest(BaseModel):
    reason: str
    data_version: int


class FinalizeRequest(BaseModel):
    force: bool = False
    data_version: int
