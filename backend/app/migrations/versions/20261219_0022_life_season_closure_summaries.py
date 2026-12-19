"""life_season_closure_summaries — 封季紀錄、年度球探報告版本、全域參照球員池與挑戰等待場次欄位（BL14a，BASEBALL_LIFE_DESIGN §12.6）。

只異動 life_* 資料表，不動任何核心資料表與既有 0018–0021 表結構（除在 life_challenge_results
新增兩個可空欄位 waiting_game_id、waiting_opponent_team_id 以精確記錄實際阻擋比賽）：
- life_season_closures：聯盟對單一賽季的正式封季紀錄（每聯盟每季唯一，附接受例外清單與冪等鍵）。
- life_season_summaries：角色年度球探報告版本歷史（內容雜湊有變才寫入新版本）。
- life_ref_players：全域參照球員池（不屬於任何聯盟、無 league_id；正式環境為空，不匯入任何真實球員資料）。
- 所有新增表皆啟用 RLS（無 policy，阻斷 Supabase PostgREST 匿名／一般角色存取）。

How to revert:
    alembic downgrade 20261219_0021

WARNING — 降版前必讀（資料遺失風險與封存角色後果）：
    downgrade 會刪除 life_season_closures、life_season_summaries 與 life_ref_players 三張表，
    以及 life_challenge_results.waiting_game_id／waiting_opponent_team_id：
    1. life_season_closures（封季決定、操作者、封季原因、已接受之例外清單）無法由成績重算，
       若正式環境已執行封季，降版前必須先備份 life_season_closures。
    2. life_ref_players（授權參照球員資料、到期日與下架紀錄）屬外部匯入授權資料，無法重算，
       降版前必須先備份。
    3. life_season_summaries 的歷史版本紀錄降版後將全部遺失，無法還原舊版時間點。
    4. 【重要】回退後原本已被封季的 life_characters 仍維持 status='archived'，但不再有對應的
       life_season_closures 紀錄，會產生以下後果：
       - 玩家查詢 GET /summary 會回 409 season_not_closed；
       - 該球員在同季仍不可重新創角（409 character_locked）；
       - 管理員執行 close-check 會顯示 already_closed=false、can_close=true；
       - 僅靠重播在未封季狀態下不會產生年度報告。
       處理方式：降版前先備份上述三張表；重新升級回 0022 後，必須將備份的 life_season_closures
       匯回（或由管理員重新執行封季），worker 才會重新產生該季的年度球探報告。
    核心成績表、既有卡片、事件、徽章與玩家挑戰選擇均不受影響。

上線前建議：
    建立外鍵時會對 leagues、seasons、games、teams、users、life_characters、life_batches 短暫取鎖，
    請於非比賽時段並先設定 lock_timeout（例如 SET lock_timeout = '5s'）後執行。
"""
from __future__ import annotations

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261219_0022"
down_revision = "20261219_0021"
branch_labels = None
depends_on = None

_NEW_TABLES = (
    "life_season_closures",
    "life_season_summaries",
    "life_ref_players",
)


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
    # 清理 BL13a 時期可能以 JSON scalar 'null' 寫入的 life_game_results.revision，改回 SQL NULL（避免後續降版 0021 失敗）
    op.execute(
        sa.text("UPDATE life_game_results SET revision = NULL WHERE revision = 'null'::jsonb")
    )

    # A 部分（BL13a 補充審查細節 1）：記錄實際阻擋挑戰的比賽與對手隊伍，避免季中轉隊／同日兩隊推測錯誤
    op.add_column(
        "life_challenge_results",
        sa.Column("waiting_game_id", sa.BigInteger(), sa.ForeignKey("games.id"), nullable=True),
    )
    op.add_column(
        "life_challenge_results",
        sa.Column("waiting_opponent_team_id", sa.BigInteger(), sa.ForeignKey("teams.id"), nullable=True),
    )

    op.create_table(
        "life_season_closures",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id"), nullable=False),
        sa.Column(
            "closed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("closed_by", sa.BigInteger(), sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column(
            "accepted_exceptions",
            JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("request_fingerprint", sa.Text(), nullable=False, server_default=sa.text("''")),
        sa.Column("character_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("archived_draft_count", sa.Integer(), nullable=False, server_default=sa.text("0")),
        _created_at(),
        sa.UniqueConstraint("league_id", "season_id", name="uq_life_season_closures_league_season"),
        sa.UniqueConstraint("league_id", "idempotency_key", name="uq_life_season_closures_league_idem"),
        sa.CheckConstraint("reason <> ''", name="ck_life_season_closures_reason_nonempty"),
        sa.CheckConstraint("idempotency_key <> ''", name="ck_life_season_closures_idem_nonempty"),
        sa.CheckConstraint("character_count >= 0", name="ck_life_season_closures_char_cnt_nonneg"),
        sa.CheckConstraint("archived_draft_count >= 0", name="ck_life_season_closures_draft_cnt_nonneg"),
    )

    op.create_table(
        "life_season_summaries",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("league_id", sa.BigInteger(), sa.ForeignKey("leagues.id"), nullable=False),
        sa.Column("season_id", sa.BigInteger(), sa.ForeignKey("seasons.id"), nullable=False),
        sa.Column("character_id", sa.BigInteger(), sa.ForeignKey("life_characters.id"), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column(
            "generated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("content", JSONB(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("algorithm_version", sa.Text(), nullable=False),
        sa.Column("sample_size", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("trigger_reason", sa.Text(), nullable=False),
        sa.Column("batch_id", sa.BigInteger(), sa.ForeignKey("life_batches.id", ondelete="SET NULL"), nullable=True),
        _created_at(),
        sa.UniqueConstraint("character_id", "version", name="uq_life_season_summaries_char_version"),
        sa.CheckConstraint("version >= 1", name="ck_life_season_summaries_version_pos"),
        sa.CheckConstraint("content_hash <> ''", name="ck_life_season_summaries_hash_nonempty"),
        sa.CheckConstraint("algorithm_version <> ''", name="ck_life_season_summaries_algo_nonempty"),
        sa.CheckConstraint("sample_size >= 0", name="ck_life_season_summaries_sample_nonneg"),
        sa.CheckConstraint(
            "trigger_reason IN ("
            "'season_closed', 'game_revised', 'character_replayed', 'reconcile'"
            ")",
            name="ck_life_season_summaries_trigger_reason",
        ),
    )
    op.create_index(
        "idx_life_season_summaries_league_season",
        "life_season_summaries",
        ["league_id", "season_id"],
    )
    op.create_index(
        "idx_life_season_summaries_char_latest",
        "life_season_summaries",
        ["character_id", "version"],
    )

    # 全域參照球員池（無 league_id，正式環境為空表）
    op.create_table(
        "life_ref_players",
        sa.Column("id", sa.BigInteger(), primary_key=True),
        sa.Column("source", sa.Text(), nullable=False),
        sa.Column("pool_tier", sa.Text(), nullable=False, server_default=sa.text("'base'")),
        sa.Column("display_name", sa.Text(), nullable=False),
        sa.Column("data_season", sa.Text(), nullable=False),
        sa.Column("player_type", sa.Text(), nullable=False),
        sa.Column("stats", JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("positions", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("allowed_uses", JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("taken_down_at", sa.DateTime(timezone=True), nullable=True),
        _created_at(),
        _updated_at(),
        sa.CheckConstraint("source <> ''", name="ck_life_ref_players_source_nonempty"),
        sa.CheckConstraint("pool_tier IN ('base', 'expanded')", name="ck_life_ref_players_pool_tier"),
        sa.CheckConstraint("display_name <> ''", name="ck_life_ref_players_name_nonempty"),
        sa.CheckConstraint("data_season <> ''", name="ck_life_ref_players_season_nonempty"),
        sa.CheckConstraint("player_type IN ('batter', 'pitcher')", name="ck_life_ref_players_type"),
    )
    op.create_index(
        "idx_life_ref_players_type_active",
        "life_ref_players",
        ["player_type", "enabled", "taken_down_at"],
    )

    for table in _NEW_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_index("idx_life_ref_players_type_active", table_name="life_ref_players")
    op.drop_table("life_ref_players")
    op.drop_index("idx_life_season_summaries_char_latest", table_name="life_season_summaries")
    op.drop_index("idx_life_season_summaries_league_season", table_name="life_season_summaries")
    op.drop_table("life_season_summaries")
    op.drop_table("life_season_closures")
    op.drop_column("life_challenge_results", "waiting_opponent_team_id")
    op.drop_column("life_challenge_results", "waiting_game_id")
