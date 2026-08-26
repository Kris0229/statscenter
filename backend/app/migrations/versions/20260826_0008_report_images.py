"""report_images cache table (§4.7, §6.6)

Cache key is (game_id, variant, template_version, data_version) — a cached
row is reused as long as data_version still matches the game's current
version; reopen/re-finalize bumps data_version, which naturally invalidates
the cache on the next request.

Revision ID: 20260826_0008
Revises: 20260826_0007
Create Date: 2026-08-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260826_0008"
down_revision: Union[str, None] = "20260826_0007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "report_images",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id", ondelete="CASCADE"), nullable=False),
        sa.Column("variant", sa.Text(), nullable=False, server_default="template"),
        sa.Column("template_version", sa.Text(), nullable=False, server_default="1"),
        sa.Column("data_version", sa.Integer(), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()")),
        sa.UniqueConstraint("game_id", "variant", name="uq_report_images_game_variant"),
    )


def downgrade() -> None:
    op.drop_table("report_images")
