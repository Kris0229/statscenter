"""life_card_ruleset — 卡片記錄各自適用的規則集版本（BL12，BASEBALL_LIFE_DESIGN §9.1）

Adds nullable `ruleset_id` (FK `life_rulesets.id`) to `life_game_results` and
backfills existing rows from their batch's `life_batches.ruleset_id`.
No other table, column, constraint, or index is modified.

How to revert
-------------
    alembic downgrade 20261219_0019

Downgrade drops only the `ruleset_id` column (and its FK) from
`life_game_results`. All other settlement data, cards, pinned/seen_at state,
events, and core tables remain intact. To keep a copy of the column mapping
before downgrading:
    \\copy (SELECT id, ruleset_id FROM life_game_results) TO 'life_card_rulesets.csv' CSV HEADER

Revision ID: 20261219_0020
Revises: 20261219_0019
Create Date: 2026-12-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261219_0020"
down_revision: Union[str, None] = "20261219_0019"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "life_game_results",
        sa.Column(
            "ruleset_id",
            sa.BigInteger(),
            sa.ForeignKey("life_rulesets.id"),
            nullable=True,
        ),
    )
    op.execute(
        sa.text(
            "UPDATE life_game_results AS r "
            "SET ruleset_id = b.ruleset_id "
            "FROM life_batches AS b "
            "WHERE r.batch_id = b.id AND r.ruleset_id IS NULL"
        )
    )


def downgrade() -> None:
    op.drop_column("life_game_results", "ruleset_id")
