"""users.token_version — access tokens stop working right after a password change (T38)

Adds `token_version INTEGER NOT NULL DEFAULT 0` to `users`. Every access token
carries the account's version in its `tv` claim; get_current_user rejects a
token whose version differs from the row (401 invalid_token). A password
change bumps the version, so other devices' access tokens stop working at
once instead of up to 15 minutes later. Tokens without the claim count as
version 0, so nobody is logged out by this migration itself.

Code that predates this column keeps working against it: its INSERTs leave the
column out and get the server default 0, and its SELECTs list columns
explicitly.

How to revert
-------------
    alembic downgrade 20261219_0022

Downgrade drops the column; no other data is touched. Roll the application
back first — code that reads users.token_version fails without the column.

Revision ID: 20261220_0023
Revises: 20261219_0022
Create Date: 2026-12-20
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261220_0023"
down_revision: Union[str, None] = "20261219_0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
    )


def downgrade() -> None:
    op.drop_column("users", "token_version")
