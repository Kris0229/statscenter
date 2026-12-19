"""life_core — 野球人生核心資料表（BL05，BASEBALL_LIFE_DESIGN §2.1）

Adds four new tables, all prefixed `life_`, each scoped by `league_id`
(FK leagues.id). No existing table, column or constraint is changed.

- life_league_settings  一個聯盟一列：聯盟開關（預設關）、時區、只存非預設的能力開關
- life_rulesets         規則與能力快照，只增不改；唯一 (league_id, code, version)
- life_characters       角色；唯一 (league_id, season_id, player_id)；status TEXT + CHECK
- life_audit            操作紀錄（操作者、時間、對象、動作、前後差異、原因）

RLS is enabled on every new table with no policies, same as 20260903_0010:
Supabase's PostgREST `anon`/`authenticated` roles see nothing, while the
backend (table owner) is unaffected.

How to revert
-------------
    alembic downgrade 20261208_0017

Downgrade drops the four `life_` tables (and with them their RLS settings,
constraints and indexes). Core data — leagues, seasons, teams, players,
games and every score table — is untouched. Everything stored in the life
tables (league switches, rulesets, characters, audit) is lost; to keep a
copy first:
    \\copy life_league_settings TO 'life_league_settings.csv' CSV HEADER
    \\copy life_rulesets        TO 'life_rulesets.csv'        CSV HEADER
    \\copy life_characters      TO 'life_characters.csv'      CSV HEADER
    \\copy life_audit           TO 'life_audit.csv'           CSV HEADER
With the global switch LIFE_ENABLED unset (the default) the /api/v1/life
routes already answer 404, so reverting needs no code change first.

Revision ID: 20261219_0018
Revises: 20261208_0017
Create Date: 2026-12-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "20261219_0018"
down_revision: Union[str, None] = "20261208_0017"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = ["life_league_settings", "life_rulesets", "life_characters", "life_audit"]

_EMPTY_JSON = sa.text("'{}'::jsonb")


def _created_at() -> sa.Column:
    return sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now())


def upgrade() -> None:
    op.create_table(
        "life_league_settings",
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("timezone", sa.Text(), nullable=False, server_default=sa.text("'Asia/Taipei'")),
        sa.Column("capabilities", JSONB(), nullable=False, server_default=_EMPTY_JSON),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_by", sa.BigInteger(), sa.ForeignKey("users.id")),
    )

    op.create_table(
        "life_rulesets",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("code", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("params", JSONB(), nullable=False, server_default=_EMPTY_JSON),
        sa.Column("capabilities", JSONB(), nullable=False),
        sa.Column("effective_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        _created_at(),
        sa.Column("created_by", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.UniqueConstraint("league_id", "code", "version", name="uq_life_rulesets_league_code_version"),
        sa.CheckConstraint("version >= 1", name="ck_life_rulesets_version_positive"),
    )

    op.create_table(
        "life_characters",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id"), nullable=False),
        sa.Column("player_id", sa.BigInteger(), sa.ForeignKey("players.id"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False, server_default=sa.text("'draft'")),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column("origin_code", sa.Text()),
        sa.Column("lineage_code", sa.Text()),
        sa.Column("roll_log", JSONB(), nullable=False, server_default=_EMPTY_JSON),
        sa.Column("initial_attributes", JSONB()),
        sa.Column("activated_at", sa.DateTime(timezone=True)),
        sa.Column("hidden", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        _created_at(),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint(
            "league_id", "season_id", "player_id", name="uq_life_characters_league_season_player",
        ),
        sa.CheckConstraint("status IN ('draft', 'active', 'archived')", name="ck_life_characters_status"),
        sa.CheckConstraint("version >= 1", name="ck_life_characters_version_positive"),
    )

    op.create_table(
        "life_audit",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("actor_id", sa.BigInteger(), sa.ForeignKey("users.id")),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("entity", sa.Text(), nullable=False),
        sa.Column("entity_id", sa.BigInteger()),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("before", JSONB()),
        sa.Column("after", JSONB()),
        sa.Column("reason", sa.Text()),
    )
    op.create_index("idx_life_audit_league_occurred", "life_audit", ["league_id", "occurred_at"])

    for table in _TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("idx_life_audit_league_occurred", table_name="life_audit")
    for table in reversed(_TABLES):
        op.drop_table(table)
