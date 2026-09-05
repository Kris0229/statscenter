from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import invitation_status_enum, user_role_enum


class Invitation(Base):
    """A one-time join link, always team-scoped.

    role='power' (captain) invites carry no player_id — accepting one just
    claims team.captain_user_id. role='user' (player) invites always carry
    an existing, still-unlinked player_id — the invite only hands that
    roster row a login, it never creates one (see app/api/teams.py's
    "roster mutation is Admin-only" note: a new person joining the roster
    still has to go through Admin first)."""

    __tablename__ = "invitations"
    __table_args__ = (Index("idx_invitations_team", "team_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("teams.id"), nullable=False)
    player_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("players.id"))
    role: Mapped[str] = mapped_column(user_role_enum, nullable=False)
    token: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    status: Mapped[str] = mapped_column(
        invitation_status_enum, nullable=False, server_default="pending",
    )
    created_by_user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id"), nullable=False,
    )
    accepted_by_user_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
