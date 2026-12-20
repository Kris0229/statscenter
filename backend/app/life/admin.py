"""野球人生聯盟管理端點（BL15，設計文件 §10）。

掛在 /api/v1/life/admin 底下（api.py 的 router 已帶全域開關與 no-store）。

權限（§10.1）：未登入 401 → super_admin 403 → 全域開關 404 → 不是該聯盟 admin 404 →
不在試辦名單 404。聯盟開關關閉時仍可用（否則無法重新開啟）。

回應只含識別碼、狀態、原因碼、時間與計數，不含卡片內容、屬性數值、置頂、已讀、骰子或球員姓名。
寫入只限：重排工作、建立規則集版本（呼叫 rulesets.create_ruleset_version）與 life_audit。
結算表（批次、角色狀態、卡片、事件）只讀；規則試算不讀寫任何角色與結算表。

依賴的引擎與結算公開函式：engine.CharacterSnapshot.create、engine.simulate_character_season、
r1_params.R1Params.from_json_dict、rulesets.create_ruleset_version、settlement.eligible_league_ids。
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Mapping, Sequence
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, Query
from fastapi.responses import JSONResponse
from sqlalchemy import exists, func, select, text
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import ApiError
from app.db.session import get_db
from app.life.access import (
    NO_STORE,
    advisory_xact_lock,
    get_life_principal,
    league_capabilities,
    league_life_on,
    league_settings,
    not_found,
    pilot_allowed,
)
from app.life.aggregation import (
    AppearanceBasis,
    AppearanceStatus,
    BattingAggregate,
    GameSortKey,
    OfficialScore,
    PitchingAggregate,
    PlayerGameAggregate,
    TeamResult,
)
from app.life.capabilities import LeagueCapabilities
from app.life.engine import CharacterSnapshot, simulate_character_season
from app.life.models import (
    JOB_STATES,
    LifeAudit,
    LifeCharacter,
    LifeGameSource,
    LifeJob,
    LifeLeagueSettings,
    LifeRuleset,
    LifeSeasonClosure,
)
from app.life.r1_params import DEFAULT_R1_PARAMS, R1Params
from app.life.rulesets import DEFAULT_CODE, create_ruleset_version
from app.life.schemas_admin import (
    AcceptedExceptionOut,
    AuditListOut,
    AuditOut,
    ChangeOut,
    CloseCharacterCountsOut,
    CloseCheckItemOut,
    CloseSeasonIn,
    CloseSeasonOut,
    CloseUnfinishedGameOut,
    JobListOut,
    JobOut,
    JobRetryOut,
    OverviewOut,
    QueueMetricsOut,
    ReasonIn,
    RulesetListOut,
    RulesetOut,
    RulesetRefOut,
    SeasonCloseCheckOut,
    TrialAttributeOut,
    TrialEventOut,
    TrialIn,
    TrialOut,
    TrialSideOut,
)
from app.life.seasons import (
    SeasonCloseCheck,
    compute_close_request_fingerprint,
    evaluate_season_close_check,
    execute_season_close,
    get_season_closure,
    lock_season_for_close,
    season_close_lock_key,
)
from app.models import Game, Season

# 每輪摘要記在掃描程序的 logger 底下，與 worker.py 既有的日誌放在一起。
logger = logging.getLogger("app.life.worker")

# 監測門檻（設計 §10.3、規格 §17.2）：最老待辦等超過 10 分鐘要提醒。
OLDEST_PENDING_WARN_SECONDS = 600
# 設計 §10.5：已開放的聯盟有已定稿比賽超過 10 分鐘仍未被掃描 → 結算程序可能沒有在執行。
UNSCANNED_GAME_WARN_SECONDS = 600
RETRYABLE_STATES = ("failed", "needs_review")
FINISHED_STATES = ("done", "failed", "needs_review")
PAGE_DEFAULT = 20
PAGE_MAX = 50
# 建立規則集版本時等鎖的上限；掃描程序第一次結算時會持有同一把鎖（設計 §5 BL15 (2)）。
RULESET_LOCK_TIMEOUT_MS = 3000
RETRY_LOCK_TIMEOUT_MS = 3000
CLOSE_LOCK_TIMEOUT_MS = 3000
BUSY_RETRY_AFTER_SECONDS = 5
IDEMPOTENCY_KEY_MAX = 200
TRIAL_DEFAULT_ATTRIBUTE = 40

router = APIRouter(prefix="/admin")


# --- 權限 ------------------------------------------------------------------------


def require_league_admin(user: Principal = Depends(get_life_principal)) -> Principal:
    """該聯盟的 admin，且聯盟在試辦名單。其他角色與不在名單一律 404（設計 §10.1）。
    聯盟開關關閉時仍通過。"""
    if user.role != "admin":
        raise not_found()
    assert user.league_id is not None
    if not pilot_allowed(user.league_id):
        raise not_found()
    return user


# --- 共用 ------------------------------------------------------------------------


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _set_lock_timeout(db: Session, ms: int) -> None:
    db.execute(text("SELECT set_config('lock_timeout', :val, true)"), {"val": f"{ms}ms"})


def _is_lock_timeout(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", exc)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code == "55P03" or type(orig).__name__ == "LockNotAvailable"


def _busy() -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "系統忙碌中，請稍後再試", "code": "busy"},
        headers={"Retry-After": str(BUSY_RETRY_AFTER_SECONDS), "Cache-Control": NO_STORE},
    )


def _parse_id(raw: str) -> int:
    if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= 2**63 - 1:
        raise not_found()
    return int(raw)


def _parse_cursor(raw: str | None) -> int | None:
    if raw is None:
        return None
    if not (raw.isascii() and raw.isdigit()) or not 1 <= int(raw) <= 2**63 - 1:
        raise ApiError(422, "cursor 格式不正確", "invalid_cursor")
    return int(raw)


def _scalar_text(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return str(value)
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _diff(before: Mapping[str, Any], after: Mapping[str, Any], prefix: str = "") -> list[ChangeOut]:
    keys = sorted(set(before) | set(after))
    return [
        ChangeOut(key=f"{prefix}{k}", before=_scalar_text(before.get(k)), after=_scalar_text(after.get(k)))
        for k in keys
        if before.get(k) != after.get(k)
    ]


def latest_effective_ruleset(db: Session, league_id: int, now: datetime | None = None) -> LifeRuleset | None:
    """目前生效的版本（只讀：不會像 rulesets.current_ruleset 那樣自動建立第 1 版）。"""
    return (
        db.query(LifeRuleset)
        .filter(
            LifeRuleset.league_id == league_id,
            LifeRuleset.code == DEFAULT_CODE,
            LifeRuleset.effective_at <= (now or _now()),
        )
        .order_by(LifeRuleset.version.desc())
        .first()
    )


def pending_changes(settings: LifeLeagueSettings | None, effective: LifeRuleset | None) -> list[ChangeOut]:
    """目前的能力設定與生效版本的差異；還沒有任何版本時視為沒有差異
    （第一次結算會以當時的設定建立第 1 版）。"""
    if effective is None:
        return []
    draft = league_capabilities(settings).to_dict()
    return _diff(dict(effective.capabilities), draft, prefix="capabilities.")


def queue_metrics(db: Session, league_ids: Sequence[int], now: datetime) -> QueueMetricsOut:
    """工作佇列的計數（總覽與掃描程序日誌共用同一個定義，設計 §10.3）。

    最老待辦：已到期（next_run_at ≤ now）的 pending，以及租約已過期的 running，
    從到期或租約過期起算的等待秒數。
    """
    counts = {state: 0 for state in JOB_STATES}
    if not league_ids:
        return QueueMetricsOut(jobs_by_state=counts, oldest_pending_wait_seconds=None, last_job_finished_at=None)
    for state, n in db.execute(
        select(LifeJob.state, func.count()).where(LifeJob.league_id.in_(list(league_ids))).group_by(LifeJob.state)
    ).all():
        counts[state] = int(n)
    due_pending = db.execute(
        select(func.min(LifeJob.next_run_at)).where(
            LifeJob.league_id.in_(list(league_ids)), LifeJob.state == "pending", LifeJob.next_run_at <= now,
        )
    ).scalar_one_or_none()
    expired_running = db.execute(
        select(func.min(LifeJob.lease_until)).where(
            LifeJob.league_id.in_(list(league_ids)), LifeJob.state == "running", LifeJob.lease_until <= now,
        )
    ).scalar_one_or_none()
    oldest = min((t for t in (due_pending, expired_running) if t is not None), default=None)
    last_finished = db.execute(
        select(func.max(LifeJob.updated_at)).where(
            LifeJob.league_id.in_(list(league_ids)), LifeJob.state.in_(FINISHED_STATES),
        )
    ).scalar_one_or_none()
    return QueueMetricsOut(
        jobs_by_state=counts,
        oldest_pending_wait_seconds=max(0, int((now - oldest).total_seconds())) if oldest is not None else None,
        last_job_finished_at=last_finished,
    )


# --- 聯盟設定的限制（設計 §11.7、審查 1 獨立判斷 d） --------------------------------

# M1 不支援、結算會忽略的開關：不接受設為 complete（前端也鎖住不能切換）。
M1_UNSUPPORTED_CAPABILITIES = ("game_available_roster", "season_frozen_dates")


def league_has_ruleset(db: Session, league_id: int) -> bool:
    """聯盟是否已有任何規則集版本；有的話時區鎖定（設計 §11.7）。"""
    return db.execute(
        select(LifeRuleset.id).where(LifeRuleset.league_id == league_id).limit(1)
    ).first() is not None


def timezone_locked_for_update(db: Session, league_id: int) -> bool:
    """改時區前呼叫：先取得建立版本用的同一把交易鎖，再看是否已有版本，
    避免與掃描程序第一次結算建立第 1 版同時發生。"""
    advisory_xact_lock(db, f"life_rulesets:{league_id}:{DEFAULT_CODE}")
    return league_has_ruleset(db, league_id)


# --- 掃描是否在跑（設計 §10.5） --------------------------------------------------


def league_active_since(db: Session, league_id: int, settings: LifeLeagueSettings | None) -> datetime | None:
    """聯盟開關最近一次由關轉開的時間（取自稽核）；沒有稽核時退回設定列的更新時間。
    停用期間累積的比賽從這個時間才開始計算等待，所以不會一恢復就提醒。"""
    turned_on = db.execute(
        select(func.max(LifeAudit.occurred_at)).where(
            LifeAudit.league_id == league_id,
            LifeAudit.entity == "life_league_settings",
            LifeAudit.action == "update_settings",
            LifeAudit.after["enabled"].astext == "true",
            func.coalesce(LifeAudit.before["enabled"].astext, "false") != "true",
        )
    ).scalar_one_or_none()
    if turned_on is not None:
        return turned_on
    return settings.updated_at if settings is not None else None


def unscanned_final_games(
    db: Session, league_id: int, settings: LifeLeagueSettings | None, now: datetime,
) -> int:
    """已定稿、但目前的 data_version 還沒被掃描（沒有對應的 life_game_sources 紀錄，
    也沒有對應的 game_changed 工作）的比賽數；只算定稿與聯盟開啟都已超過門檻的。
    只讀，呼叫端要先確認聯盟目前生效。"""
    since = league_active_since(db, league_id, settings)
    cutoff = now - timedelta(seconds=UNSCANNED_GAME_WARN_SECONDS)
    if since is None or since > cutoff:
        return 0
    source_seen = exists().where(LifeGameSource.game_id == Game.id, LifeGameSource.data_version == Game.data_version)
    job_seen = exists().where(
        LifeJob.league_id == league_id, LifeJob.game_id == Game.id,
        LifeJob.data_version == Game.data_version, LifeJob.event_type == "game_changed",
    )
    return int(db.execute(
        select(func.count()).select_from(Game).where(
            Game.league_id == league_id,
            Game.status == "final",
            func.coalesce(Game.finalized_at, Game.created_at) <= cutoff,
            ~source_seen,
            ~job_seen,
        )
    ).scalar_one())


# --- 總覽 ------------------------------------------------------------------------


@router.get("/overview", response_model=OverviewOut)
def get_overview(db: Session = Depends(get_db), admin: Principal = Depends(require_league_admin)) -> OverviewOut:
    league_id = admin.league_id
    assert league_id is not None
    now = _now()
    settings = league_settings(db, league_id)
    effective = latest_effective_ruleset(db, league_id, now)
    changes = pending_changes(settings, effective)
    active = league_life_on(settings, league_id)
    queue = queue_metrics(db, [league_id], now)
    active_characters = db.execute(
        select(func.count()).select_from(LifeCharacter).where(
            LifeCharacter.league_id == league_id, LifeCharacter.status == "active",
        )
    ).scalar_one()

    unscanned = unscanned_final_games(db, league_id, settings, now) if active else 0

    warnings: list[str] = []
    if unscanned:
        warnings.append("scan_possibly_stopped")
    if active and (queue.oldest_pending_wait_seconds or 0) > OLDEST_PENDING_WARN_SECONDS:
        warnings.append("oldest_pending_over_threshold")
    if queue.jobs_by_state["failed"]:
        warnings.append("jobs_failed")
    if queue.jobs_by_state["needs_review"]:
        warnings.append("jobs_needs_review")
    if changes:
        warnings.append("settings_pending")

    return OverviewOut(
        league_id=league_id,
        enabled=bool(settings and settings.enabled),
        pilot_allowed=True,
        active=active,
        ruleset=RulesetRefOut(
            id=effective.id, code=effective.code, version=effective.version, effective_at=effective.effective_at,
        ) if effective else None,
        settings_pending=bool(changes),
        pending_changes=changes,
        active_characters=int(active_characters),
        queue=queue,
        warnings=warnings,
        oldest_pending_threshold_seconds=OLDEST_PENDING_WARN_SECONDS,
        unscanned_final_games=unscanned,
        timezone=settings.timezone if settings else "Asia/Taipei",
        timezone_locked=league_has_ruleset(db, league_id),
    )


# --- 工作 ------------------------------------------------------------------------


def _job_out(job: LifeJob, game_date: date | None) -> JobOut:
    return JobOut(
        id=job.id, event_type=job.event_type, season_id=job.season_id, game_id=job.game_id,
        game_date=game_date.isoformat() if game_date else None, character_id=job.character_id,
        data_version=job.data_version, state=job.state, attempts=job.attempts,
        last_error_code=job.last_error_code, next_run_at=job.next_run_at,
        created_at=job.created_at, updated_at=job.updated_at, retryable=job.state in RETRYABLE_STATES,
    )


@router.get("/jobs", response_model=JobListOut)
def list_jobs(
    state: str | None = Query(None),
    cursor: str | None = Query(None),
    limit: int = Query(PAGE_DEFAULT, ge=1, le=PAGE_MAX),
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_league_admin),
) -> JobListOut:
    if state is not None and state not in JOB_STATES:
        raise ApiError(422, f"state 必須是 {', '.join(JOB_STATES)} 之一", "invalid_input")
    after_id = _parse_cursor(cursor)
    stmt = (
        select(LifeJob, Game.game_date)
        .outerjoin(Game, Game.id == LifeJob.game_id)
        .where(LifeJob.league_id == admin.league_id)
    )
    if state is not None:
        stmt = stmt.where(LifeJob.state == state)
    if after_id is not None:
        stmt = stmt.where(LifeJob.id < after_id)
    rows = db.execute(stmt.order_by(LifeJob.id.desc()).limit(limit + 1)).all()
    items = [_job_out(job, gdate) for job, gdate in rows[:limit]]
    return JobListOut(items=items, next_cursor=str(items[-1].id) if len(rows) > limit else None)


def _key_digest(key: str) -> str:
    return hashlib.sha256(key.encode("utf-8")).hexdigest()


@router.post("/jobs/{job_id}/retry", status_code=202, response_model=None)
def retry_job(
    job_id: str,
    body: ReasonIn,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_league_admin),
) -> Any:
    """只重排 failed 或 needs_review（規格 §16.1、設計 §10.2）。Idempotency-Key 的首次結果
    存在該筆稽核裡（不另建表）：相同操作者、相同鍵、相同工作與原因重送回首次結果；
    相同鍵但工作或原因不同回 409。"""
    league_id = admin.league_id
    assert league_id is not None
    if idempotency_key is None or not idempotency_key.strip():
        raise ApiError(422, "重排工作必須帶 Idempotency-Key 標頭", "idempotency_key_required")
    if len(idempotency_key) > IDEMPOTENCY_KEY_MAX:
        raise ApiError(422, f"Idempotency-Key 最長 {IDEMPOTENCY_KEY_MAX} 字元", "invalid_idempotency_key")
    jid = _parse_id(job_id)
    digest = _key_digest(idempotency_key)

    try:
        _set_lock_timeout(db, RETRY_LOCK_TIMEOUT_MS)
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
            {"key": f"life_admin_retry:{league_id}:{admin.id}:{digest}"},
        )
        earlier = db.execute(
            select(LifeAudit).where(
                LifeAudit.league_id == league_id,
                LifeAudit.actor_id == admin.id,
                LifeAudit.action == "retry_job",
                LifeAudit.after["idempotency_key_sha256"].astext == digest,
            ).order_by(LifeAudit.id.asc()).limit(1)
        ).scalar_one_or_none()
        if earlier is not None:
            if earlier.entity_id == jid and earlier.reason == body.reason:
                return (earlier.after or {}).get("result")
            raise ApiError(409, "這個 Idempotency-Key 已用於另一個請求", "idempotency_conflict")

        job = db.execute(
            select(LifeJob).where(LifeJob.id == jid, LifeJob.league_id == league_id)
            .with_for_update().execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if job is None:
            raise not_found()
        if job.state not in RETRYABLE_STATES:
            return JSONResponse(
                status_code=409,
                content={"detail": "只能重排失敗或待核實的工作", "code": "job_not_retryable", "state": job.state},
            )

        now = _now()
        before = {
            "state": job.state, "attempts": job.attempts, "last_error_code": job.last_error_code,
            "next_run_at": job.next_run_at.isoformat(),
        }
        job.state = "pending"
        job.attempts = 0
        job.lease_until = None
        job.next_run_at = now
        job.last_error_code = None
        job.updated_at = now
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            return JSONResponse(
                status_code=409,
                content={"detail": "已有相同對象的待辦工作，不需要重排", "code": "job_already_queued"},
            )
        result = JobRetryOut(
            job_id=job.id, state=job.state, attempts=job.attempts, next_run_at=job.next_run_at,
        ).model_dump(mode="json")
        db.add(LifeAudit(
            league_id=league_id, actor_id=admin.id, entity="life_job", entity_id=job.id, action="retry_job",
            before=before,
            after={
                "state": "pending", "attempts": 0, "last_error_code": None, "next_run_at": now.isoformat(),
                "idempotency_key_sha256": digest, "result": result,
            },
            reason=body.reason,
        ))
        db.commit()
    except OperationalError as exc:
        if _is_lock_timeout(exc):
            db.rollback()
            return _busy()
        raise
    return result


# --- 規則集 ----------------------------------------------------------------------


def _ruleset_changes(prev: LifeRuleset | None, cur: LifeRuleset) -> tuple[list[ChangeOut], list[ChangeOut]]:
    if prev is None:
        return [], []
    return (
        _diff(dict(prev.capabilities), dict(cur.capabilities), prefix="capabilities."),
        _diff(dict(prev.params or {}), dict(cur.params or {}), prefix="params."),
    )


@router.get("/rulesets", response_model=RulesetListOut)
def list_rulesets(db: Session = Depends(get_db), admin: Principal = Depends(require_league_admin)) -> RulesetListOut:
    league_id = admin.league_id
    assert league_id is not None
    now = _now()
    versions = (
        db.query(LifeRuleset)
        .filter(LifeRuleset.league_id == league_id, LifeRuleset.code == DEFAULT_CODE)
        .order_by(LifeRuleset.version.asc())
        .all()
    )
    effective = latest_effective_ruleset(db, league_id, now)
    items: list[RulesetOut] = []
    prev: LifeRuleset | None = None
    for rs in versions:
        caps, params = _ruleset_changes(prev, rs)
        items.append(RulesetOut(
            id=rs.id, code=rs.code, version=rs.version, effective_at=rs.effective_at, created_at=rs.created_at,
            created_by=rs.created_by, created_by_you=rs.created_by == admin.id,
            is_current=effective is not None and rs.id == effective.id,
            capability_changes=caps, param_changes=params,
        ))
        prev = rs
    changes = pending_changes(league_settings(db, league_id), effective)
    return RulesetListOut(items=list(reversed(items)), settings_pending=bool(changes), pending_changes=changes)


@router.post("/rulesets", status_code=201, response_model=None)
def create_ruleset(
    body: ReasonIn,
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_league_admin),
) -> Any:
    """以目前的能力設定建立新版本，生效時間為當下（設計 §9.1、§10.2）。只增不改。"""
    league_id = admin.league_id
    assert league_id is not None
    try:
        _set_lock_timeout(db, RULESET_LOCK_TIMEOUT_MS)
        # 先取得與 create_ruleset_version 相同的交易鎖（同一交易可重入），之後才讀最新一版；
        # 生效時間交給 create_ruleset_version 在鎖內取，並發時不會早於別人剛建立的版本（審查 1 必修 1）。
        advisory_xact_lock(db, f"life_rulesets:{league_id}:{DEFAULT_CODE}")
        latest = (
            db.query(LifeRuleset)
            .filter(LifeRuleset.league_id == league_id, LifeRuleset.code == DEFAULT_CODE)
            .order_by(LifeRuleset.version.desc())
            .first()
        )
        # 成長參數 M1 不開放編輯：沿用最新一版；還沒有任何版本時用 R1 預設參數。
        params = dict(latest.params) if latest is not None and latest.params else DEFAULT_R1_PARAMS.to_json_dict()
        try:
            created = create_ruleset_version(
                db, league_id, DEFAULT_CODE, params=params, created_by=admin.id, effective_at=None,
            )
        except ValueError as exc:  # 版本規則拒絕（例如生效時間檢查）：明確 409，不回未處理的 500
            db.rollback()
            raise ApiError(409, "目前無法建立新版本，請重新整理後再試", "ruleset_conflict") from exc
        # create_ruleset_version 持有 (聯盟, code) 的鎖，此時比對前一版不會有競爭。
        prev = (
            db.query(LifeRuleset)
            .filter(
                LifeRuleset.league_id == league_id, LifeRuleset.code == DEFAULT_CODE,
                LifeRuleset.version == created.version - 1,
            )
            .one_or_none()
        )
        if prev is not None and dict(prev.capabilities) == dict(created.capabilities) \
                and dict(prev.params or {}) == dict(created.params or {}):
            db.rollback()
            raise ApiError(409, "目前設定與生效中的版本相同，不需要建立新版本", "ruleset_unchanged")
        caps, param_changes = _ruleset_changes(prev, created)
        db.add(LifeAudit(
            league_id=league_id, actor_id=admin.id, entity="life_ruleset", entity_id=created.id,
            action="create_ruleset_version",
            before={"version": prev.version, "capabilities": dict(prev.capabilities)} if prev else None,
            after={
                "version": created.version, "capabilities": dict(created.capabilities),
                "effective_at": created.effective_at.isoformat(),
                "changes": [c.model_dump() for c in caps + param_changes],
            },
            reason=body.reason,
        ))
        db.commit()
    except OperationalError as exc:
        if _is_lock_timeout(exc):
            db.rollback()
            return _busy()
        raise
    db.refresh(created)
    return JSONResponse(
        status_code=201,
        content=RulesetOut(
            id=created.id, code=created.code, version=created.version, effective_at=created.effective_at,
            created_at=created.created_at, created_by=created.created_by, created_by_you=True, is_current=True,
            capability_changes=caps, param_changes=param_changes,
        ).model_dump(mode="json"),
    )


# --- 封季檢查與封季（BL14a，設計 §12.1、§12.5） ------------------------------------


def _close_check_out(check: SeasonCloseCheck) -> SeasonCloseCheckOut:
    return SeasonCloseCheckOut(
        season_id=check.season_id,
        season_name=check.season_name,
        season_year=check.season_year,
        already_closed=check.already_closed,
        closed_at=check.closed_at,
        closed_reason=check.closed_reason,
        can_close=check.can_close,
        character_counts=CloseCharacterCountsOut(
            active=check.character_counts["active"],
            draft=check.character_counts["draft"],
            archived=check.character_counts["archived"],
        ),
        blockers=[CloseCheckItemOut(code=b.code, count=b.count, ids=list(b.ids)) for b in check.blockers],
        exceptions=[CloseCheckItemOut(code=e.code, count=e.count, ids=list(e.ids)) for e in check.exceptions],
        unfinished_games=[
            CloseUnfinishedGameOut(
                game_id=u.game_id,
                game_date=u.game_date,
                home_team_name=u.home_team_name,
                away_team_name=u.away_team_name,
                status=u.status,
                data_version=u.data_version,
            )
            for u in check.unfinished_games
        ],
    )


def _closure_out(closure: LifeSeasonClosure) -> CloseSeasonOut:
    return CloseSeasonOut(
        closure_id=closure.id,
        season_id=closure.season_id,
        closed_at=closure.closed_at,
        character_count=closure.character_count,
        archived_draft_count=closure.archived_draft_count,
        accepted_exceptions=[
            AcceptedExceptionOut(code=str(e["code"]), count=int(e["count"]))
            for e in (closure.accepted_exceptions or [])
        ],
    )


@router.get("/seasons/{season_id}/close-check", response_model=SeasonCloseCheckOut)
def get_season_close_check(
    season_id: str,
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_league_admin),
) -> SeasonCloseCheckOut:
    """封季前檢查：列出擋住項目、需逐項確認的例外與角色數（僅識別碼與計數，不含私人內容）。"""
    league_id = admin.league_id
    assert league_id is not None
    sid = _parse_id(season_id)

    row = db.execute(
        select(Season, LifeSeasonClosure)
        .outerjoin(
            LifeSeasonClosure,
            (LifeSeasonClosure.season_id == Season.id) & (LifeSeasonClosure.league_id == league_id),
        )
        .where(Season.id == sid, Season.league_id == league_id)
    ).first()
    if row is None:
        raise not_found()
    season, closure = row
    check = evaluate_season_close_check(db, league_id=league_id, season=season, closure=closure)
    return _close_check_out(check)


@router.post("/seasons/{season_id}/close", response_model=None)
def post_close_season(
    season_id: str,
    body: CloseSeasonIn,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_league_admin),
) -> Any:
    """對單一賽季執行封季（M1 不提供取消封季）。

    - 必填原因與 Idempotency-Key；聯盟開關關閉時仍可用。
    - 鎖定封季鎖、本季比賽（FOR SHARE）與角色（FOR UPDATE），確保與並發封季、定稿、重開、結算、創角結果一致。
    - 存在擋住項目回 409 season_close_blocked；例外清單與當下現況不一致回 409 close_check_stale。
    """
    league_id = admin.league_id
    assert league_id is not None
    sid = _parse_id(season_id)

    if idempotency_key is None or not idempotency_key.strip():
        raise ApiError(422, "封季必須帶 Idempotency-Key 標頭", "idempotency_key_required")
    idem_key = idempotency_key.strip()
    if len(idem_key) > IDEMPOTENCY_KEY_MAX:
        raise ApiError(422, f"Idempotency-Key 最長 {IDEMPOTENCY_KEY_MAX} 字元", "invalid_idempotency_key")

    season = db.execute(
        select(Season).where(Season.id == sid, Season.league_id == league_id)
    ).scalar_one_or_none()
    if season is None:
        raise not_found()

    accepted_dicts = [{"code": e.code, "count": e.count} for e in body.accepted_exceptions]
    req_fp = compute_close_request_fingerprint(
        season_id=sid,
        reason=body.reason,
        accepted_exceptions=accepted_dicts,
    )

    try:
        _set_lock_timeout(db, CLOSE_LOCK_TIMEOUT_MS)
        advisory_xact_lock(db, season_close_lock_key(league_id, sid))

        existing_idem = db.execute(
            select(LifeSeasonClosure).where(
                LifeSeasonClosure.league_id == league_id,
                LifeSeasonClosure.idempotency_key == idem_key,
            )
        ).scalar_one_or_none()
        if existing_idem is not None:
            if existing_idem.season_id != sid or existing_idem.request_fingerprint != req_fp:
                raise ApiError(409, "同一個 Idempotency-Key 不可重複用於不同封季內容", "idempotency_conflict")
            return _closure_out(existing_idem).model_dump(mode="json")

        existing_closure = get_season_closure(db, league_id=league_id, season_id=sid)
        if existing_closure is not None:
            raise ApiError(409, "本賽季已經完成封季", "season_already_closed")

        lock_season_for_close(db, league_id=league_id, season_id=sid)
        check = evaluate_season_close_check(db, league_id=league_id, season=season, closure=None)

        if check.blockers:
            db.rollback()
            return JSONResponse(
                status_code=409,
                content={
                    "detail": "本賽季尚有未完成的修訂或結算項目，暫時無法封季",
                    "code": "season_close_blocked",
                    "check": _close_check_out(check).model_dump(mode="json"),
                },
                headers={"Cache-Control": NO_STORE},
            )

        submitted_sig = {(e.code, e.count) for e in body.accepted_exceptions}
        if submitted_sig != check.exception_signature():
            db.rollback()
            return JSONResponse(
                status_code=409,
                content={
                    "detail": "封季前檢查結果已變動或未逐項確認例外，請重新檢查後再封季",
                    "code": "close_check_stale",
                    "check": _close_check_out(check).model_dump(mode="json"),
                },
                headers={"Cache-Control": NO_STORE},
            )

        closure = execute_season_close(
            db,
            league_id=league_id,
            season=season,
            actor_id=admin.id,
            reason=body.reason,
            accepted_exceptions=accepted_dicts,
            idempotency_key=idem_key,
            request_fingerprint=req_fp,
            check=check,
            now=_now(),
        )
        db.commit()
        db.refresh(closure)
        return _closure_out(closure).model_dump(mode="json")
    except OperationalError as exc:
        if _is_lock_timeout(exc):
            db.rollback()
            return _busy()
        raise
    except IntegrityError:
        db.rollback()
        raise ApiError(409, "本賽季已經完成封季或重複送出", "season_already_closed")


# --- 稽核 ------------------------------------------------------------------------

# 稽核紀錄只顯示這些欄位的差異（白名單：避免把未來寫入的其他內容帶出去）。
_AUDIT_SCALAR_KEYS = (
    "enabled",
    "timezone",
    "version",
    "state",
    "attempts",
    "last_error_code",
    "next_run_at",
    "effective_at",
    "closed",
    "character_count",
    "archived_draft_count",
)


def _audit_changes(row: LifeAudit) -> list[ChangeOut]:
    before = dict(row.before or {})
    after = dict(row.after or {})
    changes = _diff(
        {k: before.get(k) for k in _AUDIT_SCALAR_KEYS if k in before},
        {k: after.get(k) for k in _AUDIT_SCALAR_KEYS if k in after},
    )
    if "capabilities" in before or "capabilities" in after:
        # 聯盟設定只存與預設不同的開關；規則集存完整開關。一律合併預設值後再比。
        b = LeagueCapabilities.from_mapping(before.get("capabilities") or {}).to_dict()
        a = LeagueCapabilities.from_mapping(after.get("capabilities") or {}).to_dict()
        if row.entity == "life_ruleset" and not before:
            b = a  # 第 1 版沒有前一版可比
        changes += _diff(b, a, prefix="capabilities.")
    return changes


@router.get("/audit", response_model=AuditListOut)
def list_audit(
    cursor: str | None = Query(None),
    limit: int = Query(PAGE_DEFAULT, ge=1, le=PAGE_MAX),
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_league_admin),
) -> AuditListOut:
    after_id = _parse_cursor(cursor)
    stmt = select(LifeAudit).where(LifeAudit.league_id == admin.league_id)
    if after_id is not None:
        stmt = stmt.where(LifeAudit.id < after_id)
    # occurred_at 由資料庫填入且只增；同一時間以 id 決定先後，cursor 用 id。
    rows = db.execute(stmt.order_by(LifeAudit.occurred_at.desc(), LifeAudit.id.desc()).limit(limit + 1)).scalars().all()
    items = [
        AuditOut(
            id=row.id, occurred_at=row.occurred_at, actor_id=row.actor_id, actor_is_you=row.actor_id == admin.id,
            action=row.action, entity=row.entity, entity_id=row.entity_id, reason=row.reason,
            changes=_audit_changes(row),
        )
        for row in rows[:limit]
    ]
    return AuditListOut(items=items, next_cursor=str(items[-1].id) if len(rows) > limit else None)


# --- 規則試算 --------------------------------------------------------------------

_TRIAL_PLAYER, _TRIAL_TEAM, _TRIAL_OPPONENT, _TRIAL_GAME = 1, 1, 2, 1


def _trial_score(team_result: str) -> tuple[OfficialScore, TeamResult]:
    if team_result == "win":
        return OfficialScore(1, 0, _TRIAL_TEAM, False, True), TeamResult.WIN
    if team_result == "loss":
        return OfficialScore(0, 1, _TRIAL_OPPONENT, False, True), TeamResult.LOSS
    if team_result == "tie":
        return OfficialScore(0, 0, None, True, True), TeamResult.TIE
    return OfficialScore(0, 0, None, False, False), TeamResult.UNKNOWN


def _trial_record(body: TrialIn, caps: LeagueCapabilities, game_date: date) -> PlayerGameAggregate:
    """把假想成績組成引擎的單場輸入（不對應任何真實比賽或球員）。"""
    b, p = body.batting, body.pitching
    pitched = any((p.outs, p.bf, p.h, p.hr, p.bb, p.hp, p.so, p.r, p.er))
    batted = b.pa > 0
    batting = BattingAggregate(
        lineup_row_count=1 if batted else 0, batting_line_count=1 if batted else 0,
        pa=b.pa, ab=b.ab, bb=b.bb, hp=b.hp, sh=b.sh, sf=b.sf, r=b.r, h=b.h, b2=b.b2, b3=b.b3, hr=b.hr,
        rbi=b.rbi, so=b.so, sb=b.sb, cs=b.cs, e=b.e, position_codes=tuple(b.position_codes),
    )
    pitching = PitchingAggregate(
        pitching_line_count=1 if pitched else 0, outs=p.outs, bf=p.bf, h=p.h, hr=p.hr, bb=p.bb, hp=p.hp,
        so=p.so, r=p.r, er=p.er,
    )
    basis = (
        AppearanceBasis.TWO_WAY if batted and pitched
        else AppearanceBasis.BATTING_PA if batted
        else AppearanceBasis.PITCHING
    )
    score, result = _trial_score(body.team_result)
    return PlayerGameAggregate(
        league_id=0, season_id=0, game_id=_TRIAL_GAME, game_code=None, game_date=game_date, start_time=None,
        data_version=1, player_id=_TRIAL_PLAYER, team_id=_TRIAL_TEAM, opponent_team_id=_TRIAL_OPPONENT,
        official_score=score, team_result=result, appearance_status=AppearanceStatus.APPEARED,
        appearance_basis=basis, is_two_way=batted and pitched, has_indirect_pinch_run_evidence=False,
        batting=batting, pitching=pitching, is_mvp=body.is_mvp,
        sort_key=GameSortKey(game_date=game_date, game_id=_TRIAL_GAME), ordering_reliable=True,
        start_time_reliable=False, observability=caps.observability(),
    )


def _trial_side(
    body: TrialIn, initial: dict[str, int], caps: LeagueCapabilities, params: R1Params, tz: str,
    *, source: str, version: int | None,
) -> TrialSideOut:
    zone = ZoneInfo(tz)
    game_date = datetime.now(zone).date()
    # 創角確認在前一天：這場一定計入成長；第一場的一致性倍率為 1。
    activated = datetime.combine(game_date - timedelta(days=1), time(12, 0), tzinfo=zone).astimezone(timezone.utc)
    snapshot = CharacterSnapshot.create(
        lineage=body.lineage, initial_attributes=initial, activated_at=activated, league_timezone=tz,
    )
    sim = simulate_character_season(snapshot, [_trial_record(body, caps, game_date)], params=params)
    game = sim.games[0]
    return TrialSideOut(
        source=source,  # type: ignore[arg-type]
        ruleset_version=version,
        capabilities=caps.to_dict(),
        attributes=[
            TrialAttributeOut(
                code=d.attribute.value, before=str(d.pre_value), delta=str(d.actual_delta), after=str(d.post_value),
                events=[TrialEventOut(code=e.code.value, count=e.count, base_value=str(e.base_value)) for e in d.events],
                skipped_events=[s.code.value for s in d.skipped_events],
            )
            for d in game.attributes
        ],
    )


@router.post("/trial", response_model=TrialOut)
def trial(body: TrialIn, db: Session = Depends(get_db), admin: Principal = Depends(require_league_admin)) -> TrialOut:
    """純計算：只讀聯盟設定與規則集，不讀寫任何角色或結算表，不落地。"""
    league_id = admin.league_id
    assert league_id is not None
    settings = league_settings(db, league_id)
    tz = settings.timezone if settings else "Asia/Taipei"
    effective = latest_effective_ruleset(db, league_id)
    params = R1Params.from_json_dict(effective.params) if effective and effective.params else DEFAULT_R1_PARAMS
    initial = (
        {k.value: v for k, v in body.initial_attributes.items()}
        if body.initial_attributes is not None
        else {a: TRIAL_DEFAULT_ATTRIBUTE for a in ("POW", "CON", "EYE", "SPD", "DEF", "ARM", "CTL", "STA")}
    )
    draft = _trial_side(body, initial, league_capabilities(settings), params, tz, source="draft", version=None)
    eff = (
        _trial_side(
            body, initial, LeagueCapabilities.from_mapping(effective.capabilities), params, tz,
            source="effective", version=effective.version,
        )
        if effective is not None
        else None
    )
    differs = (
        [a.code for a, b in zip(eff.attributes, draft.attributes, strict=True) if a.delta != b.delta]
        if eff is not None
        else []
    )
    return TrialOut(initial_attributes=initial, effective=eff, draft=draft, differs=differs)


# --- 掃描程序每輪的結構化日誌（設計 §10.3；worker.py 只呼叫這裡） --------------------


def cycle_log_record(summary: Any, metrics: QueueMetricsOut | None) -> tuple[int, dict[str, Any]]:
    """一輪的摘要：只有識別碼、計數與原因碼。回傳 (logging 等級, 內容)。

    warning 條件：最老待辦超過 10 分鐘、本輪有終止失敗（failed、needs_review）、
    本輪有版本不符（提交前檢查發現來源已變而放棄，discarded_stale）。
    """
    outcomes: dict[str, int] = {}
    error_codes: dict[str, int] = {}
    for res in summary.results:
        outcomes[res.outcome] = outcomes.get(res.outcome, 0) + 1
        if res.error_code:
            error_codes[res.error_code] = error_codes.get(res.error_code, 0) + 1
    scan = summary.scan
    record: dict[str, Any] = {
        "leagues": list(scan.eligible_leagues) if scan else [],
        "scan_completed": scan is not None,
        "enqueued": (
            {"game_changed": scan.game_jobs_enqueued, "character_replay": scan.character_jobs_enqueued,
             "reconcile": scan.reconcile_jobs_enqueued}
            if scan else {}
        ),
        "processed": len(summary.results),
        "failed": outcomes.get("failed", 0) + outcomes.get("needs_review", 0),
        "outcomes": dict(sorted(outcomes.items())),
        "error_codes": dict(sorted(error_codes.items())),
        "oldest_pending_wait_seconds": metrics.oldest_pending_wait_seconds if metrics else None,
        "jobs_by_state": metrics.jobs_by_state if metrics else None,
    }
    warnings: list[str] = []
    if metrics and (metrics.oldest_pending_wait_seconds or 0) > OLDEST_PENDING_WARN_SECONDS:
        warnings.append("oldest_pending_over_threshold")
    if outcomes.get("failed") or outcomes.get("needs_review"):
        warnings.append("terminal_failure")
    if outcomes.get("discarded_stale"):
        warnings.append("version_mismatch")
    if scan is None:
        warnings.append("scan_aborted")
    record["warnings"] = warnings
    return (logging.WARNING if warnings else logging.INFO), record


def log_worker_cycle(summary: Any, session_factory: Any) -> None:
    """掃描程序每輪結束呼叫一次。讀佇列計數失敗時仍寫日誌（計數為 null）；
    組日誌或寫日誌失敗時吞掉例外。不論哪一步失敗都正常返回，不影響結算與退出碼。"""
    if not getattr(summary, "global_enabled", False):
        return
    metrics: QueueMetricsOut | None = None
    try:
        from app.life.settlement import eligible_league_ids

        with session_factory() as db:
            metrics = queue_metrics(db, eligible_league_ids(db), _now())
    except Exception:  # noqa: BLE001 — 監測不可讓程序中斷
        metrics = None
    try:
        level, record = cycle_log_record(summary, metrics)
        logger.log(level, "life_worker_cycle %s", json.dumps(record, ensure_ascii=False, sort_keys=True))
    except Exception:  # noqa: BLE001 — 監測失敗不可影響結算與退出碼（審查 1 必修 2）
        try:
            logger.warning("life_worker_cycle log failed")
        except Exception:  # noqa: BLE001 — 連警告都寫不出去（例如磁碟滿）時直接放棄
            pass

