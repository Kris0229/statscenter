"""野球人生封季檢查與封季交易核心邏輯（BL14a，設計 §12.1、§12.5）。

固定查詢次數 O(1) 檢查封季條件，並以交易級 advisory lock ＋ 行鎖
確保「並發封季只成功一次」且「封季與定稿／重開／結算／創角並發時結果完全一致」。
回應與稽核僅含識別碼、狀態、原因碼、時間與計數，不含任何球員私人資料。
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, aliased

from app.life.models import (
    LifeAudit,
    LifeCharacter,
    LifeCharacterState,
    LifeGameSource,
    LifeJob,
    LifeSeasonClosure,
)
from app.life.settlement import compute_game_fingerprint
from app.models.game import Game
from app.models.roster import Season, Team

CLOSE_BLOCKER_CODES = (
    "reopened_games",
    "open_jobs",
    "unsettled_final_games",
    "lagging_characters",
)
CLOSE_EXCEPTION_CODES = (
    "unfinished_games",
    "failed_jobs",
    "needs_review_jobs",
    "draft_characters",
)
_UNFINISHED_GAME_STATUSES = frozenset({"scheduled", "in_progress", "postponed"})
_MAX_SAMPLE_IDS = 50


@dataclass(frozen=True)
class CloseCheckItem:
    code: str
    count: int
    ids: tuple[int, ...]


@dataclass(frozen=True)
class CloseUnfinishedGame:
    """未完成比賽的公開賽程摘要（不含任何球員或私人資料）。"""

    game_id: int
    game_date: str
    home_team_name: str
    away_team_name: str
    status: str
    data_version: int = 0


@dataclass(frozen=True)
class SeasonCloseCheck:
    season_id: int
    season_name: str
    season_year: int
    already_closed: bool
    closed_at: datetime | None
    closed_reason: str | None
    character_counts: dict[str, int]
    blockers: tuple[CloseCheckItem, ...]
    exceptions: tuple[CloseCheckItem, ...]
    unfinished_games: tuple[CloseUnfinishedGame, ...] = ()

    @property
    def can_close(self) -> bool:
        return (not self.already_closed) and (len(self.blockers) == 0)

    def exception_signature(self) -> set[tuple[str, int]]:
        return {(item.code, item.count) for item in self.exceptions}


def season_close_lock_key(league_id: int, season_id: int) -> str:
    return f"life_season_close:{league_id}:{season_id}"


def get_season_closure(db: Session, *, league_id: int, season_id: int) -> LifeSeasonClosure | None:
    return db.execute(
        select(LifeSeasonClosure).where(
            LifeSeasonClosure.league_id == league_id,
            LifeSeasonClosure.season_id == season_id,
        )
    ).scalar_one_or_none()


def compute_close_request_fingerprint(
    *,
    season_id: int,
    reason: str,
    accepted_exceptions: list[dict[str, Any]],
) -> str:
    normalized = sorted(
        ((str(e["code"]), int(e["count"])) for e in accepted_exceptions),
        key=lambda x: x[0],
    )
    payload = {
        "season_id": int(season_id),
        "reason": reason.strip(),
        "accepted_exceptions": normalized,
    }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def evaluate_season_close_check(
    db: Session,
    *,
    league_id: int,
    season: Season,
    closure: LifeSeasonClosure | None = None,
) -> SeasonCloseCheck:
    """以固定 3 支批次 SQL 查詢計算封季前檢查（不隨場次或角色數增加查詢次數）。"""
    if closure is None:
        closure = get_season_closure(db, league_id=league_id, season_id=season.id)

    # 1. 比賽與來源同步狀態（1 支查詢同時算出 reopened、unfinished＋公開賽程隊名、unsettled_final／未掃描之作廢取消場次）
    home_team = aliased(Team)
    away_team = aliased(Team)
    game_rows = db.execute(
        select(Game, LifeGameSource, home_team.name, away_team.name)
        .outerjoin(
            LifeGameSource,
            (LifeGameSource.game_id == Game.id) & (LifeGameSource.league_id == league_id),
        )
        .outerjoin(home_team, (home_team.id == Game.home_team_id) & (home_team.league_id == league_id))
        .outerjoin(away_team, (away_team.id == Game.away_team_id) & (away_team.league_id == league_id))
        .where(Game.league_id == league_id, Game.season_id == season.id)
        .order_by(Game.id.asc())
    ).all()

    reopened_ids: list[int] = []
    unfinished_ids: list[int] = []
    unfinished_details: list[CloseUnfinishedGame] = []
    unsettled_final_ids: list[int] = []
    for g, src, home_name, away_name in game_rows:
        if g.status == "reopened":
            reopened_ids.append(g.id)
        elif g.status in _UNFINISHED_GAME_STATUSES:
            unfinished_ids.append(g.id)
            unfinished_details.append(
                CloseUnfinishedGame(
                    game_id=g.id,
                    game_date=g.game_date.isoformat(),
                    home_team_name=str(home_name or ""),
                    away_team_name=str(away_name or ""),
                    status=str(g.status),
                    data_version=int(g.data_version),
                )
            )
        elif g.status == "final":
            fp = compute_game_fingerprint(g)
            if (
                src is None
                or src.status != "final"
                or src.data_version != g.data_version
                or src.fingerprint != fp
            ):
                unsettled_final_ids.append(g.id)
        elif g.status in ("void", "cancelled"):
            # BL14a 審查細節 1：曾被結算追蹤過（有 life_game_sources）的比賽改作廢／取消但尚未掃描同步時，亦須擋住封季
            if src is not None:
                fp = compute_game_fingerprint(g)
                if (
                    src.status != g.status
                    or src.data_version != g.data_version
                    or src.fingerprint != fp
                ):
                    unsettled_final_ids.append(g.id)

    unfinished_details.sort(key=lambda u: (u.game_date, u.game_id))

    # 2. 本季相關工作狀態（1 支查詢同時算出 open、failed、needs_review）
    job_season_expr = func.coalesce(LifeJob.season_id, Game.season_id, LifeCharacter.season_id)
    job_rows = db.execute(
        select(LifeJob.id, LifeJob.state)
        .outerjoin(Game, (Game.id == LifeJob.game_id) & (Game.league_id == league_id))
        .outerjoin(
            LifeCharacter,
            (LifeCharacter.id == LifeJob.character_id) & (LifeCharacter.league_id == league_id),
        )
        .where(
            LifeJob.league_id == league_id,
            LifeJob.state.in_(("pending", "running", "failed", "needs_review")),
            job_season_expr == season.id,
        )
        .order_by(LifeJob.id.asc())
    ).all()

    open_job_ids: list[int] = []
    failed_job_ids: list[int] = []
    needs_review_job_ids: list[int] = []
    for jid, jstate in job_rows:
        if jstate in ("pending", "running"):
            open_job_ids.append(int(jid))
        elif jstate == "failed":
            failed_job_ids.append(int(jid))
        elif jstate == "needs_review":
            needs_review_job_ids.append(int(jid))

    # 3. 本季角色與結算落後狀態（1 支查詢同時算出 character_counts、draft、lagging）
    char_rows = db.execute(
        select(
            LifeCharacter.id,
            LifeCharacter.status,
            LifeCharacter.version,
            LifeCharacter.activated_at,
            LifeCharacterState.last_character_version,
        )
        .outerjoin(
            LifeCharacterState,
            (LifeCharacterState.character_id == LifeCharacter.id)
            & (LifeCharacterState.league_id == league_id),
        )
        .where(
            LifeCharacter.league_id == league_id,
            LifeCharacter.season_id == season.id,
        )
        .order_by(LifeCharacter.id.asc())
    ).all()

    counts = {"active": 0, "draft": 0, "archived": 0}
    draft_ids: list[int] = []
    lagging_char_ids: list[int] = []
    for cid, cstatus, cver, activated_at, st_ver in char_rows:
        if cstatus in counts:
            counts[cstatus] += 1
        if cstatus == "draft":
            draft_ids.append(int(cid))
        elif cstatus == "active" and activated_at is not None:
            if st_ver is None or int(st_ver) < int(cver):
                lagging_char_ids.append(int(cid))

    blockers: list[CloseCheckItem] = []
    if reopened_ids:
        blockers.append(
            CloseCheckItem(code="reopened_games", count=len(reopened_ids), ids=tuple(reopened_ids[:_MAX_SAMPLE_IDS]))
        )
    if open_job_ids:
        blockers.append(
            CloseCheckItem(code="open_jobs", count=len(open_job_ids), ids=tuple(open_job_ids[:_MAX_SAMPLE_IDS]))
        )
    if unsettled_final_ids:
        blockers.append(
            CloseCheckItem(
                code="unsettled_final_games",
                count=len(unsettled_final_ids),
                ids=tuple(unsettled_final_ids[:_MAX_SAMPLE_IDS]),
            )
        )
    if lagging_char_ids:
        blockers.append(
            CloseCheckItem(
                code="lagging_characters",
                count=len(lagging_char_ids),
                ids=tuple(lagging_char_ids[:_MAX_SAMPLE_IDS]),
            )
        )

    exceptions: list[CloseCheckItem] = []
    if unfinished_ids:
        exceptions.append(
            CloseCheckItem(
                code="unfinished_games",
                count=len(unfinished_ids),
                ids=tuple(unfinished_ids[:_MAX_SAMPLE_IDS]),
            )
        )
    if failed_job_ids:
        exceptions.append(
            CloseCheckItem(
                code="failed_jobs",
                count=len(failed_job_ids),
                ids=tuple(failed_job_ids[:_MAX_SAMPLE_IDS]),
            )
        )
    if needs_review_job_ids:
        exceptions.append(
            CloseCheckItem(
                code="needs_review_jobs",
                count=len(needs_review_job_ids),
                ids=tuple(needs_review_job_ids[:_MAX_SAMPLE_IDS]),
            )
        )
    if draft_ids:
        exceptions.append(
            CloseCheckItem(
                code="draft_characters",
                count=len(draft_ids),
                ids=tuple(draft_ids[:_MAX_SAMPLE_IDS]),
            )
        )

    return SeasonCloseCheck(
        season_id=season.id,
        season_name=season.name,
        season_year=season.year,
        already_closed=closure is not None,
        closed_at=closure.closed_at if closure is not None else None,
        closed_reason=closure.reason if closure is not None else None,
        character_counts=counts,
        blockers=tuple(blockers),
        exceptions=tuple(exceptions),
        unfinished_games=tuple(unfinished_details[:_MAX_SAMPLE_IDS]),
    )


def lock_season_for_close(db: Session, *, league_id: int, season_id: int) -> None:
    """鎖定本季比賽（FOR SHARE）、本季未完成工作與角色（FOR UPDATE），與定稿／重開／結算嚴格串行。"""
    db.execute(
        select(Game.id)
        .where(Game.league_id == league_id, Game.season_id == season_id)
        .order_by(Game.id.asc())
        .with_for_update(read=True)  # PostgreSQL FOR SHARE：擋住並發 reopen/finalize 修改，不與只讀衝突
    ).all()
    db.execute(
        select(LifeCharacter.id)
        .where(LifeCharacter.league_id == league_id, LifeCharacter.season_id == season_id)
        .order_by(LifeCharacter.id.asc())
        .with_for_update()
    ).all()


def execute_season_close(
    db: Session,
    *,
    league_id: int,
    season: Season,
    actor_id: int,
    reason: str,
    accepted_exceptions: list[dict[str, Any]],
    idempotency_key: str,
    request_fingerprint: str,
    check: SeasonCloseCheck,
    now: datetime | None = None,
) -> LifeSeasonClosure:
    """在已持鎖且通過檢查的交易內寫入封季紀錄、封存該季角色、排入結算報告工作與稽核。"""
    ts = now or datetime.now(timezone.utc)
    confirmed_count = check.character_counts["active"] + check.character_counts["archived"]
    draft_count = check.character_counts["draft"]

    # 1. 將本季所有 active 與 draft 角色轉為 archived（保留草稿 activated_at=NULL 以區分未確認草稿）
    db.execute(
        update(LifeCharacter)
        .where(
            LifeCharacter.league_id == league_id,
            LifeCharacter.season_id == season.id,
            LifeCharacter.status.in_(("active", "draft")),
        )
        .values(status="archived", updated_at=ts)
    )

    # 2. 寫入封季紀錄
    normalized_ex = sorted(
        [{"code": str(e["code"]), "count": int(e["count"])} for e in accepted_exceptions],
        key=lambda x: x["code"],
    )
    closure = LifeSeasonClosure(
        league_id=league_id,
        season_id=season.id,
        closed_at=ts,
        closed_by=actor_id,
        reason=reason,
        accepted_exceptions=normalized_ex,
        idempotency_key=idempotency_key,
        request_fingerprint=request_fingerprint,
        character_count=confirmed_count,
        archived_draft_count=draft_count,
        created_at=ts,
    )
    db.add(closure)
    db.flush()

    # 3. 排入本季 reconcile 工作，讓結算程序將未結算挑戰轉 archived 並產出各角色 v1 年度球探報告
    db.execute(
        pg_insert(LifeJob)
        .values(
            league_id=league_id,
            season_id=season.id,
            event_type="reconcile",
            game_id=None,
            character_id=None,
            data_version=0,
            source_fingerprint=f"season_close:{season.id}",
            state="pending",
            attempts=0,
            next_run_at=ts,
            created_at=ts,
            updated_at=ts,
        )
        .on_conflict_do_nothing()
    )

    # 4. 寫稽核（僅含識別碼、原因與計數，不含私人內容）
    db.add(
        LifeAudit(
            league_id=league_id,
            actor_id=actor_id,
            action="close_season",
            entity="life_season_closure",
            entity_id=closure.id,
            reason=reason,
            before={"closed": False, "season_id": season.id},
            after={
                "closed": True,
                "season_id": season.id,
                "character_count": confirmed_count,
                "archived_draft_count": draft_count,
                "accepted_exceptions": normalized_ex,
            },
        )
    )
    db.flush()
    return closure
