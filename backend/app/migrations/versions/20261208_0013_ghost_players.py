"""ghost players — game_lineups / pitching_lines rows with no roster

A Ghost is recorded only as "Ghost #n" (n = ghost_no, scoped to one game and
one team; the batting-order Ghost #1 and the pitching Ghost #1 of the same
game/team are the same person). No players / season_rosters row is created,
so roster_id (and game_lineups.number_snapshot) become nullable and exactly
one of roster_id / ghost_no must be set. Ghost pitchers can never carry a
decision flag. See handoff/SPEC.md §2.2.

The XOR CHECKs spell out "ghost_no IS NOT NULL" beyond SPEC §2.2's text:
with both columns NULL, "ghost_no >= 1" is NULL and a CHECK lets NULL pass,
so the SPEC's literal expression would accept a row with neither set.

The leaderboard MVs INNER JOIN season_rosters, so ghost rows (roster_id NULL)
drop out of them without any change here.

How to revert
-------------
    alembic downgrade 20260905_0012

Downgrade refuses to run (and changes nothing) while any Ghost row exists,
because deleting them would change team scores. Before reverting:
  1. Back up every Ghost row, e.g.
       \\copy (SELECT * FROM game_lineups WHERE ghost_no IS NOT NULL) TO 'ghost_lineups.csv' CSV HEADER
       \\copy (SELECT b.* FROM batting_lines b JOIN game_lineups l ON l.id = b.lineup_id
               WHERE l.ghost_no IS NOT NULL) TO 'ghost_batting.csv' CSV HEADER
       \\copy (SELECT * FROM pitching_lines WHERE ghost_no IS NOT NULL) TO 'ghost_pitching.csv' CSV HEADER
  2. Kris decides per game what to do with them (re-enter as a real player,
     or delete the row) and that is done by hand.
  3. Then run the downgrade. It drops the ghost_no columns, the CHECKs and
     partial indexes, and restores NOT NULL on roster_id / number_snapshot.
     With no Ghost rows left, no data is lost.

Revision ID: 20261208_0013
Revises: 20260905_0012
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0013"
down_revision: Union[str, None] = "20260905_0012"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # --- game_lineups ---
    op.alter_column("game_lineups", "roster_id", existing_type=sa.BigInteger(), nullable=True)
    op.alter_column("game_lineups", "number_snapshot", existing_type=sa.SmallInteger(), nullable=True)
    op.add_column("game_lineups", sa.Column("ghost_no", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        "ck_game_lineups_ghost_xor", "game_lineups",
        "(roster_id IS NOT NULL AND number_snapshot IS NOT NULL AND ghost_no IS NULL) "
        "OR (roster_id IS NULL AND number_snapshot IS NULL AND ghost_no IS NOT NULL AND ghost_no >= 1)",
    )
    op.create_index(
        "ux_game_lineups_ghost", "game_lineups", ["game_id", "team_id", "ghost_no"],
        unique=True, postgresql_where=sa.text("ghost_no IS NOT NULL"),
    )

    # --- pitching_lines ---
    op.alter_column("pitching_lines", "roster_id", existing_type=sa.BigInteger(), nullable=True)
    op.add_column("pitching_lines", sa.Column("ghost_no", sa.SmallInteger(), nullable=True))
    op.create_check_constraint(
        "ck_pitching_lines_ghost_xor", "pitching_lines",
        "(roster_id IS NOT NULL AND ghost_no IS NULL) OR (roster_id IS NULL AND ghost_no IS NOT NULL AND ghost_no >= 1)",
    )
    op.create_check_constraint(
        "ck_pitching_lines_ghost_no_decision", "pitching_lines",
        "ghost_no IS NULL OR NOT (is_win OR is_loss OR is_save OR is_hold "
        "OR is_blown_save OR is_save_opportunity)",
    )
    op.create_index(
        "ux_pitching_lines_ghost", "pitching_lines", ["game_id", "team_id", "ghost_no", "seq"],
        unique=True, postgresql_where=sa.text("ghost_no IS NOT NULL"),
    )


def downgrade() -> None:
    conn = op.get_bind()
    rows = conn.execute(sa.text(
        "SELECT game_id, count(*) FROM ("
        "  SELECT game_id FROM game_lineups WHERE ghost_no IS NOT NULL"
        "  UNION ALL"
        "  SELECT game_id FROM pitching_lines WHERE ghost_no IS NOT NULL"
        ") g GROUP BY game_id ORDER BY game_id"
    )).all()
    if rows:
        total = sum(n for _, n in rows)
        game_ids = ", ".join(str(g) for g, _ in rows)
        msg = (
            f"Refusing to downgrade 20261208_0013: {total} Ghost row(s) still exist "
            f"(game_lineups + pitching_lines) in game_id(s): {game_ids}. "
            "Deleting them would change team scores. Back them up and resolve them "
            "by hand first — see 'How to revert' in this migration's docstring."
        )
        print(msg)
        raise RuntimeError(msg)

    op.drop_index("ux_pitching_lines_ghost", table_name="pitching_lines")
    op.drop_constraint("ck_pitching_lines_ghost_no_decision", "pitching_lines", type_="check")
    op.drop_constraint("ck_pitching_lines_ghost_xor", "pitching_lines", type_="check")
    op.drop_column("pitching_lines", "ghost_no")
    op.alter_column("pitching_lines", "roster_id", existing_type=sa.BigInteger(), nullable=False)

    op.drop_index("ux_game_lineups_ghost", table_name="game_lineups")
    op.drop_constraint("ck_game_lineups_ghost_xor", "game_lineups", type_="check")
    op.drop_column("game_lineups", "ghost_no")
    op.alter_column("game_lineups", "number_snapshot", existing_type=sa.SmallInteger(), nullable=False)
    op.alter_column("game_lineups", "roster_id", existing_type=sa.BigInteger(), nullable=False)
