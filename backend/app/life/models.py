"""野球人生資料表的 ORM（BL05，設計文件 §2.1）。

只有 `life_` 開頭的表，對應 migration 20261219_0018_life_core。每張表都有
`league_id`（FK leagues.id）；狀態欄用 TEXT 加 CHECK，不用 PostgreSQL enum。
核心模組不 import 這裡；只由 app/models/__init__.py 註冊給 Base.metadata。
"""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

CHARACTER_STATUSES = ("draft", "active", "archived")


class LifeLeagueSettings(Base):
    """聯盟開關：一個聯盟一列；沒有設定列等同關閉。"""

    __tablename__ = "life_league_settings"

    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    timezone: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'Asia/Taipei'"))
    # 只存與預設值不同的能力開關（鍵、值都必須是 capabilities.py 認得的）。
    capabilities: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))


class LifeRuleset(Base):
    """規則與能力快照，只增不改。同聯盟同 code 的 version 遞增。"""

    __tablename__ = "life_rulesets"
    __table_args__ = (
        UniqueConstraint("league_id", "code", "version", name="uq_life_rulesets_league_code_version"),
        CheckConstraint("version >= 1", name="ck_life_rulesets_version_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    code: Mapped[str] = mapped_column(Text, nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    params: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    # 當時生效的完整能力開關（合併預設值後）。
    capabilities: Mapped[dict] = mapped_column(JSONB, nullable=False)
    effective_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    created_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))


class LifeCharacter(Base):
    """角色：同聯盟、同賽季、同球員唯一（規格 §7、§16.2）。"""

    __tablename__ = "life_characters"
    __table_args__ = (
        UniqueConstraint("league_id", "season_id", "player_id", name="uq_life_characters_league_season_player"),
        CheckConstraint(
            "status IN ('draft', 'active', 'archived')", name="ck_life_characters_status",
        ),
        CheckConstraint("version >= 1", name="ck_life_characters_version_positive"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("seasons.id"), nullable=False)
    player_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("players.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'draft'"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("1"))
    origin_code: Mapped[str | None] = mapped_column(Text)
    lineage_code: Mapped[str | None] = mapped_column(Text)
    roll_log: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    initial_attributes: Mapped[dict | None] = mapped_column(JSONB)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    hidden: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    paused: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeAudit(Base):
    """操作紀錄：操作者、時間、對象、動作、版本差異（before/after）、原因。"""

    __tablename__ = "life_audit"
    __table_args__ = (Index("idx_life_audit_league_occurred", "league_id", "occurred_at"),)

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    actor_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    entity: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[int | None] = mapped_column(BigInteger)
    action: Mapped[str] = mapped_column(Text, nullable=False)
    before: Mapped[dict | None] = mapped_column(JSONB)
    after: Mapped[dict | None] = mapped_column(JSONB)
    reason: Mapped[str | None] = mapped_column(Text)


# ---------------------------------------------------------------------------
# BL10：結算工作、來源狀態、批次、角色衍生狀態、賽後卡片與成長事件（設計 §7.2）
# ---------------------------------------------------------------------------

JOB_EVENT_TYPES = ("game_changed", "character_replay", "reconcile")
JOB_STATES = ("pending", "running", "done", "failed", "needs_review")
BATCH_STATES = ("building", "active", "superseded", "discarded")
CARD_STATES = ("pending", "ready", "revising", "cancelled", "needs_review")
EVENT_ATTR_CODES = ("POW", "CON", "EYE", "SPD", "DEF", "ARM", "CTL", "STA")


class LifeJob(Base):
    """結算待辦工作佇列（設計 §7.2、SPEC §16.2）。"""

    __tablename__ = "life_jobs"
    __table_args__ = (
        UniqueConstraint(
            "league_id",
            "game_id",
            "data_version",
            "event_type",
            name="uq_life_jobs_league_game_version_type",
        ),
        CheckConstraint(
            "event_type IN ('game_changed', 'character_replay', 'reconcile')",
            name="ck_life_jobs_event_type",
        ),
        CheckConstraint(
            "state IN ('pending', 'running', 'done', 'failed', 'needs_review')",
            name="ck_life_jobs_state",
        ),
        CheckConstraint("attempts >= 0", name="ck_life_jobs_attempts_nonneg"),
        Index("idx_life_jobs_claim", "state", "next_run_at", "lease_until"),
        Index("idx_life_jobs_league_state", "league_id", "state"),
        Index(
            "uq_life_jobs_open_character_replay",
            "league_id",
            "character_id",
            unique=True,
            postgresql_where=text("event_type = 'character_replay' AND state IN ('pending', 'running')"),
        ),
        Index(
            "uq_life_jobs_open_reconcile",
            "league_id",
            "season_id",
            unique=True,
            postgresql_where=text("event_type = 'reconcile' AND state IN ('pending', 'running')"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("seasons.id"))
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    game_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("games.id"))
    character_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("life_characters.id"))
    data_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    source_fingerprint: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    last_error_code: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeGameSource(Base):
    """每場比賽上次成功處理的來源狀態與指紋（掃描器比對差異用）。"""

    __tablename__ = "life_game_sources"
    __table_args__ = (
        CheckConstraint(
            "status IN ('scheduled', 'in_progress', 'final', 'reopened', 'postponed', 'cancelled', 'void')",
            name="ck_life_game_sources_status",
        ),
        Index("idx_life_game_sources_league_season", "league_id", "season_id"),
    )

    game_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("games.id"), primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("seasons.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    data_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    fingerprint: Mapped[str] = mapped_column(Text, nullable=False)
    last_job_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("life_jobs.id"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeBatch(Base):
    """每次重算一個角色產生的批次記錄（building → active / superseded / discarded）。"""

    __tablename__ = "life_batches"
    __table_args__ = (
        CheckConstraint(
            "state IN ('building', 'active', 'superseded', 'discarded')",
            name="ck_life_batches_state",
        ),
        CheckConstraint("character_version >= 1", name="ck_life_batches_char_ver_pos"),
        Index("idx_life_batches_character_state", "character_id", "state"),
        Index("idx_life_batches_league_character", "league_id", "character_id"),
        Index(
            "uq_life_batches_character_active",
            "character_id",
            unique=True,
            postgresql_where=text("state = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    character_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_characters.id"), nullable=False)
    job_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("life_jobs.id"))
    ruleset_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_rulesets.id"), nullable=False)
    character_version: Mapped[int] = mapped_column(Integer, nullable=False)
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'building'"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LifeCharacterState(Base):
    """每個角色一列的目前衍生屬性與本季高點，讀取端以 active_batch_id 為準。"""

    __tablename__ = "life_character_state"
    __table_args__ = (Index("idx_life_character_state_league_season", "league_id", "season_id"),)

    character_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("life_characters.id"), primary_key=True,
    )
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("seasons.id"), nullable=False)
    active_batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_batches.id"), nullable=False)
    last_character_version: Mapped[int] = mapped_column(Integer, nullable=False)
    current_attributes: Mapped[dict] = mapped_column(JSONB, nullable=False)
    season_peaks: Mapped[dict] = mapped_column(JSONB, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeGameResult(Base):
    """賽後回顧卡（角色、比賽唯一；重算原地更新並保留 pinned 與 seen_at）。"""

    __tablename__ = "life_game_results"
    __table_args__ = (
        UniqueConstraint("character_id", "game_id", name="uq_life_game_results_character_game"),
        CheckConstraint(
            "state IN ('pending', 'ready', 'revising', 'cancelled', 'needs_review')",
            name="ck_life_game_results_state",
        ),
        CheckConstraint(
            "skip_growth_reason IS NULL OR skip_growth_reason IN ("
            "'before_activation', 'appearance_unknown', 'absence_below_threshold', "
            "'absence_capability_disabled', 'game_reopened', 'game_void', 'removed_from_game'"
            ")",
            name="ck_life_game_results_skip_growth_reason",
        ),
        Index("idx_life_game_results_league_character", "league_id", "character_id"),
        Index("idx_life_game_results_league_game", "league_id", "game_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    character_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_characters.id"), nullable=False)
    game_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("games.id"), nullable=False)
    data_version: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    state: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'ready'"))
    counts_for_growth: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    skip_growth_reason: Mapped[str | None] = mapped_column(Text)
    stat_snapshot: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    before_attrs: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    after_attrs: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    detail: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    revision: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    result_hash: Mapped[str] = mapped_column(Text, nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_batches.id"), nullable=False)
    ruleset_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("life_rulesets.id"))
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeEvent(Base):
    """成長事件（只增不改；舊事件以 superseded_at 標記取代，有效事件為 superseded_at IS NULL）。"""

    __tablename__ = "life_events"
    __table_args__ = (
        UniqueConstraint("batch_id", "game_id", "event_seq", name="uq_life_events_batch_game_seq"),
        CheckConstraint("event_seq >= 1", name="ck_life_events_seq_positive"),
        CheckConstraint(
            "attr_code IN ('POW', 'CON', 'EYE', 'SPD', 'DEF', 'ARM', 'CTL', 'STA')",
            name="ck_life_events_attr_code",
        ),
        Index("idx_life_events_char_game_active", "character_id", "game_id", "superseded_at"),
        Index("idx_life_events_league_char", "league_id", "character_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    character_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_characters.id"), nullable=False)
    game_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("games.id"), nullable=False)
    data_version: Mapped[int] = mapped_column(Integer, nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_batches.id"), nullable=False)
    event_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    attr_code: Mapped[str] = mapped_column(Text, nullable=False)
    source_code: Mapped[str] = mapped_column(Text, nullable=False)
    delta: Mapped[Decimal] = mapped_column(Numeric(10, 4), nullable=False)
    params_version: Mapped[str] = mapped_column(Text, nullable=False)
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


# ---------------------------------------------------------------------------
# BL13a：里程碑、挑戰選擇歷程、挑戰推導結果與徽章（設計 §11.2）
# ---------------------------------------------------------------------------

CHALLENGE_TARGETS = ("plate_appearance", "hit", "walk", "strikeout", "appearance")
CHALLENGE_STATUSES = (
    "selected",
    "achieved",
    "not_achieved",
    "superseded",
    "waiting_previous",
    "personal_goal_only",
    "archived",
)
CHALLENGE_REASON_CODES = (
    "target_not_met",
    "replaced_by_new_choice",
    "skipped_by_player",
    "skipped",
    "previous_game_not_final",
    "unreliable_game_time",
    "unreliable_game_order",
    "season_archived",
)
BADGE_CODES = (
    "season_first_hit",
    "season_hits_20",
    "season_first_so",
    "season_games_10",
    "challenge_plate_appearance",
    "challenge_hit",
    "challenge_walk",
    "challenge_strikeout",
    "challenge_appearance",
)


class LifeChallengeChoice(Base):
    """玩家挑戰選擇輸入歷程（只增不改不刪；target_code 為 NULL 表示略過）。"""

    __tablename__ = "life_challenge_choices"
    __table_args__ = (
        UniqueConstraint("character_id", "idempotency_key", name="uq_life_challenge_choices_char_idem"),
        CheckConstraint(
            "target_code IS NULL OR target_code IN ("
            "'plate_appearance', 'hit', 'walk', 'strikeout', 'appearance'"
            ")",
            name="ck_life_challenge_choices_target_code",
        ),
        CheckConstraint("idempotency_key <> ''", name="ck_life_challenge_choices_idem_nonempty"),
        Index("idx_life_challenge_choices_char_selected", "character_id", "selected_at", "id"),
        Index("idx_life_challenge_choices_league_char", "league_id", "character_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    character_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_characters.id"), nullable=False)
    target_code: Mapped[str | None] = mapped_column(Text)
    selected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeChallengeResult(Base):
    """每筆挑戰選擇目前的推導結果（衍生資料；重播時依 result_hash 原地更新）。"""

    __tablename__ = "life_challenge_results"
    __table_args__ = (
        UniqueConstraint("choice_id", name="uq_life_challenge_results_choice"),
        CheckConstraint(
            "status IN ("
            "'selected', 'achieved', 'not_achieved', 'superseded', "
            "'waiting_previous', 'personal_goal_only', 'archived'"
            ")",
            name="ck_life_challenge_results_status",
        ),
        CheckConstraint(
            "reason_code IS NULL OR reason_code IN ("
            "'target_not_met', 'replaced_by_new_choice', 'skipped_by_player', 'skipped', "
            "'previous_game_not_final', 'unreliable_game_time', 'unreliable_game_order', "
            "'season_archived'"
            ")",
            name="ck_life_challenge_results_reason_code",
        ),
        Index("idx_life_challenge_results_league_char", "league_id", "character_id"),
        Index("idx_life_challenge_results_char_game", "character_id", "game_id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    character_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_characters.id"), nullable=False)
    choice_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_challenge_choices.id"), nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    game_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("games.id"))
    waiting_game_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("games.id"))
    waiting_opponent_team_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("teams.id"))
    reason_code: Mapped[str | None] = mapped_column(Text)
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_batches.id"), nullable=False)
    result_hash: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeBadge(Base):
    """衍生徽章（季里程碑與挑戰章；只增不改，改判移動或撤銷時以 superseded_at 標記取代）。"""

    __tablename__ = "life_badges"
    __table_args__ = (
        CheckConstraint(
            "badge_code IN ("
            "'season_first_hit', 'season_hits_20', 'season_first_so', 'season_games_10', "
            "'challenge_plate_appearance', 'challenge_hit', 'challenge_walk', "
            "'challenge_strikeout', 'challenge_appearance'"
            ")",
            name="ck_life_badges_code",
        ),
        CheckConstraint("scope_key <> ''", name="ck_life_badges_scope_nonempty"),
        Index(
            "uq_life_badges_char_code_scope_active",
            "character_id",
            "badge_code",
            "scope_key",
            unique=True,
            postgresql_where=text("superseded_at IS NULL"),
        ),
        Index("idx_life_badges_league_char_active", "league_id", "character_id", "superseded_at"),
        Index("idx_life_badges_char_game_active", "character_id", "game_id", "superseded_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    character_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_characters.id"), nullable=False)
    badge_code: Mapped[str] = mapped_column(Text, nullable=False)
    scope_key: Mapped[str] = mapped_column(Text, nullable=False)
    game_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("games.id"), nullable=False)
    data_version: Mapped[int] = mapped_column(Integer, nullable=False)
    batch_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_batches.id"), nullable=False)
    awarded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )

# ---------------------------------------------------------------------------
# BL14a：封季、年度球探報告版本與全域參照球員池（設計 §12.1–§12.6）
# ---------------------------------------------------------------------------

SUMMARY_TRIGGER_REASONS = (
    "season_closed",
    "game_revised",
    "character_replayed",
    "reconcile",
)
REF_PLAYER_TYPES = ("batter", "pitcher")
REF_POOL_TIERS = ("base", "expanded")


class LifeSeasonClosure(Base):
    """聯盟對單一賽季執行封季的正式紀錄（每聯盟每季至多一筆；M1 不提供取消封季）。"""

    __tablename__ = "life_season_closures"
    __table_args__ = (
        UniqueConstraint("league_id", "season_id", name="uq_life_season_closures_league_season"),
        UniqueConstraint("league_id", "idempotency_key", name="uq_life_season_closures_league_idem"),
        CheckConstraint("reason <> ''", name="ck_life_season_closures_reason_nonempty"),
        CheckConstraint("idempotency_key <> ''", name="ck_life_season_closures_idem_nonempty"),
        CheckConstraint("character_count >= 0", name="ck_life_season_closures_char_cnt_nonneg"),
        CheckConstraint("archived_draft_count >= 0", name="ck_life_season_closures_draft_cnt_nonneg"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("seasons.id"), nullable=False)
    closed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    closed_by: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.id"))
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    accepted_exceptions: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    request_fingerprint: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("''"))
    character_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    archived_draft_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeSeasonSummary(Base):
    """有版本的年度球探報告（衍生資料，僅內容雜湊有變時產生新版本，保留歷史版本）。"""

    __tablename__ = "life_season_summaries"
    __table_args__ = (
        UniqueConstraint("character_id", "version", name="uq_life_season_summaries_char_version"),
        CheckConstraint("version >= 1", name="ck_life_season_summaries_version_pos"),
        CheckConstraint("content_hash <> ''", name="ck_life_season_summaries_hash_nonempty"),
        CheckConstraint("algorithm_version <> ''", name="ck_life_season_summaries_algo_nonempty"),
        CheckConstraint("sample_size >= 0", name="ck_life_season_summaries_sample_nonneg"),
        CheckConstraint(
            "trigger_reason IN ("
            "'season_closed', 'game_revised', 'character_replayed', 'reconcile'"
            ")",
            name="ck_life_season_summaries_trigger_reason",
        ),
        Index("idx_life_season_summaries_league_season", "league_id", "season_id"),
        Index("idx_life_season_summaries_char_latest", "character_id", "version"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    league_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("leagues.id"), nullable=False)
    season_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("seasons.id"), nullable=False)
    character_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("life_characters.id"), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    generated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    content: Mapped[dict] = mapped_column(JSONB, nullable=False)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    algorithm_version: Mapped[str] = mapped_column(Text, nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    trigger_reason: Mapped[str] = mapped_column(Text, nullable=False)
    batch_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("life_batches.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )


class LifeRefPlayer(Base):
    """全域參照球員池（不屬任何聯盟，正式環境預設空表，不含真實球員資料）。"""

    __tablename__ = "life_ref_players"
    __table_args__ = (
        CheckConstraint("source <> ''", name="ck_life_ref_players_source_nonempty"),
        CheckConstraint("pool_tier IN ('base', 'expanded')", name="ck_life_ref_players_pool_tier"),
        CheckConstraint("display_name <> ''", name="ck_life_ref_players_name_nonempty"),
        CheckConstraint("data_season <> ''", name="ck_life_ref_players_season_nonempty"),
        CheckConstraint("player_type IN ('batter', 'pitcher')", name="ck_life_ref_players_type"),
        Index("idx_life_ref_players_type_active", "player_type", "enabled", "taken_down_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    source: Mapped[str] = mapped_column(Text, nullable=False)
    pool_tier: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'base'"))
    display_name: Mapped[str] = mapped_column(Text, nullable=False)
    data_season: Mapped[str] = mapped_column(Text, nullable=False)
    player_type: Mapped[str] = mapped_column(Text, nullable=False)
    stats: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"))
    positions: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    allowed_uses: Mapped[list] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("true"))
    taken_down_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(),
    )
