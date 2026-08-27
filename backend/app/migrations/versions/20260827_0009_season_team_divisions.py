"""season_team_divisions — optional per-season team grouping for standings

A team with no row here is ungrouped for that season. If *no* team in a
season has a row, standings render as one flat table (league-wide); if
*any* team does, standings group by division, with the rest falling into
an "unassigned" bucket.

Revision ID: 20260827_0009
Revises: 20260826_0008
Create Date: 2026-08-27
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260827_0009"
down_revision: Union[str, None] = "20260826_0008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "season_team_divisions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id", ondelete="CASCADE"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("division", sa.Text(), nullable=False),
        sa.UniqueConstraint("season_id", "team_id", name="uq_season_team_divisions_season_team"),
    )
    op.create_index(
        "idx_season_team_divisions_season", "season_team_divisions", ["season_id"],
    )


def downgrade() -> None:
    op.drop_table("season_team_divisions")
