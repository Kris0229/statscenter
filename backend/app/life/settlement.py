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
from app.life.engine import (
    AttributeGameDetail,
    CharacterSeasonSimulation,
    CharacterSnapshot,
    GameGrowthResult,
    simulate_character_season,
)
from app.life.models import (
    LifeBatch,
    LifeCharacter,
    LifeCharacterState,
    LifeEvent,
    LifeGameResult,
    LifeGameSource,
    LifeJob,
    LifeLeagueSettings,
    LifeRuleset,
)
from app.life.r1_params import R1Params
from app.life.rulesets import current_r1_ruleset
from app.models.game import Game, GameLineup, PitchingLine
from app.models.roster import SeasonRoster
from app.models.tenancy import League

RETRY_BACKOFF_MINUTES: tuple[int, ...] = (1, 5, 30)
_ERROR_CODE_RE = re.compile(r"[^a-z0-9_]+")
_QUANT_2DP = Decimal("0.01")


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

        # (b) 角色版本／剛確認創角掃描：character_replay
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
                LifeCharacter.status == "active",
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
    capabilities: LeagueCapabilities,
    target_player_ids: Collection[int],
    batch_games: int,
) -> dict[int, list[PlayerGameAggregate]]:
    """以完整比賽日分批呼叫 BL08 聚合層，並於逐批篩出目標球員後即釋放整批結果。"""
    target_set = set(target_player_ids)
    records_by_player: dict[int, list[PlayerGameAggregate]] = {pid: [] for pid in target_set}
    if not target_set:
        return records_by_player

    final_pairs = [
        (int(row.id), row.game_date)
        for row in db.execute(
            select(Game.id, Game.game_date)
            .where(
                Game.league_id == league_id,
                Game.season_id == season_id,
                Game.status == "final",
            )
            .order_by(Game.game_date.asc(), Game.id.asc())
        ).all()
    ]
    for batch_gids in _partition_games_by_complete_date(final_pairs, max_batch_games=batch_games):
        batch_result = aggregate_season_games(
            db,
            league_id=league_id,
            season_id=season_id,
            capabilities=capabilities,
            game_ids=batch_gids,
        )
        for rec in batch_result.records:
            if rec.player_id in target_set:
                records_by_player[rec.player_id].append(rec)
        # 明確釋放該批物件參照
        del batch_result

    return records_by_player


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

    chars = db.execute(
        select(LifeCharacter)
        .where(
            LifeCharacter.league_id == league_id,
            LifeCharacter.season_id == game.season_id,
            LifeCharacter.status == "active",
            or_(
                LifeCharacter.player_id.in_(lineup_pids),
                LifeCharacter.player_id.in_(pitch_pids),
                LifeCharacter.id.in_(card_cids),
            ),
        )
        .order_by(LifeCharacter.id.asc())
    ).scalars().all()
    return list(chars)


@dataclass
class _CardUpdatePlan:
    game_id: int
    data_version: int
    state: str
    counts_for_growth: bool
    skip_growth_reason: str | None
    stat_snapshot: dict[str, Any]
    before_attrs: dict[str, str]
    after_attrs: dict[str, str]
    detail: dict[str, Any]
    result_hash: str
    event_specs: list[tuple[int, str, str, Decimal]]
    existing_card_id: int | None


@dataclass
class _CharacterReplayPlan:
    character: LifeCharacter
    ruleset_id: int
    params_version: str
    start_char_version: int
    start_latest_batch_id: int | None
    existing_state_exists: bool
    existing_state_changed: bool
    current_attributes: dict[str, str]
    season_peaks: dict[str, str]
    card_plans: list[_CardUpdatePlan]

    @property
    def has_any_change(self) -> bool:
        return bool(self.card_plans) or (not self.existing_state_exists) or self.existing_state_changed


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

    # 確保聯盟預設 R1 規則集已存在且含完整 R1 參數（驗收條件 #12）
    default_ruleset: LifeRuleset = current_r1_ruleset(db, league_id, now=ts)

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
        if char.status == "active":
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
                    LifeCharacter.status == "active",
                )
                .order_by(LifeCharacter.id.asc())
            ).scalars().all()
        )
    else:
        raise DataIncompleteError("unknown_event_type")

    # 2. 預載快照、既有狀態、既有卡片、最新批次與分批聚合資料（全為批次查詢）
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
        # 依驗收條件 #12：重播已有批次的角色沿用該批次綁定的 ruleset，新角色採用目前生效 R1 規則集
        active_batch_ids = [st.active_batch_id for st in existing_states.values()]
        batch_ruleset_id_by_bid: dict[int, int] = {}
        if active_batch_ids:
            for bid, rsid in db.execute(
                select(LifeBatch.id, LifeBatch.ruleset_id).where(
                    LifeBatch.league_id == league_id,
                    LifeBatch.id.in_(active_batch_ids),
                )
            ).all():
                batch_ruleset_id_by_bid[int(bid)] = int(rsid)

        bound_ruleset_ids = {default_ruleset.id} | set(batch_ruleset_id_by_bid.values())
        rulesets_by_id: dict[int, LifeRuleset] = {default_ruleset.id: default_ruleset}
        extra_rs_ids = sorted(bound_ruleset_ids - {default_ruleset.id})
        if extra_rs_ids:
            for rs_obj in db.execute(
                select(LifeRuleset).where(
                    LifeRuleset.league_id == league_id,
                    LifeRuleset.id.in_(extra_rs_ids),
                )
            ).scalars().all():
                rulesets_by_id[rs_obj.id] = rs_obj

        ruleset_by_cid: dict[int, LifeRuleset] = {}
        for c in characters:
            ex_st = existing_states.get(c.id)
            bound_rs_id = (
                batch_ruleset_id_by_bid.get(ex_st.active_batch_id)
                if ex_st is not None
                else None
            )
            ruleset_by_cid[c.id] = (
                rulesets_by_id[bound_rs_id]
                if bound_rs_id is not None and bound_rs_id in rulesets_by_id
                else default_ruleset
            )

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

        # 以完整比賽日分批聚合整季，依各規則集能力開關分組共用聚合結果
        chars_by_ruleset_id: dict[int, list[LifeCharacter]] = defaultdict(list)
        for c in characters:
            chars_by_ruleset_id[ruleset_by_cid[c.id].id].append(c)

        records_by_pid: dict[int, list[PlayerGameAggregate]] = {}
        for rs_id, rs_chars in chars_by_ruleset_id.items():
            rs_obj = rulesets_by_id[rs_id]
            rs_caps = LeagueCapabilities.from_mapping(rs_obj.capabilities)
            part = _aggregate_season_batched(
                db,
                league_id=league_id,
                season_id=season_id,
                capabilities=rs_caps,
                target_player_ids=[c.player_id for c in rs_chars],
                batch_games=max_batch,
            )
            records_by_pid.update(part)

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

        # 3. 逐角色純記憶體重播整季並計算雜湊差異
        for char in characters:
            char_ruleset = ruleset_by_cid[char.id]
            char_params = R1Params.from_json_dict(char_ruleset.params)
            snap = snapshots_by_cid[char.id]
            player_recs = records_by_pid.get(char.player_id, [])
            rec_by_gid = {r.game_id: r for r in player_recs}

            sim: CharacterSeasonSimulation = simulate_character_season(
                snap,
                player_recs,
                params=char_params,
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
                    ruleset_id=char_ruleset.id,
                )
                ex = existing_cards.get(g_res.game_id)
                if ex is not None and ex.result_hash == r_hash:
                    continue

                card_plans.append(
                    _CardUpdatePlan(
                        game_id=g_res.game_id,
                        data_version=g_res.data_version,
                        state="ready",
                        counts_for_growth=g_res.counts_for_growth,
                        skip_growth_reason=skip_reason,
                        stat_snapshot=stat_snap,
                        before_attrs=before_attrs,
                        after_attrs=after_attrs,
                        detail=detail_json,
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

                if g_obj.status == "void":
                    new_state = "cancelled"
                    skip_reason = "game_void"
                elif g_obj.status != "final":
                    new_state = "revising"
                    skip_reason = "game_reopened"
                else:
                    new_state = "cancelled"
                    skip_reason = "removed_from_game"

                empty_detail = {
                    "game_id": g_obj.id,
                    "game_status": g_obj.status,
                    "ruleset_code": char_params.ruleset_code,
                    "params_version": char_params.params_version,
                    "counts_for_growth": False,
                    "skip_growth_reason": skip_reason,
                }
                r_hash = _compute_result_hash(
                    state=new_state,
                    data_version=g_obj.data_version,
                    counts_for_growth=False,
                    skip_growth_reason=skip_reason,
                    stat_snapshot=ex_card.stat_snapshot,
                    before_attrs=cur_attrs_dict,
                    after_attrs=cur_attrs_dict,
                    detail=empty_detail,
                    ruleset_id=char_ruleset.id,
                )
                if ex_card.result_hash == r_hash:
                    continue

                card_plans.append(
                    _CardUpdatePlan(
                        game_id=old_gid,
                        data_version=g_obj.data_version,
                        state=new_state,
                        counts_for_growth=False,
                        skip_growth_reason=skip_reason,
                        stat_snapshot=ex_card.stat_snapshot,
                        before_attrs=cur_attrs_dict,
                        after_attrs=cur_attrs_dict,
                        detail=empty_detail,
                        result_hash=r_hash,
                        event_specs=[],
                        existing_card_id=ex_card.id,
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
                    ruleset_id=char_ruleset.id,
                    params_version=char_params.params_version,
                    start_char_version=char.version,
                    start_latest_batch_id=latest_batch_by_cid.get(char.id),
                    existing_state_exists=(ex_st is not None),
                    existing_state_changed=state_changed,
                    current_attributes=cur_attrs_dict,
                    season_peaks=peaks_dict,
                    card_plans=card_plans,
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
        latest_now_by_cid = {
            int(cid): int(bid)
            for cid, bid in db.execute(
                select(LifeBatch.character_id, func.max(LifeBatch.id))
                .where(
                    LifeBatch.league_id == league_id,
                    LifeBatch.character_id.in_([p.character.id for p in changed_plans]),
                )
                .group_by(LifeBatch.character_id)
            ).all()
            if bid is not None
        }
        for plan in changed_plans:
            fresh_char = locked_chars.get(plan.character.id)
            if (
                fresh_char is None
                or fresh_char.version != plan.start_char_version
                or latest_now_by_cid.get(plan.character.id) != plan.start_latest_batch_id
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
                    ruleset_id=plan.ruleset_id,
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
                ruleset_id=plan.ruleset_id,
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

        # 6d. 收集全部新事件、新增卡片、既有卡片更新與角色狀態更新
        event_rows_to_insert: list[dict[str, Any]] = []
        new_card_rows_to_insert: list[dict[str, Any]] = []
        new_state_rows_to_insert: list[dict[str, Any]] = []

        for plan in changed_plans:
            char = locked_chars[plan.character.id]
            new_batch = new_batch_by_cid[char.id]
            existing_cards = existing_cards_by_cid[char.id]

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
                            "params_version": plan.params_version,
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
                    ex_card_row.result_hash = cp.result_hash
                    ex_card_row.batch_id = new_batch.id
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
                            "result_hash": cp.result_hash,
                            "batch_id": new_batch.id,
                            "pinned": False,
                            "seen_at": None,
                            "created_at": ts,
                            "updated_at": ts,
                        }
                    )
                cards_written += 1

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
        if new_state_rows_to_insert:
            db.execute(insert(LifeCharacterState), new_state_rows_to_insert)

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
