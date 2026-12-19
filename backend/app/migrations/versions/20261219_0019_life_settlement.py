"""life_settlement — 野球人生結算工作、批次、卡片與事件資料表（BL10，BASEBALL_LIFE_DESIGN §7.2）

Adds six new tables, all prefixed `life_`, each scoped by `league_id`
(FK leagues.id). No existing table (including 0018's four `life_` tables),
column or constraint is changed.

- life_jobs             結算待辦工作佇列（game_changed / character_replay / reconcile）
- life_game_sources     每場比賽上次成功處理的來源狀態與指紋
- life_batches          單一角色每次重算批次（building / active / superseded / discarded）
- life_character_state  每角色一列的目前屬性、本季高點與 active_batch_id
- life_game_results     賽後回顧卡（character_id, game_id 唯一；重算保留 pinned 與 seen_at）
- life_events           成長事件（只增不改；舊事件以 superseded_at 標記取代）

RLS is enabled on every new table with no policies, matching 20260903_0010 and
20261219_0018: Supabase's PostgREST `anon`/`authenticated` roles see nothing,
while the backend/worker (table owner) is unaffected.

How to revert
-------------
    alembic downgrade 20261219_0018

Downgrade drops the six settlement `life_` tables (and with them their RLS
settings, constraints and indexes). Core data and 0018's four `life_` tables
(settings, rulesets, characters, audit) are untouched. To keep a copy of the
settlement tables before downgrading:
    \\copy life_jobs            TO 'life_jobs.csv'            CSV HEADER
    \\copy life_game_sources    TO 'life_game_sources.csv'    CSV HEADER
    \\copy life_batches         TO 'life_batches.csv'         CSV HEADER
    \\copy life_character_state TO 'life_character_state.csv' CSV HEADER
    \\copy life_game_results    TO 'life_game_results.csv'    CSV HEADER
    \\copy life_events          TO 'life_events.csv'          CSV HEADER
To pause settlement without losing data, simply stop the worker process or set
LIFE_ENABLED=false; do NOT use downgrade for an emergency disable.

Revision ID: 20261219_0019
Revises: 20261219_0018
Create Date: 2026-12-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "20261219_0019"
down_revision: Union[str, None] = "20261219_0018"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLES = [
    "life_jobs",
    "life_game_sources",
    "life_batches",
    "life_character_state",
    "life_game_results",
    "life_events",
]

_EMPTY_JSON = sa.text("'{}'::jsonb")


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def _updated_at() -> sa.Column:
    return sa.Column(
        "updated_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def upgrade() -> None:
    op.create_table(
        "life_jobs",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id")),
        sa.Column("event_type", sa.Text(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id")),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id")),
        sa.Column("data_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("source_fingerprint", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("state", sa.Text(), nullable=False, server_default=sa.text("'pending'")),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("lease_until", sa.DateTime(timezone=True)),
        sa.Column(
            "next_run_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("last_error_code", sa.Text()),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint(
            "league_id",
            "game_id",
            "data_version",
            "event_type",
            name="uq_life_jobs_league_game_version_type",
        ),
        sa.CheckConstraint(
            "event_type IN ('game_changed', 'character_replay', 'reconcile')",
            name="ck_life_jobs_event_type",
        ),
        sa.CheckConstraint(
            "state IN ('pending', 'running', 'done', 'failed', 'needs_review')",
            name="ck_life_jobs_state",
        ),
        sa.CheckConstraint("attempts >= 0", name="ck_life_jobs_attempts_nonneg"),
    )
    op.create_index("idx_life_jobs_claim", "life_jobs", ["state", "next_run_at", "lease_until"])
    op.create_index("idx_life_jobs_league_state", "life_jobs", ["league_id", "state"])
    op.create_index(
        "uq_life_jobs_open_character_replay",
        "life_jobs",
        ["league_id", "character_id"],
        unique=True,
        postgresql_where=sa.text("event_type = 'character_replay' AND state IN ('pending', 'running')"),
    )
    op.create_index(
        "uq_life_jobs_open_reconcile",
        "life_jobs",
        ["league_id", "season_id"],
        unique=True,
        postgresql_where=sa.text("event_type = 'reconcile' AND state IN ('pending', 'running')"),
    )

    op.create_table(
        "life_game_sources",
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id"), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id"), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("data_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("fingerprint", sa.Text(), nullable=False),
        sa.Column("last_job_id", sa.BigInteger(), sa.ForeignKey("life_jobs.id")),
        _updated_at(),
        sa.CheckConstraint(
            "status IN ('scheduled', 'in_progress', 'final', 'reopened', 'postponed', 'cancelled', 'void')",
            name="ck_life_game_sources_status",
        ),
    )
    op.create_index(
        "idx_life_game_sources_league_season", "life_game_sources", ["league_id", "season_id"],
    )

    op.create_table(
        "life_batches",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), nullable=False),
        sa.Column("job_id", sa.BigInteger(), sa.ForeignKey("life_jobs.id")),
        sa.Column("ruleset_id", sa.BigInteger(), sa.ForeignKey("life_rulesets.id"), nullable=False),
        sa.Column("character_version", sa.Integer(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False, server_default=sa.text("'building'")),
        _created_at(),
        sa.Column("completed_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "state IN ('building', 'active', 'superseded', 'discarded')",
            name="ck_life_batches_state",
        ),
        sa.CheckConstraint("character_version >= 1", name="ck_life_batches_char_ver_pos"),
    )
    op.create_index("idx_life_batches_character_state", "life_batches", ["character_id", "state"])
    op.create_index("idx_life_batches_league_character", "life_batches", ["league_id", "character_id"])
    op.create_index(
        "uq_life_batches_character_active",
        "life_batches",
        ["character_id"],
        unique=True,
        postgresql_where=sa.text("state = 'active'"),
    )

    op.create_table(
        "life_character_state",
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id"), nullable=False),
        sa.Column("active_batch_id", sa.BigInteger(), sa.ForeignKey("life_batches.id"), nullable=False),
        sa.Column("last_character_version", sa.Integer(), nullable=False),
        sa.Column("current_attributes", JSONB(), nullable=False),
        sa.Column("season_peaks", JSONB(), nullable=False),
        _updated_at(),
    )
    op.create_index(
        "idx_life_character_state_league_season",
        "life_character_state",
        ["league_id", "season_id"],
    )

    op.create_table(
        "life_game_results",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id"), nullable=False),
        sa.Column("data_version", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("state", sa.Text(), nullable=False, server_default=sa.text("'ready'")),
        sa.Column("counts_for_growth", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("skip_growth_reason", sa.Text()),
        sa.Column("stat_snapshot", JSONB(), nullable=False, server_default=_EMPTY_JSON),
        sa.Column("before_attrs", JSONB(), nullable=False, server_default=_EMPTY_JSON),
        sa.Column("after_attrs", JSONB(), nullable=False, server_default=_EMPTY_JSON),
        sa.Column("detail", JSONB(), nullable=False, server_default=_EMPTY_JSON),
        sa.Column("result_hash", sa.Text(), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), sa.ForeignKey("life_batches.id"), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("seen_at", sa.DateTime(timezone=True)),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("character_id", "game_id", name="uq_life_game_results_character_game"),
        sa.CheckConstraint(
            "state IN ('pending', 'ready', 'revising', 'cancelled', 'needs_review')",
            name="ck_life_game_results_state",
        ),
        sa.CheckConstraint(
            "skip_growth_reason IS NULL OR skip_growth_reason IN ("
            "'before_activation', 'appearance_unknown', 'absence_below_threshold', "
            "'absence_capability_disabled', 'game_reopened', 'game_void', 'removed_from_game'"
            ")",
            name="ck_life_game_results_skip_growth_reason",
        ),
    )
    op.create_index(
        "idx_life_game_results_league_character", "life_game_results", ["league_id", "character_id"],
    )
    op.create_index("idx_life_game_results_league_game", "life_game_results", ["league_id", "game_id"])

    op.create_table(
        "life_events",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id"), nullable=False),
        sa.Column("data_version", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), sa.ForeignKey("life_batches.id"), nullable=False),
        sa.Column("event_seq", sa.Integer(), nullable=False),
        sa.Column("attr_code", sa.Text(), nullable=False),
        sa.Column("source_code", sa.Text(), nullable=False),
        sa.Column("delta", sa.Numeric(10, 4), nullable=False),
        sa.Column("params_version", sa.Text(), nullable=False),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        _created_at(),
        sa.UniqueConstraint("batch_id", "game_id", "event_seq", name="uq_life_events_batch_game_seq"),
        sa.CheckConstraint("event_seq >= 1", name="ck_life_events_seq_positive"),
        sa.CheckConstraint(
            "attr_code IN ('POW', 'CON', 'EYE', 'SPD', 'DEF', 'ARM', 'CTL', 'STA')",
            name="ck_life_events_attr_code",
        ),
    )
    op.create_index(
        "idx_life_events_char_game_active",
        "life_events",
        ["character_id", "game_id", "superseded_at"],
    )
    op.create_index("idx_life_events_league_char", "life_events", ["league_id", "character_id"])

    for table in _TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("idx_life_events_league_char", table_name="life_events")
    op.drop_index("idx_life_events_char_game_active", table_name="life_events")
    op.drop_index("idx_life_game_results_league_game", table_name="life_game_results")
    op.drop_index("idx_life_game_results_league_character", table_name="life_game_results")
    op.drop_index("idx_life_character_state_league_season", table_name="life_character_state")
    op.drop_index("uq_life_batches_character_active", table_name="life_batches")
    op.drop_index("idx_life_batches_league_character", table_name="life_batches")
    op.drop_index("idx_life_batches_character_state", table_name="life_batches")
    op.drop_index("idx_life_game_sources_league_season", table_name="life_game_sources")
    op.drop_index("uq_life_jobs_open_reconcile", table_name="life_jobs")
    op.drop_index("uq_life_jobs_open_character_replay", table_name="life_jobs")
    op.drop_index("idx_life_jobs_league_state", table_name="life_jobs")
    op.drop_index("idx_life_jobs_claim", table_name="life_jobs")
    for table in reversed(_TABLES):
        op.drop_table(table)
