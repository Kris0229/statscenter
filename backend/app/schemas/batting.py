from pydantic import BaseModel


class BattingLineIn(BaseModel):
    lineup_id: int
    ab: int = 0
    bb: int = 0
    hp: int = 0
    sh: int = 0
    sf: int = 0
    r: int = 0
    h: int = 0
    b2: int = 0
    b3: int = 0
    hr: int = 0
    rbi: int = 0
    so: int = 0
    sb: int = 0
    cs: int = 0
    gidp: int = 0
    e: int = 0  # 失策 — per-player fielding error (v1.9, optional)


class BattingLineOut(BattingLineIn):
    id: int
    pa: int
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


class BattingLinesUpsert(BaseModel):
    lines: list[BattingLineIn]
    data_version: int
