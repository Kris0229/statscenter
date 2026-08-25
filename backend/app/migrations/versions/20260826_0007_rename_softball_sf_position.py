"""rename softball SF position 短外野手 -> 自由手

Renames only already-seeded default (non-custom) rows — any league that
customized their own SF position name is left alone.

Revision ID: 20260826_0007
Revises: 20260826_0006
Create Date: 2026-08-26
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "20260826_0007"
down_revision: Union[str, None] = "20260826_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE positions SET name_zh = '自由手' "
            "WHERE code = 'SF' AND name_zh = '短外野手' AND is_custom = false",
        ),
    )


def downgrade() -> None:
    op.execute(
        sa.text(
            "UPDATE positions SET name_zh = '短外野手' "
            "WHERE code = 'SF' AND name_zh = '自由手' AND is_custom = false",
        ),
    )
