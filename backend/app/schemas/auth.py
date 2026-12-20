from pydantic import BaseModel


class LoginRequest(BaseModel):
    email: str
    password: str
    league_id: int | None = None  # SPEC §3.4: pick the league to log into


class MembershipOut(BaseModel):
    league_id: int
    league_name: str
    role: str


class SwitchLeagueRequest(BaseModel):
    league_id: int


class TokenResponse(BaseModel):
    """The refresh token is never in the body — it's the httpOnly `sc_refresh`
    cookie (SPEC §4.3)."""

    access_token: str
    token_type: str = "bearer"
    active_league_id: int | None
    memberships: list[MembershipOut]


class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ChangePasswordRequest(BaseModel):
    """Change the caller's own (account-level) password."""

    current_password: str
    new_password: str
