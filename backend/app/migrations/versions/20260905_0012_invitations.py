"""invitations — link-based onboarding for team captains and players

Admin invites a team's captain; a team's captain invites their own
already-rostered players. Accepting a link lets the person set their own
email/password rather than Admin typing one in for them. See
app/models/invitation.py for the shape.

Revision ID: 20260905_0012
Revises: 20260903_0011
Create Date: 2026-09-05
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20260905_0012"
down_revision: Union[str, None] = "20260903_0011"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    conn = op.get_bind()
    postgresql.ENUM(
        "pending", "accepted", "revoked", name="invitation_status", create_type=True,
    ).create(conn, checkfirst=True)

    op.create_table(
        "invitations",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("team_id", sa.BigInteger(), sa.ForeignKey("teams.id"), nullable=False),
        sa.Column("player_id", sa.BigInteger(), sa.ForeignKey("players.id")),
        sa.Column(
            "role", postgresql.ENUM(
                "super_admin", "admin", "power", "user", name="user_role", create_type=False,
            ), nullable=False,
        ),
        sa.Column("token", sa.Text(), nullable=False, unique=True),
        sa.Column(
            "status", postgresql.ENUM(
                "pending", "accepted", "revoked", name="invitation_status", create_type=False,
            ), nullable=False, server_default="pending",
        ),
        sa.Column("created_by_user_id", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("accepted_by_user_id", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False,
                  server_default=sa.text("now()")),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
    )
    op.create_index("idx_invitations_team", "invitations", ["team_id"])


def downgrade() -> None:
    op.drop_table("invitations")
    op.execute("DROP TYPE invitation_status")
