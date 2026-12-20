from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from app.schemas.enum_fields import EntityStatus


class LeagueCreate(BaseModel):
    name: str
    slug: str
    sport: Literal["baseball", "softball"]
    logo_url: str | None = None


class LeagueUpdate(BaseModel):
    name: str | None = None
    logo_url: str | None = None
    status: EntityStatus | None = None
    public_enabled: bool | None = None


class LeagueOut(BaseModel):
    id: int
    name: str
    slug: str
    sport: str
    logo_url: str | None
    status: str
    public_enabled: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class LeagueAdminBootstrapRequest(BaseModel):
    email: str
    display_name: str
    password: str


class LeagueAdminPromoteRequest(BaseModel):
    """Exactly one of (SPEC §3.5): `user_id` — must already be a member of
    this league; `email` — any existing non-super_admin account, which gains
    an admin membership here if it isn't a member yet."""

    user_id: int | None = None
    email: str | None = None


class LeagueAdminOut(BaseModel):
    """`role` / `league_id` are the account's membership in *this* league."""

    id: int
    email: str
    display_name: str
    role: str
    league_id: int

    model_config = {"from_attributes": True}


class LeagueUserOut(BaseModel):
    """A non-admin account (team captain or player login) in the league —
    the candidate pool for promoting to admin without minting a new login.
    `role` is the account's membership role in this league."""

    id: int
    email: str
    display_name: str
    role: str

    model_config = {"from_attributes": True}
