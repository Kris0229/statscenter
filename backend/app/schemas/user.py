from pydantic import BaseModel

from app.schemas.auth import MembershipOut


class UserOut(BaseModel):
    """`role` / `league_id` / `league_name` are for the *current* league."""

    id: int
    email: str
    display_name: str
    role: str
    league_id: int | None
    league_name: str | None = None
    status: str
    memberships: list[MembershipOut] = []

    model_config = {"from_attributes": True}
