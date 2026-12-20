from datetime import datetime

from sqlalchemy import (
    BigInteger, Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, UniqueConstraint, func,
)
from sqlalchemy.dialects.postgresql import CITEXT
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import entity_status_enum, sport_type_enum, user_role_enum


class League(Base):
    __tablename__ = "leagues"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    slug: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    sport: Mapped[str] = mapped_column(sport_type_enum, nullable=False, server_default="baseball")
    logo_url: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        entity_status_enum, nullable=False, server_default="active",
    )
    public_enabled: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "(role = 'super_admin' AND league_id IS NULL)"
            " OR (role <> 'super_admin' AND league_id IS NOT NULL)",
            name="ck_users_tenancy",
        ),
        Index("idx_users_league", "league_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    # The account's *default* league (where login lands when none is asked
    # for); NULL for super_admin. Which leagues the account belongs to, and
    # its role in each, live in LeagueMembership (SPEC §3.2).
    league_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("leagues.id"))
    email: Mapped[str] = mapped_column(CITEXT(), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    # Only use this to tell super_admin apart. For everyone else the real
    # role is per league, in LeagueMembership.role — this column can drift
    # from it and must never be used for authorization (SPEC §3.2).
    role: Mapped[str] = mapped_column(
        user_role_enum, nullable=False, server_default="user",
    )
    status: Mapped[str] = mapped_column(
        entity_status_enum, nullable=False, server_default="active",
    )
    # Bumped on every password change; access tokens carry it in their `tv`
    # claim and stop working once it no longer matches (T38).
    token_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
        server_default=func.now(), onupdate=func.now(),
    )


class LeagueMembership(Base):
    """A non-super_admin account's role in one league (SPEC §3.2). Read and
    written only through app/services/memberships.py."""

    __tablename__ = "league_memberships"
    __table_args__ = (
        CheckConstraint("role <> 'super_admin'", name="ck_league_memberships_role"),
        UniqueConstraint("league_id", "user_id", name="uq_league_memberships_league_user"),
        Index("idx_league_memberships_user", "user_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), nullable=False)
    role: Mapped[str] = mapped_column(user_role_enum, nullable=False)
    status: Mapped[str] = mapped_column(
        entity_status_enum, nullable=False, server_default="active",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
