from pydantic import BaseModel


class LineupRowIn(BaseModel):
    # Exactly one of: jersey number (-> season_rosters row, server-side) or
    # ghost_no (a Ghost, "Ghost #n", no roster row; SPEC §2.3).
    number: int | None = None
    ghost_no: int | None = None
    bat_order: int
    sub_index: int = 0
    is_pinch: bool = False
    position_id: int | None = None  # §5.2: dropdown from /positions, never free text


class LineupRowOut(BaseModel):
    id: int  # game_lineups.id
    roster_id: int | None
    player_id: int | None
    name: str
    number: int | None
    is_ghost: bool
    ghost_no: int | None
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
