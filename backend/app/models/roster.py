from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import (
    entity_status_enum,
    player_status_enum,
    player_title_enum,
)


class Position(Base):
    """Per-league position list (§3, §5.2) — game_lineups.position_id
    references this; lineup position entry is a dropdown, never free text.
    10 standard positions are seeded per league (see migration 0005);
    `is_custom` marks ones an Admin added, which are the only ones
    PATCH/DELETE may touch."""

    __tablename__ = "positions"
    __table_args__ = (UniqueConstraint("league_id", "code", name="uq_positions_league_code"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    name_zh: Mapped[str] = mapped_column(Text, nullable=False)
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    is_custom: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    status: Mapped[str] = mapped_column(entity_status_enum, nullable=False, server_default="active")


class Season(Base):
    __tablename__ = "seasons"
    __table_args__ = (Index("idx_seasons_league", "league_id"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("leagues.id"), nullable=False,
    )
    year: Mapped[int] = mapped_column(Integer, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    innings_per_game: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default="7",
    )
    pa_qualifier_factor: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, server_default="2.00",
    )
    ip_qualifier_factor: Mapped[Decimal] = mapped_column(
        Numeric(4, 2), nullable=False, server_default="1.00",
    )
    is_current: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (
        UniqueConstraint("league_id", "name", name="uq_teams_league_name"),
        Index("idx_teams_league", "league_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("leagues.id"), nullable=False,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    logo_url: Mapped[str | None] = mapped_column(Text)
    captain_user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"),
    )
    status: Mapped[str] = mapped_column(
        entity_status_enum, nullable=False, server_default="active",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class Player(Base):
    __tablename__ = "players"
    __table_args__ = (
        CheckConstraint("number BETWEEN 0 AND 99", name="ck_players_number_range"),
        CheckConstraint("bats IN ('R','L','S')", name="ck_players_bats"),
        CheckConstraint("throws IN ('R','L')", name="ck_players_throws"),
        UniqueConstraint(
            "team_id", "number",
            name="uq_players_team_number",
            deferrable=True, initially="DEFERRED",
        ),
        Index("idx_players_league", "league_id"),
        Index(
            "ux_players_league_user",
            "league_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("leagues.id"), nullable=False,
    )
    team_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("teams.id"), nullable=False,
    )
    user_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("users.id"),
    )
    # RESERVED for future cross-league identity; keep NULL for now (§1.3).
    person_id: Mapped[int | None] = mapped_column(BigInteger)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    positions: Mapped[str | None] = mapped_column(Text)
    bats: Mapped[str | None] = mapped_column(Text)      # CHAR(1) in DDL, but stored as text w/ CHECK
    throws: Mapped[str | None] = mapped_column(Text)
    photo_url: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str] = mapped_column(
        player_title_enum, nullable=False, server_default="member",
    )
    email: Mapped[str | None] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        player_status_enum, nullable=False, server_default="active",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class SeasonRoster(Base):
    """A player's team/number/positions snapshot for one season (§3, §5.2).

    Never created directly by roster-admin UI — `players`/team-roster admin
    (add player, Excel import) are unchanged and still just edit `players`.
    A row here is lazily materialized the first time a player appears in a
    game lineup for that season (app/services/roster_snapshot.py), capturing
    their team/number/positions *at that moment*. That's what keeps a later
    team transfer from silently rewriting past seasons' stats to the new
    team — each season's games reference that season's own snapshot row,
    which a subsequent transfer never touches.
    """

    __tablename__ = "season_rosters"
    __table_args__ = (
        CheckConstraint("number BETWEEN 0 AND 99", name="ck_season_rosters_number_range"),
        UniqueConstraint("season_id", "team_id", "player_id", name="uq_season_rosters_season_team_player"),
        Index("idx_season_rosters_season_team", "season_id", "team_id"),
        Index(
            "ux_season_rosters_active_player",
            "season_id",
            "player_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("seasons.id"), nullable=False)
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("teams.id"), nullable=False)
    player_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("players.id"), nullable=False)
    number: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    positions: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(
        entity_status_enum, nullable=False, server_default="active",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class SeasonTeamDivision(Base):
    """A team's standings group for one season (league standings feature,
    added post-BUILD_SPEC by request — not in the original §3 schema).
    No row = ungrouped for that season; see migration 20260827_0009."""

    __tablename__ = "season_team_divisions"
    __table_args__ = (
        UniqueConstraint("season_id", "team_id", name="uq_season_team_divisions_season_team"),
        Index("idx_season_team_divisions_season", "season_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("seasons.id"), nullable=False)
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("teams.id"), nullable=False)
    division: Mapped[str] = mapped_column(Text, nullable=False)


