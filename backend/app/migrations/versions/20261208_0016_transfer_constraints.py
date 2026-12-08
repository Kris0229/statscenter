"""transfer constraints + multi-team leaderboard MV unique indexes (SPEC §5.2)

Adds two partial unique indexes enforcing player identity / single active
season-roster invariants, and widens the leaderboard materialized views'
unique indexes from (player_id, season_id) to (player_id, season_id, team_id)
so midseason team transfers don't break REFRESH MATERIALIZED VIEW on finalize.

Pre-checks abort upgrade without modifying any data if existing rows violate
either new partial unique index.

How to revert
-------------
    alembic downgrade 20261208_0015

Downgrade drops the two partial unique indexes and restores the old
(player_id, season_id) unique indexes on mv_batting_season and
mv_pitching_season.

If any player already has midseason multi-team rows in mv_batting_season or
mv_pitching_season (the same (player_id, season_id) appearing under more than
one team_id), downgrade refuses to run and changes nothing. Before reverting:
  1. Back up season_rosters / game_lineups / pitching_lines for the reported
     (player_id, season_id) pairs.
  2. Kris decides how to reconcile those players' roster snapshots, and the
     materialized views are refreshed so no (player_id, season_id) duplicates
     remain.
  3. Re-run `alembic downgrade 20261208_0015`.

Revision ID: 20261208_0016
Revises: 20261208_0015
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0016"
down_revision: Union[str, None] = "20261208_0015"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()

    dup_player_users = conn.execute(sa.text(
        "SELECT league_id, user_id, count(*) "
        "FROM players "
        "WHERE user_id IS NOT NULL "
        "GROUP BY league_id, user_id "
        "HAVING count(*) > 1 "
        "ORDER BY league_id, user_id"
    )).all()
    dup_active_rosters = conn.execute(sa.text(
        "SELECT season_id, player_id, count(*) "
        "FROM season_rosters "
        "WHERE status = 'active' "
        "GROUP BY season_id, player_id "
        "HAVING count(*) > 1 "
        "ORDER BY season_id, player_id"
    )).all()

    if dup_player_users or dup_active_rosters:
        parts: list[str] = []
        if dup_player_users:
            pairs = ", ".join(f"(league_id={lid}, user_id={uid}, count={cnt})" for lid, uid, cnt in dup_player_users)
            parts.append(f"duplicate players(league_id, user_id): {pairs}")
        if dup_active_rosters:
            pairs = ", ".join(
                f"(season_id={sid}, player_id={pid}, count={cnt})" for sid, pid, cnt in dup_active_rosters
            )
            parts.append(f"duplicate active season_rosters(season_id, player_id): {pairs}")
        msg = (
            "Refusing to upgrade to 20261208_0016 because existing data violates "
            "new uniqueness constraints: " + "; ".join(parts) + ". "
            "Resolve the duplicates manually before re-running upgrade."
        )
        print(msg)
        raise RuntimeError(msg)

    op.create_index(
        "ux_players_league_user",
        "players",
        ["league_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("user_id IS NOT NULL"),
    )
    op.create_index(
        "ux_season_rosters_active_player",
        "season_rosters",
        ["season_id", "player_id"],
        unique=True,
        postgresql_where=sa.text("status = 'active'"),
    )

    op.execute("DROP INDEX ux_mv_batting_season_player_season")
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_batting_season_player_season_team "
        "ON mv_batting_season(player_id, season_id, team_id)"
    )
    op.execute("DROP INDEX ux_mv_pitching_season_player_season")
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_pitching_season_player_season_team "
        "ON mv_pitching_season(player_id, season_id, team_id)"
    )


def downgrade() -> None:
    conn = op.get_bind()
    mv_dups = conn.execute(sa.text(
        "SELECT 'mv_batting_season' AS view_name, player_id, season_id, count(*) "
        "FROM mv_batting_season "
        "GROUP BY player_id, season_id "
        "HAVING count(*) > 1 "
        "UNION ALL "
        "SELECT 'mv_pitching_season' AS view_name, player_id, season_id, count(*) "
        "FROM mv_pitching_season "
        "GROUP BY player_id, season_id "
        "HAVING count(*) > 1 "
        "ORDER BY view_name, season_id, player_id"
    )).all()
    if mv_dups:
        details = ", ".join(
            f"{view}(player_id={pid}, season_id={sid}, teams={cnt})" for view, pid, sid, cnt in mv_dups
        )
        msg = (
            "Refusing to downgrade 20261208_0016: midseason multi-team rows exist in "
            f"leaderboard materialized views ({details}). Restoring the old "
            "(player_id, season_id) unique index would fail. Resolve those roster rows "
            "and refresh MVs first — see 'How to revert' in this migration's docstring."
        )
        print(msg)
        raise RuntimeError(msg)

    op.execute("DROP INDEX ux_mv_pitching_season_player_season_team")
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_pitching_season_player_season "
        "ON mv_pitching_season(player_id, season_id)"
    )
    op.execute("DROP INDEX ux_mv_batting_season_player_season_team")
    op.execute(
        "CREATE UNIQUE INDEX ux_mv_batting_season_player_season "
        "ON mv_batting_season(player_id, season_id)"
    )
    op.drop_index("ux_season_rosters_active_player", table_name="season_rosters")
    op.drop_index("ux_players_league_user", table_name="players")
