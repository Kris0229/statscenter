"""refresh_tokens — opaque, rotatable refresh tokens (SPEC §4.2)

Stores only SHA-256 hex hashes of opaque refresh tokens, grouped into a
per-login `family_id` so token rotation, reuse detection, and logout
revocation can operate server-side.

RLS is enabled with no policy, for the same reason as 20260903_0010.

How to revert
-------------
    alembic downgrade 20261208_0014

Downgrade drops the `refresh_tokens` table. All currently logged-in users
will have to sign in again, with no business data lost. If you want an audit
snapshot of active sessions first, export the table before downgrading:
    \\copy (SELECT * FROM refresh_tokens) TO 'refresh_tokens.csv' CSV HEADER

The older app revision (JWT-based refresh tokens) must be rolled back
together with this downgrade.

Revision ID: 20261208_0015
Revises: 20261208_0014
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0015"
down_revision: Union[str, None] = "20261208_0014"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "refresh_tokens",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=True),
        sa.Column("family_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False, unique=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.text("now()"),
        ),
        sa.Column("rotated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("idx_refresh_tokens_user", "refresh_tokens", ["user_id"])
    op.create_index("idx_refresh_tokens_family", "refresh_tokens", ["family_id"])
    op.execute("ALTER TABLE refresh_tokens ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("refresh_tokens")
