"""leagues.sport + softball position defaults (§3)

BUILD_SPEC §3: `leagues.sport sport_type NOT NULL`. Existing leagues (all
seeded with the baseball position list in migration 0005) backfill to
'baseball'. New leagues pick their sport at creation and get the matching
position list (app/services/position_seed.py) — softball's differs from
baseball's (short fielder instead of DH, per the league's slow-pitch rules).

Revision ID: 20260826_0006
Revises: 20260826_0005
Create Date: 2026-08-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260826_0006"
down_revision: Union[str, None] = "20260826_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    sa.Enum("baseball", "softball", name="sport_type").create(conn, checkfirst=True)
    op.add_column(
        "leagues",
        sa.Column(
            "sport", sa.Enum("baseball", "softball", name="sport_type", create_type=False),
            nullable=False, server_default="baseball",
        ),
    )


def downgrade() -> None:
    op.drop_column("leagues", "sport")
    conn = op.get_bind()
    sa.Enum(name="sport_type").drop(conn, checkfirst=True)
