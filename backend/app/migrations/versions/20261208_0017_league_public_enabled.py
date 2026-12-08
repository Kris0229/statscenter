"""leagues.public_enabled — opt-in unauthenticated public pages (SPEC §6.1)

Adds `public_enabled BOOLEAN NOT NULL DEFAULT false` to `leagues`. All
existing and newly created leagues default to disabled; only super_admin
can toggle it via `PATCH /admin/leagues/{id}`.

How to revert
-------------
    alembic downgrade 20261208_0016

Downgrade drops the `leagues.public_enabled` column. Every public league
page will stop being served (returning 404); no other data is lost. If you
want to record which leagues had public pages enabled before reverting:
    \\copy (SELECT id, slug, public_enabled FROM leagues WHERE public_enabled) TO 'public_enabled_leagues.csv' CSV HEADER

Revision ID: 20261208_0017
Revises: 20261208_0016
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0017"
down_revision: Union[str, None] = "20261208_0016"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "leagues",
        sa.Column("public_enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("leagues", "public_enabled")
