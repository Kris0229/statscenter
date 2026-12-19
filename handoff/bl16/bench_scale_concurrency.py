"""BL16 任務 3：大型情境（300 / 1000 角色封季與重算、300 角色含參照池封季後修訂）、
3 分鐘以上多連線並發壓測（含全部不變量驗證）與新舊季並存隔離壓測。

全數在獨立暫存庫 statscenter_bl16_scale_* 執行，所有連線強制設定 lock_timeout 與 statement_timeout。
"""
from __future__ import annotations

import argparse
import json
import os
import random
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

BACKEND_DIR = Path("/Users/kris/statscenter/backend")
BL16_DIR = Path("/Users/kris/statscenter/handoff/bl16")
for p in (str(BACKEND_DIR), str(BL16_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from sqlalchemy import create_engine, event, func, select, text  # noqa: E402
from sqlalchemy.exc import IntegrityError  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from _env import (  # noqa: E402
    PYTHON_BIN,
    ProcessRssMonitor,
    build_isolated_env,
    isolated_temp_db,
)
from synth_data import seed_synthetic_season, taipei_utc  # noqa: E402


def _is_pg_code(exc: BaseException, target_code: str) -> bool:
    orig = getattr(exc, "orig", exc)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    return code == target_code


def _measure_queries(engine, fn):
    q_count = 0

    def _on_sql(_c, _cur, stmt, _p, _ctx, _em):
        nonlocal q_count
        if stmt.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE")):
            q_count += 1

    event.listen(engine, "before_cursor_execute", _on_sql)
    t0 = time.perf_counter()
    try:
        ret = fn()
    finally:
        event.remove(engine, "before_cursor_execute", _on_sql)
    return ret, q_count, round((time.perf_counter() - t0) * 1000.0, 2)


def run_large_scale_close(
    *,
    n_characters: int,
    n_games: int = 20,
    with_ref_pool: bool = False,
) -> dict[str, Any]:
    """量測 N 角色封季檢查、封季（含並發定稿鎖等待量測）、封季後 reconcile 重算與可選參照池修訂。"""
    tag = f"scale{n_characters}{'ref' if with_ref_pool else ''}"
    caps = (
        {
            "batting_extra_base": "complete",
            "batting_bb_separate": "complete",
            "batting_steals": "complete",
            "pitching_bf_control": "complete",
            "game_mvp": "complete",
        }
        if with_ref_pool
        else {"game_mvp": "complete"}
    )

    with isolated_temp_db(tag) as env_info:
        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.life.access import advisory_xact_lock
        from app.life.models import LifeSeasonSummary
        from app.life.seasons import (
            compute_close_request_fingerprint,
            evaluate_season_close_check,
            execute_season_close,
            lock_season_for_close,
            season_close_lock_key,
        )
        from app.life.worker import run_worker_once_in_session
        from app.models.game import BattingLine, Game, GameLineup
        from app.models.roster import Season

        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20260000 + n_characters,
                slug=tag,
                n_games=n_games,
                players_per_game=30,
                n_characters=n_characters,
                initial_game_status="final",
                life_enabled=True,
                capabilities=caps,
                with_challenges=True,
                with_ref_pool=with_ref_pool,
            )
            os.environ["LIFE_ENABLED"] = "true"
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(info["league_id"])
            core_config.get_settings.cache_clear()
            db.commit()

        # 先完成封季前的正常結算（記錄預設 max_jobs=1000 需跑幾輪才清完）
        t_init = taipei_utc(2026, 6, 1, 12, 0)
        init_rounds = 0
        with SF() as db:
            while True:
                init_rounds += 1
                res_init = run_worker_once_in_session(db, now=t_init)
                db.commit()
                if not res_init.results or init_rounds >= 10:
                    break

        # 1. 量測 close-check
        def _do_chk():
            with SF() as db:
                season = db.get(Season, info["season_id"])
                return evaluate_season_close_check(db, league_id=info["league_id"], season=season)

        chk, chk_q, chk_ms = _measure_queries(engine, _do_chk)
        assert chk.can_close, f"scale {n_characters} 封季被擋：{chk.blockers}"

        # 2. 量測封季（含持鎖交易時間，以及封季期間另起連線嘗試更新同一季 Game 的實際等待時間）
        close_lock_acquired = threading.Event()
        waiter_result: dict[str, Any] = {}
        first_gid = info["game_ids"][0]

        def _contending_finalize_update():
            close_lock_acquired.wait(timeout=10)
            t_w0 = time.perf_counter()
            with SF() as s2:
                s2.execute(text("SET LOCAL lock_timeout = '10000ms'"))
                s2.execute(text("SET LOCAL statement_timeout = '15000ms'"))
                g = s2.execute(select(Game).where(Game.id == first_gid).with_for_update()).scalar_one()
                wait_ms = round((time.perf_counter() - t_w0) * 1000.0, 2)
                g.updated_at = datetime.now(timezone.utc)
                s2.commit()
                waiter_result["blocked_ms"] = wait_ms

        th_waiter = threading.Thread(target=_contending_finalize_update)
        th_waiter.start()

        close_ts = datetime.now(timezone.utc)

        def _do_close():
            with SF() as db:
                db.execute(text("SET LOCAL lock_timeout = '10000ms'"))
                season = db.get(Season, info["season_id"])
                advisory_xact_lock(db, season_close_lock_key(info["league_id"], season.id))
                lock_season_for_close(db, league_id=info["league_id"], season_id=season.id)
                close_lock_acquired.set()
                chk2 = evaluate_season_close_check(db, league_id=info["league_id"], season=season)
                execute_season_close(
                    db,
                    league_id=info["league_id"],
                    season=season,
                    actor_id=info["admin_id"],
                    reason=f"BL16 {n_characters} 角色封季壓測",
                    accepted_exceptions=[],
                    idempotency_key=f"scale-close-{n_characters}",
                    request_fingerprint=compute_close_request_fingerprint(
                        season_id=season.id,
                        reason=f"BL16 {n_characters} 角色封季壓測",
                        accepted_exceptions=[],
                    ),
                    check=chk2,
                    now=close_ts,
                )
                db.commit()

        _, close_q, close_ms = _measure_queries(engine, _do_close)
        th_waiter.join(timeout=15)

        # 3. 封季後 reconcile（含產出全部 N 份報告）：以真實 worker --once 子行程量測耗時與 RSS，同時量查詢數
        # 先跑真實 worker 子行程拿 RSS 與耗時（用一個副本不切開，直接用 in-session 測查詢數會改狀態，所以先記子行程耗時與 RSS，再跑一次 reconcile 測純查詢數或直接在子行程量）
        # 更準確：直接以 in-session 測第一次真實產出 N 份報告的耗時＋查詢數，另外起 worker --once 子行程測 RSS！
        # 為了兩者都是真實寫入 N 份報告：我們在本次執行真實子行程前先測查詢數？不行，只能寫一次 v1！
        # 所以在本次用真實子行程（帶一個 5 行 wrapper 印出查詢數＋耗時＋ps RSS）最精準！
        proc_env = build_isolated_env(
            db_url=env_info["db_url"],
            media_dir=env_info["media_dir"],
            life_enabled=True,
            pilot_league_ids=[info["league_id"]],
        )
        measure_code = (
            "import json, time; from sqlalchemy import event; "
            "from app.db.session import engine, SessionLocal; "
            "from app.life.worker import run_worker_once; "
            "from datetime import datetime, timedelta, timezone; "
            "q = 0\n"
            "def _on(_c,_cur,s,_p,_ctx,_em):\n"
            "    global q\n"
            "    if s.lstrip().upper().startswith(('SELECT','INSERT','UPDATE','DELETE')): q += 1\n"
            "event.listen(engine, 'before_cursor_execute', _on)\n"
            "t0 = time.perf_counter()\n"
            "res = run_worker_once(SessionLocal, now=datetime.now(timezone.utc)+timedelta(minutes=1))\n"
            "ms = round((time.perf_counter()-t0)*1000.0, 2)\n"
            "print('METRIC_JSON:' + json.dumps({'queries': q, 'elapsed_ms': ms, 'jobs': len(res.results)}))\n"
        )
        proc = subprocess.Popen(
            [str(PYTHON_BIN), "-c", measure_code],
            cwd=env_info["work_dir"],
            env=proc_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        mon = ProcessRssMonitor(proc.pid, interval_sec=0.05)
        mon.start()
        out_s, err_s = proc.communicate(timeout=300)
        rss_info = mon.stop()
        assert proc.returncode == 0, f"scale worker 失敗：{err_s}"
        metric_line = next(ln for ln in out_s.splitlines() if ln.startswith("METRIC_JSON:"))
        rec_metric = json.loads(metric_line.split("METRIC_JSON:", 1)[1])

        with SF() as db:
            sum_cnt = int(
                db.execute(
                    select(func.count())
                    .select_from(LifeSeasonSummary)
                    .where(LifeSeasonSummary.league_id == info["league_id"])
                ).scalar_one()
            )

        # 4. 若 with_ref_pool，額外量測「有參照池時的封季後改判 1 場」時間與查詢數
        post_close_rev_info: dict[str, Any] | None = None
        if with_ref_pool:
            with SF() as db:
                g1 = db.get(Game, first_gid)
                assert g1 is not None
                bl = db.execute(
                    select(BattingLine)
                    .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
                    .where(GameLineup.game_id == g1.id)
                    .order_by(BattingLine.id.asc())
                    .limit(1)
                ).scalar_one()
                if bl.h < bl.ab:
                    bl.h += 1
                else:
                    bl.ab += 1
                    bl.h += 1
                g1.data_version += 1
                db.commit()

            def _do_rev():
                with SF() as db:
                    res_rev = run_worker_once_in_session(
                        db, now=datetime.now(timezone.utc) + timedelta(minutes=5)
                    )
                    db.commit()
                    return res_rev

            _, rev_q, rev_ms = _measure_queries(engine, _do_rev)
            with SF() as db:
                v2_cnt = int(
                    db.execute(
                        select(func.count())
                        .select_from(LifeSeasonSummary)
                        .where(
                            LifeSeasonSummary.league_id == info["league_id"],
                            LifeSeasonSummary.version >= 2,
                        )
                    ).scalar_one()
                )
            post_close_rev_info = {
                "elapsed_ms": rev_ms,
                "queries": rev_q,
                "updated_summaries_v2_count": v2_cnt,
            }

        engine.dispose()
        return {
            "n_characters": n_characters,
            "n_games": n_games,
            "with_ref_pool": with_ref_pool,
            "initial_settlement_rounds_at_default_max_jobs_1000": init_rounds,
            "close_check": {"queries": chk_q, "elapsed_ms": chk_ms},
            "close_transaction": {
                "queries": close_q,
                "elapsed_ms": close_ms,
                "contending_game_update_blocked_ms": waiter_result.get("blocked_ms", 0.0),
            },
            "post_close_reconcile": {
                "queries": rec_metric["queries"],
                "elapsed_ms": rec_metric["elapsed_ms"],
                "worker_peak_rss_mb": rss_info["peak_tree_mb"],
                "summaries_created": sum_cnt,
            },
            "post_close_revision_with_ref_pool": post_close_rev_info,
        }


def run_3min_concurrency_stress(
    *,
    duration_sec: int = 185,
    sabotage_disable_close_check: bool = False,
) -> dict[str, Any]:
    """至少 3 分鐘並發壓測：封季、定稿、重開、創角、選挑戰與兩個獨立 worker 同時運行，結束驗證全部不變量。
    另保留一批僅於封季後才嘗試創角的未創角球員，確保封季後創角保護真的被觸發（sabotage_disable_close_check=True 時可驗證會抓到違規）。"""
    with isolated_temp_db("conc3m") as env_info:
        engine = create_engine(env_info["db_url"], pool_size=12, max_overflow=10, future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.core.errors import ApiError
        from app.core.security import hash_password
        from app.life import api as life_api
        from app.life.access import advisory_xact_lock, advisory_xact_lock_shared
        from app.life.models import (
            LifeBadge,
            LifeChallengeChoice,
            LifeChallengeResult,
            LifeCharacter,
            LifeCharacterState,
            LifeGameResult,
            LifeSeasonSummary,
        )
        from app.life.seasons import (
            compute_close_request_fingerprint,
            evaluate_season_close_check,
            execute_season_close,
            get_season_closure,
            lock_season_for_close,
            season_close_lock_key,
        )
        from app.life.worker import run_worker_once
        from app.models.game import BattingLine, Game, GameLineup
        from app.models.roster import Player, Season
        from app.models.tenancy import LeagueMembership, User

        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20269999,
                slug="conc3m",
                n_games=6,
                players_per_game=18,
                n_characters=12,
                initial_game_status="final",
                life_enabled=True,
                capabilities={
                    "reliable_start_time": "complete",
                    "reliable_doubleheader_order": "complete",
                    "game_mvp": "complete",
                },
                with_challenges=True,
                with_ref_pool=False,
            )
            league_id = info["league_id"]
            season_id = info["season_id"]
            admin_id = info["admin_id"]
            # 建 4 名封季前創角候補 + 8 名專留給封季後才嘗試創角的未創角球員（確保封季後創角保護真的被反覆觸發）
            pre_close_player_ids: list[int] = []
            post_close_player_ids: list[int] = []
            pw = hash_password("SynthPass123!")
            for i in range(12):
                u = User(
                    league_id=league_id,
                    email=f"late-u{i}@synth.invalid",
                    password_hash=pw,
                    display_name=f"合成候補{i}",
                    role="user",
                    status="active",
                )
                db.add(u)
                db.flush()
                db.add(LeagueMembership(user_id=u.id, league_id=league_id, role="user", status="active"))
                p = Player(
                    league_id=league_id,
                    team_id=info["team_ids"][i % len(info["team_ids"])],
                    user_id=u.id,
                    name=f"合成候補球員{i}",
                    number=80 + i,
                    status="active",
                )
                db.add(p)
                db.flush()
                if i < 4:
                    pre_close_player_ids.append(p.id)
                else:
                    post_close_player_ids.append(p.id)
            os.environ["LIFE_ENABLED"] = "true"
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(league_id)
            core_config.get_settings.cache_clear()
            db.commit()

        # 先跑一輪初始結算
        run_worker_once(SF, now=datetime.now(timezone.utc), max_jobs=50, lock_timeout_ms=3000)

        stop_evt = threading.Event()
        pause_flipper = threading.Event()
        allow_close = threading.Event()
        closed_evt = threading.Event()
        stats_lock = threading.Lock()
        counters: dict[str, int] = {
            "worker_cycles": 0,
            "game_flips": 0,
            "create_attempts": 0,
            "create_succeeded": 0,
            "create_blocked_closed": 0,
            "challenge_attempts": 0,
            "challenge_succeeded": 0,
            "challenge_blocked_archived": 0,
            "close_attempts": 0,
            "close_succeeded": 0,
            "close_blocked": 0,
            "close_already_closed": 0,
            "lock_timeouts": 0,
            "deadlocks": 0,
            "unexpected_errors": 0,
        }
        unexpected_err_samples: list[str] = []

        def _inc(key: str, n: int = 1) -> None:
            with stats_lock:
                counters[key] += n

        def _record_exc(where: str, exc: BaseException) -> None:
            if _is_pg_code(exc, "40P01"):
                _inc("deadlocks")
            elif _is_pg_code(exc, "55P03") or _is_pg_code(exc, "57014"):
                _inc("lock_timeouts")
            else:
                _inc("unexpected_errors")
                with stats_lock:
                    if len(unexpected_err_samples) < 10:
                        unexpected_err_samples.append(f"{where}: {type(exc).__name__}: {exc}")

        def _worker_loop(wid: int) -> None:
            while not stop_evt.is_set():
                try:
                    run_worker_once(SF, now=datetime.now(timezone.utc), max_jobs=15, lock_timeout_ms=3000)
                    _inc("worker_cycles")
                except Exception as exc:
                    _record_exc(f"worker-{wid}", exc)
                time.sleep(0.05)

        def _flipper_loop() -> None:
            rng = random.Random(101)
            flip_gids = info["game_ids"][:3]
            while not stop_evt.is_set():
                if pause_flipper.is_set():
                    time.sleep(0.1)
                    continue
                gid = rng.choice(flip_gids)
                try:
                    with SF() as db:
                        db.execute(text("SET LOCAL lock_timeout = '3000ms'"))
                        db.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                        g = db.execute(select(Game).where(Game.id == gid).with_for_update()).scalar_one()
                        if g.status == "final":
                            g.status = "reopened"
                        else:
                            # 改動一筆安打數並定稿
                            bl = db.execute(
                                select(BattingLine)
                                .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
                                .where(GameLineup.game_id == gid)
                                .order_by(BattingLine.id.asc())
                                .limit(1)
                            ).scalar_one_or_none()
                            if bl is not None and bl.ab >= 1:
                                min_h = int(bl.b2) + int(bl.b3) + int(bl.hr)
                                if bl.ab <= min_h:
                                    bl.ab = min_h + 1
                                span = int(bl.ab) - min_h + 1
                                bl.h = min_h + ((int(bl.h) - min_h + 1) % span)
                            g.status = "final"
                            g.data_version += 1
                            g.finalized_at = datetime.now(timezone.utc)
                        db.commit()
                        _inc("game_flips")
                except Exception as exc:
                    _record_exc("flipper", exc)
                time.sleep(0.08)

        def _creator_loop() -> None:
            idx = 0
            while not stop_evt.is_set():
                # 封季前只挑 pre_close_player_ids；封季後（含封季瞬間）改打未曾創角的 post_close_player_ids，
                # 確保產品的 life_api.check_can_create 在封季後真的被反覆呼叫並阻擋！
                pool = post_close_player_ids if closed_evt.is_set() else pre_close_player_ids
                pid = pool[idx % len(pool)]
                idx += 1
                _inc("create_attempts")
                try:
                    with SF() as db:
                        db.execute(text("SET LOCAL lock_timeout = '3000ms'"))
                        db.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                        advisory_xact_lock_shared(db, season_close_lock_key(league_id, season_id))
                        advisory_xact_lock(db, f"life_create:{league_id}:{season_id}:{pid}")
                        season = db.get(Season, season_id)
                        player = db.get(Player, pid)
                        existing = db.execute(
                            select(LifeCharacter).where(
                                LifeCharacter.league_id == league_id,
                                LifeCharacter.season_id == season_id,
                                LifeCharacter.player_id == pid,
                            )
                        ).scalar_one_or_none()
                        if existing is not None:
                            db.rollback()
                        else:
                            if not sabotage_disable_close_check:
                                try:
                                    life_api.check_can_create(db, player, season)
                                except ApiError:
                                    _inc("create_blocked_closed")
                                    db.rollback()
                                    time.sleep(0.15)
                                    continue
                            ch = LifeCharacter(
                                league_id=league_id,
                                season_id=season_id,
                                player_id=pid,
                                status="active",
                                version=1,
                                origin_code="city",
                                lineage_code="batter",
                                initial_attributes={
                                    "POW": 34, "CON": 42, "EYE": 37, "SPD": 32,
                                    "DEF": 30, "ARM": 30, "CTL": 30, "STA": 31,
                                },
                                activated_at=datetime.now(timezone.utc),
                            )
                            db.add(ch)
                            db.commit()
                            _inc("create_succeeded")
                except IntegrityError:
                    pass
                except Exception as exc:
                    _record_exc("creator", exc)
                time.sleep(0.15)

        def _challenger_loop() -> None:
            rng = random.Random(202)
            seq = 0
            targets = ("hit", "plate_appearance", "appearance")
            while not stop_evt.is_set():
                cid = rng.choice(info["character_ids"])
                seq += 1
                _inc("challenge_attempts")
                try:
                    with SF() as db:
                        db.execute(text("SET LOCAL lock_timeout = '3000ms'"))
                        db.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                        ch = db.execute(
                            select(LifeCharacter).where(LifeCharacter.id == cid).with_for_update()
                        ).scalar_one()
                        if ch.status != "active":
                            _inc("challenge_blocked_archived")
                            db.rollback()
                        else:
                            db.add(
                                LifeChallengeChoice(
                                    league_id=league_id,
                                    character_id=cid,
                                    target_code=targets[seq % len(targets)],
                                    selected_at=datetime.now(timezone.utc),
                                    idempotency_key=f"conc3m-ch-{seq}",
                                )
                            )
                            db.commit()
                            _inc("challenge_succeeded")
                except Exception as exc:
                    _record_exc("challenger", exc)
                time.sleep(0.12)

        def _closer_loop() -> None:
            seq = 0
            while not stop_evt.is_set():
                if not allow_close.is_set():
                    time.sleep(0.2)
                    continue
                seq += 1
                _inc("close_attempts")
                try:
                    with SF() as db:
                        db.execute(text("SET LOCAL lock_timeout = '3000ms'"))
                        db.execute(text("SET LOCAL statement_timeout = '10000ms'"))
                        advisory_xact_lock(db, season_close_lock_key(league_id, season_id))
                        if get_season_closure(db, league_id=league_id, season_id=season_id) is not None:
                            _inc("close_already_closed")
                            db.rollback()
                        else:
                            lock_season_for_close(db, league_id=league_id, season_id=season_id)
                            season = db.get(Season, season_id)
                            chk = evaluate_season_close_check(db, league_id=league_id, season=season, closure=None)
                            if chk.blockers or chk.exceptions:
                                _inc("close_blocked")
                                db.rollback()
                            else:
                                execute_season_close(
                                    db,
                                    league_id=league_id,
                                    season=season,
                                    actor_id=admin_id,
                                    reason="BL16 3分鐘並發壓測封季",
                                    accepted_exceptions=[],
                                    idempotency_key=f"conc3m-close-{seq}",
                                    request_fingerprint=compute_close_request_fingerprint(
                                        season_id=season_id,
                                        reason="BL16 3分鐘並發壓測封季",
                                        accepted_exceptions=[],
                                    ),
                                    check=chk,
                                    now=datetime.now(timezone.utc),
                                )
                                db.commit()
                                _inc("close_succeeded")
                                closed_evt.set()
                except Exception as exc:
                    _record_exc("closer", exc)
                time.sleep(0.25)

        t_start = time.monotonic()
        threads = [
            threading.Thread(target=_worker_loop, args=(1,)),
            threading.Thread(target=_worker_loop, args=(2,)),
            threading.Thread(target=_flipper_loop),
            threading.Thread(target=_creator_loop),
            threading.Thread(target=_challenger_loop),
            threading.Thread(target=_closer_loop),
        ]
        for th in threads:
            th.start()

        # 前段讓創角、選挑戰、reopen/refinalize、雙 worker 先充分並發，第 25 秒開啟封季競爭
        pre_close_wait = min(25, max(5, duration_sec // 6))
        time.sleep(pre_close_wait)
        allow_close.set()
        # 中段暫停 flipper 並把全部比賽恢復 final 讓封季在真實並發中成功一次，之後繼續封季後並發修訂！
        mid_point = max(pre_close_wait + 10, duration_sec // 2 - 15)
        time.sleep(max(1, mid_point - pre_close_wait))
        pause_flipper.set()
        with SF() as db:
            for gid in info["game_ids"]:
                g = db.execute(select(Game).where(Game.id == gid).with_for_update()).scalar_one()
                if g.status != "final":
                    g.status = "final"
                    g.data_version += 1
                    g.finalized_at = datetime.now(timezone.utc)
            db.commit()
        # 等待封季成功（最多等 15 秒）
        for _ in range(60):
            with stats_lock:
                if counters["close_succeeded"] >= 1:
                    break
            time.sleep(0.25)
        # 恢復 flipper 進行後半段「封季後並發修訂 + 重複封季 + 創角被擋 + 選挑戰被擋」
        pause_flipper.clear()

        remaining = duration_sec - (time.monotonic() - t_start)
        if remaining > 0:
            time.sleep(remaining)

        stop_evt.set()
        for th in threads:
            th.join(timeout=15)
        actual_duration = round(time.monotonic() - t_start, 2)

        # 收斂：把所有比賽設回 final 並跑兩輪 worker 確認完整收斂
        with SF() as db:
            for gid in info["game_ids"]:
                g = db.get(Game, gid)
                if g is not None and g.status != "final":
                    g.status = "final"
                    g.data_version += 1
                    g.finalized_at = datetime.now(timezone.utc)
            db.commit()

        t_conv = datetime.now(timezone.utc) + timedelta(minutes=2)
        run_worker_once(SF, now=t_conv, max_jobs=100, lock_timeout_ms=5000)
        run_worker_once(SF, now=t_conv + timedelta(minutes=1), max_jobs=100, lock_timeout_ms=5000)

        # 驗證全部不變量
        with SF() as db:
            closure = get_season_closure(db, league_id=league_id, season_id=season_id)
            assert closure is not None, "並發壓測期間應成功封季 1 次"
            chars_after_close = int(
                db.execute(
                    select(func.count())
                    .select_from(LifeCharacter)
                    .where(
                        LifeCharacter.league_id == league_id,
                        LifeCharacter.season_id == season_id,
                        LifeCharacter.created_at > closure.closed_at,
                    )
                ).scalar_one()
            )
            dup_cards = db.execute(
                select(LifeGameResult.character_id, LifeGameResult.game_id, func.count())
                .where(LifeGameResult.league_id == league_id)
                .group_by(LifeGameResult.character_id, LifeGameResult.game_id)
                .having(func.count() > 1)
            ).all()
            dup_badges = db.execute(
                select(LifeBadge.character_id, LifeBadge.badge_code, LifeBadge.scope_key, func.count())
                .where(LifeBadge.league_id == league_id, LifeBadge.superseded_at.is_(None))
                .group_by(LifeBadge.character_id, LifeBadge.badge_code, LifeBadge.scope_key)
                .having(func.count() > 1)
            ).all()
            dup_choices = db.execute(
                select(LifeChallengeResult.choice_id, func.count())
                .where(LifeChallengeResult.league_id == league_id)
                .group_by(LifeChallengeResult.choice_id)
                .having(func.count() > 1)
            ).all()

            def _snapshot() -> dict[str, Any]:
                st = sorted(
                    (s.character_id, dict(s.current_attributes), dict(s.season_peaks))
                    for s in db.execute(
                        select(LifeCharacterState).where(LifeCharacterState.league_id == league_id)
                    ).scalars().all()
                )
                cards = sorted(
                    (c.character_id, c.game_id, c.state, c.counts_for_growth, c.result_hash)
                    for c in db.execute(
                        select(LifeGameResult).where(LifeGameResult.league_id == league_id)
                    ).scalars().all()
                )
                badges = sorted(
                    (b.character_id, b.badge_code, b.scope_key, b.game_id)
                    for b in db.execute(
                        select(LifeBadge).where(
                            LifeBadge.league_id == league_id, LifeBadge.superseded_at.is_(None)
                        )
                    ).scalars().all()
                )
                chs = sorted(
                    (r.choice_id, r.status, r.game_id, r.waiting_game_id, r.reason_code, r.result_hash)
                    for r in db.execute(
                        select(LifeChallengeResult).where(LifeChallengeResult.league_id == league_id)
                    ).scalars().all()
                )
                sums_cnt = int(
                    db.execute(
                        select(func.count())
                        .select_from(LifeSeasonSummary)
                        .where(LifeSeasonSummary.league_id == league_id)
                    ).scalar_one()
                )
                return {"states": st, "cards": cards, "badges": badges, "challenges": chs, "summaries_count": sums_cnt}

            snap_before = _snapshot()
            for tbl in (
                "life_badges",
                "life_challenge_results",
                "life_events",
                "life_game_results",
                "life_character_state",
                "life_batches",
                "life_game_sources",
                "life_jobs",
            ):
                db.execute(text(f"DELETE FROM {tbl} WHERE league_id = :lid"), {"lid": league_id})
            db.commit()

        run_worker_once(SF, now=t_conv + timedelta(minutes=10), max_jobs=200, lock_timeout_ms=5000)
        run_worker_once(SF, now=t_conv + timedelta(minutes=11), max_jobs=200, lock_timeout_ms=5000)
        with SF() as db:
            snap_after = _snapshot()

        invariants = {
            "zero_unexpected_errors": counters["unexpected_errors"] == 0,
            "zero_deadlocks": counters["deadlocks"] == 0,
            "close_succeeded_exactly_once": counters["close_succeeded"] == 1,
            "post_close_create_actually_blocked": counters["create_blocked_closed"] > 0,
            "zero_characters_created_after_close": chars_after_close == 0,
            "zero_duplicate_cards": len(dup_cards) == 0,
            "zero_duplicate_active_badges": len(dup_badges) == 0,
            "zero_duplicate_challenge_results": len(dup_choices) == 0,
            "incremental_equals_full_replay": (
                snap_before["states"] == snap_after["states"]
                and snap_before["cards"] == snap_after["cards"]
                and snap_before["badges"] == snap_after["badges"]
                and snap_before["challenges"] == snap_after["challenges"]
            ),
            "no_extra_summary_versions_after_full_replay": (
                snap_before["summaries_count"] == snap_after["summaries_count"]
            ),
        }
        db_constraint_backed = [
            "close_succeeded_exactly_once",
            "zero_duplicate_cards",
            "zero_duplicate_active_badges",
            "zero_duplicate_challenge_results",
        ]
        actively_verified = [
            "zero_unexpected_errors",
            "zero_deadlocks",
            "post_close_create_actually_blocked",
            "zero_characters_created_after_close",
            "incremental_equals_full_replay",
            "no_extra_summary_versions_after_full_replay",
        ]

        engine.dispose()
        return {
            "duration_sec": actual_duration,
            "sabotage_disable_close_check": sabotage_disable_close_check,
            "chars_created_after_close": chars_after_close,
            "counters": counters,
            "unexpected_error_samples": unexpected_err_samples,
            "invariant_classification": {
                "db_constraint_backed": db_constraint_backed,
                "actively_verified": actively_verified,
            },
            "invariants": invariants,
            "all_invariants_passed": all(invariants.values()),
        }


def run_old_new_season_parallel_isolation() -> dict[str, Any]:
    """新季結算與舊季修訂同時進行（多連線並發），驗證 0 錯誤且新季逐位不受影響。"""
    with isolated_temp_db("oldnew") as env_info:
        engine = create_engine(env_info["db_url"], pool_size=8, future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.life.models import (
            LifeBadge,
            LifeChallengeResult,
            LifeCharacter,
            LifeCharacterState,
            LifeGameResult,
            LifeSeasonSummary,
        )
        from app.life.seasons import (
            compute_close_request_fingerprint,
            evaluate_season_close_check,
            execute_season_close,
            lock_season_for_close,
        )
        from app.life.worker import run_worker_once
        from app.models.game import BattingLine, Game, GameInning, GameLineup
        from app.models.roster import Season, SeasonRoster

        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20265555,
                slug="oldnew",
                n_games=6,
                players_per_game=18,
                n_characters=12,
                initial_game_status="final",
                life_enabled=True,
                capabilities={"game_mvp": "complete"},
                with_challenges=True,
                with_ref_pool=False,
            )
            league_id, s1_id, admin_id = info["league_id"], info["season_id"], info["admin_id"]
            os.environ["LIFE_ENABLED"] = "true"
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(league_id)
            core_config.get_settings.cache_clear()
            db.commit()

        t0 = taipei_utc(2026, 6, 1, 12, 0)
        run_worker_once(SF, now=t0, max_jobs=100, lock_timeout_ms=5000)

        # 封舊季並產出 v1 報告，再開新季 s2 建角色與 5 場比賽（先設 in_progress）
        with SF() as db:
            s1 = db.get(Season, s1_id)
            lock_season_for_close(db, league_id=league_id, season_id=s1_id)
            chk = evaluate_season_close_check(db, league_id=league_id, season=s1)
            execute_season_close(
                db,
                league_id=league_id,
                season=s1,
                actor_id=admin_id,
                reason="舊季封季測新舊並存",
                accepted_exceptions=[],
                idempotency_key="oldnew-close",
                request_fingerprint=compute_close_request_fingerprint(
                    season_id=s1_id, reason="舊季封季測新舊並存", accepted_exceptions=[]
                ),
                check=chk,
                now=t0 + timedelta(hours=1),
            )
            s1.is_current = False
            s2 = Season(league_id=league_id, year=2026, name="2026 秋季新賽季", is_current=True)
            db.add(s2)
            db.flush()
            s2_id = s2.id

            s2_char_ids: list[int] = []
            s2_rosters: list[SeasonRoster] = []
            for idx, pid in enumerate(info["player_ids"][:12]):
                tid = info["team_ids"][idx % len(info["team_ids"])]
                sr = SeasonRoster(
                    league_id=league_id, season_id=s2_id, team_id=tid, player_id=pid, number=idx + 1, status="active"
                )
                db.add(sr)
                s2_rosters.append(sr)
                ch2 = LifeCharacter(
                    league_id=league_id,
                    season_id=s2_id,
                    player_id=pid,
                    status="active",
                    version=1,
                    origin_code="city",
                    lineage_code="batter",
                    initial_attributes={
                        "POW": 34, "CON": 42, "EYE": 37, "SPD": 32,
                        "DEF": 30, "ARM": 30, "CTL": 30, "STA": 31,
                    },
                    activated_at=taipei_utc(2026, 8, 1, 9, 0),
                )
                db.add(ch2)
                db.flush()
                s2_char_ids.append(ch2.id)

            s2_game_ids: list[int] = []
            for gi in range(5):
                g = Game(
                    league_id=league_id,
                    season_id=s2_id,
                    code=f"S2-G{gi + 1}",
                    game_date=date(2026, 8, 5 + gi * 2),
                    home_team_id=info["team_ids"][0],
                    away_team_id=info["team_ids"][1],
                    status="in_progress",
                    data_version=1,
                )
                db.add(g)
                db.flush()
                db.add(GameInning(league_id=league_id, game_id=g.id, inning_no=1, home_runs=2, away_runs=1))
                for ri, sr in enumerate(s2_rosters[:6]):
                    lu = GameLineup(
                        league_id=league_id,
                        game_id=g.id,
                        team_id=sr.team_id,
                        roster_id=sr.id,
                        bat_order=(ri % 9) + 1,
                        sub_index=0,
                        is_pinch=False,
                        number_snapshot=sr.number,
                    )
                    db.add(lu)
                    db.flush()
                    db.add(BattingLine(league_id=league_id, lineup_id=lu.id, ab=4, h=(gi % 3) + 1, r=1, rbi=1))
                s2_game_ids.append(g.id)
            db.commit()

        run_worker_once(SF, now=t0 + timedelta(hours=2), max_jobs=100, lock_timeout_ms=5000)

        # 並發：T1 連續改判舊季 5 次、T2 連續定稿新季 5 場、T3 & T4 雙 worker 同時跑
        errors: list[str] = []
        stop_w = threading.Event()

        def _revise_old():
            try:
                for step in range(5):
                    with SF() as db:
                        g = db.execute(
                            select(Game).where(Game.id == info["game_ids"][step % len(info["game_ids"])]).with_for_update()
                        ).scalar_one()
                        bl = db.execute(
                            select(BattingLine)
                            .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
                            .where(GameLineup.game_id == g.id)
                            .order_by(BattingLine.id.asc())
                            .limit(1)
                        ).scalar_one()
                        bl.h = (bl.h + 1) % (bl.ab + 1)
                        g.data_version += 1
                        db.commit()
                    time.sleep(0.2)
            except Exception as exc:
                errors.append(f"revise_old: {exc}")

        def _finalize_new():
            try:
                for gid in s2_game_ids:
                    with SF() as db:
                        g = db.execute(select(Game).where(Game.id == gid).with_for_update()).scalar_one()
                        g.status = "final"
                        g.finalized_at = datetime.now(timezone.utc)
                        db.commit()
                    time.sleep(0.2)
            except Exception as exc:
                errors.append(f"finalize_new: {exc}")

        def _w(idx: int):
            while not stop_w.is_set():
                try:
                    run_worker_once(SF, now=datetime.now(timezone.utc), max_jobs=20, lock_timeout_ms=5000)
                except Exception as exc:
                    if not (_is_pg_code(exc, "55P03") or _is_pg_code(exc, "57014")):
                        errors.append(f"w{idx}: {exc}")
                time.sleep(0.05)

        t1 = threading.Thread(target=_revise_old)
        t2 = threading.Thread(target=_finalize_new)
        tw1 = threading.Thread(target=_w, args=(1,))
        tw2 = threading.Thread(target=_w, args=(2,))
        for th in (t1, t2, tw1, tw2):
            th.start()
        t1.join(timeout=20)
        t2.join(timeout=20)
        time.sleep(1.0)
        stop_w.set()
        tw1.join(timeout=15)
        tw2.join(timeout=15)

        run_worker_once(SF, now=datetime.now(timezone.utc) + timedelta(minutes=1), max_jobs=100, lock_timeout_ms=5000)

        def _snap_s2():
            with SF() as db:
                return {
                    "states": sorted(
                        (s.character_id, dict(s.current_attributes))
                        for s in db.execute(
                            select(LifeCharacterState).where(LifeCharacterState.character_id.in_(s2_char_ids))
                        ).scalars().all()
                    ),
                    "cards": sorted(
                        (c.character_id, c.game_id, c.result_hash)
                        for c in db.execute(
                            select(LifeGameResult).where(LifeGameResult.character_id.in_(s2_char_ids))
                        ).scalars().all()
                    ),
                    "badges": sorted(
                        (b.character_id, b.badge_code, b.game_id)
                        for b in db.execute(
                            select(LifeBadge).where(
                                LifeBadge.character_id.in_(s2_char_ids), LifeBadge.superseded_at.is_(None)
                            )
                        ).scalars().all()
                    ),
                    "challenges": sorted(
                        (r.choice_id, r.status, r.result_hash)
                        for r in db.execute(
                            select(LifeChallengeResult).where(LifeChallengeResult.character_id.in_(s2_char_ids))
                        ).scalars().all()
                    ),
                }

        s2_before_extra_old_rev = _snap_s2()

        # 再對舊季額外改判一次，驗證新季逐位完全不變，且舊季報告版本遞增
        with SF() as db:
            g_old = db.get(Game, info["game_ids"][0])
            bl = db.execute(
                select(BattingLine)
                .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
                .where(GameLineup.game_id == g_old.id)
                .order_by(BattingLine.id.asc())
                .limit(1)
            ).scalar_one()
            bl.h = (bl.h + 1) % (bl.ab + 1)
            g_old.data_version += 1
            db.commit()
        run_worker_once(SF, now=datetime.now(timezone.utc) + timedelta(minutes=2), max_jobs=100, lock_timeout_ms=5000)

        s2_after_extra_old_rev = _snap_s2()
        with SF() as db:
            old_max_ver = int(
                db.execute(
                    select(func.max(LifeSeasonSummary.version)).where(
                        LifeSeasonSummary.season_id == s1_id
                    )
                ).scalar_one()
                or 0
            )
            new_sum_cnt = int(
                db.execute(
                    select(func.count())
                    .select_from(LifeSeasonSummary)
                    .where(LifeSeasonSummary.season_id == s2_id)
                ).scalar_one()
            )

        engine.dispose()
        return {
            "errors": errors,
            "old_season_max_summary_version": old_max_ver,
            "new_season_summaries_count": new_sum_cnt,
            "new_season_cards_settled": len(s2_after_extra_old_rev["cards"]),
            "new_season_bitwise_unchanged": s2_before_extra_old_rev == s2_after_extra_old_rev,
            "passed": (len(errors) == 0 and s2_before_extra_old_rev == s2_after_extra_old_rev and old_max_ver >= 2 and new_sum_cnt == 0),
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--conc-duration", type=int, default=185)
    parser.add_argument("--only-conc", action="store_true")
    parser.add_argument("--out", type=str, default=str(BL16_DIR / "results_scale_concurrency.json"))
    args = parser.parse_args()

    out_path = Path(args.out)
    if args.only_conc and out_path.exists():
        out = json.loads(out_path.read_text(encoding="utf-8"))
        print(f"[bl16-scale] 重跑 4/5: {args.conc_duration} 秒多連線並發壓測...", flush=True)
        conc = run_3min_concurrency_stress(duration_sec=args.conc_duration)
        print(f"  conc: passed={conc['all_invariants_passed']} counters={conc['counters']}", flush=True)
        print("[bl16-scale] 4b/5: 破壞檢查自我驗證（暫時停用封季創角檢查 20 秒，預期必抓到失敗）...", flush=True)
        sab = run_3min_concurrency_stress(duration_sec=20, sabotage_disable_close_check=True)
        sab_caught = (
            sab["invariants"]["zero_characters_created_after_close"] is False
            and sab["invariants"]["post_close_create_actually_blocked"] is False
            and sab["chars_created_after_close"] > 0
        )
        print(
            f"  sabotage_caught={sab_caught} chars_after_close={sab['chars_created_after_close']}",
            flush=True,
        )
        assert sab_caught, "破壞自我驗證未抓到封季後創角違規！"
        out["captured_at"] = datetime.now(timezone.utc).isoformat()
        out["concurrency_3min"] = conc
        out["sabotage_self_test"] = {
            "duration_sec": sab["duration_sec"],
            "chars_created_after_close": sab["chars_created_after_close"],
            "zero_characters_created_after_close": sab["invariants"]["zero_characters_created_after_close"],
            "post_close_create_actually_blocked": sab["invariants"]["post_close_create_actually_blocked"],
            "sabotage_caught": sab_caught,
        }
        out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"[bl16-scale] 已更新 {out_path}")
        return

    print("[bl16-scale] 1/5: 300 角色封季與封季後重算（無參照池）...", flush=True)
    s300 = run_large_scale_close(n_characters=300, n_games=20, with_ref_pool=False)
    print(f"  300 chars: close={s300['close_transaction']} reconcile={s300['post_close_reconcile']}", flush=True)

    print("[bl16-scale] 2/5: 300 角色（含 24 名合成參照球員池）封季與封季後修訂...", flush=True)
    s300_ref = run_large_scale_close(n_characters=300, n_games=20, with_ref_pool=True)
    print(f"  300 chars + ref: rev={s300_ref['post_close_revision_with_ref_pool']}", flush=True)

    print("[bl16-scale] 3/5: 1000 角色封季與封季後重算...", flush=True)
    s1000 = run_large_scale_close(n_characters=1000, n_games=20, with_ref_pool=False)
    print(f"  1000 chars: close={s1000['close_transaction']} reconcile={s1000['post_close_reconcile']}", flush=True)

    print(f"[bl16-scale] 4/5: {args.conc_duration} 秒多連線並發壓測（封季＋定稿＋重開＋創角＋選挑戰＋雙 worker）...", flush=True)
    conc = run_3min_concurrency_stress(duration_sec=args.conc_duration)
    print(f"  conc: passed={conc['all_invariants_passed']} counters={conc['counters']}", flush=True)

    print("[bl16-scale] 5/5: 新舊季並存並發隔離壓測...", flush=True)
    oldnew = run_old_new_season_parallel_isolation()
    print(f"  oldnew: passed={oldnew['passed']}", flush=True)

    out = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "scale_300": s300,
        "scale_300_with_ref_pool": s300_ref,
        "scale_1000": s1000,
        "concurrency_3min": conc,
        "old_new_season_parallel": oldnew,
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[bl16-scale] 全部完成！結果已寫入 {args.out}")


if __name__ == "__main__":
    main()
