"""league_memberships — one account, many leagues (SPEC §3.2)

New table league_memberships (league_id, user_id, role, status). Every
non-super_admin user is backfilled with one membership copied from
users.league_id / users.role / users.status. users.league_id and users.role
stay as they are: league_id becomes the account's *default* league, and role
is only meaningful for telling super_admin apart. A non-super_admin's real
role in a league comes from its membership.

RLS is enabled with no policy, for the same reason as 20260903_0010.

How to revert
-------------
    alembic downgrade 20261208_0013

Before running it, export the whole table, e.g.
    \\copy (SELECT * FROM league_memberships) TO 'league_memberships.csv' CSV HEADER

Downgrade first writes each user's membership role in their default league
(users.league_id) back to users.role, then drops the table. Every membership
in a league *other than* the user's default league is lost — accounts go back
to one league each. super_admin rows in users are untouched.

Revision ID: 20261208_0014
Revises: 20261208_0013
Create Date: 2026-12-08
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0014"
down_revision: Union[str, None] = "20261208_0013"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "league_memberships",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column(
            "role", postgresql.ENUM(
                "super_admin", "admin", "power", "user", name="user_role", create_type=False,
            ), nullable=False,
        ),
        sa.Column(
            "status", postgresql.ENUM("active", "inactive", name="entity_status", create_type=False),
            nullable=False, server_default="active",
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.CheckConstraint("role <> 'super_admin'", name="ck_league_memberships_role"),
        sa.UniqueConstraint("league_id", "user_id", name="uq_league_memberships_league_user"),
    )
    op.create_index("idx_league_memberships_user", "league_memberships", ["user_id", "status"])
    op.execute("ALTER TABLE league_memberships ENABLE ROW LEVEL SECURITY")

    op.execute(
        "INSERT INTO league_memberships (league_id, user_id, role, status) "
        "SELECT league_id, id, role, status FROM users WHERE role <> 'super_admin'"
    )


def downgrade() -> None:
    op.execute(
        "UPDATE users u SET role = m.role FROM league_memberships m "
        "WHERE m.user_id = u.id AND m.league_id = u.league_id"
    )
    op.drop_table("league_memberships")
