"""野球人生結算掃描、工作領取、整季重播與原子切換（BL10，設計文件 §7）。

設計原則：
- 核心完賽／重開／作廢不呼叫這裡；全由獨立 worker 掃描發現差異。
- 只處理三層開關（全域 LIFE_ENABLED、試辦名單 LIFE_PILOT_LEAGUE_IDS、聯盟 enabled）全通過的聯盟。
- 每次重算對單一角色從該季第一場整季重播，依內容雜湊只寫有差異的場次（重送不重算）。
- 提交前鎖定角色列並重驗來源指紋、角色版本與最新批次；過期即放棄並重新排程（D03）。
- 聚合依 BL08 建議以完整比賽日為邊界分批，並由同工作內受影響角色共用批次聚合結果。
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from sqlalchemy import and_, func, insert, or_, select, text, tuple_, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.life.aggregation import PlayerGameAggregate, aggregate_season_games
from app.life.capabilities import LeagueCapabilities
from app.life.challenge_engine import (
    BLOCKING_UNFINALIZED_GAME_STATUSES,
    ChallengeChoiceInput,
    ChallengeDerivedResult,
    ChallengeTarget,
    UnfinalizedTeamGame,
    evaluate_challenges,
)
from app.life.engine import (
    AttributeGameDetail,
    CharacterSeasonSimulation,
    CharacterSnapshot,
    GameGrowthResult,
    simulate_character_season,
)
from app.life.milestones import BadgeAwardSpec, evaluate_milestones
from app.life.models import (
    EVENT_ATTR_CODES,
    LifeBadge,
    LifeBatch,
    LifeChallengeChoice,
    LifeChallengeResult,
    LifeCharacter,
    LifeCharacterState,
    LifeEvent,
    LifeGameResult,
    LifeGameSource,
    LifeJob,
    LifeLeagueSettings,
    LifeRuleset,
    LifeSeasonClosure,
    LifeSeasonSummary,
)
from app.life.r1_params import R1Params
from app.life.rulesets import current_r1_ruleset, list_ruleset_versions, resolve_game_ruleset
from app.models.game import Game, GameLineup, PitchingLine
from app.models.roster import SeasonRoster
from app.models.tenancy import League

RETRY_BACKOFF_MINUTES: tuple[int, ...] = (1, 5, 30)
_ERROR_CODE_RE = re.compile(r"[^a-z0-9_]+")
_QUANT_2DP = Decimal("0.01")


def _settleable_character_clause() -> Any:
    """設計 §12.2：結算同時處理 active 角色與已確認封存（archived 且 activated_at 非空）角色。"""
    return or_(
        LifeCharacter.status == "active",
        and_(LifeCharacter.status == "archived", LifeCharacter.activated_at.is_not(None)),
    )


def _is_settleable_character(char: LifeCharacter) -> bool:
    return char.status == "active" or (char.status == "archived" and char.activated_at is not None)


class TransientSettlementError(Exception):
    """暫時性錯誤：依 1、5、30 分鐘退避重試，超過後轉 failed。"""

    def __init__(self, error_code: str = "transient_error") -> None:
        self.error_code = sanitize_error_code(error_code)
        super().__init__(self.error_code)


class DataIncompleteError(Exception):
    """資料不完整或跨租戶異常：立即標 needs_review，不無限重試。"""

    def __init__(self, error_code: str = "data_incomplete") -> None:
        self.error_code = sanitize_error_code(error_code)
        super().__init__(self.error_code)


@dataclass(frozen=True)
class ScanSummary:
    eligible_leagues: tuple[int, ...]
    game_jobs_enqueued: int
    character_jobs_enqueued: int
    reconcile_jobs_enqueued: int


@dataclass(frozen=True)
class JobExecutionResult:
    job_id: int
    event_type: str
    outcome: str  # "done" | "discarded_stale" | "retry_scheduled" | "failed" | "needs_review" | "skipped_disabled"
    batches_activated: int = 0
    batches_discarded: int = 0
    cards_written: int = 0
    events_written: int = 0
    error_code: str | None = None


def sanitize_error_code(raw: str | None) -> str:
    """只保留精簡機器錯誤代碼（不含個資、例外全文或堆疊）。"""
    if not raw:
        return "unknown_error"
    cleaned = _ERROR_CODE_RE.sub("_", raw.strip().lower()).strip("_")
    return (cleaned[:64] or "unknown_error")


def _utcnow(now: datetime | None = None) -> datetime:
    return now if now is not None else datetime.now(timezone.utc)


def compute_game_fingerprint(game: Game) -> str:
    """計算比賽來源指紋，涵蓋所有會影響結算且未必遞增 data_version 的欄位。

    涵蓋欄位：game_id、league_id、season_id、status、data_version、mvp_roster_id、
    game_date、start_time、home_team_id、away_team_id、ended_early、end_reason。
    """
    payload = {
        "game_id": game.id,
        "league_id": game.league_id,
        "season_id": game.season_id,
        "status": game.status,
        "data_version": game.data_version,
        "mvp_roster_id": game.mvp_roster_id,
        "game_date": game.game_date.isoformat(),
        "start_time": game.start_time.isoformat() if game.start_time is not None else None,
        "home_team_id": game.home_team_id,
        "away_team_id": game.away_team_id,
        "ended_early": bool(game.ended_early),
        "end_reason": game.end_reason,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def assert_same_league_and_season(
    *,
    league_id: int,
    character: LifeCharacter,
    game: Game,
) -> None:
    """程式層跨聯盟／跨賽季一致性檢查（驗收條件 #1）。"""
    if character.league_id != league_id or game.league_id != league_id:
        raise DataIncompleteError("cross_league_mismatch")
    if character.season_id != game.season_id:
        raise DataIncompleteError("cross_season_mismatch")


def eligible_league_ids(db: Session) -> list[int]:
    """回傳三層開關（全域、試辦名單、聯盟開關且聯盟為 active）全數通過的聯盟 ID 清單。"""
    settings = get_settings()
    if not settings.LIFE_ENABLED:
        return []
    pilot_ids = sorted(settings.life_pilot_league_ids)
    if not pilot_ids:
        return []
    rows = db.execute(
        select(LifeLeagueSettings.league_id)
        .join(League, League.id == LifeLeagueSettings.league_id)
        .where(
            LifeLeagueSettings.enabled.is_(True),
            LifeLeagueSettings.league_id.in_(pilot_ids),
            League.status == "active",
        )
        .order_by(LifeLeagueSettings.league_id.asc())
    ).scalars().all()
    return [int(lid) for lid in rows]


def apply_local_lock_timeout(db: Session, lock_timeout_ms: int | None = None) -> None:
    """於當前交易／savepoint 套用 PostgreSQL lock_timeout，防止 worker 無限等鎖。"""
    raw_ms = (
        lock_timeout_ms
        if lock_timeout_ms is not None
        else get_settings().LIFE_WORKER_LOCK_TIMEOUT_MS
    )
    ms = max(1, int(raw_ms))
    db.execute(text("SELECT set_config('lock_timeout', :val, true)"), {"val": f"{ms}ms"})


def is_lock_timeout_error(exc: BaseException) -> bool:
    """判定例外是否為 PostgreSQL 鎖逾時（SQLSTATE 55P03 / LockNotAvailable）。"""
    orig = getattr(exc, "orig", exc)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code == "55P03":
        return True
    return type(orig).__name__ == "LockNotAvailable"


def _is_league_eligible(db: Session, league_id: int) -> bool:
    return league_id in set(eligible_league_ids(db))


# ---------------------------------------------------------------------------
# 1. 掃描器（§7.3 #1）
# ---------------------------------------------------------------------------

def scan_pending_work(
    db: Session,
    *,
    now: datetime | None = None,
    reconcile_interval_seconds: int | None = None,
    lock_timeout_ms: int | None = None,
) -> ScanSummary:
    """掃描所有三層開關通過的聯盟，建立／重設 game_changed、character_replay 與 reconcile 工作。"""
    apply_local_lock_timeout(db, lock_timeout_ms)
    ts = _utcnow(now)
    interval = (
        reconcile_interval_seconds
        if reconcile_interval_seconds is not None
        else get_settings().LIFE_WORKER_RECONCILE_INTERVAL_SECONDS
    )
    leagues = eligible_league_ids(db)
    if not leagues:
        return ScanSummary(
            eligible_leagues=(),
            game_jobs_enqueued=0,
            character_jobs_enqueued=0,
            reconcile_jobs_enqueued=0,
        )

    game_enq = 0
    char_enq = 0
    rec_enq = 0

    for league_id in leagues:
        # (a) 比賽差異掃描：比對 Game 與 life_game_sources
        sources_by_gid = {
            s.game_id: s
            for s in db.execute(
                select(LifeGameSource).where(LifeGameSource.league_id == league_id)
            ).scalars().all()
        }
        card_gids = set(
            db.execute(
                select(LifeGameResult.game_id)
                .where(LifeGameResult.league_id == league_id)
                .distinct()
            ).scalars().all()
        )
        tracked_gids = set(sources_by_gid.keys()) | card_gids

        game_filter = [Game.status == "final"]
        if tracked_gids:
            game_filter.append(Game.id.in_(sorted(tracked_gids)))

        # 若聯盟內有處於 waiting_previous 的挑戰，連同作廢／取消／延賽場次一併追蹤以即時解除阻塞
        waiting_season_ids = set(
            db.execute(
                select(LifeCharacter.season_id)
                .join(LifeChallengeResult, LifeChallengeResult.character_id == LifeCharacter.id)
                .where(
                    LifeChallengeResult.league_id == league_id,
                    LifeChallengeResult.status == "waiting_previous",
                )
                .distinct()
            ).scalars().all()
        )
        if waiting_season_ids:
            game_filter.append(
                and_(
                    Game.season_id.in_(sorted(waiting_season_ids)),
                    Game.status.in_(("void", "cancelled", "postponed")),
                )
            )

        games = db.execute(
            select(Game)
            .where(Game.league_id == league_id, or_(*game_filter))
            .order_by(Game.game_date.asc(), Game.id.asc())
        ).scalars().all()

        for g in games:
            fp = compute_game_fingerprint(g)
            src = sources_by_gid.get(g.id)
            if src is not None and src.fingerprint == fp:
                continue

            existing_job = db.execute(
                select(LifeJob).where(
                    LifeJob.league_id == league_id,
                    LifeJob.game_id == g.id,
                    LifeJob.data_version == g.data_version,
                    LifeJob.event_type == "game_changed",
                )
            ).scalar_one_or_none()

            if existing_job is None:
                inserted_id = db.execute(
                    pg_insert(LifeJob)
                    .values(
                        league_id=league_id,
                        season_id=g.season_id,
                        event_type="game_changed",
                        game_id=g.id,
                        data_version=g.data_version,
                        source_fingerprint=fp,
                        state="pending",
                        attempts=0,
                        next_run_at=ts,
                        created_at=ts,
                        updated_at=ts,
                    )
                    .on_conflict_do_nothing(
                        constraint="uq_life_jobs_league_game_version_type",
                    )
                    .returning(LifeJob.id)
                ).scalar_one_or_none()
                if inserted_id is not None:
                    game_enq += 1
            elif existing_job.source_fingerprint != fp:
                if existing_job.state in ("done", "failed", "needs_review"):
                    existing_job.state = "pending"
                    existing_job.source_fingerprint = fp
                    existing_job.attempts = 0
                    existing_job.lease_until = None
                    existing_job.next_run_at = ts
                    existing_job.last_error_code = None
                    existing_job.updated_at = ts
                    game_enq += 1
                elif existing_job.state == "pending":
                    existing_job.source_fingerprint = fp
                    existing_job.next_run_at = min(existing_job.next_run_at, ts)
                    existing_job.updated_at = ts

        # (b) 角色版本／剛確認創角掃描：character_replay（含封存確認角色，§12.2）
        char_rows = db.execute(
            select(LifeCharacter, LifeCharacterState)
            .outerjoin(
                LifeCharacterState,
                and_(
                    LifeCharacterState.character_id == LifeCharacter.id,
                    LifeCharacterState.league_id == league_id,
                ),
            )
            .where(
                LifeCharacter.league_id == league_id,
                _settleable_character_clause(),
            )
            .order_by(LifeCharacter.id.asc())
        ).all()

        active_seasons: dict[int, datetime] = {}
        for char, cstate in char_rows:
            ref_t = char.activated_at or char.created_at
            if char.season_id not in active_seasons or ref_t < active_seasons[char.season_id]:
                active_seasons[char.season_id] = ref_t

            if cstate is not None and cstate.last_character_version >= char.version:
                continue

            existing_char_job = db.execute(
                select(LifeJob.id).where(
                    LifeJob.league_id == league_id,
                    LifeJob.event_type == "character_replay",
                    LifeJob.character_id == char.id,
                    LifeJob.data_version >= char.version,
                    LifeJob.state.in_(("pending", "running", "failed", "needs_review")),
                )
            ).first()
            if existing_char_job is None:
                inserted_id = db.execute(
                    pg_insert(LifeJob)
                    .values(
                        league_id=league_id,
                        season_id=char.season_id,
                        event_type="character_replay",
                        character_id=char.id,
                        data_version=char.version,
                        source_fingerprint=f"char:{char.id}:v{char.version}",
                        state="pending",
                        attempts=0,
                        next_run_at=ts,
                        created_at=ts,
                        updated_at=ts,
                    )
                    .on_conflict_do_nothing(
                        index_elements=["league_id", "character_id"],
                        index_where=text(
                            "event_type = 'character_replay' AND state IN ('pending', 'running')"
                        ),
                    )
                    .returning(LifeJob.id)
                ).scalar_one_or_none()
                if inserted_id is not None:
                    char_enq += 1

        # (c) 定期對帳掃描：reconcile（預設間隔 1 小時）
        if interval > 0:
            for season_id, earliest_char_time in sorted(active_seasons.items()):
                open_rec = db.execute(
                    select(LifeJob.id).where(
                        LifeJob.league_id == league_id,
                        LifeJob.season_id == season_id,
                        LifeJob.event_type == "reconcile",
                        LifeJob.state.in_(("pending", "running")),
                    )
                ).first()
                if open_rec is not None:
                    continue

                latest_rec_at = db.execute(
                    select(func.max(LifeJob.created_at)).where(
                        LifeJob.league_id == league_id,
                        LifeJob.season_id == season_id,
                        LifeJob.event_type == "reconcile",
                    )
                ).scalar_one_or_none()
                ref_time = latest_rec_at if latest_rec_at is not None else earliest_char_time
                if (ts - ref_time) >= timedelta(seconds=interval):
                    inserted_id = db.execute(
                        pg_insert(LifeJob)
                        .values(
                            league_id=league_id,
                            season_id=season_id,
                            event_type="reconcile",
                            data_version=0,
                            source_fingerprint=f"reconcile:{league_id}:{season_id}:{int(ts.timestamp())}",
                            state="pending",
                            attempts=0,
                            next_run_at=ts,
                            created_at=ts,
                            updated_at=ts,
                        )
                        .on_conflict_do_nothing(
                            index_elements=["league_id", "season_id"],
                            index_where=text(
                                "event_type = 'reconcile' AND state IN ('pending', 'running')"
                            ),
                        )
                        .returning(LifeJob.id)
                    ).scalar_one_or_none()
                    if inserted_id is not None:
                        rec_enq += 1

        # (d) 已封季賽季補漏：若已封季但仍有確認角色缺少年度球探報告，排入 reconcile
        closed_missing_seasons = db.execute(
            select(LifeSeasonClosure.season_id)
            .join(
                LifeCharacter,
                and_(
                    LifeCharacter.league_id == LifeSeasonClosure.league_id,
                    LifeCharacter.season_id == LifeSeasonClosure.season_id,
                    LifeCharacter.activated_at.is_not(None),
                ),
            )
            .outerjoin(
                LifeSeasonSummary,
                and_(
                    LifeSeasonSummary.league_id == LifeCharacter.league_id,
                    LifeSeasonSummary.character_id == LifeCharacter.id,
                ),
            )
            .where(
                LifeSeasonClosure.league_id == league_id,
                LifeSeasonSummary.id.is_(None),
            )
            .distinct()
        ).scalars().all()
        for c_sid in closed_missing_seasons:
            inserted_id = db.execute(
                pg_insert(LifeJob)
                .values(
                    league_id=league_id,
                    season_id=int(c_sid),
                    event_type="reconcile",
                    data_version=0,
                    source_fingerprint=f"season_close_backfill:{league_id}:{int(c_sid)}",
                    state="pending",
                    attempts=0,
                    next_run_at=ts,
                    created_at=ts,
                    updated_at=ts,
                )
                .on_conflict_do_nothing(
                    index_elements=["league_id", "season_id"],
                    index_where=text(
                        "event_type = 'reconcile' AND state IN ('pending', 'running')"
                    ),
                )
                .returning(LifeJob.id)
            ).scalar_one_or_none()
            if inserted_id is not None:
                rec_enq += 1

    db.flush()
    return ScanSummary(
        eligible_leagues=tuple(leagues),
        game_jobs_enqueued=game_enq,
        character_jobs_enqueued=char_enq,
        reconcile_jobs_enqueued=rec_enq,
    )


# ---------------------------------------------------------------------------
# 2. 領取工作（FOR UPDATE SKIP LOCKED + 租約接手，§7.3 #2）
# ---------------------------------------------------------------------------

def claim_next_job(
    db: Session,
    *,
    now: datetime | None = None,
    lease_seconds: int | None = None,
    eligible_leagues: Sequence[int] | None = None,
    lock_timeout_ms: int | None = None,
) -> LifeJob | None:
    """以 FOR UPDATE SKIP LOCKED 領取一筆到期工作或租約過期的 running 工作。"""
    apply_local_lock_timeout(db, lock_timeout_ms)
    ts = _utcnow(now)
    lease_sec = (
        lease_seconds if lease_seconds is not None else get_settings().LIFE_WORKER_LEASE_SECONDS
    )
    leagues = list(eligible_leagues) if eligible_leagues is not None else eligible_league_ids(db)
    if not leagues:
        return None

    stmt = (
        select(LifeJob)
        .where(
            LifeJob.league_id.in_(leagues),
            or_(
                and_(LifeJob.state == "pending", LifeJob.next_run_at <= ts),
                and_(
                    LifeJob.state == "running",
                    LifeJob.lease_until.is_not(None),
                    LifeJob.lease_until <= ts,
                ),
            ),
        )
        .order_by(LifeJob.next_run_at.asc(), LifeJob.id.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    job = db.execute(stmt).scalar_one_or_none()
    if job is None:
        return None

    job.state = "running"
    job.attempts += 1
    job.lease_until = ts + timedelta(seconds=lease_sec)
    job.updated_at = ts
    db.flush()
    return job


# ---------------------------------------------------------------------------
# 3. 聚合分批、事件拆解與雜湊比對
# ---------------------------------------------------------------------------

def _partition_games_by_complete_date(
    game_date_pairs: Sequence[tuple[int, date]],
    *,
    max_batch_games: int,
) -> list[list[int]]:
    """依 handoff/bl08/README.md 建議，以完整比賽日為邊界分批（同日場次絕不拆開）。"""
    if not game_date_pairs:
        return []
    by_date: dict[date, list[int]] = defaultdict(list)
    for gid, gdate in game_date_pairs:
        by_date[gdate].append(gid)

    batches: list[list[int]] = []
    current: list[int] = []
    limit = max(1, max_batch_games)
    for gdate in sorted(by_date):
        day_gids = by_date[gdate]
        if current and len(current) + len(day_gids) > limit:
            batches.append(current)
            current = list(day_gids)
        else:
            current.extend(day_gids)
    if current:
        batches.append(current)
    return batches


def _aggregate_season_batched(
    db: Session,
    *,
    league_id: int,
    season_id: int,
    default_capabilities: LeagueCapabilities,
    ruleset_versions: Sequence[LifeRuleset],
    league_timezone: str,
    target_player_ids: Collection[int],
    batch_games: int,
) -> tuple[dict[int, list[PlayerGameAggregate]], dict[int, LifeRuleset]]:
    """以完整比賽日分批呼叫 BL08 聚合層，並逐場帶入該場歸屬規則集的能力開關（BL12 §9.1）。"""
    target_set = set(target_player_ids)
    records_by_player: dict[int, list[PlayerGameAggregate]] = {pid: [] for pid in target_set}
    ruleset_by_gid: dict[int, LifeRuleset] = {}
    if not target_set:
        return records_by_player, ruleset_by_gid

    final_rows = db.execute(
        select(Game.id, Game.game_date, Game.start_time)
        .where(
            Game.league_id == league_id,
            Game.season_id == season_id,
            Game.status == "final",
        )
        .order_by(Game.game_date.asc(), Game.id.asc())
    ).all()

    final_pairs: list[tuple[int, date]] = []
    caps_override_by_gid: dict[int, dict[str, str]] = {}
    for row in final_rows:
        gid = int(row.id)
        final_pairs.append((gid, row.game_date))
        rs = resolve_game_ruleset(
            game_date=row.game_date,
            start_time=row.start_time,
            versions=ruleset_versions,
            league_timezone=league_timezone,
        )
        ruleset_by_gid[gid] = rs
        caps_override_by_gid[gid] = dict(rs.capabilities)

    for batch_gids in _partition_games_by_complete_date(final_pairs, max_batch_games=batch_games):
        batch_overrides = {gid: caps_override_by_gid[gid] for gid in batch_gids}
        batch_result = aggregate_season_games(
            db,
            league_id=league_id,
            season_id=season_id,
            capabilities=default_capabilities,
            game_ids=batch_gids,
            game_capability_overrides=batch_overrides,
        )
        for rec in batch_result.records:
            if rec.player_id in target_set:
                records_by_player[rec.player_id].append(rec)
        # 明確釋放該批物件參照
        del batch_result

    return records_by_player, ruleset_by_gid


def _build_stat_snapshot(rec: PlayerGameAggregate) -> dict[str, Any]:
    return {
        "game_code": rec.game_code,
        "game_date": rec.game_date.isoformat(),
        "team_id": rec.team_id,
        "opponent_team_id": rec.opponent_team_id,
        "official_score": {
            "home_runs": rec.official_score.home_runs,
            "away_runs": rec.official_score.away_runs,
            "has_innings": rec.official_score.has_innings,
            "is_tie": rec.official_score.is_tie,
            "winner_team_id": rec.official_score.winner_team_id,
        },
        "team_result": rec.team_result.value,
        "appearance_status": rec.appearance_status.value,
        "appearance_basis": rec.appearance_basis.value,
        "is_two_way": rec.is_two_way,
        "is_mvp": rec.is_mvp,
        "batting": {
            "pa": rec.batting.pa,
            "ab": rec.batting.ab,
            "h": rec.batting.h,
            "b2": rec.batting.b2,
            "b3": rec.batting.b3,
            "hr": rec.batting.hr,
            "r": rec.batting.r,
            "rbi": rec.batting.rbi,
            "bb": rec.batting.bb,
            "hp": rec.batting.hp,
            "so": rec.batting.so,
            "sb": rec.batting.sb,
            "cs": rec.batting.cs,
            "sh": rec.batting.sh,
            "sf": rec.batting.sf,
            "e": rec.batting.e,
            "position_codes": list(rec.batting.position_codes),
        },
        "pitching": {
            "outs": rec.pitching.outs,
            "bf": rec.pitching.bf,
            "h": rec.pitching.h,
            "hr": rec.pitching.hr,
            "bb": rec.pitching.bb,
            "hp": rec.pitching.hp,
            "so": rec.pitching.so,
            "r": rec.pitching.r,
            "er": rec.pitching.er,
        },
    }


def _strip_revision_meta(detail: dict[str, Any]) -> dict[str, Any]:
    """向後相容輔助函式：BL13a 起修訂中繼資料已搬至 life_game_results.revision 獨立欄位。"""
    if "_revision" not in detail and "_revision_anchor" not in detail:
        return detail
    return {k: v for k, v in detail.items() if k not in ("_revision", "_revision_anchor")}


def _extract_revision_anchor(card: LifeGameResult | None) -> dict[str, Any] | None:
    """取得該張卡片上一次已定稿（ready）的屬性與成績基準，跨 revising／cancelled 保留供修訂差額比對。"""
    if card is None:
        return None
    if card.state == "ready" and isinstance(card.after_attrs, dict) and card.after_attrs:
        return {
            "data_version": int(card.data_version),
            "before_attrs": {
                k: f"{Decimal(str(v)):.2f}"
                for k, v in (card.before_attrs or {}).items()
                if k in EVENT_ATTR_CODES
            },
            "after_attrs": {
                k: f"{Decimal(str(v)):.2f}"
                for k, v in card.after_attrs.items()
                if k in EVENT_ATTR_CODES
            },
            "ruleset_id": card.ruleset_id,
            "stat_snapshot": (
                dict(card.stat_snapshot) if isinstance(card.stat_snapshot, dict) else None
            ),
        }
    if isinstance(card.revision, dict) and isinstance(card.revision.get("_anchor"), dict):
        return dict(card.revision["_anchor"])
    if isinstance(card.detail, dict) and isinstance(card.detail.get("_revision_anchor"), dict):
        return dict(card.detail["_revision_anchor"])
    return None


def _extract_existing_revision_public(card: LifeGameResult | None) -> dict[str, Any] | None:
    """讀取既有卡片的公開修訂欄位（排除內部 _anchor），供保留前次修訂紀錄。"""
    if card is None:
        return None
    raw = card.revision if isinstance(card.revision, dict) else None
    if raw is None and isinstance(card.detail, dict) and isinstance(card.detail.get("_revision"), dict):
        raw = card.detail["_revision"]
    if not isinstance(raw, dict) or "revised_at" not in raw:
        return None
    return {k: v for k, v in raw.items() if k != "_anchor"}


def _compute_attr_diffs(
    prev_after: dict[str, str],
    new_after: dict[str, str],
) -> dict[str, str]:
    diffs: dict[str, str] = {}
    for code in EVENT_ATTR_CODES:
        prev_d = Decimal(str(prev_after.get(code, "0.00")))
        new_d = Decimal(str(new_after.get(code, "0.00")))
        diffs[code] = f"{(new_d - prev_d):.2f}"
    return diffs


def _compute_result_hash(
    *,
    state: str,
    data_version: int,
    counts_for_growth: bool,
    skip_growth_reason: str | None,
    stat_snapshot: dict[str, Any],
    before_attrs: dict[str, str],
    after_attrs: dict[str, str],
    detail: dict[str, Any],
    ruleset_id: int,
) -> str:
    payload = {
        "state": state,
        "data_version": data_version,
        "counts_for_growth": counts_for_growth,
        "skip_growth_reason": skip_growth_reason,
        "stat_snapshot": stat_snapshot,
        "before_attrs": before_attrs,
        "after_attrs": after_attrs,
        "detail": detail,
        "ruleset_id": ruleset_id,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _decompose_attr_event_deltas(detail: AttributeGameDetail) -> list[tuple[str, Decimal]]:
    """將單項屬性的實際增量對應回每個來源事件，確保事件 delta 合計精確等於 actual_delta。"""
    if not detail.events or detail.actual_delta == Decimal("0.00"):
        return []
    if detail.absence_adjustment_applied:
        return [(detail.events[0].code.value, detail.actual_delta)]

    mult = (
        detail.consistency_mult
        * detail.lineage_weight
        * detail.item_mult
        * detail.diminishing_mult
    )
    raw_shares = [ev.base_value * mult for ev in detail.events]
    raw_total = sum(raw_shares, Decimal("0"))
    if raw_total == Decimal("0"):
        return []

    if detail.was_capped:
        # 套上限截斷時依比例分攤 actual_delta，餘數由最後一筆吸收
        allocated: list[Decimal] = []
        running = Decimal("0.00")
        for idx, share in enumerate(raw_shares):
            if idx == len(raw_shares) - 1:
                piece = detail.actual_delta - running
            else:
                piece = (detail.actual_delta * share / raw_total).quantize(
                    _QUANT_2DP, rounding=ROUND_HALF_UP,
                )
                running += piece
            allocated.append(piece)
        return [
            (ev.code.value, piece)
            for ev, piece in zip(detail.events, allocated, strict=True)
            if piece != Decimal("0.00")
        ]

    rounded = [s.quantize(_QUANT_2DP, rounding=ROUND_HALF_UP) for s in raw_shares]
    residual = detail.actual_delta - sum(rounded, Decimal("0.00"))
    if residual != Decimal("0.00"):
        rounded[-1] += residual
    return [
        (ev.code.value, piece)
        for ev, piece in zip(detail.events, rounded, strict=True)
        if piece != Decimal("0.00")
    ]


def _build_event_specs_for_game(game_res: GameGrowthResult) -> list[tuple[int, str, str, Decimal]]:
    """回傳該場要寫入 life_events 的 (event_seq, attr_code, source_code, delta) 清單。"""
    if not game_res.counts_for_growth:
        return []
    out: list[tuple[int, str, str, Decimal]] = []
    seq = 1
    for attr_detail in game_res.attributes:
        for src_code, delta in _decompose_attr_event_deltas(attr_detail):
            out.append((seq, attr_detail.attribute.value, src_code, delta))
            seq += 1
    return out


def _character_to_snapshot(char: LifeCharacter, *, league_timezone: str) -> CharacterSnapshot:
    if (
        char.lineage_code is None
        or char.initial_attributes is None
        or char.activated_at is None
    ):
        raise DataIncompleteError("character_data_incomplete")
    try:
        return CharacterSnapshot.create(
            lineage=char.lineage_code,
            initial_attributes=char.initial_attributes,
            activated_at=char.activated_at,
            league_timezone=league_timezone,
        )
    except (ValueError, TypeError) as exc:
        raise DataIncompleteError("character_data_incomplete") from exc


def _affected_characters_for_game(
    db: Session,
    *,
    league_id: int,
    game: Game,
) -> list[LifeCharacter]:
    """找出受單場比賽影響的全部活躍角色（當場出賽者 ∪ 已有該場卡片者）。"""
    lineup_pids = select(SeasonRoster.player_id).join(
        GameLineup, GameLineup.roster_id == SeasonRoster.id,
    ).where(
        GameLineup.league_id == league_id,
        GameLineup.game_id == game.id,
        SeasonRoster.league_id == league_id,
        SeasonRoster.season_id == game.season_id,
    )
    pitch_pids = select(SeasonRoster.player_id).join(
        PitchingLine, PitchingLine.roster_id == SeasonRoster.id,
    ).where(
        PitchingLine.league_id == league_id,
        PitchingLine.game_id == game.id,
        SeasonRoster.league_id == league_id,
        SeasonRoster.season_id == game.season_id,
    )
    card_cids = select(LifeGameResult.character_id).where(
        LifeGameResult.league_id == league_id,
        LifeGameResult.game_id == game.id,
    )
    waiting_cids = select(LifeChallengeResult.character_id).where(
        LifeChallengeResult.league_id == league_id,
        LifeChallengeResult.status == "waiting_previous",
    )

    chars = db.execute(
        select(LifeCharacter)
        .where(
            LifeCharacter.league_id == league_id,
            LifeCharacter.season_id == game.season_id,
            _settleable_character_clause(),
            or_(
                LifeCharacter.player_id.in_(lineup_pids),
                LifeCharacter.player_id.in_(pitch_pids),
                LifeCharacter.id.in_(card_cids),
                LifeCharacter.id.in_(waiting_cids),
            ),
        )
        .order_by(LifeCharacter.id.asc())
    ).scalars().all()
    return list(chars)


@dataclass
class _CardUpdatePlan:
    game_id: int
    data_version: int
    ruleset_id: int
    params_version: str
    state: str
    counts_for_growth: bool
    skip_growth_reason: str | None
    stat_snapshot: dict[str, Any]
    before_attrs: dict[str, str]
    after_attrs: dict[str, str]
    detail: dict[str, Any]
    revision: dict[str, Any] | None
    result_hash: str
    event_specs: list[tuple[int, str, str, Decimal]]
    existing_card_id: int | None


@dataclass
class _ChallengeResultUpdatePlan:
    derived: ChallengeDerivedResult
    existing_result_id: int | None


@dataclass
class _CharacterReplayPlan:
    character: LifeCharacter
    batch_ruleset_id: int
    start_char_version: int
    start_latest_batch_id: int | None
    start_latest_choice_id: int | None
    existing_state_exists: bool
    existing_state_changed: bool
    current_attributes: dict[str, str]
    season_peaks: dict[str, str]
    card_plans: list[_CardUpdatePlan]
    badge_ids_to_supersede: list[int]
    badges_to_insert: list[BadgeAwardSpec]
    challenge_result_plans: list[_ChallengeResultUpdatePlan]

    @property
    def has_any_change(self) -> bool:
        return (
            bool(self.card_plans)
            or bool(self.badge_ids_to_supersede)
            or bool(self.badges_to_insert)
            or bool(self.challenge_result_plans)
            or (not self.existing_state_exists)
            or self.existing_state_changed
        )


# ---------------------------------------------------------------------------
# 4. 執行單筆工作（§7.3 #3–#6）
# ---------------------------------------------------------------------------

def execute_claimed_job(
    db: Session,
    job: LifeJob,
    *,
    now: datetime | None = None,
    batch_games: int | None = None,
    before_commit_hook: Callable[[Session, LifeJob], None] | None = None,
    lock_timeout_ms: int | None = None,
) -> JobExecutionResult:
    """執行已領取的一筆工作；失敗時依規則排程退避重試或標記 failed／needs_review。

    呼叫端負責在執行完後 commit（本函式內部在異常重試／放棄過期路徑會妥善處理交易狀態）。
    """
    ts = _utcnow(now)
    league_id = job.league_id
    max_batch = batch_games if batch_games is not None else get_settings().LIFE_WORKER_BATCH_GAMES

    # 重驗三層開關：若於領取後、執行前聯盟被停用，對該聯盟不做任何寫入（含不改寫 job 列；
    # 若日後重新開啟聯盟，租約過期後會由 claim_next_job 自動接手）
    if not _is_league_eligible(db, league_id):
        return JobExecutionResult(
            job_id=job.id,
            event_type=job.event_type,
            outcome="skipped_disabled",
        )

    try:
        with db.begin_nested():
            apply_local_lock_timeout(db, lock_timeout_ms)
            return _execute_job_inner(
                db,
                job,
                ts=ts,
                max_batch=max_batch,
                before_commit_hook=before_commit_hook,
            )
    except DataIncompleteError as exc:
        job.state = "needs_review"
        job.lease_until = None
        job.last_error_code = exc.error_code
        job.updated_at = ts
        db.flush()
        return JobExecutionResult(
            job_id=job.id,
            event_type=job.event_type,
            outcome="needs_review",
            error_code=exc.error_code,
        )
    except (TransientSettlementError, OperationalError, TimeoutError) as exc:
        if isinstance(exc, TransientSettlementError):
            code = exc.error_code
        elif is_lock_timeout_error(exc):
            code = "db_lock_timeout"
        else:
            code = "transient_db_error"
        return _schedule_retry_or_fail(db, job, ts=ts, error_code=code)
    except Exception:
        return _schedule_retry_or_fail(db, job, ts=ts, error_code="unexpected_runtime_error")


def _schedule_retry_or_fail(
    db: Session,
    job: LifeJob,
    *,
    ts: datetime,
    error_code: str,
) -> JobExecutionResult:
    code = sanitize_error_code(error_code)
    if job.attempts <= len(RETRY_BACKOFF_MINUTES):
        delay = timedelta(minutes=RETRY_BACKOFF_MINUTES[job.attempts - 1])
        job.state = "pending"
        job.next_run_at = ts + delay
        job.lease_until = None
        job.last_error_code = code
        job.updated_at = ts
        db.flush()
        return JobExecutionResult(
            job_id=job.id,
            event_type=job.event_type,
            outcome="retry_scheduled",
            error_code=code,
        )
    job.state = "failed"
    job.lease_until = None
    job.last_error_code = code
    job.updated_at = ts
    db.flush()
    return JobExecutionResult(
        job_id=job.id,
        event_type=job.event_type,
        outcome="failed",
        error_code=code,
    )


def _execute_job_inner(
    db: Session,
    job: LifeJob,
    *,
    ts: datetime,
    max_batch: int,
    before_commit_hook: Callable[[Session, LifeJob], None] | None,
) -> JobExecutionResult:
    league_id = job.league_id
    settings_row = db.get(LifeLeagueSettings, league_id)
    league_tz = settings_row.timezone if settings_row is not None else "Asia/Taipei"

    # 確保聯盟至少已有第 1 版 R1 規則集，並載入全部版本供逐場歸屬（BL12 §9.1）
    all_rulesets: list[LifeRuleset] = list_ruleset_versions(db, league_id)
    effective_candidates = [rs for rs in all_rulesets if rs.effective_at <= ts]
    if effective_candidates:
        latest_ruleset = effective_candidates[-1]
    elif all_rulesets:
        # 已有版本但生效時間皆晚於 ts（例如預先排程的第 1 版）：依 §9.1 仍取第 1 版
        latest_ruleset = all_rulesets[0]
    else:
        latest_ruleset = current_r1_ruleset(db, league_id, now=ts)
        all_rulesets = [latest_ruleset]
    params_by_rs_id: dict[int, R1Params] = {
        rs.id: R1Params.from_json_dict(rs.params) for rs in all_rulesets
    }
    caps_by_rs_id: dict[int, LeagueCapabilities] = {
        rs.id: LeagueCapabilities.from_mapping(rs.capabilities) for rs in all_rulesets
    }
    latest_params = params_by_rs_id.get(
        latest_ruleset.id, R1Params.from_json_dict(latest_ruleset.params)
    )
    latest_caps = caps_by_rs_id.get(
        latest_ruleset.id, LeagueCapabilities.from_mapping(latest_ruleset.capabilities)
    )

    # 1. 解析目標賽季與受影響角色
    target_game: Game | None = None
    start_game_fp: str | None = None
    season_id: int | None = None
    characters: list[LifeCharacter] = []

    if job.event_type == "game_changed":
        if job.game_id is None:
            raise DataIncompleteError("missing_game_id")
        target_game = db.get(Game, job.game_id)
        if target_game is None or target_game.league_id != league_id:
            raise DataIncompleteError("game_not_found")
        start_game_fp = compute_game_fingerprint(target_game)
        season_id = target_game.season_id
        characters = _affected_characters_for_game(db, league_id=league_id, game=target_game)
    elif job.event_type == "character_replay":
        if job.character_id is None:
            raise DataIncompleteError("missing_character_id")
        char = db.get(LifeCharacter, job.character_id)
        if char is None or char.league_id != league_id:
            raise DataIncompleteError("character_not_found")
        if _is_settleable_character(char):
            season_id = char.season_id
            characters = [char]
        else:
            season_id = char.season_id
            characters = []
    elif job.event_type == "reconcile":
        if job.season_id is None:
            raise DataIncompleteError("missing_season_id")
        season_id = job.season_id
        characters = list(
            db.execute(
                select(LifeCharacter)
                .where(
                    LifeCharacter.league_id == league_id,
                    LifeCharacter.season_id == season_id,
                    _settleable_character_clause(),
                )
                .order_by(LifeCharacter.id.asc())
            ).scalars().all()
        )
    else:
        raise DataIncompleteError("unknown_event_type")

    # 2. 預載封季紀錄、快照、既有狀態、既有卡片、最新批次與分批聚合資料（全為批次查詢）
    season_closure: LifeSeasonClosure | None = (
        db.execute(
            select(LifeSeasonClosure).where(
                LifeSeasonClosure.league_id == league_id,
                LifeSeasonClosure.season_id == season_id,
            )
        ).scalar_one_or_none()
        if season_id is not None
        else None
    )
    char_ids = [c.id for c in characters]
    plans: list[_CharacterReplayPlan] = []

    if characters and season_id is not None:
        # 驗證全部角色快照完整（若缺必填欄位標 needs_review）
        snapshots_by_cid: dict[int, CharacterSnapshot] = {
            c.id: _character_to_snapshot(c, league_timezone=league_tz) for c in characters
        }

        existing_states = {
            st.character_id: st
            for st in db.execute(
                select(LifeCharacterState).where(
                    LifeCharacterState.league_id == league_id,
                    LifeCharacterState.character_id.in_(char_ids),
                )
            ).scalars().all()
        }

        existing_cards_by_cid: dict[int, dict[int, LifeGameResult]] = defaultdict(dict)
        for card in db.execute(
            select(LifeGameResult).where(
                LifeGameResult.league_id == league_id,
                LifeGameResult.character_id.in_(char_ids),
            )
        ).scalars().all():
            existing_cards_by_cid[card.character_id][card.game_id] = card

        latest_batch_by_cid: dict[int, int] = {
            int(cid): int(bid)
            for cid, bid in db.execute(
                select(LifeBatch.character_id, func.max(LifeBatch.id))
                .where(
                    LifeBatch.league_id == league_id,
                    LifeBatch.character_id.in_(char_ids),
                )
                .group_by(LifeBatch.character_id)
            ).all()
            if bid is not None
        }

        # BL13a 預載：有效徽章、挑戰選擇歷程；僅於存在選擇時才預載既有挑戰結果與未定稿比賽（維持低查詢次數）
        existing_badges_by_cid: dict[int, dict[tuple[str, str], LifeBadge]] = defaultdict(dict)
        for b_row in db.execute(
            select(LifeBadge).where(
                LifeBadge.league_id == league_id,
                LifeBadge.character_id.in_(char_ids),
                LifeBadge.superseded_at.is_(None),
            )
        ).scalars().all():
            existing_badges_by_cid[b_row.character_id][(b_row.badge_code, b_row.scope_key)] = b_row

        choices_by_cid: dict[int, list[ChallengeChoiceInput]] = defaultdict(list)
        latest_choice_by_cid: dict[int, int] = {}
        any_choices = False
        for ch_row in db.execute(
            select(LifeChallengeChoice)
            .where(
                LifeChallengeChoice.league_id == league_id,
                LifeChallengeChoice.character_id.in_(char_ids),
            )
            .order_by(LifeChallengeChoice.selected_at.asc(), LifeChallengeChoice.id.asc())
        ).scalars().all():
            any_choices = True
            choices_by_cid[ch_row.character_id].append(
                ChallengeChoiceInput(
                    choice_id=ch_row.id,
                    target_code=(
                        ChallengeTarget(ch_row.target_code)
                        if ch_row.target_code is not None
                        else None
                    ),
                    selected_at=ch_row.selected_at,
                )
            )
            prev_max = latest_choice_by_cid.get(ch_row.character_id)
            if prev_max is None or ch_row.id > prev_max:
                latest_choice_by_cid[ch_row.character_id] = ch_row.id

        existing_ch_results_by_cid: dict[int, dict[int, LifeChallengeResult]] = defaultdict(dict)
        unfinalized_team_games: list[UnfinalizedTeamGame] = []
        if any_choices:
            for cr_row in db.execute(
                select(LifeChallengeResult).where(
                    LifeChallengeResult.league_id == league_id,
                    LifeChallengeResult.character_id.in_(char_ids),
                )
            ).scalars().all():
                existing_ch_results_by_cid[cr_row.character_id][cr_row.choice_id] = cr_row

            for ug in db.execute(
                select(
                    Game.id,
                    Game.game_date,
                    Game.start_time,
                    Game.home_team_id,
                    Game.away_team_id,
                    Game.status,
                ).where(
                    Game.league_id == league_id,
                    Game.season_id == season_id,
                    Game.status.in_(tuple(sorted(BLOCKING_UNFINALIZED_GAME_STATUSES))),
                )
            ).all():
                unfinalized_team_games.append(
                    UnfinalizedTeamGame(
                        game_id=int(ug.id),
                        game_date=ug.game_date,
                        start_time=ug.start_time,
                        home_team_id=int(ug.home_team_id),
                        away_team_id=int(ug.away_team_id),
                        status=str(ug.status),
                    )
                )

        # 以完整比賽日分批聚合整季，所有角色共用同份逐場規則集歸屬與聚合結果（BL12 §9.1）
        records_by_pid, ruleset_by_gid = _aggregate_season_batched(
            db,
            league_id=league_id,
            season_id=season_id,
            default_capabilities=latest_caps,
            ruleset_versions=all_rulesets,
            league_timezone=league_tz,
            target_player_ids=[c.player_id for c in characters],
            batch_games=max_batch,
        )

        # 載入所有需要寫卡的比賽物件（用於同聯盟／同賽季檢查）
        needed_gids: set[int] = set()
        for c in characters:
            for rec in records_by_pid.get(c.player_id, ()):
                needed_gids.add(rec.game_id)
            needed_gids.update(existing_cards_by_cid[c.id].keys())
        if target_game is not None:
            needed_gids.add(target_game.id)

        games_by_id: dict[int, Game] = {}
        if needed_gids:
            for g_obj in db.execute(
                select(Game).where(Game.id.in_(sorted(needed_gids)))
            ).scalars().all():
                games_by_id[g_obj.id] = g_obj

        # 3. 逐角色純記憶體重播整季（逐場套用該場規則集版本）並計算雜湊差異
        for char in characters:
            snap = snapshots_by_cid[char.id]
            player_recs = records_by_pid.get(char.player_id, [])
            rec_by_gid = {r.game_id: r for r in player_recs}
            params_by_game = {
                rec.game_id: params_by_rs_id[ruleset_by_gid[rec.game_id].id]
                for rec in player_recs
            }

            sim: CharacterSeasonSimulation = simulate_character_season(
                snap,
                player_recs,
                params=latest_params,
                params_by_game=params_by_game,
            )

            cur_attrs_dict = {k.value: str(v) for k, v in sim.final_attributes}
            peaks_dict = {k.value: str(v) for k, v in sim.season_peaks}
            existing_cards = existing_cards_by_cid[char.id]
            card_plans: list[_CardUpdatePlan] = []
            seen_final_gids: set[int] = set()

            for g_res in sim.games:
                seen_final_gids.add(g_res.game_id)
                g_obj = games_by_id.get(g_res.game_id)
                if g_obj is None:
                    raise DataIncompleteError("game_not_found")
                assert_same_league_and_season(league_id=league_id, character=char, game=g_obj)

                g_ruleset = ruleset_by_gid[g_res.game_id]
                g_params = params_by_rs_id[g_ruleset.id]
                rec = rec_by_gid[g_res.game_id]
                stat_snap = _build_stat_snapshot(rec)
                before_attrs = {a.attribute.value: str(a.pre_value) for a in g_res.attributes}
                after_attrs = {a.attribute.value: str(a.post_value) for a in g_res.attributes}
                detail_json = g_res.to_json_dict()
                skip_reason = (
                    g_res.skip_growth_reason.value if g_res.skip_growth_reason is not None else None
                )
                r_hash = _compute_result_hash(
                    state="ready",
                    data_version=g_res.data_version,
                    counts_for_growth=g_res.counts_for_growth,
                    skip_growth_reason=skip_reason,
                    stat_snapshot=stat_snap,
                    before_attrs=before_attrs,
                    after_attrs=after_attrs,
                    detail=detail_json,
                    ruleset_id=g_ruleset.id,
                )
                ex = existing_cards.get(g_res.game_id)
                if ex is not None and ex.result_hash == r_hash and ex.ruleset_id == g_ruleset.id:
                    continue

                # 記錄修訂前後差額與上一版成績快照於獨立欄位 revision（BL12 審查細節 4、SPEC §3.6）
                rev_payload: dict[str, Any] | None = None
                if ex is not None:
                    anchor = _extract_revision_anchor(ex)
                    prev_pub = _extract_existing_revision_public(ex)
                    if anchor is not None and anchor.get("after_attrs"):
                        prev_after = dict(anchor["after_attrs"])
                        diffs = _compute_attr_diffs(prev_after, after_attrs)
                        prev_dv = int(anchor.get("data_version", ex.data_version))
                        prev_rs_id = anchor.get("ruleset_id")
                        has_diff = any(Decimal(v) != Decimal("0.00") for v in diffs.values())
                        rs_changed = prev_rs_id is not None and int(prev_rs_id) != g_ruleset.id
                        if g_res.data_version != prev_dv:
                            rev_reason = "game_revised"
                        elif rs_changed:
                            rev_reason = "ruleset_changed"
                        else:
                            rev_reason = "upstream_replayed"
                        if has_diff or g_res.data_version != prev_dv or rs_changed:
                            rev_payload = {
                                "revised_at": ts.isoformat(),
                                "reason": rev_reason,
                                "previous_data_version": prev_dv,
                                "previous_after_attrs": prev_after,
                                "after_diffs": diffs,
                                "previous_stat_snapshot": anchor.get("stat_snapshot"),
                                "previous_ruleset_id": prev_rs_id,
                            }
                        elif prev_pub is not None:
                            rev_payload = prev_pub
                    elif prev_pub is not None:
                        rev_payload = prev_pub

                card_plans.append(
                    _CardUpdatePlan(
                        game_id=g_res.game_id,
                        data_version=g_res.data_version,
                        ruleset_id=g_ruleset.id,
                        params_version=g_params.params_version,
                        state="ready",
                        counts_for_growth=g_res.counts_for_growth,
                        skip_growth_reason=skip_reason,
                        stat_snapshot=stat_snap,
                        before_attrs=before_attrs,
                        after_attrs=after_attrs,
                        detail=detail_json,
                        revision=rev_payload,
                        result_hash=r_hash,
                        event_specs=_build_event_specs_for_game(g_res),
                        existing_card_id=(ex.id if ex is not None else None),
                    )
                )

            # 處理既有卡片但本次不再屬於 final 出賽集合的場次（reopen / void / 從名單移除）
            for old_gid, ex_card in sorted(existing_cards.items()):
                if old_gid in seen_final_gids:
                    continue
                g_obj = games_by_id.get(old_gid)
                if g_obj is None:
                    continue
                assert_same_league_and_season(league_id=league_id, character=char, game=g_obj)

                g_ruleset = resolve_game_ruleset(
                    game_date=g_obj.game_date,
                    start_time=g_obj.start_time,
                    versions=all_rulesets,
                    league_timezone=league_tz,
                )
                g_params = params_by_rs_id[g_ruleset.id]

                if g_obj.status == "void":
                    new_state = "cancelled"
                    skip_reason = "game_void"
                elif g_obj.status != "final":
                    new_state = "revising"
                    skip_reason = "game_reopened"
                else:
                    new_state = "cancelled"
                    skip_reason = "removed_from_game"

                anchor = _extract_revision_anchor(ex_card)
                prev_pub = _extract_existing_revision_public(ex_card)
                if new_state == "revising":
                    # SPEC §3.6：重開後標記修訂中，保留上次結算快照供參照（不因後續新場次浮動）
                    card_before = dict(ex_card.before_attrs or {})
                    card_after = dict(ex_card.after_attrs or {})
                else:
                    # 已取消／移出名單不計屬性；固定為空字典，避免後續新場次造成雜湊空轉
                    card_before = {}
                    card_after = {}

                empty_detail: dict[str, Any] = {
                    "game_id": g_obj.id,
                    "game_status": g_obj.status,
                    "ruleset_code": g_params.ruleset_code,
                    "params_version": g_params.params_version,
                    "counts_for_growth": False,
                    "skip_growth_reason": skip_reason,
                }
                r_hash = _compute_result_hash(
                    state=new_state,
                    data_version=g_obj.data_version,
                    counts_for_growth=False,
                    skip_growth_reason=skip_reason,
                    stat_snapshot=ex_card.stat_snapshot,
                    before_attrs=card_before,
                    after_attrs=card_after,
                    detail=empty_detail,
                    ruleset_id=g_ruleset.id,
                )
                if ex_card.result_hash == r_hash and ex_card.ruleset_id == g_ruleset.id:
                    continue

                non_ready_rev: dict[str, Any] | None = None
                if new_state == "cancelled" and anchor is not None and anchor.get("after_attrs"):
                    prev_after = dict(anchor["after_attrs"])
                    prev_before = dict(anchor.get("before_attrs") or prev_after)
                    non_ready_rev = {
                        "revised_at": ts.isoformat(),
                        "reason": skip_reason,
                        "previous_data_version": int(anchor.get("data_version", ex_card.data_version)),
                        "previous_after_attrs": prev_after,
                        "after_diffs": _compute_attr_diffs(prev_after, prev_before),
                        "previous_stat_snapshot": anchor.get("stat_snapshot"),
                        "previous_ruleset_id": anchor.get("ruleset_id"),
                    }
                elif new_state == "revising" and (
                    ex_card.state == "cancelled"
                    or (prev_pub is not None and prev_pub.get("reason") in ("game_void", "removed_from_game"))
                ):
                    # BL12 審查細節 3：作廢或移出後又重開，修訂原因更新為 game_reopened，不可停在舊的作廢理由
                    base_rev = dict(prev_pub or {})
                    if anchor is not None and anchor.get("after_attrs") and "previous_after_attrs" not in base_rev:
                        prev_after = dict(anchor["after_attrs"])
                        prev_before = dict(anchor.get("before_attrs") or prev_after)
                        base_rev["previous_data_version"] = int(anchor.get("data_version", ex_card.data_version))
                        base_rev["previous_after_attrs"] = prev_after
                        base_rev["after_diffs"] = _compute_attr_diffs(prev_after, prev_before)
                        base_rev["previous_stat_snapshot"] = anchor.get("stat_snapshot")
                        base_rev["previous_ruleset_id"] = anchor.get("ruleset_id")
                    if "previous_after_attrs" in base_rev:
                        base_rev["revised_at"] = ts.isoformat()
                        base_rev["reason"] = "game_reopened"
                        non_ready_rev = base_rev
                elif prev_pub is not None:
                    non_ready_rev = dict(prev_pub)

                if anchor is not None:
                    if non_ready_rev is None:
                        non_ready_rev = {"_anchor": anchor}
                    else:
                        non_ready_rev["_anchor"] = anchor

                card_plans.append(
                    _CardUpdatePlan(
                        game_id=old_gid,
                        data_version=g_obj.data_version,
                        ruleset_id=g_ruleset.id,
                        params_version=g_params.params_version,
                        state=new_state,
                        counts_for_growth=False,
                        skip_growth_reason=skip_reason,
                        stat_snapshot=ex_card.stat_snapshot,
                        before_attrs=card_before,
                        after_attrs=card_after,
                        detail=empty_detail,
                        revision=non_ready_rev,
                        result_hash=r_hash,
                        event_specs=[],
                        existing_card_id=ex_card.id,
                    )
                )

            # BL13a：純函式推導季里程碑與下一場挑戰（絕不影響八項屬性）
            caps_by_gid_char = {
                rec.game_id: caps_by_rs_id[ruleset_by_gid[rec.game_id].id]
                for rec in player_recs
            }
            ms_eval = evaluate_milestones(
                season_id=season_id,
                records=player_recs,
                caps_by_game=caps_by_gid_char,
                current_caps=latest_caps,
            )
            ch_eval = evaluate_challenges(
                character=snap,
                choices=choices_by_cid.get(char.id, ()),
                final_records=player_recs,
                caps_by_game=caps_by_gid_char,
                current_caps=latest_caps,
                unfinalized_team_games=unfinalized_team_games,
                season_closed_at=(season_closure.closed_at if season_closure is not None else None),
            )

            desired_badges: dict[tuple[str, str], BadgeAwardSpec] = {
                (b.badge_code, b.scope_key): b for b in (*ms_eval.badges, *ch_eval.badges)
            }
            ex_badges = existing_badges_by_cid.get(char.id, {})
            badge_ids_to_supersede: list[int] = []
            superseded_keys: set[tuple[str, str]] = set()
            for key, ex_b in ex_badges.items():
                want = desired_badges.get(key)
                if want is None or (ex_b.game_id, ex_b.data_version) != (want.game_id, want.data_version):
                    badge_ids_to_supersede.append(ex_b.id)
                    superseded_keys.add(key)

            badges_to_insert: list[BadgeAwardSpec] = [
                b
                for key, b in desired_badges.items()
                if key not in ex_badges or key in superseded_keys
            ]

            ex_ch_results = existing_ch_results_by_cid.get(char.id, {})
            ch_result_plans: list[_ChallengeResultUpdatePlan] = []
            for dr in ch_eval.results:
                ex_cr = ex_ch_results.get(dr.choice_id)
                if ex_cr is not None and ex_cr.result_hash == dr.result_hash:
                    continue
                ch_result_plans.append(
                    _ChallengeResultUpdatePlan(
                        derived=dr,
                        existing_result_id=(ex_cr.id if ex_cr is not None else None),
                    )
                )

            ex_st = existing_states.get(char.id)
            state_changed = (
                ex_st is None
                or ex_st.last_character_version != char.version
                or ex_st.current_attributes != cur_attrs_dict
                or ex_st.season_peaks != peaks_dict
            )
            plans.append(
                _CharacterReplayPlan(
                    character=char,
                    batch_ruleset_id=latest_ruleset.id,
                    start_char_version=char.version,
                    start_latest_batch_id=latest_batch_by_cid.get(char.id),
                    start_latest_choice_id=latest_choice_by_cid.get(char.id),
                    existing_state_exists=(ex_st is not None),
                    existing_state_changed=state_changed,
                    current_attributes=cur_attrs_dict,
                    season_peaks=peaks_dict,
                    card_plans=card_plans,
                    badge_ids_to_supersede=badge_ids_to_supersede,
                    badges_to_insert=badges_to_insert,
                    challenge_result_plans=ch_result_plans,
                )
            )

    # 4. 測試可注入掛勾：模擬「計算完成、提交前」來源或角色批次發生異動（D03）
    if before_commit_hook is not None:
        before_commit_hook(db, job)

    # 5. 提交前鎖定角色列（升冪防死結）並重驗來源指紋、角色版本與最新批次
    changed_plans = [p for p in plans if p.has_any_change]
    if changed_plans:
        lock_cids = sorted(p.character.id for p in changed_plans)
        locked_chars = {
            c.id: c
            for c in db.execute(
                select(LifeCharacter)
                .where(LifeCharacter.league_id == league_id, LifeCharacter.id.in_(lock_cids))
                .order_by(LifeCharacter.id.asc())
                .with_for_update()
                .execution_options(populate_existing=True)
            ).scalars().all()
        }
    else:
        locked_chars = {}

    is_stale = False
    fresh_game: Game | None = None
    fresh_fp: str | None = None

    if target_game is not None:
        fresh_game = db.execute(
            select(Game).where(Game.id == target_game.id).execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if fresh_game is None or fresh_game.league_id != league_id:
            is_stale = True
        else:
            fresh_fp = compute_game_fingerprint(fresh_game)
            if fresh_fp != start_game_fp:
                is_stale = True

    if not is_stale and changed_plans:
        changed_plan_cids = [p.character.id for p in changed_plans]
        latest_now_by_cid = {
            int(cid): int(bid)
            for cid, bid in db.execute(
                select(LifeBatch.character_id, func.max(LifeBatch.id))
                .where(
                    LifeBatch.league_id == league_id,
                    LifeBatch.character_id.in_(changed_plan_cids),
                )
                .group_by(LifeBatch.character_id)
            ).all()
            if bid is not None
        }
        latest_choice_now_by_cid = {
            int(cid): int(chid)
            for cid, chid in db.execute(
                select(LifeChallengeChoice.character_id, func.max(LifeChallengeChoice.id))
                .where(
                    LifeChallengeChoice.league_id == league_id,
                    LifeChallengeChoice.character_id.in_(changed_plan_cids),
                )
                .group_by(LifeChallengeChoice.character_id)
            ).all()
            if chid is not None
        }
        for plan in changed_plans:
            fresh_char = locked_chars.get(plan.character.id)
            if (
                fresh_char is None
                or fresh_char.version != plan.start_char_version
                or latest_now_by_cid.get(plan.character.id) != plan.start_latest_batch_id
                or latest_choice_now_by_cid.get(plan.character.id) != plan.start_latest_choice_id
            ):
                is_stale = True
                break

    if is_stale:
        discarded_count = 0
        for plan in changed_plans:
            db.add(
                LifeBatch(
                    league_id=league_id,
                    character_id=plan.character.id,
                    job_id=job.id,
                    ruleset_id=plan.batch_ruleset_id,
                    character_version=plan.start_char_version,
                    state="discarded",
                    created_at=ts,
                    completed_at=ts,
                )
            )
            discarded_count += 1
        _reschedule_stale_job(db, job, fresh_game=fresh_game, fresh_fp=fresh_fp, ts=ts)
        db.flush()
        return JobExecutionResult(
            job_id=job.id,
            event_type=job.event_type,
            outcome="discarded_stale",
            batches_discarded=discarded_count,
        )

    # 6. 原子切換寫入（批次化 SQL）：標記舊事件 superseded、寫入新事件、原地更新／批次新增卡片、更新 character_state 與 game_sources
    batches_activated = 0
    cards_written = 0
    events_written = 0

    if changed_plans:
        changed_cids = [p.character.id for p in changed_plans]

        # 6a. 單支批次 UPDATE 將所有異動角色的舊 active 批次標為 superseded
        db.execute(
            update(LifeBatch)
            .where(
                LifeBatch.league_id == league_id,
                LifeBatch.character_id.in_(changed_cids),
                LifeBatch.state == "active",
            )
            .values(state="superseded")
        )

        # 6b. 批次建立新 active 批次（單次 flush 取得全部 batch.id）
        new_batch_by_cid: dict[int, LifeBatch] = {}
        for plan in changed_plans:
            char = locked_chars[plan.character.id]
            nb = LifeBatch(
                league_id=league_id,
                character_id=char.id,
                job_id=job.id,
                ruleset_id=plan.batch_ruleset_id,
                character_version=char.version,
                state="active",
                created_at=ts,
                completed_at=ts,
            )
            db.add(nb)
            new_batch_by_cid[char.id] = nb
        db.flush()
        batches_activated = len(new_batch_by_cid)

        # 6c. 單支批次 UPDATE 將所有有既有卡片的異動 (character_id, game_id) 舊有效事件標上 superseded_at
        supersede_pairs = [
            (plan.character.id, cp.game_id)
            for plan in changed_plans
            for cp in plan.card_plans
            if cp.existing_card_id is not None
        ]
        if supersede_pairs:
            db.execute(
                update(LifeEvent)
                .where(
                    LifeEvent.league_id == league_id,
                    tuple_(LifeEvent.character_id, LifeEvent.game_id).in_(supersede_pairs),
                    LifeEvent.superseded_at.is_(None),
                )
                .values(superseded_at=ts)
            )

        # 6c-2. 單支批次 UPDATE 將被撤銷或移動的舊有效徽章標上 superseded_at（須早於 6d 插入新徽章以滿足部分唯一索引）
        all_badge_ids_to_supersede = [
            bid
            for plan in changed_plans
            for bid in plan.badge_ids_to_supersede
        ]
        if all_badge_ids_to_supersede:
            db.execute(
                update(LifeBadge)
                .where(
                    LifeBadge.league_id == league_id,
                    LifeBadge.id.in_(all_badge_ids_to_supersede),
                    LifeBadge.superseded_at.is_(None),
                )
                .values(superseded_at=ts)
            )

        # 6d. 收集全部新事件、新增卡片、既有卡片更新、徽章、挑戰結果與角色狀態更新
        event_rows_to_insert: list[dict[str, Any]] = []
        new_card_rows_to_insert: list[dict[str, Any]] = []
        new_badge_rows_to_insert: list[dict[str, Any]] = []
        new_ch_result_rows_to_insert: list[dict[str, Any]] = []
        new_state_rows_to_insert: list[dict[str, Any]] = []

        for plan in changed_plans:
            char = locked_chars[plan.character.id]
            new_batch = new_batch_by_cid[char.id]
            existing_cards = existing_cards_by_cid[char.id]
            ex_ch_results = existing_ch_results_by_cid.get(char.id, {})

            for cp in plan.card_plans:
                for seq, attr_code, src_code, delta in cp.event_specs:
                    event_rows_to_insert.append(
                        {
                            "league_id": league_id,
                            "character_id": char.id,
                            "game_id": cp.game_id,
                            "data_version": cp.data_version,
                            "batch_id": new_batch.id,
                            "event_seq": seq,
                            "attr_code": attr_code,
                            "source_code": src_code,
                            "delta": delta,
                            "params_version": cp.params_version,
                            "superseded_at": None,
                            "created_at": ts,
                        }
                    )

                if cp.existing_card_id is not None:
                    ex_card_row = existing_cards[cp.game_id]
                    ex_card_row.data_version = cp.data_version
                    ex_card_row.state = cp.state
                    ex_card_row.counts_for_growth = cp.counts_for_growth
                    ex_card_row.skip_growth_reason = cp.skip_growth_reason
                    ex_card_row.stat_snapshot = cp.stat_snapshot
                    ex_card_row.before_attrs = cp.before_attrs
                    ex_card_row.after_attrs = cp.after_attrs
                    ex_card_row.detail = cp.detail
                    ex_card_row.revision = cp.revision
                    ex_card_row.result_hash = cp.result_hash
                    ex_card_row.batch_id = new_batch.id
                    ex_card_row.ruleset_id = cp.ruleset_id
                    ex_card_row.updated_at = ts
                else:
                    new_card_rows_to_insert.append(
                        {
                            "league_id": league_id,
                            "character_id": char.id,
                            "game_id": cp.game_id,
                            "data_version": cp.data_version,
                            "state": cp.state,
                            "counts_for_growth": cp.counts_for_growth,
                            "skip_growth_reason": cp.skip_growth_reason,
                            "stat_snapshot": cp.stat_snapshot,
                            "before_attrs": cp.before_attrs,
                            "after_attrs": cp.after_attrs,
                            "detail": cp.detail,
                            "revision": cp.revision,
                            "result_hash": cp.result_hash,
                            "batch_id": new_batch.id,
                            "ruleset_id": cp.ruleset_id,
                            "pinned": False,
                            "seen_at": None,
                            "created_at": ts,
                            "updated_at": ts,
                        }
                    )
                cards_written += 1

            ex_badges = existing_badges_by_cid.get(char.id, {})
            for b_spec in plan.badges_to_insert:
                prev_b = ex_badges.get((b_spec.badge_code, b_spec.scope_key))
                awarded_at = (
                    prev_b.awarded_at
                    if (prev_b is not None and prev_b.game_id == b_spec.game_id)
                    else ts
                )
                new_badge_rows_to_insert.append(
                    {
                        "league_id": league_id,
                        "character_id": char.id,
                        "badge_code": b_spec.badge_code,
                        "scope_key": b_spec.scope_key,
                        "game_id": b_spec.game_id,
                        "data_version": b_spec.data_version,
                        "batch_id": new_batch.id,
                        "awarded_at": awarded_at,
                        "superseded_at": None,
                        "created_at": ts,
                    }
                )

            for cr_plan in plan.challenge_result_plans:
                dr = cr_plan.derived
                if cr_plan.existing_result_id is not None:
                    ex_cr_row = ex_ch_results[dr.choice_id]
                    ex_cr_row.status = dr.status.value
                    ex_cr_row.game_id = dr.game_id
                    ex_cr_row.waiting_game_id = dr.waiting_game_id
                    ex_cr_row.waiting_opponent_team_id = dr.waiting_opponent_team_id
                    ex_cr_row.reason_code = dr.reason_code
                    ex_cr_row.batch_id = new_batch.id
                    ex_cr_row.result_hash = dr.result_hash
                    ex_cr_row.updated_at = ts
                else:
                    new_ch_result_rows_to_insert.append(
                        {
                            "league_id": league_id,
                            "character_id": char.id,
                            "choice_id": dr.choice_id,
                            "status": dr.status.value,
                            "game_id": dr.game_id,
                            "waiting_game_id": dr.waiting_game_id,
                            "waiting_opponent_team_id": dr.waiting_opponent_team_id,
                            "reason_code": dr.reason_code,
                            "batch_id": new_batch.id,
                            "result_hash": dr.result_hash,
                            "created_at": ts,
                            "updated_at": ts,
                        }
                    )

            cstate = existing_states.get(char.id)
            if cstate is None:
                new_state_rows_to_insert.append(
                    {
                        "character_id": char.id,
                        "league_id": league_id,
                        "season_id": char.season_id,
                        "active_batch_id": new_batch.id,
                        "last_character_version": char.version,
                        "current_attributes": plan.current_attributes,
                        "season_peaks": plan.season_peaks,
                        "updated_at": ts,
                    }
                )
            else:
                cstate.active_batch_id = new_batch.id
                cstate.last_character_version = char.version
                cstate.current_attributes = plan.current_attributes
                cstate.season_peaks = plan.season_peaks
                cstate.updated_at = ts

        if event_rows_to_insert:
            db.execute(insert(LifeEvent), event_rows_to_insert)
            events_written = len(event_rows_to_insert)
        if new_card_rows_to_insert:
            db.execute(insert(LifeGameResult), new_card_rows_to_insert)
        if new_badge_rows_to_insert:
            db.execute(insert(LifeBadge), new_badge_rows_to_insert)
        if new_ch_result_rows_to_insert:
            db.execute(insert(LifeChallengeResult), new_ch_result_rows_to_insert)
        if new_state_rows_to_insert:
            db.execute(insert(LifeCharacterState), new_state_rows_to_insert)

    # BL14a：已封季賽季於重播完成後同步年度球探報告（內容雜湊有變才產生新版本）
    if season_closure is not None and characters and season_id is not None:
        from app.life.summaries import sync_season_summaries_for_characters

        trigger_map = {
            "game_changed": "game_revised",
            "character_replay": "character_replayed",
            "reconcile": "reconcile",
        }
        batch_id_by_cid = (
            {cid: nb.id for cid, nb in new_batch_by_cid.items()}
            if changed_plans
            else {}
        )
        sync_season_summaries_for_characters(
            db,
            league_id=league_id,
            season_id=season_id,
            characters=characters,
            trigger_reason=trigger_map.get(job.event_type, "reconcile"),
            batch_id_by_cid=batch_id_by_cid,
            now=ts,
        )

    # 更新 life_game_sources（記錄已處理到的來源指紋）
    if target_game is not None and start_game_fp is not None:
        src_row = db.get(LifeGameSource, target_game.id)
        if src_row is None:
            db.add(
                LifeGameSource(
                    game_id=target_game.id,
                    league_id=league_id,
                    season_id=target_game.season_id,
                    status=target_game.status,
                    data_version=target_game.data_version,
                    fingerprint=start_game_fp,
                    last_job_id=job.id,
                    updated_at=ts,
                )
            )
        else:
            src_row.status = target_game.status
            src_row.data_version = target_game.data_version
            src_row.fingerprint = start_game_fp
            src_row.last_job_id = job.id
            src_row.updated_at = ts

    job.state = "done"
    job.lease_until = None
    job.last_error_code = None
    job.updated_at = ts
    db.flush()

    return JobExecutionResult(
        job_id=job.id,
        event_type=job.event_type,
        outcome="done",
        batches_activated=batches_activated,
        cards_written=cards_written,
        events_written=events_written,
    )


def _reschedule_stale_job(
    db: Session,
    job: LifeJob,
    *,
    fresh_game: Game | None,
    fresh_fp: str | None,
    ts: datetime,
) -> None:
    if job.event_type == "game_changed" and fresh_game is not None and fresh_fp is not None:
        if fresh_game.data_version == job.data_version:
            job.state = "pending"
            job.source_fingerprint = fresh_fp
            job.attempts = 0
            job.lease_until = None
            job.next_run_at = ts
            job.last_error_code = None
            job.updated_at = ts
            return
        # data_version 已遞增：舊版工作結案，為新版建立／重設 pending 工作
        job.state = "done"
        job.lease_until = None
        job.updated_at = ts
        newer = db.execute(
            select(LifeJob).where(
                LifeJob.league_id == job.league_id,
                LifeJob.game_id == fresh_game.id,
                LifeJob.data_version == fresh_game.data_version,
                LifeJob.event_type == "game_changed",
            )
        ).scalar_one_or_none()
        if newer is None:
            db.execute(
                pg_insert(LifeJob)
                .values(
                    league_id=job.league_id,
                    season_id=fresh_game.season_id,
                    event_type="game_changed",
                    game_id=fresh_game.id,
                    data_version=fresh_game.data_version,
                    source_fingerprint=fresh_fp,
                    state="pending",
                    attempts=0,
                    next_run_at=ts,
                    created_at=ts,
                    updated_at=ts,
                )
                .on_conflict_do_nothing(
                    constraint="uq_life_jobs_league_game_version_type",
                )
            )
        elif newer.state in ("done", "failed", "needs_review"):
            newer.state = "pending"
            newer.source_fingerprint = fresh_fp
            newer.attempts = 0
            newer.lease_until = None
            newer.next_run_at = ts
            newer.last_error_code = None
            newer.updated_at = ts
        return

    # 其他工作（角色版本或批次已更新）：將本工作重新排入 pending
    job.state = "pending"
    job.attempts = 0
    job.lease_until = None
    job.next_run_at = ts
    job.last_error_code = None
    job.updated_at = ts
