"""BL16 必修 2 & 必修 3a：
1. A/B 交錯定稿延遲壓測（每組 210 有效樣本、排除每輪前 5 次暖機、B 組期間真實排程 worker --once 並行、保存原始樣本、Bootstrap 95% CI）。
2. 真正 100 並行回顧讀取壓測（max_workers=100 + Barrier(100)、涵蓋 /me、列表、單張卡、徽章、挑戰、年度報告 6 端點、重複 3 輪、保存原始樣本）。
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
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

BACKEND_DIR = Path("/Users/kris/statscenter/backend")
BL16_DIR = Path("/Users/kris/statscenter/handoff/bl16")
for p in (str(BACKEND_DIR), str(BL16_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

import httpx  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from _env import PYTHON_BIN, build_isolated_env, isolated_temp_db  # noqa: E402
from synth_data import seed_synthetic_season, taipei_utc  # noqa: E402


def _percentile(sorted_vals: list[float], p: float) -> float:
    if not sorted_vals:
        return 0.0
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    return sorted_vals[f] + (k - f) * (sorted_vals[c] - sorted_vals[f])


def _bootstrap_ci_ab(
    samples_a: list[float],
    samples_b: list[float],
    *,
    n_resamples: int = 5000,
    seed: int = 20261219,
) -> dict[str, Any]:
    rng = random.Random(seed)
    na, nb = len(samples_a), len(samples_b)
    sa_sorted = sorted(samples_a)
    sb_sorted = sorted(samples_b)
    a_p50 = _percentile(sa_sorted, 50)
    a_p95 = _percentile(sa_sorted, 95)
    b_p50 = _percentile(sb_sorted, 50)
    b_p95 = _percentile(sb_sorted, 95)
    diff_p95_pct = ((b_p95 - a_p95) / a_p95 * 100.0) if a_p95 > 0 else 0.0
    diff_p50_pct = ((b_p50 - a_p50) / a_p50 * 100.0) if a_p50 > 0 else 0.0

    boot_a_p50: list[float] = []
    boot_a_p95: list[float] = []
    boot_b_p50: list[float] = []
    boot_b_p95: list[float] = []
    boot_diff_p95_pct: list[float] = []
    boot_diff_p50_pct: list[float] = []

    for _ in range(n_resamples):
        ra = sorted(samples_a[rng.randrange(na)] for _ in range(na))
        rb = sorted(samples_b[rng.randrange(nb)] for _ in range(nb))
        pa50 = _percentile(ra, 50)
        pa95 = _percentile(ra, 95)
        pb50 = _percentile(rb, 50)
        pb95 = _percentile(rb, 95)
        boot_a_p50.append(pa50)
        boot_a_p95.append(pa95)
        boot_b_p50.append(pb50)
        boot_b_p95.append(pb95)
        boot_diff_p95_pct.append(((pb95 - pa95) / pa95 * 100.0) if pa95 > 0 else 0.0)
        boot_diff_p50_pct.append(((pb50 - pa50) / pa50 * 100.0) if pa50 > 0 else 0.0)

    for arr in (boot_a_p50, boot_a_p95, boot_b_p50, boot_b_p95, boot_diff_p95_pct, boot_diff_p50_pct):
        arr.sort()

    p95_ci_low = round(_percentile(boot_diff_p95_pct, 2.5), 2)
    p95_ci_high = round(_percentile(boot_diff_p95_pct, 97.5), 2)
    if p95_ci_high <= 10.0:
        verdict = "pass"
    elif p95_ci_low > 10.0:
        verdict = "fail"
    else:
        verdict = "inconclusive"

    return {
        "n_a": na,
        "n_b": nb,
        "bootstrap_resamples": n_resamples,
        "A": {
            "p50_ms": round(a_p50, 2),
            "p50_ci95_ms": [round(_percentile(boot_a_p50, 2.5), 2), round(_percentile(boot_a_p50, 97.5), 2)],
            "p95_ms": round(a_p95, 2),
            "p95_ci95_ms": [round(_percentile(boot_a_p95, 2.5), 2), round(_percentile(boot_a_p95, 97.5), 2)],
            "mean_ms": round(sum(samples_a) / na, 2),
            "min_ms": round(sa_sorted[0], 2),
            "max_ms": round(sa_sorted[-1], 2),
        },
        "B": {
            "p50_ms": round(b_p50, 2),
            "p50_ci95_ms": [round(_percentile(boot_b_p50, 2.5), 2), round(_percentile(boot_b_p50, 97.5), 2)],
            "p95_ms": round(b_p95, 2),
            "p95_ci95_ms": [round(_percentile(boot_b_p95, 2.5), 2), round(_percentile(boot_b_p95, 97.5), 2)],
            "mean_ms": round(sum(samples_b) / nb, 2),
            "min_ms": round(sb_sorted[0], 2),
            "max_ms": round(sb_sorted[-1], 2),
        },
        "p50_increase_pct": round(diff_p50_pct, 2),
        "p50_increase_ci95_pct": [round(_percentile(boot_diff_p50_pct, 2.5), 2), round(_percentile(boot_diff_p50_pct, 97.5), 2)],
        "p95_increase_pct": round(diff_p95_pct, 2),
        "p95_increase_ci95_pct": [p95_ci_low, p95_ci_high],
        "target_lte_10pct_verdict": verdict,
    }


def _start_uvicorn(port: int, env: dict[str, str], cwd: str) -> subprocess.Popen[str]:
    proc = subprocess.Popen(
        [
            str(PYTHON_BIN),
            str(BL16_DIR / "uvicorn_entry.py"),
            "--port",
            str(port),
            "--disable-report-image",
        ],
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    url = f"http://127.0.0.1:{port}/api/v1/health"
    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            out, err = proc.communicate(timeout=5)
            raise RuntimeError(f"uvicorn 提前結束 (rc={proc.returncode}):\n{out}\n{err}")
        try:
            r = httpx.get(url, timeout=1.0)
            if r.status_code == 200:
                return proc
        except Exception:
            pass
        time.sleep(0.1)
    proc.terminate()
    raise RuntimeError(f"uvicorn port={port} 啟動逾時")


def _stop_proc(proc: subprocess.Popen[str]) -> None:
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)


def run_interleaved_finalize_ab(
    *,
    blocks: int = 3,
    warmup_per_block: int = 5,
    measured_per_block: int = 70,
    port_a: int = 18616,
    port_b: int = 18617,
) -> dict[str, Any]:
    """A 與 B 交錯執行（ABABAB），每組至少 210 個有效樣本，排除每區塊前 5 次暖機，B 期間真實 worker --once 並行運作。"""
    total_games_needed = blocks * (warmup_per_block + measured_per_block)
    extra_seed_b = 5  # B 組開跑前先有 5 場 final 讓第一個 worker 馬上承受真實結算負載

    with isolated_temp_db("finA") as env_a, isolated_temp_db("finB") as env_b:
        eng_a = create_engine(env_a["db_url"], future=True)
        eng_b = create_engine(env_b["db_url"], future=True)
        sf_a = sessionmaker(bind=eng_a, future=True)
        sf_b = sessionmaker(bind=eng_b, future=True)

        from app.core.security import create_access_token
        from app.models.game import Game

        with sf_a() as db:
            info_a = seed_synthetic_season(
                db,
                seed=20268001,
                slug="fina",
                n_games=total_games_needed,
                players_per_game=12,
                n_characters=0,
                initial_game_status="in_progress",
                life_enabled=False,
                with_challenges=False,
                with_ref_pool=False,
            )
            tok_a = create_access_token(user_id=info_a["admin_id"], role="admin", league_id=info_a["league_id"])
            db.commit()

        with sf_b() as db:
            info_b = seed_synthetic_season(
                db,
                seed=20268002,
                slug="finb",
                n_games=total_games_needed + extra_seed_b,
                players_per_game=12,
                n_characters=36,
                initial_game_status="in_progress",
                life_enabled=True,
                capabilities={"game_mvp": "complete", "batting_steals": "complete"},
                with_challenges=True,
                with_ref_pool=False,
            )
            # 先把最後 extra_seed_b 場設為 final，讓 B1 開始時 worker 立即有工作可算
            for gid in info_b["game_ids"][total_games_needed:]:
                g = db.execute(select(Game).where(Game.id == gid)).scalar_one()
                g.status = "final"
                g.finalized_at = datetime.now(timezone.utc)
            tok_b = create_access_token(user_id=info_b["admin_id"], role="admin", league_id=info_b["league_id"])
            db.commit()

        eng_a.dispose()
        eng_b.dispose()

        proc_env_a = build_isolated_env(
            db_url=env_a["db_url"],
            media_dir=env_a["media_dir"],
            life_enabled=False,
        )
        proc_env_b = build_isolated_env(
            db_url=env_b["db_url"],
            media_dir=env_b["media_dir"],
            life_enabled=True,
            pilot_league_ids=[info_b["league_id"]],
        )

        uv_a = _start_uvicorn(port_a, proc_env_a, env_a["work_dir"])
        uv_b = _start_uvicorn(port_b, proc_env_b, env_b["work_dir"])

        samples_a: list[float] = []
        samples_b: list[float] = []
        block_details: list[dict[str, Any]] = []
        worker_stats = {"runs_completed": 0, "runs_failed": 0, "last_stderr": ""}

        try:
            with (
                httpx.Client(base_url=f"http://127.0.0.1:{port_a}", timeout=30.0) as cli_a,
                httpx.Client(base_url=f"http://127.0.0.1:{port_b}", timeout=30.0) as cli_b,
            ):
                hdr_a = {"Authorization": f"Bearer {tok_a}"}
                hdr_b = {"Authorization": f"Bearer {tok_b}"}
                stride = warmup_per_block + measured_per_block

                for blk in range(blocks):
                    gids_a = info_a["game_ids"][blk * stride : (blk + 1) * stride]
                    gids_b = info_b["game_ids"][blk * stride : (blk + 1) * stride]
                    # 交錯順序：偶數輪先 A 後 B，奇數輪先 B 後 A，消除單向順序偏移
                    order = ("A", "B") if blk % 2 == 0 else ("B", "A")
                    for side in order:
                        if side == "A":
                            warm_ms: list[float] = []
                            meas_ms: list[float] = []
                            for idx, gid in enumerate(gids_a):
                                t0 = time.perf_counter()
                                r = cli_a.post(
                                    f"/api/v1/games/{gid}/finalize",
                                    json={"data_version": 1, "force": True},
                                    headers={**hdr_a, "Idempotency-Key": f"ab-a-{blk}-{idx}"},
                                )
                                elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
                                assert r.status_code == 200 and r.json()["game"]["status"] == "final", r.text
                                if idx < warmup_per_block:
                                    warm_ms.append(elapsed)
                                else:
                                    meas_ms.append(elapsed)
                            samples_a.extend(meas_ms)
                            block_details.append(
                                {
                                    "block": blk + 1,
                                    "group": "A",
                                    "warmup_discarded_ms": warm_ms,
                                    "measured_count": len(meas_ms),
                                    "p50_ms": round(_percentile(sorted(meas_ms), 50), 2),
                                    "p95_ms": round(_percentile(sorted(meas_ms), 95), 2),
                                }
                            )
                        else:
                            # B 區塊：背景並行持續執行真實 python -m app.life.worker --once
                            stop_w = threading.Event()
                            runs_before = worker_stats["runs_completed"]

                            def _bg_worker() -> None:
                                while not stop_w.is_set():
                                    res = subprocess.run(
                                        [str(PYTHON_BIN), "-m", "app.life.worker", "--once"],
                                        cwd=env_b["work_dir"],
                                        env=proc_env_b,
                                        capture_output=True,
                                        text=True,
                                        timeout=60,
                                        check=False,
                                    )
                                    if res.returncode == 0:
                                        worker_stats["runs_completed"] += 1
                                    else:
                                        worker_stats["runs_failed"] += 1
                                        worker_stats["last_stderr"] = res.stderr[-300:]
                                    stop_w.wait(0.1)

                            th_w = threading.Thread(target=_bg_worker, daemon=True)
                            th_w.start()
                            # 稍微讓 worker 先啟動進入工作狀態再開始計時
                            time.sleep(0.15)
                            warm_ms = []
                            meas_ms = []
                            try:
                                for idx, gid in enumerate(gids_b):
                                    t0 = time.perf_counter()
                                    r = cli_b.post(
                                        f"/api/v1/games/{gid}/finalize",
                                        json={"data_version": 1, "force": True},
                                        headers={**hdr_b, "Idempotency-Key": f"ab-b-{blk}-{idx}"},
                                    )
                                    elapsed = round((time.perf_counter() - t0) * 1000.0, 3)
                                    assert r.status_code == 200 and r.json()["game"]["status"] == "final", r.text
                                    if idx < warmup_per_block:
                                        warm_ms.append(elapsed)
                                    else:
                                        meas_ms.append(elapsed)
                            finally:
                                stop_w.set()
                                th_w.join(timeout=65)
                            runs_during = worker_stats["runs_completed"] - runs_before
                            samples_b.extend(meas_ms)
                            block_details.append(
                                {
                                    "block": blk + 1,
                                    "group": "B",
                                    "warmup_discarded_ms": warm_ms,
                                    "measured_count": len(meas_ms),
                                    "p50_ms": round(_percentile(sorted(meas_ms), 50), 2),
                                    "p95_ms": round(_percentile(sorted(meas_ms), 95), 2),
                                    "concurrent_worker_once_runs_completed": runs_during,
                                }
                            )
        finally:
            _stop_proc(uv_a)
            _stop_proc(uv_b)

    stats = _bootstrap_ci_ab(samples_a, samples_b)
    return {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "uptime_at_capture": subprocess.check_output(["uptime"], text=True).strip(),
        "design": {
            "blocks": blocks,
            "order": "interleaved AB / BA alternating",
            "warmup_discarded_per_block": warmup_per_block,
            "measured_per_block": measured_per_block,
            "total_measured_per_group": blocks * measured_per_block,
            "b_group_concurrent_worker": "python -m app.life.worker --once looping during finalize",
            "report_image_disabled": True,
        },
        "worker_concurrency_stats": worker_stats,
        "summary": stats,
        "blocks": block_details,
        "raw_samples_ms": {
            "A": samples_a,
            "B": samples_b,
        },
    }


def run_true_100_concurrent_reads(*, repeats: int = 3, port: int = 18618) -> dict[str, Any]:
    """真正 100 並行回顧讀取壓測（ThreadPoolExecutor(max_workers=100) + Barrier(100)），涵蓋 6 端點含年度報告。"""
    with isolated_temp_db("reads100") as env_info:
        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.core.security import create_access_token
        from app.life.models import LifeCharacter, LifeGameResult
        from app.life.seasons import (
            compute_close_request_fingerprint,
            evaluate_season_close_check,
            execute_season_close,
            lock_season_for_close,
        )
        from app.life.worker import run_worker_once_in_session
        from app.models.roster import Player, Season

        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20269100,
                slug="r100",
                n_games=20,
                players_per_game=30,
                n_characters=36,
                initial_game_status="final",
                life_enabled=True,
                capabilities={"game_mvp": "complete", "batting_steals": "complete"},
                with_challenges=True,
                with_ref_pool=True,
            )
            lid, sid = info["league_id"], info["season_id"]
            os.environ["LIFE_ENABLED"] = "true"
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
            core_config.get_settings.cache_clear()
            db.commit()

            t0 = taipei_utc(2026, 6, 1, 12, 0)
            run_worker_once_in_session(db, now=t0)
            db.commit()

            # 封季並產出全部 36 份年度報告，確保 /summary 全部回 200
            season = db.get(Season, sid)
            lock_season_for_close(db, league_id=lid, season_id=sid)
            chk = evaluate_season_close_check(db, league_id=lid, season=season)
            execute_season_close(
                db,
                league_id=lid,
                season=season,
                actor_id=info["admin_id"],
                reason="100 並行讀取壓測封季",
                accepted_exceptions=[],
                idempotency_key="r100-close",
                request_fingerprint=compute_close_request_fingerprint(
                    season_id=sid, reason="100 並行讀取壓測封季", accepted_exceptions=[]
                ),
                check=chk,
                now=t0 + timedelta(hours=1),
            )
            db.commit()
            run_worker_once_in_session(db, now=t0 + timedelta(hours=2))
            db.commit()

            # 為 36 位角色各準備 token 與 1 個已結算 game_id
            char_targets: list[dict[str, Any]] = []
            for cid in info["character_ids"]:
                ch = db.get(LifeCharacter, cid)
                assert ch is not None
                pl = db.get(Player, ch.player_id)
                assert pl is not None and pl.user_id is not None
                card = db.execute(
                    select(LifeGameResult)
                    .where(LifeGameResult.character_id == cid)
                    .order_by(LifeGameResult.id.asc())
                    .limit(1)
                ).scalar_one()
                tok = create_access_token(user_id=pl.user_id, role="player", league_id=lid)
                char_targets.append({"cid": cid, "gid": card.game_id, "token": tok})
        engine.dispose()

        proc_env = build_isolated_env(
            db_url=env_info["db_url"],
            media_dir=env_info["media_dir"],
            life_enabled=True,
            pilot_league_ids=[lid],
        )
        uv = _start_uvicorn(port, proc_env, env_info["work_dir"])

        # 暖機 6 支端點各 1 次
        endpoints_spec = [
            ("me", lambda t: "/api/v1/life/me"),
            ("cards_list", lambda t: f"/api/v1/life/characters/{t['cid']}/games?limit=20"),
            ("card_detail", lambda t: f"/api/v1/life/characters/{t['cid']}/games/{t['gid']}"),
            ("badges", lambda t: f"/api/v1/life/characters/{t['cid']}/badges"),
            ("challenge", lambda t: f"/api/v1/life/characters/{t['cid']}/challenge"),
            ("summary", lambda t: f"/api/v1/life/characters/{t['cid']}/summary"),
        ]
        try:
            with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=30.0) as warm_cli:
                t0_target = char_targets[0]
                for ep_name, fn in endpoints_spec:
                    rw = warm_cli.get(fn(t0_target), headers={"Authorization": f"Bearer {t0_target['token']}"})
                    assert rw.status_code == 200, f"warmup {ep_name} failed: {rw.status_code} {rw.text}"

            def _run_batch(*, concurrency: int, n_rounds: int, total_reqs: int = 100, req_timeout: float = 35.0) -> dict[str, Any]:
                b_rounds: list[dict[str, Any]] = []
                b_raw: list[dict[str, Any]] = []
                for r_idx in range(n_rounds):
                    barrier = threading.Barrier(concurrency)
                    plan = []
                    for i in range(total_reqs):
                        ep_name, fn = endpoints_spec[i % len(endpoints_spec)]
                        target = char_targets[i % len(char_targets)]
                        plan.append((i, ep_name, fn(target), target["token"]))

                    def _fire(item: tuple[int, str, str, str]) -> dict[str, Any]:
                        idx, ep_name, path, tok = item
                        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=req_timeout) as cli:
                            if idx < concurrency:
                                barrier.wait(timeout=15)
                            t_s = time.perf_counter()
                            try:
                                resp = cli.get(path, headers={"Authorization": f"Bearer {tok}"})
                                ms = round((time.perf_counter() - t_s) * 1000.0, 2)
                                return {
                                    "round": r_idx + 1,
                                    "endpoint": ep_name,
                                    "status": resp.status_code,
                                    "ms": ms,
                                    "ok": resp.status_code == 200,
                                    "error": None if resp.status_code == 200 else resp.text[:160],
                                }
                            except Exception as exc:
                                ms = round((time.perf_counter() - t_s) * 1000.0, 2)
                                return {
                                    "round": r_idx + 1,
                                    "endpoint": ep_name,
                                    "status": 0,
                                    "ms": ms,
                                    "ok": False,
                                    "error": f"{type(exc).__name__}: {exc}"[:160],
                                }

                    with ThreadPoolExecutor(max_workers=concurrency) as ex:
                        res_list = list(ex.map(_fire, plan))

                    b_raw.extend(res_list)
                    ok_ms = sorted(x["ms"] for x in res_list if x["ok"])
                    err_items = [x for x in res_list if not x["ok"]]
                    b_rounds.append(
                        {
                            "round": r_idx + 1,
                            "concurrency": concurrency,
                            "total_requests": total_reqs,
                            "ok_count": len(ok_ms),
                            "error_count": len(err_items),
                            "http_500_count": sum(1 for x in err_items if x["status"] == 500),
                            "timeout_count": sum(1 for x in err_items if x["status"] == 0),
                            "error_samples": err_items[:5],
                            "p50_ms": round(_percentile(ok_ms, 50), 2),
                            "p95_ms": round(_percentile(ok_ms, 95), 2),
                            "max_ms": round(ok_ms[-1], 2) if ok_ms else 0.0,
                        }
                    )
                all_ok = sorted(x["ms"] for x in b_raw if x["ok"])
                tot_err = sum(1 for x in b_raw if not x["ok"])
                by_ep: dict[str, dict[str, Any]] = {}
                for ep_name, _ in endpoints_spec:
                    ep_rows = [x for x in b_raw if x["endpoint"] == ep_name]
                    ep_ok = sorted(x["ms"] for x in ep_rows if x["ok"])
                    by_ep[ep_name] = {
                        "count": len(ep_rows),
                        "errors": len(ep_rows) - len(ep_ok),
                        "p50_ms": round(_percentile(ep_ok, 50), 2),
                        "p95_ms": round(_percentile(ep_ok, 95), 2),
                        "max_ms": round(ep_ok[-1], 2) if ep_ok else 0.0,
                    }
                p95_med = sorted(r["p95_ms"] for r in b_rounds)[len(b_rounds) // 2]
                p50_med = sorted(r["p50_ms"] for r in b_rounds)[len(b_rounds) // 2]
                return {
                    "concurrency": concurrency,
                    "repeats": n_rounds,
                    "total_requests": len(b_raw),
                    "total_errors": tot_err,
                    "round_p50_median_ms": p50_med,
                    "round_p95_median_ms": p95_med,
                    "round_p95_range_ms": [min(r["p95_ms"] for r in b_rounds), max(r["p95_ms"] for r in b_rounds)],
                    "pooled_p50_ms": round(_percentile(all_ok, 50), 2),
                    "pooled_p95_ms": round(_percentile(all_ok, 95), 2),
                    "pooled_max_ms": round(all_ok[-1], 2) if all_ok else 0.0,
                    "meets_p95_under_1000ms_and_zero_errors": (p95_med < 1000.0 and tot_err == 0 and len(all_ok) == len(b_raw)),
                    "by_endpoint": by_ep,
                    "rounds": b_rounds,
                    "raw_samples": b_raw,
                }

            # 先跑安全基準 20 並行（3 輪）、35 並行（1 輪），最後跑 100 並行（3 輪）以免 100 並行飢餓污染前面輪次
            res_c20 = _run_batch(concurrency=20, n_rounds=repeats, total_reqs=100, req_timeout=15.0)
            res_c35 = _run_batch(concurrency=35, n_rounds=1, total_reqs=100, req_timeout=15.0)
            res_c100 = _run_batch(concurrency=100, n_rounds=repeats, total_reqs=100, req_timeout=35.0)
        finally:
            time.sleep(0.5)
            _stop_proc(uv)
            try:
                _uv_out, uv_err = uv.communicate(timeout=5)
            except Exception:
                uv_err = ""
            err_lines = [ln for ln in uv_err.splitlines() if "Error" in ln or "Timeout" in ln or "Exception" in ln]

        return {
            "captured_at": datetime.now(timezone.utc).isoformat(),
            "concurrency": 100,
            "repeats": repeats,
            "total_requests": res_c100["total_requests"],
            "total_errors": res_c100["total_errors"],
            "round_p50_median_ms": res_c100["round_p50_median_ms"],
            "round_p95_median_ms": res_c100["round_p95_median_ms"],
            "round_p95_range_ms": res_c100["round_p95_range_ms"],
            "meets_p95_under_1000ms_and_zero_errors": res_c100["meets_p95_under_1000ms_and_zero_errors"],
            "concurrency_100": res_c100,
            "concurrency_35_probe": res_c35,
            "concurrency_20_baseline": res_c20,
            "uvicorn_error_lines_sample": err_lines[:15],
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--blocks", type=int, default=3)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--measured", type=int, default=70)
    parser.add_argument("--reads-repeats", type=int, default=3)
    parser.add_argument("--skip-ab", action="store_true")
    parser.add_argument("--skip-reads", action="store_true")
    args = parser.parse_args()

    if not args.skip_ab:
        print(f"[bl16-ab] 執行交錯 A/B 定稿壓測（{args.blocks} blocks × ({args.warmup} 暖機 + {args.measured} 樣本)/組）...", flush=True)
        ab_res = run_interleaved_finalize_ab(
            blocks=args.blocks, warmup_per_block=args.warmup, measured_per_block=args.measured
        )
        out_ab = BL16_DIR / "results_finalize_ab.json"
        out_ab.write_text(json.dumps(ab_res, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        s = ab_res["summary"]
        print(
            f"  A p95={s['A']['p95_ms']}ms, B p95={s['B']['p95_ms']}ms, "
            f"diff={s['p95_increase_pct']}% CI95={s['p95_increase_ci95_pct']} verdict={s['target_lte_10pct_verdict']} "
            f"worker_runs={ab_res['worker_concurrency_stats']['runs_completed']}",
            flush=True,
        )

    if not args.skip_reads:
        print(f"[bl16-r100] 執行真正 100 並行回顧讀取壓測（{args.repeats if hasattr(args, 'repeats') else args.reads_repeats} 輪）...", flush=True)
        r100 = run_true_100_concurrent_reads(repeats=args.reads_repeats)
        out_r100 = BL16_DIR / "results_reads_100.json"
        out_r100.write_text(json.dumps(r100, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(
            f"  100-concurrent: p50_med={r100['round_p50_median_ms']}ms "
            f"p95_med={r100['round_p95_median_ms']}ms errors={r100['total_errors']} "
            f"pass={r100['meets_p95_under_1000ms_and_zero_errors']}",
            flush=True,
        )


if __name__ == "__main__":
    main()
