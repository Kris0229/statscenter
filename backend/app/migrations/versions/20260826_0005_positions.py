"""positions master list; game_lineups.pos free text -> position_id FK (§3, §5.2)

BUILD_SPEC §5.2: "Position is selected by position_id; no free text." Adds
the per-league positions table (seeded with the 10 standard baseball/
softball positions for every existing league) and repoints
game_lineups.pos at it.

Revision ID: 20260826_0005
Revises: 20260825_0004
Create Date: 2026-08-26
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260826_0005"
down_revision: Union[str, None] = "20260825_0004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# (code, name_zh, sort_order)
DEFAULT_POSITIONS = [
    ("P", "投手", 1),
    ("C", "捕手", 2),
    ("1B", "一壘手", 3),
    ("2B", "二壘手", 4),
    ("3B", "三壘手", 5),
    ("SS", "游擊手", 6),
    ("LF", "左外野手", 7),
    ("CF", "中外野手", 8),
    ("RF", "右外野手", 9),
    ("DH", "指定打擊", 10),
]


def upgrade() -> None:
    op.create_table(
        "positions",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("name_zh", sa.Text(), nullable=False),
        sa.Column("sort_order", sa.SmallInteger(), nullable=False, server_default="0"),
        sa.Column("is_custom", sa.Boolean(), nullable=False, server_default="false"),
        sa.Column("status", sa.Text(), nullable=False, server_default="active"),
        sa.UniqueConstraint("league_id", "code", name="uq_positions_league_code"),
    )

    conn = op.get_bind()
    league_ids = [row[0] for row in conn.execute(sa.text("SELECT id FROM leagues"))]
    if league_ids:
        rows = [
            {"league_id": lid, "code": code, "name_zh": name_zh, "sort_order": sort_order}
            for lid in league_ids
            for code, name_zh, sort_order in DEFAULT_POSITIONS
        ]
        conn.execute(
            sa.text(
                "INSERT INTO positions (league_id, code, name_zh, sort_order, is_custom, status) "
                "VALUES (:league_id, :code, :name_zh, :sort_order, false, 'active')",
            ),
            rows,
        )

    op.add_column("game_lineups", sa.Column("position_id", sa.BigInteger(), sa.ForeignKey("positions.id")))
    op.execute(
        "UPDATE game_lineups gl SET position_id = p.id "
        "FROM positions p WHERE p.league_id = gl.league_id AND p.code = gl.pos",
    )
    op.drop_column("game_lineups", "pos")


def downgrade() -> None:
    op.add_column("game_lineups", sa.Column("pos", sa.Text()))
    op.execute(
        "UPDATE game_lineups gl SET pos = p.code "
        "FROM positions p WHERE p.id = gl.position_id",
    )
    op.drop_column("game_lineups", "position_id")
    op.drop_table("positions")
