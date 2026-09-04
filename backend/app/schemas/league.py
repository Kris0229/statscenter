from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class LeagueCreate(BaseModel):
    name: str
    slug: str
    sport: Literal["baseball", "softball"]
    logo_url: str | None = None


class LeagueUpdate(BaseModel):
    name: str | None = None
    logo_url: str | None = None
    status: str | None = None  # 'active' | 'inactive'


class LeagueOut(BaseModel):
    id: int
    name: str
    slug: str
    sport: str
    logo_url: str | None
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class LeagueAdminBootstrapRequest(BaseModel):
    email: str
    display_name: str
    password: str


class LeagueAdminPromoteRequest(BaseModel):
    user_id: int


class LeagueAdminOut(BaseModel):
    id: int
    email: str
    display_name: str
    role: str
    league_id: int

    model_config = {"from_attributes": True}


class LeagueUserOut(BaseModel):
    """A non-admin account (team captain or player login) in the league —
    the candidate pool for promoting to admin without minting a new login."""

    id: int
    email: str
    display_name: str
    role: str

    model_config = {"from_attributes": True}
