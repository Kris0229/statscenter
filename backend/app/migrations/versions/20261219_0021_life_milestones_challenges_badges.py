"""life_milestones_challenges_badges — 挑戰選擇、挑戰結果、徽章與卡片獨立修訂欄位（BL13a，BASEBALL_LIFE_DESIGN §11.2）

Adds three `life_` tables (each scoped by `league_id` FK leagues.id, RLS enabled
with no policies, TEXT + CHECK constraints, no PostgreSQL enum) and moves
revision metadata from `life_game_results.detail` into a dedicated JSONB column
`life_game_results.revision`:

- life_challenge_choices   玩家挑戰選擇輸入歷程（只增不改不刪，含 Idempotency-Key 唯一約束）
- life_challenge_results   每筆選擇的衍生推導結果（choice_id 唯一，重播原地更新）
- life_badges              衍生徽章（季里程碑按季唯一、挑戰章按場唯一；有效列部分唯一索引）
- life_game_results.revision  獨立 JSONB 欄位，從既有 detail._revision / _revision_anchor 搬移

No core table or earlier `life_` table other than `life_game_results` is modified.

How to revert
-------------
    alembic downgrade 20261219_0020

Downgrade drops the three new tables (`life_badges`, `life_challenge_results`,
`life_challenge_choices`) and drops `life_game_results.revision`. Note that
`life_challenge_choices` holds player input history that cannot be re-derived;
back it up before downgrading:
    \\copy life_challenge_choices TO 'life_challenge_choices.csv' CSV HEADER
    \\copy life_challenge_results TO 'life_challenge_results.csv' CSV HEADER
    \\copy life_badges            TO 'life_badges.csv'            CSV HEADER
    \\copy (SELECT id, revision FROM life_game_results WHERE revision IS NOT NULL) TO 'life_card_revisions.csv' CSV HEADER

Revision ID: 20261219_0021
Revises: 20261219_0020
Create Date: 2026-12-19
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "20261219_0021"
down_revision: Union[str, None] = "20261219_0020"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_NEW_TABLES = [
    "life_challenge_choices",
    "life_challenge_results",
    "life_badges",
]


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
        "life_challenge_choices",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), nullable=False),
        sa.Column("target_code", sa.Text()),
        sa.Column(
            "selected_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        _created_at(),
        sa.UniqueConstraint(
            "character_id", "idempotency_key", name="uq_life_challenge_choices_char_idem",
        ),
        sa.CheckConstraint(
            "target_code IS NULL OR target_code IN ("
            "'plate_appearance', 'hit', 'walk', 'strikeout', 'appearance'"
            ")",
            name="ck_life_challenge_choices_target_code",
        ),
        sa.CheckConstraint("idempotency_key <> ''", name="ck_life_challenge_choices_idem_nonempty"),
    )
    op.create_index(
        "idx_life_challenge_choices_char_selected",
        "life_challenge_choices",
        ["character_id", "selected_at", "id"],
    )
    op.create_index(
        "idx_life_challenge_choices_league_char",
        "life_challenge_choices",
        ["league_id", "character_id"],
    )

    op.create_table(
        "life_challenge_results",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), nullable=False),
        sa.Column(
            "choice_id",
            sa.BigInteger(),
            sa.ForeignKey("life_challenge_choices.id"),
            nullable=False,
        ),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id")),
        sa.Column("reason_code", sa.Text()),
        sa.Column("batch_id", sa.BigInteger(), sa.ForeignKey("life_batches.id"), nullable=False),
        sa.Column("result_hash", sa.Text(), nullable=False),
        _created_at(),
        _updated_at(),
        sa.UniqueConstraint("choice_id", name="uq_life_challenge_results_choice"),
        sa.CheckConstraint(
            "status IN ("
            "'selected', 'achieved', 'not_achieved', 'superseded', "
            "'waiting_previous', 'personal_goal_only', 'archived'"
            ")",
            name="ck_life_challenge_results_status",
        ),
        sa.CheckConstraint(
            "reason_code IS NULL OR reason_code IN ("
            "'target_not_met', 'replaced_by_new_choice', 'skipped_by_player', 'skipped', "
            "'previous_game_not_final', 'unreliable_game_time', 'unreliable_game_order', "
            "'season_archived'"
            ")",
            name="ck_life_challenge_results_reason_code",
        ),
    )
    op.create_index(
        "idx_life_challenge_results_league_char",
        "life_challenge_results",
        ["league_id", "character_id"],
    )
    op.create_index(
        "idx_life_challenge_results_char_game",
        "life_challenge_results",
        ["character_id", "game_id"],
    )

    op.create_table(
        "life_badges",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), nullable=False),
        sa.Column("badge_code", sa.Text(), nullable=False),
        sa.Column("scope_key", sa.Text(), nullable=False),
        sa.Column("game_id", sa.BigInteger(), sa.ForeignKey("games.id"), nullable=False),
        sa.Column("data_version", sa.Integer(), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), sa.ForeignKey("life_batches.id"), nullable=False),
        sa.Column(
            "awarded_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("superseded_at", sa.DateTime(timezone=True)),
        _created_at(),
        sa.CheckConstraint(
            "badge_code IN ("
            "'season_first_hit', 'season_hits_20', 'season_first_so', 'season_games_10', "
            "'challenge_plate_appearance', 'challenge_hit', 'challenge_walk', "
            "'challenge_strikeout', 'challenge_appearance'"
            ")",
            name="ck_life_badges_code",
        ),
        sa.CheckConstraint("scope_key <> ''", name="ck_life_badges_scope_nonempty"),
    )
    op.create_index(
        "uq_life_badges_char_code_scope_active",
        "life_badges",
        ["character_id", "badge_code", "scope_key"],
        unique=True,
        postgresql_where=sa.text("superseded_at IS NULL"),
    )
    op.create_index(
        "idx_life_badges_league_char_active",
        "life_badges",
        ["league_id", "character_id", "superseded_at"],
    )
    op.create_index(
        "idx_life_badges_char_game_active",
        "life_badges",
        ["character_id", "game_id", "superseded_at"],
    )

    for table in _NEW_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")

    # BL12 審查細節 4：將修訂資料搬離 detail._revision / _revision_anchor 至獨立欄位
    op.add_column("life_game_results", sa.Column("revision", JSONB(), nullable=True))
    op.execute(
        sa.text(
            "UPDATE life_game_results "
            "SET revision = CASE "
            "        WHEN (detail ? '_revision') AND (detail ? '_revision_anchor') "
            "            THEN (detail->'_revision') || jsonb_build_object('_anchor', detail->'_revision_anchor') "
            "        WHEN (detail ? '_revision') "
            "            THEN detail->'_revision' "
            "        WHEN (detail ? '_revision_anchor') "
            "            THEN jsonb_build_object('_anchor', detail->'_revision_anchor') "
            "        ELSE revision "
            "    END, "
            "    detail = detail - '_revision' - '_revision_anchor' "
            "WHERE (detail ? '_revision') OR (detail ? '_revision_anchor')"
        )
    )


def downgrade() -> None:
    # 降版前將獨立欄位 revision 還原回 detail._revision / detail._revision_anchor，避免遺失既有修訂資訊
    op.execute(
        sa.text(
            "UPDATE life_game_results "
            "SET detail = detail "
            "    || CASE "
            "           WHEN (revision - '_anchor') <> '{}'::jsonb "
            "               THEN jsonb_build_object('_revision', revision - '_anchor') "
            "           ELSE '{}'::jsonb "
            "       END "
            "    || CASE "
            "           WHEN (revision ? '_anchor') "
            "               THEN jsonb_build_object('_revision_anchor', revision->'_anchor') "
            "           ELSE '{}'::jsonb "
            "       END "
            "WHERE revision IS NOT NULL AND jsonb_typeof(revision) = 'object'"
        )
    )
    op.drop_column("life_game_results", "revision")
    op.drop_index("idx_life_badges_char_game_active", table_name="life_badges")
    op.drop_index("idx_life_badges_league_char_active", table_name="life_badges")
    op.drop_index("uq_life_badges_char_code_scope_active", table_name="life_badges")
    op.drop_index("idx_life_challenge_results_char_game", table_name="life_challenge_results")
    op.drop_index("idx_life_challenge_results_league_char", table_name="life_challenge_results")
    op.drop_index("idx_life_challenge_choices_league_char", table_name="life_challenge_choices")
    op.drop_index("idx_life_challenge_choices_char_selected", table_name="life_challenge_choices")
    for table in reversed(_NEW_TABLES):
        op.drop_table(table)
