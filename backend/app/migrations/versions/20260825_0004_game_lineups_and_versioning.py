"""season rosters, game lineups/innings/team-totals, data_version, reopen/void (§3, §4.4, §4.5)

Replaces the flat player_id-keyed batting_lines/pitching_lines with a
season_rosters -> game_lineups snapshot chain, so a player's historical game
stats keep pointing at the team they played for at the time even after a
later roster transfer (BUILD_SPEC Golden Dataset #9). season_rosters rows
are lazily materialized the first time a player appears in a game lineup for
that season (see app/services/roster_snapshot.py) — there is no separate
roster-management UI for them; `players`/team-roster admin are untouched by
this migration.

Also replaces games.line_score (a single JSONB blob) with normalized
game_innings + game_team_totals tables, and adds games.data_version for
optimistic concurrency plus the reopen/void lifecycle.

Revision ID: 20260825_0004
Revises: 20260723_0003
Create Date: 2026-08-25
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260825_0004"
down_revision: Union[str, None] = "20260723_0003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD_GAME_STATUS_VALUES = ("scheduled", "in_progress", "final", "postponed", "cancelled")
_NEW_GAME_STATUS_VALUES = (*_OLD_GAME_STATUS_VALUES, "reopened", "void")


_MV_BATTING_SEASON_NEW = """
CREATE MATERIALIZED VIEW mv_batting_season AS
SELECT sr.player_id AS player_id, g.league_id, g.season_id, sr.team_id,
       COUNT(DISTINCT gl.game_id) AS g,
       SUM(bl.pa) pa, SUM(bl.ab) ab, SUM(bl.r) r, SUM(bl.h) h,
       SUM(bl.b2) b2, SUM(bl.b3) b3, SUM(bl.hr) hr, SUM(bl.rbi) rbi,
       SUM(bl.bb) bb, SUM(bl.hp) hp, SUM(bl.sf) sf, SUM(bl.sh) sh,
       SUM(bl.so) so, SUM(bl.sb) sb, SUM(bl.cs) cs
FROM batting_lines bl
JOIN game_lineups gl ON gl.id = bl.lineup_id
JOIN games g ON g.id = gl.game_id AND g.status = 'final'
JOIN season_rosters sr ON sr.id = gl.roster_id
GROUP BY sr.player_id, g.league_id, g.season_id, sr.team_id
"""

_MV_PITCHING_SEASON_NEW = """
CREATE MATERIALIZED VIEW mv_pitching_season AS
SELECT sr.player_id AS player_id, g.league_id, g.season_id, sr.team_id,
       COUNT(DISTINCT pl.game_id) AS g,
       SUM(CASE WHEN pl.gs THEN 1 ELSE 0 END) gs,
       SUM(CASE WHEN pl.is_win THEN 1 ELSE 0 END) w,
       SUM(CASE WHEN pl.is_loss THEN 1 ELSE 0 END) l,
       SUM(CASE WHEN pl.is_save THEN 1 ELSE 0 END) sv,
       SUM(CASE WHEN pl.cg THEN 1 ELSE 0 END) cg,
       SUM(CASE WHEN pl.sho THEN 1 ELSE 0 END) sho,
       SUM(pl.outs) outs, SUM(pl.np) np, SUM(pl.bf) bf, SUM(pl.ab) ab,
       SUM(pl.h) h, SUM(pl.hr) hr, SUM(pl.bb) bb, SUM(pl.hp) hp,
       SUM(pl.so) so, SUM(pl.r) r, SUM(pl.er) er
FROM pitching_lines pl
JOIN games g ON g.id = pl.game_id AND g.status = 'final'
JOIN season_rosters sr ON sr.id = pl.roster_id
GROUP BY sr.player_id, g.league_id, g.season_id, sr.team_id
"""

_MV_BATTING_SEASON_OLD = """
CREATE MATERIALIZED VIEW mv_batting_season AS
SELECT p.id AS player_id, g.league_id, g.season_id, p.team_id,
       COUNT(DISTINCT bl.game_id) AS g,
       SUM(bl.pa) pa, SUM(bl.ab) ab, SUM(bl.r) r, SUM(bl.h) h,
       SUM(bl.b2) b2, SUM(bl.b3) b3, SUM(bl.hr) hr, SUM(bl.rbi) rbi,
       SUM(bl.bb) bb, SUM(bl.hp) hp, SUM(bl.sf) sf, SUM(bl.sh) sh,
       SUM(bl.so) so, SUM(bl.sb) sb, SUM(bl.cs) cs
FROM batting_lines bl
JOIN games g   ON g.id = bl.game_id AND g.status = 'final'
JOIN players p ON p.id = bl.player_id
GROUP BY p.id, g.league_id, g.season_id, p.team_id
"""

_MV_PITCHING_SEASON_OLD = """
CREATE MATERIALIZED VIEW mv_pitching_season AS
SELECT p.id AS player_id, g.league_id, g.season_id, p.team_id,
       COUNT(DISTINCT pl.game_id) AS g,
       SUM(CASE WHEN pl.gs THEN 1 ELSE 0 END) gs,
       SUM(CASE WHEN pl.decision='W' THEN 1 ELSE 0 END) w,
       SUM(CASE WHEN pl.decision='L' THEN 1 ELSE 0 END) l,
       SUM(CASE WHEN pl.decision='SV' THEN 1 ELSE 0 END) sv,
       SUM(CASE WHEN pl.cg THEN 1 ELSE 0 END) cg,
       SUM(CASE WHEN pl.sho THEN 1 ELSE 0 END) sho,
       SUM(pl.outs) outs, SUM(pl.np) np, SUM(pl.bf) bf, SUM(pl.ab) ab,
       SUM(pl.h) h, SUM(pl.hr) hr, SUM(pl.bb) bb, SUM(pl.hp) hp,
       SUM(pl.so) so, SUM(pl.r) r, SUM(pl.er) er
FROM pitching_lines pl
JOIN games g   ON g.id = pl.game_id AND g.status = 'final'
JOIN players p ON p.id = pl.player_id
GROUP BY p.id, g.league_id, g.season_id, p.team_id
"""


def upgrade() -> None:
    conn = op.get_bind()

    # Drop the old MVs first — they depend on columns this migration removes.
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_pitching_season")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_batting_season")

    for value in ("reopened", "void"):
        conn.execute(sa.text(f"ALTER TYPE game_status ADD VALUE IF NOT EXISTS '{value}'"))

    op.drop_table("pitching_lines")
    op.drop_table("batting_lines")

    op.create_table(
        "season_rosters",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("player_id", sa.BigInteger(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("number", sa.SmallInteger(), nullable=False),
        sa.Column("positions", sa.Text()),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint("number BETWEEN 0 AND 99", name="ck_season_rosters_number_range"),
        sa.UniqueConstraint("season_id", "team_id", "player_id", name="uq_season_rosters_season_team_player"),
    )
    op.create_index("idx_season_rosters_season_team", "season_rosters", ["season_id", "team_id"])

    op.create_table(
        "game_innings",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("inning_no", sa.SmallInteger(), nullable=False),
        sa.Column("away_runs", sa.SmallInteger(), nullable=False),
        sa.Column("home_runs", sa.SmallInteger()),  # NULL = bottom half not played
        sa.CheckConstraint("inning_no > 0", name="ck_game_innings_inning_no"),
        sa.CheckConstraint("away_runs >= 0", name="ck_game_innings_away_runs"),
        sa.CheckConstraint("home_runs IS NULL OR home_runs >= 0", name="ck_game_innings_home_runs"),
        sa.UniqueConstraint("game_id", "inning_no", name="uq_game_innings_game_inning"),
    )

    op.create_table(
        "game_team_totals",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("errors", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("lob", sa.SmallInteger()),
        sa.CheckConstraint("errors >= 0", name="ck_game_team_totals_errors"),
        sa.CheckConstraint("lob IS NULL OR lob >= 0", name="ck_game_team_totals_lob"),
        sa.UniqueConstraint("game_id", "team_id", name="uq_game_team_totals_game_team"),
    )

    op.create_table(
        "game_lineups",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("roster_id", sa.BigInteger(), sa.ForeignKey("season_rosters.id"), nullable=False),
        sa.Column("bat_order", sa.SmallInteger(), nullable=False),
        sa.Column("sub_index", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("is_pinch", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("number_snapshot", sa.SmallInteger(), nullable=False),
        sa.Column("pos", sa.Text()),
        sa.CheckConstraint("bat_order > 0", name="ck_game_lineups_bat_order"),
        sa.CheckConstraint("sub_index >= 0", name="ck_game_lineups_sub_index"),
        sa.UniqueConstraint("game_id", "team_id", "bat_order", "sub_index", name="uq_game_lineups_slot"),
    )
    op.create_index("idx_game_lineups_game_team", "game_lineups", ["game_id", "team_id"])

    op.create_table(
        "batting_lines",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), nullable=False),
        sa.Column(
            "lineup_id", sa.BigInteger(),
            sa.ForeignKey("game_lineups.id", ondelete="CASCADE"),
            nullable=False, unique=True,
        ),
        sa.Column("ab", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("bb", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sh", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sf", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("pa", sa.SmallInteger(), sa.Computed("ab + bb + hp + sh + sf", persisted=True), nullable=False),
        sa.Column("r", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("h", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("b2", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("b3", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hr", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("rbi", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("so", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sb", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("cs", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("gidp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("e", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.CheckConstraint("h >= b2 + b3 + hr", name="ck_batting_h_min"),
        sa.CheckConstraint(
            "ab >= 0 AND bb >= 0 AND hp >= 0 AND sh >= 0 AND sf >= 0 AND r >= 0 AND h >= 0 "
            "AND b2 >= 0 AND b3 >= 0 AND hr >= 0 AND rbi >= 0 AND so >= 0 AND sb >= 0 "
            "AND cs >= 0 AND gidp >= 0 AND e >= 0",
            name="ck_batting_nonneg",
        ),
    )

    op.create_table(
        "pitching_lines",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("roster_id", sa.BigInteger(), sa.ForeignKey("season_rosters.id"), nullable=False),
        sa.Column("seq", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("outs", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("np", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("bf", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("ab", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("h", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hr", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("bb", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("so", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("r", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("er", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("wp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("gs", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("cg", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("sho", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_win", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_loss", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_save", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_hold", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_blown_save", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("is_save_opportunity", sa.Boolean(), nullable=False, server_default="false"),
        sa.CheckConstraint("er <= r", name="ck_pitching_er_le_r"),
        sa.CheckConstraint(
            "outs >= 0 AND np >= 0 AND bf >= 0 AND ab >= 0 AND h >= 0 AND hr >= 0 "
            "AND bb >= 0 AND hp >= 0 AND so >= 0 AND r >= 0 AND er >= 0 AND wp >= 0",
            name="ck_pitching_nonneg",
        ),
        sa.UniqueConstraint("game_id", "roster_id", "seq", name="uq_pitching_lines_game_roster_seq"),
    )
    op.create_index("idx_pitching_lines_game_team", "pitching_lines", ["game_id", "team_id"])

    op.add_column("games", sa.Column("data_version", sa.Integer(), nullable=False, server_default="0"))
    op.add_column("games", sa.Column("ended_early", sa.Boolean(), nullable=False, server_default="false"))
    op.add_column("games", sa.Column("end_reason", sa.Text()))
    op.add_column("games", sa.Column("mvp_roster_id", sa.BigInteger(), sa.ForeignKey("season_rosters.id")))
    op.add_column("games", sa.Column("reopen_reason", sa.Text()))
    op.add_column("games", sa.Column("last_finalize_idempotency_key", sa.Text()))
    op.add_column("audit_logs", sa.Column("reason", sa.Text()))
    op.create_check_constraint(
        "ck_games_end_reason",
        "games",
        "end_reason IS NULL OR end_reason IN ('time_limit','mercy','forfeit','weather','other')",
    )
    op.create_check_constraint(
        "ck_games_ended_early_reason",
        "games",
        "(ended_early AND end_reason IS NOT NULL) OR (NOT ended_early AND end_reason IS NULL)",
    )
    op.drop_column("games", "line_score")

    op.execute(_MV_BATTING_SEASON_NEW)
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_batting_season_player_season "
        "ON mv_batting_season(player_id, season_id)",
    )
    op.execute(
        "CREATE INDEX idx_mv_batting_season_league ON mv_batting_season(league_id, season_id)",
    )
    op.execute(_MV_PITCHING_SEASON_NEW)
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_pitching_season_player_season "
        "ON mv_pitching_season(player_id, season_id)",
    )
    op.execute(
        "CREATE INDEX idx_mv_pitching_season_league ON mv_pitching_season(league_id, season_id)",
    )


def downgrade() -> None:
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_pitching_season")
    op.execute("DROP MATERIALIZED VIEW IF EXISTS mv_batting_season")

    op.add_column("games", sa.Column("line_score", postgresql.JSONB()))
    op.drop_constraint("ck_games_ended_early_reason", "games", type_="check")
    op.drop_constraint("ck_games_end_reason", "games", type_="check")
    op.drop_column("audit_logs", "reason")
    op.drop_column("games", "last_finalize_idempotency_key")
    op.drop_column("games", "reopen_reason")
    op.drop_column("games", "mvp_roster_id")
    op.drop_column("games", "end_reason")
    op.drop_column("games", "ended_early")
    op.drop_column("games", "data_version")

    op.drop_table("pitching_lines")
    op.drop_table("batting_lines")
    op.drop_table("game_lineups")
    op.drop_table("game_team_totals")
    op.drop_table("game_innings")
    op.drop_table("season_rosters")

    conn = op.get_bind()
    conn.execute(sa.text("ALTER TABLE games ALTER COLUMN status DROP DEFAULT"))
    conn.execute(sa.text(
        "ALTER TYPE game_status RENAME TO game_status_new",
    ))
    conn.execute(sa.text(
        "CREATE TYPE game_status AS ENUM " + str(_OLD_GAME_STATUS_VALUES),
    ))
    conn.execute(sa.text(
        "ALTER TABLE games ALTER COLUMN status TYPE game_status USING status::text::game_status",
    ))
    conn.execute(sa.text("ALTER TABLE games ALTER COLUMN status SET DEFAULT 'scheduled'"))
    conn.execute(sa.text("DROP TYPE game_status_new"))

    op.create_table(
        "batting_lines",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("player_id", sa.BigInteger(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("bat_order", sa.SmallInteger()),
        sa.Column("sub_index", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("pos", sa.Text()),
        sa.Column("pa", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("ab", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sh", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sf", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("bb", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("io", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("tie", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("r", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("h", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("b2", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("b3", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hr", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("rbi", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("so", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("sb", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("cs", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("gidp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("e", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.UniqueConstraint("game_id", "player_id", name="uq_batting_lines_game_player"),
        sa.CheckConstraint("h >= b2 + b3 + hr", name="ck_batting_h_min"),
        sa.CheckConstraint(
            "pa = ab + sh + sf + bb + hp + io + tie", name="ck_batting_pa_breakdown",
        ),
    )
    op.create_index("idx_batting_game", "batting_lines", ["game_id"])
    op.create_index("idx_batting_player", "batting_lines", ["player_id"])

    op.create_table(
        "pitching_lines",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("player_id", sa.BigInteger(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("seq", sa.SmallInteger(), nullable=False, server_default="1"),
        sa.Column("decision", postgresql.ENUM(
            "W", "L", "SV", "BS", "HLD", "SVO", "none", name="pitch_decision", create_type=False,
        ), nullable=False, server_default="none"),
        sa.Column("outs", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("np", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("bf", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("ab", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("h", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hr", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("bb", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("hp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("so", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("r", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("er", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("wp", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("gs", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("cg", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("sho", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("sv", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("svo", sa.Boolean(), nullable=False, server_default="false"),
        sa.UniqueConstraint(
            "game_id", "player_id", "seq", name="uq_pitching_lines_game_player_seq",
        ),
        sa.CheckConstraint("er <= r", name="ck_pitching_er_le_r"),
    )
    op.create_index("idx_pitching_game", "pitching_lines", ["game_id"])
    op.create_index("idx_pitching_player", "pitching_lines", ["player_id"])

    op.execute(_MV_BATTING_SEASON_OLD)
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_batting_season_player_season "
        "ON mv_batting_season(player_id, season_id)",
    )
    op.execute(
        "CREATE INDEX idx_mv_batting_season_league ON mv_batting_season(league_id, season_id)",
    )
    op.execute(_MV_PITCHING_SEASON_OLD)
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_pitching_season_player_season "
        "ON mv_pitching_season(player_id, season_id)",
    )
    op.execute(
        "CREATE INDEX idx_mv_pitching_season_league ON mv_pitching_season(league_id, season_id)",
    )
