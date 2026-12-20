"""T32 連線池修正實測（真實 uvicorn，單一行程）。

改寫自 handoff/bl16/bench_finalize_ab_and_reads100.py 的 100 並行讀取（唯讀引用 bl16 的 synth_data）。
每個情境以環境變數 DB_POOL_SIZE / DB_MAX_OVERFLOW / DB_POOL_TIMEOUT 啟動一個新的 uvicorn：
- before_*：5、10、30（重現修改前的設定）
- after_*：不設環境變數（產品新預設 10、30、10）
- limitc_*：uvicorn --limit-concurrency
- small_*：故意縮小的連線池 2 + 0
每個請求用獨立 HTTP 連線，前 N 個請求以 Barrier 同時送出。原始樣本全部寫入 results_pool.json。
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

BACKEND_DIR = Path("/Users/kris/statscenter/backend")
T32_DIR = Path(__file__).resolve().parent
BL16_DIR = Path("/Users/kris/statscenter/handoff/bl16")
# T32_DIR 在最前面：_env 取 t32 版本（前綴 statscenter_t32_）；synth_data 取 bl16 版本（唯讀）
for p in (str(BL16_DIR), str(BACKEND_DIR), str(T32_DIR)):
    if p in sys.path:
        sys.path.remove(p)
    sys.path.insert(0, p)

import httpx  # noqa: E402
import psycopg  # noqa: E402
from sqlalchemy import create_engine, select  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

import _env  # noqa: E402
from _env import PYTHON_BIN, admin_dsn, build_isolated_env, isolated_temp_db  # noqa: E402
from synth_data import seed_synthetic_season, taipei_utc  # noqa: E402

assert _env.DB_PREFIX == "statscenter_t32_", _env.DB_PREFIX

OLD_POOL = {"DB_POOL_SIZE": "5", "DB_MAX_OVERFLOW": "10", "DB_POOL_TIMEOUT": "30"}
SMALL_POOL = {"DB_POOL_SIZE": "2", "DB_MAX_OVERFLOW": "0"}


def pct(vals: list[float], p: float) -> float:
    if not vals:
        return 0.0
    v = sorted(vals)
    k = (len(v) - 1) * p / 100.0
    f = int(k)
    c = min(f + 1, len(v) - 1)
    return round(v[f] + (k - f) * (v[c] - v[f]), 2)


class ConnSampler:
    """每 0.2 秒查一次本暫存庫的後端連線數，記錄峰值（確認不會把本機 max_connections 用滿）。"""

    def __init__(self, db_name: str) -> None:
        self.db_name = db_name
        self.peak_db = 0
        self.peak_total = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        with psycopg.connect(admin_dsn(), autocommit=True) as conn:
            while not self._stop.is_set():
                row = conn.execute(
                    "SELECT count(*) FILTER (WHERE datname = %s), count(*) FROM pg_stat_activity",
                    (self.db_name,),
                ).fetchone()
                assert row is not None
                self.peak_db = max(self.peak_db, int(row[0]))
                self.peak_total = max(self.peak_total, int(row[1]))
                self._stop.wait(0.2)

    def __enter__(self) -> ConnSampler:
        self._t.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._t.join(timeout=3)


def start_uvicorn(port: int, env: dict[str, str], cwd: str, log_path: Path, limit_concurrency: int | None):
    cmd = [str(PYTHON_BIN), str(T32_DIR / "uvicorn_entry.py"), "--port", str(port), "--disable-report-image"]
    if limit_concurrency:
        cmd += ["--limit-concurrency", str(limit_concurrency)]
    log_f = open(log_path, "w")  # 寫檔而非 PIPE：大量 traceback 不會塞滿管線讓伺服器卡住
    proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=log_f, stderr=subprocess.STDOUT, text=True)
    deadline = time.monotonic() + 30.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"uvicorn 提前結束 rc={proc.returncode}，見 {log_path}")
        try:
            if httpx.get(f"http://127.0.0.1:{port}/api/v1/health", timeout=1.0).status_code == 200:
                return proc, log_f
        except Exception:
            pass
        time.sleep(0.1)
    proc.kill()
    raise RuntimeError("uvicorn 啟動逾時")


def stop_uvicorn(proc: subprocess.Popen[str], log_f: Any) -> str:
    how = "already-exited"
    if proc.poll() is None:
        proc.terminate()
        try:
            proc.wait(timeout=10)
            how = "SIGTERM"
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
            how = "SIGKILL（SIGTERM 10 秒內未結束）"
    log_f.close()
    return how


def fire_batch(
    port: int, plan: list[tuple[str, str, str]], concurrency: int, req_timeout: float, preconnect: bool = False
) -> dict[str, Any]:
    barrier = threading.Barrier(min(concurrency, len(plan)))
    t_batch = time.perf_counter()

    def one(item: tuple[int, tuple[str, str, str]]) -> dict[str, Any]:
        idx, (ep, path, tok) = item
        with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=req_timeout) as cli:
            if preconnect:
                # T32 第二段：先用健康檢查（不經過閘門）建好 keep-alive 連線，避免 300 個 TCP 同時連線
                # 撐爆 macOS 的 listen 佇列（kern.ipc.somaxconn=128）；量測的請求走同一條連線。
                for _ in range(10):
                    try:
                        cli.get("/api/v1/health")
                        break
                    except httpx.TransportError:
                        time.sleep(0.05)
            if idx < concurrency:
                barrier.wait(timeout=30)
            t0 = time.perf_counter()
            try:
                r = cli.get(path, headers={"Authorization": f"Bearer {tok}"})
                status, err = r.status_code, (None if r.status_code == 200 else r.text[:160])
            except Exception as exc:
                status, err = 0, f"{type(exc).__name__}: {exc}"[:160]
            return {
                "endpoint": ep,
                "status": status,
                "ms": round((time.perf_counter() - t0) * 1000.0, 2),
                "end_s": round(time.perf_counter() - t_batch, 3),
                "error": err,
            }

    with ThreadPoolExecutor(max_workers=concurrency) as ex:
        rows = list(ex.map(one, enumerate(plan)))
    ok = [r["ms"] for r in rows if r["status"] == 200]
    bad = [r for r in rows if r["status"] != 200]
    by_status = Counter(str(r["status"]) for r in rows)
    fail_ms = [r["ms"] for r in bad]
    return {
        "requests": len(rows),
        "concurrency": concurrency,
        "status_counts": dict(sorted(by_status.items())),
        "ok": len(ok),
        "errors": len(bad),
        "p50_ms": pct(ok, 50),
        "p95_ms": pct(ok, 95),
        "max_ok_ms": max(ok) if ok else None,
        "fail_ms_min": min(fail_ms) if fail_ms else None,
        "fail_ms_p50": pct(fail_ms, 50) if fail_ms else None,
        "fail_ms_max": max(fail_ms) if fail_ms else None,
        "batch_wall_s": round(time.perf_counter() - t_batch, 2),
        "error_samples": [{k: r[k] for k in ("endpoint", "status", "ms", "error")} for r in bad[:4]],
        "raw": rows,
    }


def seed(env_info: dict[str, str]) -> dict[str, Any]:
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
            seed=20261232,
            slug="t32",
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
        season = db.get(Season, sid)
        lock_season_for_close(db, league_id=lid, season_id=sid)
        chk = evaluate_season_close_check(db, league_id=lid, season=season)
        reason = "T32 連線池壓測封季"
        execute_season_close(
            db,
            league_id=lid,
            season=season,
            actor_id=info["admin_id"],
            reason=reason,
            accepted_exceptions=[],
            idempotency_key="t32-close",
            request_fingerprint=compute_close_request_fingerprint(
                season_id=sid, reason=reason, accepted_exceptions=[]
            ),
            check=chk,
            now=t0 + timedelta(hours=1),
        )
        db.commit()
        run_worker_once_in_session(db, now=t0 + timedelta(hours=2))
        db.commit()
        targets = []
        for cid in info["character_ids"]:
            ch = db.get(LifeCharacter, cid)
            pl = db.get(Player, ch.player_id)
            card = db.execute(
                select(LifeGameResult).where(LifeGameResult.character_id == cid).order_by(LifeGameResult.id).limit(1)
            ).scalar_one()
            targets.append(
                {
                    "cid": cid,
                    "gid": card.game_id,
                    "token": create_access_token(user_id=pl.user_id, role="player", league_id=lid),
                }
            )
        admin_tok = create_access_token(user_id=info["admin_id"], role="admin", league_id=lid)
    engine.dispose()
    return {"league_id": lid, "game_ids": info["game_ids"], "admin_token": admin_tok, "targets": targets}


LIFE_EPS = [
    ("me", lambda t: "/api/v1/life/me"),
    ("cards_list", lambda t: f"/api/v1/life/characters/{t['cid']}/games?limit=20"),
    ("card_detail", lambda t: f"/api/v1/life/characters/{t['cid']}/games/{t['gid']}"),
    ("badges", lambda t: f"/api/v1/life/characters/{t['cid']}/badges"),
    ("challenge", lambda t: f"/api/v1/life/characters/{t['cid']}/challenge"),
    ("summary", lambda t: f"/api/v1/life/characters/{t['cid']}/summary"),
]


def core_plan(data: dict[str, Any], n: int) -> list[tuple[str, str, str]]:
    gids = data["game_ids"]
    return [("core_game", f"/api/v1/games/{gids[i % len(gids)]}", data["admin_token"]) for i in range(n)]


def life_plan(data: dict[str, Any], n: int) -> list[tuple[str, str, str]]:
    out = []
    for i in range(n):
        ep, fn = LIFE_EPS[i % len(LIFE_EPS)]
        t = data["targets"][i % len(data["targets"])]
        out.append((ep, fn(t), t["token"]))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="", help="逗號分隔的情境名稱；空白＝全部")
    ap.add_argument("--port", type=int, default=18632)
    args = ap.parse_args()
    only = {x for x in args.only.split(",") if x}

    # (名稱, life_enabled, 環境變數, limit_concurrency, [(種類, 並行數, 輪數, 請求逾時)], 結束後恢復檢查)
    scenarios: list[tuple[str, bool, dict[str, str], int | None, list[tuple[str, int, int, float]], bool]] = [
        ("before_core_lifeoff", False, OLD_POOL, None, [("core", 100, 1, 45.0)], True),
        ("before_life_reads", True, OLD_POOL, None, [("life", 100, 1, 45.0)], True),
        ("after_core_lifeoff", False, {}, None, [("core", 100, 3, 45.0), ("core", 150, 2, 45.0)], False),
        ("after_life_reads", True, {}, None, [("life", 100, 3, 45.0), ("life", 150, 2, 45.0)], False),
        ("limitc15_oldpool_core", False, OLD_POOL, 15, [("core", 100, 1, 45.0)], True),
        ("limitc40_oldpool_core", False, OLD_POOL, 40, [("core", 100, 1, 45.0)], True),
        ("limitc40_newpool_core", False, {}, 40, [("core", 100, 1, 45.0), ("core", 150, 1, 45.0)], True),
        ("small_2plus0_timeout10_core", False, SMALL_POOL, None, [("core", 100, 1, 45.0)], True),
        # 門檻探測：死鎖是否在「並行數 ≥ 連線池上限 + AnyIO 執行緒 40」時出現
        ("probe_default_core", False, {}, None, [("core", c, 2, 45.0) for c in (60, 75, 79, 81, 90)], True),
        (
            "probe_pool30plus40_core",
            False,
            {"DB_POOL_SIZE": "30", "DB_MAX_OVERFLOW": "40"},
            None,
            [("core", 100, 3, 45.0), ("core", 109, 2, 45.0), ("core", 115, 2, 45.0), ("core", 150, 1, 45.0)],
            True,
        ),
        ("small_2plus0_timeout30_core", False, {**SMALL_POOL, "DB_POOL_TIMEOUT": "30"}, None, [("core", 100, 1, 45.0)], True),
    ]
    out_path = T32_DIR / "results_pool.json"
    logs_dir = T32_DIR / "uvicorn_logs"
    logs_dir.mkdir(exist_ok=True)
    results: dict[str, Any] = {}
    if only and out_path.exists():
        results = json.loads(out_path.read_text()).get("scenarios", {})

    with isolated_temp_db("pool") as env_info:
        data = seed(env_info)
        print(f"[t32] db={env_info['db_name']} seeded league={data['league_id']}", flush=True)
        for name, life_on, pool_env, limitc, batches, recovery in scenarios:
            if only and name not in only:
                continue
            env = build_isolated_env(
                db_url=env_info["db_url"],
                media_dir=env_info["media_dir"],
                life_enabled=life_on,
                pilot_league_ids=[data["league_id"]] if life_on else None,
                extra=pool_env or None,
            )
            for k in ("DB_POOL_SIZE", "DB_MAX_OVERFLOW", "DB_POOL_TIMEOUT"):
                assert (k in env) == (k in pool_env)
            log_path = logs_dir / f"{name}.log"
            proc, log_f = start_uvicorn(args.port, env, env_info["work_dir"], log_path, limitc)
            rec: dict[str, Any] = {
                "life_enabled": life_on,
                "pool_env": pool_env or "（未設，使用產品預設 10、30、10）",
                "limit_concurrency": limitc,
                "batches": [],
            }
            try:
                # 暖機：每個端點 1 次
                warm_plan = core_plan(data, 1) if not life_on else life_plan(data, len(LIFE_EPS))
                if life_on:
                    warm_plan += core_plan(data, 1)
                w = fire_batch(args.port, warm_plan, 1, 30.0)
                assert w["errors"] == 0, w["error_samples"]
                with ConnSampler(env_info["db_name"]) as cs:
                    for kind, conc, rounds, to in batches:
                        for r in range(rounds):
                            plan = core_plan(data, conc) if kind == "core" else life_plan(data, conc)
                            b = fire_batch(args.port, plan, conc, to)
                            b.update({"kind": kind, "round": r + 1})
                            rec["batches"].append(b)
                            print(
                                f"[t32] {name} {kind} c={conc} r={r + 1}: {b['status_counts']} "
                                f"p50={b['p50_ms']} p95={b['p95_ms']} fail_ms={b['fail_ms_min']}..{b['fail_ms_max']} "
                                f"wall={b['batch_wall_s']}s",
                                flush=True,
                            )
                            time.sleep(1.0)
                    if recovery:
                        # 爆量之後：等 2 秒，再送 20 個依序請求與 20 並行，看是否自行恢復
                        time.sleep(2.0)
                        t_rec = time.perf_counter()
                        seq = fire_batch(args.port, core_plan(data, 20), 1, 45.0)
                        par = fire_batch(args.port, core_plan(data, 20), 20, 45.0)
                        rec["recovery"] = {
                            "sequential_20": {k: seq[k] for k in ("status_counts", "p50_ms", "p95_ms")},
                            "concurrent_20": {k: par[k] for k in ("status_counts", "p50_ms", "p95_ms")},
                            "elapsed_s": round(time.perf_counter() - t_rec, 2),
                        }
                        print(f"[t32] {name} recovery: {rec['recovery']}", flush=True)
                rec["peak_backend_conns_this_db"] = cs.peak_db
                rec["peak_backend_conns_all_dbs"] = cs.peak_total
            finally:
                rec["server_stop"] = stop_uvicorn(proc, log_f)
            log_txt = log_path.read_text(errors="replace")
            rec["log_lines_with_QueuePool"] = sum(1 for ln in log_txt.splitlines() if "QueuePool limit" in ln)
            rec["log_QueuePool_sample"] = next(
                (ln.strip() for ln in log_txt.splitlines() if "QueuePool limit" in ln), None
            )
            results[name] = rec
            print(f"[t32] {name} stop={rec['server_stop']} peak_conns={rec['peak_backend_conns_this_db']}", flush=True)
            out_path.write_text(
                json.dumps(
                    {"captured_at": datetime.now(timezone.utc).isoformat(), "scenarios": results},
                    ensure_ascii=False,
                    indent=1,
                )
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
