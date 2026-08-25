from pydantic import BaseModel


class LineupRowIn(BaseModel):
    number: int  # jersey number -> resolved to a season_rosters row server-side
    bat_order: int
    sub_index: int = 0
    is_pinch: bool = False
    position_id: int | None = None  # §5.2: dropdown from /positions, never free text


class LineupRowOut(BaseModel):
    id: int  # game_lineups.id
    roster_id: int
    player_id: int
    name: str
    number: int
    bat_order: int
    sub_index: int
    is_pinch: bool
    position_id: int | None
    position_code: str | None
    position_name_zh: str | None

    model_config = {"from_attributes": True}


class LineupUpsert(BaseModel):
    rows: list[LineupRowIn]
    data_version: int
