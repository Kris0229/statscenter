from datetime import datetime

from pydantic import BaseModel


class InvitationOut(BaseModel):
    id: int
    team_id: int
    player_id: int | None
    role: str
    token: str
    status: str
    expires_at: datetime
    created_at: datetime
    accepted_at: datetime | None

    model_config = {"from_attributes": True}


class InvitationPreview(BaseModel):
    valid: bool
    reason: str | None = None  # 'not_found' | 'expired' | 'used' | 'revoked'
    league_name: str | None = None
    team_name: str | None = None
    role: str | None = None
    player_name: str | None = None


class InvitationAcceptRequest(BaseModel):
    """New email: creates the account with this password. Existing email:
    `password` must be that account's password (SPEC §3.5) and
    `display_name` is ignored."""

    email: str
    password: str
    display_name: str | None = None


class InvitationAcceptResponse(BaseModel):
    """Refresh token goes in the `sc_refresh` cookie, not the body (SPEC §4.3)."""

    access_token: str
    token_type: str = "bearer"
