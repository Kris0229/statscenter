from pydantic import BaseModel
from app.schemas.enum_fields import EntityStatus


class TeamOut(BaseModel):
    id: int
    name: str
    logo_url: str | None
    captain_user_id: int | None
    status: str

    model_config = {"from_attributes": True}


class TeamCreate(BaseModel):
    name: str
    logo_url: str | None = None
    captain_user_id: int | None = None


class TeamUpdate(BaseModel):
    name: str | None = None
    logo_url: str | None = None
    captain_user_id: int | None = None
    status: EntityStatus | None = None


class TeamCaptainCreate(BaseModel):
    email: str
    password: str
    display_name: str
