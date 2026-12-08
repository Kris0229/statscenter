from pydantic import BaseModel


class PitchingLineIn(BaseModel):
    # Exactly one of: jersey number (-> season_rosters row, server-side) or
    # ghost_no (a Ghost pitcher; no decision flag may be set; SPEC §2.3).
    number: int | None = None
    ghost_no: int | None = None
    seq: int = 1
    outs: int = 0
    np: int = 0
    bf: int = 0
    ab: int = 0
    h: int = 0
    hr: int = 0
    bb: int = 0
    hp: int = 0
    so: int = 0
    r: int = 0
    er: int = 0
    wp: int = 0
    gs: bool = False
    cg: bool = False
    sho: bool = False
    is_win: bool = False
    is_loss: bool = False
    is_save: bool = False
    is_hold: bool = False
    is_blown_save: bool = False
    is_save_opportunity: bool = False


class PitchingLineOut(BaseModel):
    id: int
    roster_id: int | None
    player_id: int | None
    name: str
    number: int | None
    is_ghost: bool
    ghost_no: int | None
    seq: int
    outs: int
    np: int
    bf: int
    ab: int
    h: int
    hr: int
    bb: int
    hp: int
    so: int
    r: int
    er: int
    wp: int
    gs: bool
    cg: bool
    sho: bool
    is_win: bool
    is_loss: bool
    is_save: bool
    is_hold: bool
    is_blown_save: bool
    is_save_opportunity: bool

    model_config = {"from_attributes": True}


class PitchingLinesUpsert(BaseModel):
    lines: list[PitchingLineIn]
    data_version: int
