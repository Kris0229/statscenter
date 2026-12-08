from datetime import date, datetime, time

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Computed,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.enums import game_status_enum


class Game(Base):
    __tablename__ = "games"
    __table_args__ = (
        CheckConstraint("home_team_id <> away_team_id", name="ck_games_teams_differ"),
        Index("idx_games_season", "season_id", "status"),
        Index("idx_games_league", "league_id", "status"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("leagues.id"), nullable=False,
    )
    season_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("seasons.id"), nullable=False,
    )
    game_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time | None] = mapped_column(Time)
    venue: Mapped[str | None] = mapped_column(Text)
    game_type: Mapped[str] = mapped_column(
        Text, nullable=False, server_default="regular",
    )
    home_team_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("teams.id"), nullable=False,
    )
    away_team_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("teams.id"), nullable=False,
    )
    status: Mapped[str] = mapped_column(
        game_status_enum, nullable=False, server_default="scheduled",
    )
    # BUILD_SPEC §4.5: bumped on every re-finalize; PUT score endpoints and
    # reopen/void require the caller's data_version to match (409 if stale).
    data_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    ended_early: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    end_reason: Mapped[str | None] = mapped_column(Text)
    mvp_roster_id: Mapped[int | None] = mapped_column(
        BigInteger, ForeignKey("season_rosters.id"),
    )
    reopen_reason: Mapped[str | None] = mapped_column(Text)
    # BUILD_SPEC §6.4: "Repeated finalize with the same idempotency key
    # returns the same result" — a single last-key column is sufficient since
    # only the most recent finalize call's key ever needs to be replay-safe.
    last_finalize_idempotency_key: Mapped[str | None] = mapped_column(Text)
    code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class GameInning(Base):
    """One row per inning (§3). home_runs NULL = bottom half not played
    (e.g. home team winning going into the bottom of the last inning);
    0 means it was played with no run — the two must never be conflated."""

    __tablename__ = "game_innings"
    __table_args__ = (
        CheckConstraint("inning_no > 0", name="ck_game_innings_inning_no"),
        CheckConstraint("away_runs >= 0", name="ck_game_innings_away_runs"),
        CheckConstraint("home_runs IS NULL OR home_runs >= 0", name="ck_game_innings_home_runs"),
        UniqueConstraint("game_id", "inning_no", name="uq_game_innings_game_inning"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    game_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("games.id", ondelete="CASCADE"), nullable=False,
    )
    inning_no: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    away_runs: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    home_runs: Mapped[int | None] = mapped_column(SmallInteger)


class GameTeamTotals(Base):
    __tablename__ = "game_team_totals"
    __table_args__ = (
        CheckConstraint("errors >= 0", name="ck_game_team_totals_errors"),
        CheckConstraint("lob IS NULL OR lob >= 0", name="ck_game_team_totals_lob"),
        UniqueConstraint("game_id", "team_id", name="uq_game_team_totals_game_team"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    game_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("games.id", ondelete="CASCADE"), nullable=False,
    )
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("teams.id"), nullable=False)
    errors: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    lob: Mapped[int | None] = mapped_column(SmallInteger)


class GameLineup(Base):
    """Batting-order snapshot for one game (§3/§5.2). Pitchers who don't bat
    never get a row here — pitching_lines is independent, keyed by roster_id
    directly."""

    __tablename__ = "game_lineups"
    __table_args__ = (
        CheckConstraint("bat_order > 0", name="ck_game_lineups_bat_order"),
        CheckConstraint("sub_index >= 0", name="ck_game_lineups_sub_index"),
        UniqueConstraint("game_id", "team_id", "bat_order", "sub_index", name="uq_game_lineups_slot"),
        Index("idx_game_lineups_game_team", "game_id", "team_id"),
        # Ghost rows (SPEC §2.2): exactly one of roster or ghost_no.
        CheckConstraint(
            "(roster_id IS NOT NULL AND number_snapshot IS NOT NULL AND ghost_no IS NULL) "
            "OR (roster_id IS NULL AND number_snapshot IS NULL AND ghost_no IS NOT NULL AND ghost_no >= 1)",
            name="ck_game_lineups_ghost_xor",
        ),
        Index(
            "ux_game_lineups_ghost", "game_id", "team_id", "ghost_no",
            unique=True, postgresql_where=text("ghost_no IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    game_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("games.id", ondelete="CASCADE"), nullable=False,
    )
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("teams.id"), nullable=False)
    # NULL only for a Ghost row (ghost_no set instead).
    roster_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("season_rosters.id"))
    bat_order: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    sub_index: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    is_pinch: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    number_snapshot: Mapped[int | None] = mapped_column(SmallInteger)
    # "Ghost #n", scoped to (game, team); shared with pitching_lines.ghost_no.
    ghost_no: Mapped[int | None] = mapped_column(SmallInteger)
    position_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("positions.id"))


class BattingLine(Base):
    __tablename__ = "batting_lines"
    __table_args__ = (
        CheckConstraint("h >= b2 + b3 + hr", name="ck_batting_h_min"),
        CheckConstraint(
            "ab >= 0 AND bb >= 0 AND hp >= 0 AND sh >= 0 AND sf >= 0 AND r >= 0 AND h >= 0 "
            "AND b2 >= 0 AND b3 >= 0 AND hr >= 0 AND rbi >= 0 AND so >= 0 AND sb >= 0 "
            "AND cs >= 0 AND gidp >= 0 AND e >= 0",
            name="ck_batting_nonneg",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    lineup_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("game_lineups.id", ondelete="CASCADE"), nullable=False, unique=True,
    )

    ab: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    bb: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    hp: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    sh: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    sf: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    pa: Mapped[int] = mapped_column(
        SmallInteger, Computed("ab + bb + hp + sh + sf", persisted=True), nullable=False,
    )

    r: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    h: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    b2: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    b3: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    hr: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    rbi: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    so: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    sb: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    cs: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    gidp: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    e: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")  # 失策 per player


class PitchingLine(Base):
    __tablename__ = "pitching_lines"
    __table_args__ = (
        CheckConstraint("er <= r", name="ck_pitching_er_le_r"),
        CheckConstraint(
            "outs >= 0 AND np >= 0 AND bf >= 0 AND ab >= 0 AND h >= 0 AND hr >= 0 "
            "AND bb >= 0 AND hp >= 0 AND so >= 0 AND r >= 0 AND er >= 0 AND wp >= 0",
            name="ck_pitching_nonneg",
        ),
        UniqueConstraint("game_id", "roster_id", "seq", name="uq_pitching_lines_game_roster_seq"),
        Index("idx_pitching_lines_game_team", "game_id", "team_id"),
        # Ghost pitchers (SPEC §2.2): exactly one of roster or ghost_no, and
        # never any decision flag.
        CheckConstraint(
            "(roster_id IS NOT NULL AND ghost_no IS NULL) OR (roster_id IS NULL AND ghost_no IS NOT NULL AND ghost_no >= 1)",
            name="ck_pitching_lines_ghost_xor",
        ),
        CheckConstraint(
            "ghost_no IS NULL OR NOT (is_win OR is_loss OR is_save OR is_hold "
            "OR is_blown_save OR is_save_opportunity)",
            name="ck_pitching_lines_ghost_no_decision",
        ),
        Index(
            "ux_pitching_lines_ghost", "game_id", "team_id", "ghost_no", "seq",
            unique=True, postgresql_where=text("ghost_no IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, nullable=False)
    game_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("games.id", ondelete="CASCADE"), nullable=False,
    )
    team_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("teams.id"), nullable=False)
    # NULL only for a Ghost pitcher (ghost_no set instead).
    roster_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("season_rosters.id"))
    ghost_no: Mapped[int | None] = mapped_column(SmallInteger)
    seq: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="1")
    outs: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    np: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    bf: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    ab: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    h: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    hr: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    bb: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    hp: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    so: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    r: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    er: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    wp: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    gs: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    cg: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    sho: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    # Independent decision flags (§2 model, §4 checks) — a pitcher can carry a
    # blown save and a later win in the same appearance, so these are never
    # collapsed into one mutually-exclusive "decision" field.
    is_win: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_loss: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_save: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_hold: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_blown_save: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    is_save_opportunity: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
