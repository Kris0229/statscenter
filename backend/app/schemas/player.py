from pydantic import BaseModel, Field
from app.schemas.enum_fields import PlayerTitleOrDefault


class PlayerOut(BaseModel):
    id: int
    team_id: int
    user_id: int | None
    name: str
    number: int
    positions: str | None
    bats: str | None
    throws: str | None
    photo_url: str | None
    title: str  # 'manager' | 'coach' | 'captain' | 'member'
    email: str | None
    phone: str | None
    status: str

    model_config = {"from_attributes": True}


class PlayerCreate(BaseModel):
    name: str
    number: int
    positions: str | None = None
    bats: str | None = None
    throws: str | None = None
    user_id: int | None = None
    title: PlayerTitleOrDefault = None  # defaults to 'member'
    email: str | None = None
    phone: str | None = None


class PlayerPhotoUpdate(BaseModel):
    photo_url: str


class PlayerAccountCreate(BaseModel):
    email: str
    password: str


class PlayerTransferRequest(BaseModel):
    to_team_id: int
    number: int | None = Field(default=None, ge=0, le=99)
