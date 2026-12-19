"""野球人生獨立掃描與結算程序進入點（BL10，設計文件 §7.4）。

用法：
  # 跑一輪（掃描 + 逐筆消化所有到期工作後退出）
  python -m app.life.worker --once

  # 循環模式（每隔 LIFE_WORKER_POLL_SECONDS 秒掃描並處理到期工作，收 SIGINT/SIGTERM 優雅停止）
  python -m app.life.worker

本程序絕不在 FastAPI 網頁程序內啟動；全域開關 LIFE_ENABLED 關閉時啟動後不做任何事。
"""
from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.session import SessionLocal
from app.life.admin import log_worker_cycle
from app.life.settlement import (
    JobExecutionResult,
    ScanSummary,
    apply_local_lock_timeout,
    claim_next_job,
    eligible_league_ids,
    execute_claimed_job,
    is_lock_timeout_error,
    sanitize_error_code,
    scan_pending_work,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class WorkerCycleSummary:
    global_enabled: bool
    scan: ScanSummary | None
    results: tuple[JobExecutionResult, ...]


def run_worker_once_in_session(
    db: Session,
    *,
    now: datetime | None = None,
    max_jobs: int = 1000,
    reconcile_interval_seconds: int | None = None,
    lease_seconds: int | None = None,
    batch_games: int | None = None,
    lock_timeout_ms: int | None = None,
    before_commit_hook: Callable[[Session, Any], None] | None = None,
    commit_each_step: bool = False,
) -> WorkerCycleSummary:
    """在單一既有 Session 內執行一輪掃描與消化到期工作（便於單元測試與單連線呼叫）。

    - 全域開關 LIFE_ENABLED 關閉時不做任何查詢與寫入，直接回傳。
    - 一次只處理一筆工作；單筆工作失敗會記錄為 pending(retry)／failed／needs_review，
      絕不阻擋同輪其餘工作。
    """
    if not get_settings().LIFE_ENABLED:
        return WorkerCycleSummary(global_enabled=False, scan=None, results=())

    scan = scan_pending_work(
        db,
        now=now,
        reconcile_interval_seconds=reconcile_interval_seconds,
        lock_timeout_ms=lock_timeout_ms,
    )
    if commit_each_step:
        db.commit()

    results: list[JobExecutionResult] = []
    # 本輪同一筆工作若被重新排成立刻到期（例如過期放棄重排），避免單輪內無窮迴圈
    stale_seen_ids: set[int] = set()

    for _ in range(max_jobs):
        leagues = eligible_league_ids(db)
        if not leagues:
            break
        job = claim_next_job(
            db,
            now=now,
            lease_seconds=lease_seconds,
            eligible_leagues=leagues,
            lock_timeout_ms=lock_timeout_ms,
        )
        if job is None:
            break
        if commit_each_step:
            db.commit()

        res = execute_claimed_job(
            db,
            job,
            now=now,
            batch_games=batch_games,
            before_commit_hook=before_commit_hook,
            lock_timeout_ms=lock_timeout_ms,
        )
        if commit_each_step:
            db.commit()
        results.append(res)

        if res.outcome == "discarded_stale":
            if res.job_id in stale_seen_ids:
                break
            stale_seen_ids.add(res.job_id)

    return WorkerCycleSummary(global_enabled=True, scan=scan, results=tuple(results))


def run_worker_once(
    session_factory: Callable[[], Session] = SessionLocal,
    *,
    now: datetime | None = None,
    max_jobs: int = 1000,
    reconcile_interval_seconds: int | None = None,
    lease_seconds: int | None = None,
    batch_games: int | None = None,
    lock_timeout_ms: int | None = None,
    before_commit_hook: Callable[[Session, Any], None] | None = None,
) -> WorkerCycleSummary:
    """正式程序與多連線測試用的一輪執行入口：每筆工作於獨立交易提交，互不干擾。

    所有連線均套用 lock_timeout；掃描或領取遭遇鎖逾時／暫時性 DB 錯誤時回滾並結束本輪，
    待下輪輪詢重試，絕不無限等待。
    """
    if not get_settings().LIFE_ENABLED:
        return WorkerCycleSummary(global_enabled=False, scan=None, results=())

    scan: ScanSummary | None = None
    with session_factory() as db:
        try:
            scan = scan_pending_work(
                db,
                now=now,
                reconcile_interval_seconds=reconcile_interval_seconds,
                lock_timeout_ms=lock_timeout_ms,
            )
            db.commit()
        except OperationalError as exc:
            db.rollback()
            err_code = "db_lock_timeout" if is_lock_timeout_error(exc) else "transient_db_error"
            logger.warning("life worker scan aborted (%s); will retry next cycle.", err_code)
            return WorkerCycleSummary(global_enabled=True, scan=None, results=())
        except IntegrityError:
            db.rollback()
            logger.warning("life worker scan conflict (scan_unique_conflict); skipping this scan.")
            return WorkerCycleSummary(global_enabled=True, scan=None, results=())

    results: list[JobExecutionResult] = []
    stale_seen_ids: set[int] = set()

    for _ in range(max_jobs):
        # 領取並提交租約，使並發 worker 立即看到 running 與 lease_until
        job_id: int | None = None
        job_cls: type[Any] | None = None
        with session_factory() as db:
            try:
                job = claim_next_job(
                    db,
                    now=now,
                    lease_seconds=lease_seconds,
                    lock_timeout_ms=lock_timeout_ms,
                )
                if job is None:
                    break
                job_id = job.id
                job_cls = type(job)
                db.commit()
            except OperationalError as exc:
                db.rollback()
                err_code = "db_lock_timeout" if is_lock_timeout_error(exc) else "transient_db_error"
                logger.warning("life worker claim aborted (%s); will retry next cycle.", err_code)
                break

        # 於獨立交易執行該筆工作
        assert job_id is not None and job_cls is not None
        with session_factory() as db:
            try:
                apply_local_lock_timeout(db, lock_timeout_ms)
                claimed = db.get(job_cls, job_id)
                if claimed is None:
                    break
                res = execute_claimed_job(
                    db,
                    claimed,
                    now=now,
                    batch_games=batch_games,
                    before_commit_hook=before_commit_hook,
                    lock_timeout_ms=lock_timeout_ms,
                )
                db.commit()
            except OperationalError as exc:
                db.rollback()
                err_code = "db_lock_timeout" if is_lock_timeout_error(exc) else "transient_db_error"
                logger.warning("life worker execute commit aborted (%s); will retry next cycle.", err_code)
                break
            except IntegrityError:
                db.rollback()
                logger.warning("life worker execute commit conflict (execute_unique_conflict); will retry next cycle.")
                break
        results.append(res)

        if res.outcome == "discarded_stale":
            if res.job_id in stale_seen_ids:
                break
            stale_seen_ids.add(res.job_id)

    return WorkerCycleSummary(global_enabled=True, scan=scan, results=tuple(results))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="野球人生獨立掃描與結算程序（BL10）")
    parser.add_argument("--once", action="store_true", help="執行一輪掃描與結算後結束")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

    settings = get_settings()
    if not settings.LIFE_ENABLED:
        logger.info("LIFE_ENABLED is false; worker idle and exiting.")
        return 0

    if args.once:
        try:
            summary = run_worker_once()
        except Exception as exc:
            err_code = sanitize_error_code(type(exc).__name__)
            logger.error("life worker --once failed (%s)", err_code)
            sys.stderr.write(f"life worker --once failed: {err_code}\n")
            return 1
        log_worker_cycle(summary, SessionLocal)  # BL15：每輪一行結構化摘要（設計 §10.3）
        logger.info(
            "life worker --once finished: leagues=%s jobs=%d",
            summary.scan.eligible_leagues if summary.scan else (),
            len(summary.results),
        )
        return 0

    stopping = False

    def _stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, _stop)
    signal.signal(signal.SIGTERM, _stop)

    poll_sec = max(1, settings.LIFE_WORKER_POLL_SECONDS)
    logger.info("life worker loop started (poll=%ss)", poll_sec)
    while not stopping:
        try:
            if not get_settings().LIFE_ENABLED:
                logger.info("LIFE_ENABLED turned false; worker exiting.")
                break
            summary = run_worker_once()
            log_worker_cycle(summary, SessionLocal)  # BL15：每輪一行結構化摘要（設計 §10.3）
            if summary.results:
                logger.info(
                    "life worker cycle processed %d job(s): %s",
                    len(summary.results),
                    [(r.job_id, r.event_type, r.outcome) for r in summary.results],
                )
        except Exception as exc:
            err_code = sanitize_error_code(type(exc).__name__)
            logger.error("life worker cycle failed (%s); continuing next cycle.", err_code)
        if not stopping:
            time.sleep(poll_sec)

    logger.info("life worker stopped cleanly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
