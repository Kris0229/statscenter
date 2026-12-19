"""BL16 任務 2：A（核心單獨）／B（加遊戲）／C（加遊戲＋真實 T31 Chromium 戰報產圖）三組真實行程基準壓測。

每組預設重複 3 次，各自建立獨立暫存庫 statscenter_bl16_abc_*、獨立無 .env 工作目錄、
真實 uvicorn 子行程（port 18616）與真實 `python -m app.life.worker --once` 子行程，
以 ps 每 50ms 抽樣 API 行程樹與 worker 行程 RSS 峰值，並抽查日誌是否含私人內容。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import math
import os
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

BACKEND_DIR = Path("/Users/kris/statscenter/backend")
BL16_DIR = Path("/Users/kris/statscenter/handoff/bl16")
for p in (str(BACKEND_DIR), str(BL16_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import httpx  # noqa: E402
from sqlalchemy import create_engine, event, func, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from _env import (  # noqa: E402
    PYTHON_BIN,
    ProcessRssMonitor,
    build_isolated_env,
    isolated_temp_db,
)
from synth_data import seed_synthetic_season  # noqa: E402


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return round(s[int(k)], 2)
    return round(s[f] + (s[c] - s[f]) * (k - f), 2)


def wait_server_ready(base_url: str, timeout_sec: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_sec
    last_err = ""
    while time.monotonic() < deadline:
        try:
            r = httpx.get(f"{base_url}/api/v1/health", timeout=2.0)
            if r.status_code == 200:
                return
            last_err = f"status={r.status_code}"
        except Exception as exc:
            last_err = str(exc)
        time.sleep(0.1)
    raise RuntimeError(f"uvicorn 未於 {timeout_sec}s 內就緒：{last_err}")


def run_worker_subprocess(
    *,
    env: dict[str, str],
    cwd: str,
    timeout_sec: int = 120,
) -> dict[str, Any]:
    """以真實子行程執行 `python -m app.life.worker --once` 並量測耗時與 RSS 峰值。"""
    t0 = time.perf_counter()
    proc = subprocess.Popen(
        [str(PYTHON_BIN), "-m", "app.life.worker", "--once"],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    mon = ProcessRssMonitor(proc.pid, interval_sec=0.05)
    mon.start()
    try:
        stdout, stderr = proc.communicate(timeout=timeout_sec)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise RuntimeError(f"worker --once 超過 {timeout_sec}s 逾時")
    finally:
        rss = mon.stop()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    return {
        "returncode": proc.returncode,
        "elapsed_ms": elapsed_ms,
        "rss": rss,
        "stdout": stdout,
        "stderr": stderr,
    }


def _check_log_privacy(logs: list[str]) -> dict[str, Any]:
    """抽查日誌是否洩漏球員姓名、會員姓名、email 或 roll_log 等私人內容。"""
    forbidden = ("合成球員", "合成會員", "@synth.invalid", "roll_log", "initial_attributes", "before_attrs")
    combined = "\n".join(logs)
    lines = [ln for ln in combined.splitlines() if ln.strip()]
    hits = [tok for tok in forbidden if tok in combined]
    sample_cycle_lines = [ln for ln in lines if "life_worker_cycle" in ln][:3]
    return {
        "total_log_lines": len(lines),
        "forbidden_hits": hits,
        "clean": len(hits) == 0,
        "sample_worker_cycle_lines": sample_cycle_lines,
    }


def run_single_trial(
    *,
    group: str,
    trial_idx: int,
    port: int,
    n_games: int = 20,
    players_per_game: int = 30,
    n_characters: int = 36,
) -> dict[str, Any]:
    """執行單一組別單次試驗（獨立暫存庫＋獨立 uvicorn＋獨立 worker）。"""
    life_on = group in ("B", "C")
    disable_report_img = group in ("A", "B")
    tag = f"abc{group.lower()}r{trial_idx}"

    with isolated_temp_db(tag) as env_info:
        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        # 1. 建立固定種子 20 場 × 30 人合成賽季（狀態皆為 in_progress，準備透過真實 HTTP finalize）
        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20261219 + trial_idx,
                slug=tag,
                n_games=n_games,
                players_per_game=players_per_game,
                n_characters=n_characters,
                initial_game_status="in_progress",
                life_enabled=life_on,
                capabilities={
                    "reliable_start_time": "complete",
                    "reliable_doubleheader_order": "complete",
                    "game_mvp": "complete",
                },
                with_challenges=life_on,
                with_ref_pool=False,
            )
            db.commit()

            from app.core.security import create_access_token
            from app.models.tenancy import User

            admin_user = db.get(User, info["admin_id"])
            assert admin_user is not None
            admin_token = create_access_token(
                user_id=admin_user.id, role=admin_user.role, league_id=info["league_id"]
            )
            user_tokens = [
                create_access_token(user_id=uid, role="user", league_id=info["league_id"])
                for uid in info["user_ids"]
            ]

        proc_env = build_isolated_env(
            db_url=env_info["db_url"],
            media_dir=env_info["media_dir"],
            life_enabled=life_on,
            pilot_league_ids=[info["league_id"]] if life_on else [],
        )
        # 啟動真實 uvicorn 子行程
        uv_cmd = [
            str(PYTHON_BIN),
            str(BL16_DIR / "uvicorn_entry.py"),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ]
        if disable_report_img:
            uv_cmd.append("--disable-report-image")

        uv_proc = subprocess.Popen(
            uv_cmd,
            cwd=env_info["work_dir"],
            env=proc_env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        uv_mon = ProcessRssMonitor(uv_proc.pid, interval_sec=0.05)
        uv_mon.start()
        base_url = f"http://127.0.0.1:{port}"
        collected_logs: list[str] = []

        try:
            wait_server_ready(base_url, timeout_sec=25.0)
            adm_h = {"Authorization": f"Bearer {admin_token}"}

            # 暖機 1 次 GET /api/v1/health
            httpx.get(f"{base_url}/api/v1/health", timeout=5.0)

            # 2. 逐場透過真實 HTTP 呼叫 POST /api/v1/games/{id}/finalize（20 場）
            finalize_lat_ms: list[float] = []
            with httpx.Client(base_url=base_url, timeout=30.0) as hc:
                for idx, gid in enumerate(info["game_ids"]):
                    t0 = time.perf_counter()
                    r = hc.post(
                        f"/api/v1/games/{gid}/finalize",
                        json={"data_version": 1, "force": True},
                        headers={**adm_h, "Idempotency-Key": f"{tag}-fin-{idx}"},
                    )
                    dt_ms = (time.perf_counter() - t0) * 1000.0
                    if r.status_code != 200 or r.json().get("needs_confirmation"):
                        raise RuntimeError(f"finalize game {gid} 失敗：{r.status_code} {r.text}")
                    finalize_lat_ms.append(dt_ms)

            # 若為組 C，等待背景 T31 Chromium 戰報產圖全部寫入 report_images（最多等 90 秒）
            report_img_info: dict[str, Any] = {"enabled": not disable_report_img}
            if not disable_report_img:
                from app.models import ReportImage

                t_img0 = time.perf_counter()
                deadline = time.monotonic() + 90.0
                rendered = 0
                while time.monotonic() < deadline:
                    with SF() as db:
                        rendered = int(
                            db.execute(
                                select(func.count())
                                .select_from(ReportImage)
                                .where(ReportImage.league_id == info["league_id"])
                            ).scalar_one()
                        )
                    if rendered >= n_games:
                        break
                    time.sleep(0.2)
                report_img_info["rendered_count"] = rendered
                report_img_info["expected_count"] = n_games
                report_img_info["wait_complete_ms"] = round((time.perf_counter() - t_img0) * 1000.0, 2)

            # 3. 組 B／C：真實執行 `python -m app.life.worker --once` 清完 20 場積壓
            backlog_info: dict[str, Any] = {}
            reads_info: dict[str, Any] = {}
            recompute_info: dict[str, Any] = {}

            if life_on:
                rounds: list[dict[str, Any]] = []
                total_worker_ms = 0.0
                peak_worker_rss_mb = 0.0
                for rd in range(1, 6):
                    w_res = run_worker_subprocess(env=proc_env, cwd=env_info["work_dir"], timeout_sec=120)
                    assert w_res["returncode"] == 0, f"worker --once 失敗：{w_res['stderr']}"
                    collected_logs.extend([w_res["stdout"], w_res["stderr"]])
                    total_worker_ms += w_res["elapsed_ms"]
                    peak_worker_rss_mb = max(peak_worker_rss_mb, w_res["rss"]["peak_tree_mb"])
                    with SF() as db:
                        from app.life.models import LifeJob

                        rem = int(
                            db.execute(
                                select(func.count())
                                .select_from(LifeJob)
                                .where(
                                    LifeJob.league_id == info["league_id"],
                                    LifeJob.state.in_(("pending", "running")),
                                )
                            ).scalar_one()
                        )
                    rounds.append(
                        {
                            "round": rd,
                            "elapsed_ms": w_res["elapsed_ms"],
                            "worker_rss_mb": w_res["rss"]["peak_tree_mb"],
                            "remaining_open_jobs": rem,
                        }
                    )
                    if rem == 0:
                        break

                # 推算排程間隔 1 / 2 / 5 分鐘下，定稿到個人結果出現的時間（假設均勻到達）
                worker_sec = total_worker_ms / 1000.0
                schedule_estimates = {}
                for iv_min in (1, 2, 5):
                    iv_sec = iv_min * 60.0
                    schedule_estimates[f"every_{iv_min}m"] = {
                        "p50_sec": round(0.5 * iv_sec + worker_sec, 2),
                        "p95_sec": round(0.95 * iv_sec + worker_sec, 2),
                        "max_sec": round(iv_sec + worker_sec, 2),
                        "meets_p95_under_120s": (0.95 * iv_sec + worker_sec) <= 120.0,
                    }

                backlog_info = {
                    "games_backlogged": n_games,
                    "rounds_to_drain": len(rounds),
                    "total_drain_ms": round(total_worker_ms, 2),
                    "worker_peak_rss_mb": round(peak_worker_rss_mb, 2),
                    "rounds": rounds,
                    "schedule_latency_estimates": schedule_estimates,
                }

                # 封季並跑一輪 worker 產出年度報告，讓 100 次並行回顧讀取能實測全部 6 個端點（含 /summary 200）
                with httpx.Client(base_url=base_url, timeout=30.0) as hc:
                    r_close = hc.post(
                        f"/api/v1/life/admin/seasons/{info['season_id']}/close",
                        json={"reason": "BL16 壓測封季以實測年度報告讀取", "accepted_exceptions": []},
                        headers={**adm_h, "Idempotency-Key": f"{tag}-close"},
                    )
                    assert r_close.status_code == 200, r_close.text
                w_sum = run_worker_subprocess(env=proc_env, cwd=env_info["work_dir"], timeout_sec=120)
                assert w_sum["returncode"] == 0, w_sum["stderr"]
                collected_logs.extend([w_sum["stdout"], w_sum["stderr"]])
                backlog_info["post_close_summary_worker_ms"] = w_sum["elapsed_ms"]
                backlog_info["worker_peak_rss_mb"] = round(
                    max(peak_worker_rss_mb, w_sum["rss"]["peak_tree_mb"]), 2
                )

                # 4. 100 次並行回顧讀取（均勻覆蓋 /me、games 列表、單張卡、badges、challenge、summary）
                read_tasks: list[tuple[str, str, str]] = []
                n_chars = len(info["character_ids"])
                first_gid = info["game_ids"][0]
                for i in range(100):
                    c_idx = i % n_chars
                    cid = info["character_ids"][c_idx]
                    tok = user_tokens[c_idx]
                    kind = i % 6
                    if kind == 0:
                        read_tasks.append(("me", "/api/v1/life/me", tok))
                    elif kind == 1:
                        read_tasks.append(("games_list", f"/api/v1/life/characters/{cid}/games", tok))
                    elif kind == 2:
                        read_tasks.append(("card_detail", f"/api/v1/life/characters/{cid}/games/{first_gid}", tok))
                    elif kind == 3:
                        read_tasks.append(("badges", f"/api/v1/life/characters/{cid}/badges", tok))
                    elif kind == 4:
                        read_tasks.append(("challenge", f"/api/v1/life/characters/{cid}/challenge", tok))
                    else:
                        read_tasks.append(("summary", f"/api/v1/life/characters/{cid}/summary", tok))

                # 單張卡若該角色未出賽 first_gid 應改取該角色實際有卡的 game_id
                with SF() as db:
                    from app.life.models import LifeGameResult

                    any_gid_by_cid = {
                        cid: gid
                        for cid, gid in db.execute(
                            select(LifeGameResult.character_id, func.min(LifeGameResult.game_id))
                            .where(LifeGameResult.league_id == info["league_id"])
                            .group_by(LifeGameResult.character_id)
                        ).all()
                    }
                fixed_tasks: list[tuple[str, str, str]] = []
                for idx, (label, path, tok) in enumerate(read_tasks):
                    if label == "card_detail":
                        c_idx = idx % n_chars
                        cid = info["character_ids"][c_idx]
                        gid = any_gid_by_cid.get(cid, first_gid)
                        path = f"/api/v1/life/characters/{cid}/games/{gid}"
                    fixed_tasks.append((label, path, tok))

                def _do_read(item: tuple[str, str, str]) -> tuple[str, int, float]:
                    lbl, url_path, tk = item
                    t0 = time.perf_counter()
                    with httpx.Client(base_url=base_url, timeout=30.0) as hc:
                        resp = hc.get(url_path, headers={"Authorization": f"Bearer {tk}"})
                    return lbl, resp.status_code, (time.perf_counter() - t0) * 1000.0

                t_reads0 = time.perf_counter()
                all_read_ms: list[float] = []
                by_ep: dict[str, list[float]] = {}
                errors = 0
                with concurrent.futures.ThreadPoolExecutor(max_workers=20) as ex:
                    for lbl, sc, ms in ex.map(_do_read, fixed_tasks):
                        all_read_ms.append(ms)
                        by_ep.setdefault(lbl, []).append(ms)
                        if sc != 200:
                            errors += 1
                reads_info = {
                    "total_requests": len(fixed_tasks),
                    "concurrency": 20,
                    "wall_ms": round((time.perf_counter() - t_reads0) * 1000.0, 2),
                    "errors": errors,
                    "p50_ms": percentile(all_read_ms, 50),
                    "p95_ms": percentile(all_read_ms, 95),
                    "max_ms": round(max(all_read_ms), 2),
                    "by_endpoint": {
                        ep: {"count": len(vs), "p50_ms": percentile(vs, 50), "p95_ms": percentile(vs, 95)}
                        for ep, vs in sorted(by_ep.items())
                    },
                }

                # 5. 一次整季重算（僅在組 B 量測一次：單場改判重播 vs 清空衍生表後全季重跑）
                if group == "B":
                    from app.core import config as core_config
                    from app.life.worker import run_worker_once_in_session
                    from app.models.game import BattingLine, Game, GameLineup

                    os.environ["DATABASE_URL"] = env_info["db_url"]
                    os.environ["LIFE_ENABLED"] = "true"
                    os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(info["league_id"])
                    core_config.get_settings.cache_clear()

                    # (a) 單場改判重播
                    with SF() as db:
                        g1 = db.get(Game, info["game_ids"][0])
                        assert g1 is not None
                        bl = db.execute(
                            select(BattingLine)
                            .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
                            .where(GameLineup.game_id == g1.id)
                            .order_by(BattingLine.id.asc())
                            .limit(1)
                        ).scalar_one()
                        bl.h = min(bl.ab, bl.h + 1)
                        g1.data_version += 1
                        db.commit()

                    q_rev = 0

                    def _cnt_rev(_c, _cur, stmt, _p, _ctx, _em):
                        nonlocal q_rev
                        if stmt.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE")):
                            q_rev += 1

                    event.listen(engine, "before_cursor_execute", _cnt_rev)
                    t_rev0 = time.perf_counter()
                    try:
                        with SF() as db:
                            run_worker_once_in_session(db, now=datetime.now(timezone.utc))
                            db.commit()
                    finally:
                        event.remove(engine, "before_cursor_execute", _cnt_rev)
                    rev_ms = round((time.perf_counter() - t_rev0) * 1000.0, 2)

                    # (b) 清空 8 張衍生表後全季重跑（保留封季紀錄與報告歷史）
                    with SF() as db:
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
                            db.execute(text(f"DELETE FROM {tbl} WHERE league_id = :lid"), {"lid": info["league_id"]})
                        db.commit()

                    q_full = 0

                    def _cnt_full(_c, _cur, stmt, _p, _ctx, _em):
                        nonlocal q_full
                        if stmt.lstrip().upper().startswith(("SELECT", "INSERT", "UPDATE", "DELETE")):
                            q_full += 1

                    event.listen(engine, "before_cursor_execute", _cnt_full)
                    t_full0 = time.perf_counter()
                    try:
                        with SF() as db:
                            run_worker_once_in_session(db, now=datetime.now(timezone.utc))
                            db.commit()
                    finally:
                        event.remove(engine, "before_cursor_execute", _cnt_full)
                    full_ms = round((time.perf_counter() - t_full0) * 1000.0, 2)

                    recompute_info = {
                        "single_game_revision_replay": {"elapsed_ms": rev_ms, "queries": q_rev},
                        "full_season_clean_replay": {"elapsed_ms": full_ms, "queries": q_full},
                    }
        finally:
            uv_proc.terminate()
            try:
                u_out, u_err = uv_proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                uv_proc.kill()
                u_out, u_err = uv_proc.communicate()
            collected_logs.extend([u_out, u_err])
            api_rss = uv_mon.stop()
            engine.dispose()

        return {
            "group": group,
            "trial": trial_idx,
            "finalize": {
                "count": len(finalize_lat_ms),
                "p50_ms": percentile(finalize_lat_ms, 50),
                "p95_ms": percentile(finalize_lat_ms, 95),
                "max_ms": round(max(finalize_lat_ms), 2),
                "mean_ms": round(statistics.mean(finalize_lat_ms), 2),
            },
            "report_image": report_img_info,
            "backlog": backlog_info,
            "concurrent_reads_100": reads_info,
            "recompute": recompute_info,
            "api_rss": api_rss,
            "log_privacy": _check_log_privacy(collected_logs),
        }


def _med_range(vals: list[float]) -> dict[str, float]:
    return {
        "median": round(statistics.median(vals), 2),
        "min": round(min(vals), 2),
        "max": round(max(vals), 2),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--port", type=int, default=18616)
    parser.add_argument("--out", type=str, default=str(BL16_DIR / "results_bench_abc.json"))
    args = parser.parse_args()

    # 記錄主機環境與當下系統負載
    uptime_str = subprocess.check_output(["uptime"], text=True).strip()
    cpu_str = subprocess.check_output(["sysctl", "-n", "machdep.cpu.brand_string"], text=True).strip()
    ncpu = int(subprocess.check_output(["sysctl", "-n", "hw.ncpu"], text=True).strip())
    mem_gb = round(int(subprocess.check_output(["sysctl", "-n", "hw.memsize"], text=True).strip()) / (1024**3), 1)

    trials_by_group: dict[str, list[dict[str, Any]]] = {"A": [], "B": [], "C": []}
    for grp in ("A", "B", "C"):
        for r_idx in range(1, args.repeats + 1):
            print(f"[bl16-abc] 執行組 {grp} 第 {r_idx}/{args.repeats} 輪...", flush=True)
            res = run_single_trial(group=grp, trial_idx=r_idx, port=args.port)
            trials_by_group[grp].append(res)
            print(
                f"  finalize p50={res['finalize']['p50_ms']}ms p95={res['finalize']['p95_ms']}ms "
                f"api_rss={res['api_rss']['peak_tree_mb']}MB "
                + (
                    f"worker_drain={res['backlog'].get('total_drain_ms')}ms "
                    f"worker_rss={res['backlog'].get('worker_peak_rss_mb')}MB "
                    f"reads_p95={res['concurrent_reads_100'].get('p95_ms')}ms "
                    if grp in ("B", "C")
                    else ""
                ),
                flush=True,
            )

    # 彙總各組中位數與範圍，並計算 B 相對 A 與 C 相對 A 增幅
    summary: dict[str, Any] = {}
    for grp, items in trials_by_group.items():
        s: dict[str, Any] = {
            "finalize_p50_ms": _med_range([x["finalize"]["p50_ms"] for x in items]),
            "finalize_p95_ms": _med_range([x["finalize"]["p95_ms"] for x in items]),
            "api_self_rss_mb": _med_range([x["api_rss"]["peak_self_mb"] for x in items]),
            "api_tree_rss_mb": _med_range([x["api_rss"]["peak_tree_mb"] for x in items]),
            "all_logs_clean": all(x["log_privacy"]["clean"] for x in items),
        }
        if grp in ("B", "C"):
            s["reads_100_p50_ms"] = _med_range([x["concurrent_reads_100"]["p50_ms"] for x in items])
            s["reads_100_p95_ms"] = _med_range([x["concurrent_reads_100"]["p95_ms"] for x in items])
            s["reads_100_total_errors"] = sum(x["concurrent_reads_100"]["errors"] for x in items)
            s["worker_drain_ms"] = _med_range([x["backlog"]["total_drain_ms"] for x in items])
            s["worker_rounds_to_drain"] = [x["backlog"]["rounds_to_drain"] for x in items]
            s["worker_peak_rss_mb"] = _med_range([x["backlog"]["worker_peak_rss_mb"] for x in items])
            s["combined_peak_rss_mb"] = _med_range(
                [x["api_rss"]["peak_tree_mb"] + x["backlog"]["worker_peak_rss_mb"] for x in items]
            )
            s["schedule_estimates_from_median"] = items[len(items) // 2]["backlog"]["schedule_latency_estimates"]
        if grp == "B":
            s["single_revision_ms"] = _med_range(
                [x["recompute"]["single_game_revision_replay"]["elapsed_ms"] for x in items]
            )
            s["single_revision_queries"] = [
                x["recompute"]["single_game_revision_replay"]["queries"] for x in items
            ]
            s["full_replay_ms"] = _med_range(
                [x["recompute"]["full_season_clean_replay"]["elapsed_ms"] for x in items]
            )
            s["full_replay_queries"] = [
                x["recompute"]["full_season_clean_replay"]["queries"] for x in items
            ]
        if grp == "C":
            s["report_images_rendered"] = [x["report_image"]["rendered_count"] for x in items]
            s["report_images_wait_ms"] = _med_range([x["report_image"]["wait_complete_ms"] for x in items])
        summary[grp] = s

    a_p95 = summary["A"]["finalize_p95_ms"]["median"]
    b_p95 = summary["B"]["finalize_p95_ms"]["median"]
    c_p95 = summary["C"]["finalize_p95_ms"]["median"]
    b_vs_a_pct = round(((b_p95 - a_p95) / a_p95) * 100.0, 2) if a_p95 > 0 else 0.0
    c_vs_a_pct = round(((c_p95 - a_p95) / a_p95) * 100.0, 2) if a_p95 > 0 else 0.0

    output = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "host": {"cpu": cpu_str, "ncpu": ncpu, "mem_gb": mem_gb, "uptime": uptime_str},
        "repeats": args.repeats,
        "comparisons": {
            "finalize_p95_B_vs_A_pct": b_vs_a_pct,
            "finalize_p95_C_vs_A_pct": c_vs_a_pct,
            "target_B_vs_A_lte_10pct_pass": b_vs_a_pct <= 10.0,
        },
        "summary": summary,
        "trials": trials_by_group,
    }
    Path(args.out).write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[bl16-abc] 完成！B vs A finalize p95 增幅 = {b_vs_a_pct}%，結果已寫入 {args.out}")


if __name__ == "__main__":
    main()
