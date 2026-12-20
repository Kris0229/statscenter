"""T32 第二段：資料庫名額閘門驗收（真實 uvicorn，單一行程）。

子情境（--only 逗號分隔；空白＝全部）：
  accept     預設設定：核心（野球人生關閉）與野球人生讀取，100／150／300 並行各 3 輪
  busy503    排隊上限時間到 → 503（含 CORS 標頭）→ 立即恢復
  small      連線池故意設小（5＋10、2＋0）
  finalize   定稿延遲交錯 A/B（A＝修改前：閘門關閉＋5、10、30；B＝新預設），各 210 樣本
  chromium   T31 真實 Chromium 背景產圖（定稿 2 場）＋產圖期間 100 並行讀取
  smoke      登入、refresh、上傳、標頭／狀態碼／CORS 與閘門關閉時逐一比對
  worker     結算程序（python -m app.life.worker --once 連續執行）與網頁 300 並行同時運作，各自的連線數峰值
  soak       2 分鐘以上混合壓測（含隨機斷線、例外、串流、背景工作、503），結束後名額回到初始值
結果寫入 results_gate.json（含原始樣本）；伺服器輸出在 uvicorn_logs/gate_*.log。
"""

from __future__ import annotations

import argparse
import base64
import json
import random
import statistics
import subprocess
import sys
import threading
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

T32_DIR = Path(__file__).resolve().parent
if str(T32_DIR) not in sys.path:
    sys.path.insert(0, str(T32_DIR))

import bench_pool as bp  # noqa: E402  （會先載入 t32 的 _env，前綴 statscenter_t32_）
import httpx  # noqa: E402
import psycopg  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from _env import PYTHON_BIN, admin_dsn, build_isolated_env, isolated_temp_db  # noqa: E402
from synth_data import seed_synthetic_season  # noqa: E402

_fire_raw = bp.fire_batch


def _fire_preconnected(*a: Any, **k: Any) -> dict[str, Any]:
    k.setdefault("preconnect", True)
    return _fire_raw(*a, **k)


bp.fire_batch = _fire_preconnected  # 本檔所有批次都先建好連線（見 bench_pool.fire_batch 的說明）

OUT = T32_DIR / "results_gate.json"
FIN_BLOCKS = 12
LOGS = T32_DIR / "uvicorn_logs"
OLD = {"DB_GATE_ENABLED": "false", "DB_POOL_SIZE": "5", "DB_MAX_OVERFLOW": "10", "DB_POOL_TIMEOUT": "30"}
ORIGIN = "http://localhost:5173"
PNG_1x1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)


def save(section: str, data: Any) -> None:
    allres = json.loads(OUT.read_text()) if OUT.exists() else {}
    allres[section] = {"captured_at": datetime.now(timezone.utc).isoformat(), **data}
    OUT.write_text(json.dumps(allres, ensure_ascii=False, indent=1))


def summarize(b: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in b.items() if k != "raw"}


class AppConnSampler:
    """每 0.2 秒依 application_name 統計本暫存庫的連線數，記錄各自峰值與總峰值。"""

    def __init__(self, db_name: str) -> None:
        self.db_name = db_name
        self.peaks: Counter[str] = Counter()
        self.peak_db_total = 0
        self.peak_server_total = 0
        self._stop = threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True)

    def _run(self) -> None:
        with psycopg.connect(admin_dsn(), autocommit=True) as conn:
            while not self._stop.is_set():
                rows = conn.execute(
                    "SELECT coalesce(application_name,''), count(*) FROM pg_stat_activity "
                    "WHERE datname = %s GROUP BY 1",
                    (self.db_name,),
                ).fetchall()
                tot = 0
                for name, n in rows:
                    self.peaks[name] = max(self.peaks[name], int(n))
                    tot += int(n)
                self.peak_db_total = max(self.peak_db_total, tot)
                all_n = conn.execute("SELECT count(*) FROM pg_stat_activity").fetchone()[0]
                self.peak_server_total = max(self.peak_server_total, int(all_n))
                self._stop.wait(0.2)

    def __enter__(self) -> AppConnSampler:
        self._t.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self._stop.set()
        self._t.join(timeout=3)

    def report(self) -> dict[str, Any]:
        return {
            "peak_by_application_name": dict(self.peaks),
            "peak_this_db_total": self.peak_db_total,
            "peak_postgres_server_total": self.peak_server_total,
        }


class Server:
    def __init__(
        self,
        name: str,
        env_info: dict[str, str],
        port: int,
        *,
        life_on: bool,
        league_id: int | None,
        extra: dict[str, str] | None = None,
        report_image: bool = False,
        t32_routes: bool = False,
    ) -> None:
        self.name, self.port = name, port
        env = build_isolated_env(
            db_url=env_info["db_url"] + f"?application_name=t32_{name}",
            media_dir=env_info["media_dir"],
            life_enabled=life_on,
            pilot_league_ids=[league_id] if (life_on and league_id) else None,
            extra=extra,
        )
        cmd = [str(PYTHON_BIN), str(T32_DIR / "uvicorn_entry.py"), "--port", str(port)]
        if not report_image:
            cmd.append("--disable-report-image")
        if t32_routes:
            cmd.append("--t32-routes")
        LOGS.mkdir(exist_ok=True)
        self.log_path = LOGS / f"gate_{name}.log"
        self._log = open(self.log_path, "w")
        self.proc = subprocess.Popen(
            cmd, cwd=env_info["work_dir"], env=env, stdout=self._log, stderr=subprocess.STDOUT, text=True
        )
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise RuntimeError(f"{name} 提前結束，見 {self.log_path}")
            try:
                if httpx.get(self.url("/api/v1/health"), timeout=1).status_code == 200:
                    return
            except Exception:
                pass
            time.sleep(0.1)
        self.stop()
        raise RuntimeError(f"{name} 啟動逾時")

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.port}{path}"

    def gate(self) -> dict[str, Any]:
        return httpx.get(self.url("/__t32/gate"), timeout=5).json()

    def stop(self) -> str:
        how = "already-exited"
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=15)
                how = "SIGTERM"
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(timeout=5)
                how = "SIGKILL"
        self._log.close()
        return how

    def __enter__(self) -> Server:
        return self

    def __exit__(self, *exc: object) -> None:
        self.stopped_how = self.stop()


def wait_gate_idle(srv: Server, timeout: float = 20.0) -> dict[str, Any]:
    deadline = time.monotonic() + timeout
    g = srv.gate()
    while time.monotonic() < deadline and g.get("enabled") and (g["in_use"] or g["waiting"] or g["queue_len"]):
        time.sleep(0.1)
        g = srv.gate()
    return g


def recovery(srv: Server, data: dict[str, Any]) -> dict[str, Any]:
    seq = bp.fire_batch(srv.port, bp.core_plan(data, 20), 1, 30.0)
    par = bp.fire_batch(srv.port, bp.core_plan(data, 20), 20, 30.0)
    return {"sequential_20": seq["status_counts"], "concurrent_20": par["status_counts"], "p95_conc_ms": par["p95_ms"]}


def run_batches(srv: Server, data: dict[str, Any], batches: list[tuple[str, int, int]], to: float = 45.0) -> list:
    out = []
    for kind, conc, rounds in batches:
        for r in range(rounds):
            plan = bp.core_plan(data, conc) if kind == "core" else bp.life_plan(data, conc)
            b = bp.fire_batch(srv.port, plan, conc, to)
            b.update({"kind": kind, "round": r + 1})
            out.append(b)
            print(
                f"[t32g] {srv.name} {kind} c={conc} r={r + 1}: {b['status_counts']} p50={b['p50_ms']} "
                f"p95={b['p95_ms']} max={b['max_ok_ms']} wall={b['batch_wall_s']}s",
                flush=True,
            )
            time.sleep(0.5)
    return out


# ---------------------------------------------------------------- 情境


def sc_accept(env_info, data, port) -> None:
    res: dict[str, Any] = {}
    for name, life_on in (("accept_core_lifeoff", False), ("accept_life_reads", True)):
        kind = "life" if life_on else "core"
        with AppConnSampler(env_info["db_name"]) as cs:
            with Server(name, env_info, port, life_on=life_on, league_id=data["league_id"]) as srv:
                bp.fire_batch(port, bp.life_plan(data, 6) if life_on else bp.core_plan(data, 2), 1, 30)
                batches = run_batches(srv, data, [(kind, 100, 3), (kind, 150, 3), (kind, 300, 3)])
                g = wait_gate_idle(srv)
        res[name] = {
            "batches": [summarize(b) for b in batches],
            "gate_after": g,
            "conns": cs.report(),
            "stop": srv.stopped_how,
            "raw": [b["raw"] for b in batches],
        }
    save("accept", res)


def sc_busy503(env_info, data, port) -> None:
    res: dict[str, Any] = {}
    extra = {"DB_GATE_WAIT_TIMEOUT": "0.5", "CORS_ORIGINS": ORIGIN}
    with Server("busy503", env_info, port, life_on=True, league_id=data["league_id"], extra=extra, t32_routes=True) as srv:
        tok = data["admin_token"]
        plan = [("slowdb", "/__t32/slowdb?ms=200", tok)] * 300
        b = bp.fire_batch(port, plan, 300, 30.0)
        res["slowdb200ms_c300_wait0.5"] = summarize(b)
        print(f"[t32g] busy503 slowdb c=300: {b['status_counts']} fail_ms={b['fail_ms_min']}..{b['fail_ms_max']}")
        # 503 的標頭（帶 Origin）
        hold = [("slowdb", "/__t32/slowdb?ms=1500", tok)] * 60
        t = threading.Thread(target=bp.fire_batch, args=(port, hold, 60, 30.0))
        t.start()
        time.sleep(0.4)
        r = httpx.get(
            srv.url(f"/api/v1/games/{data['game_ids'][0]}"),
            headers={"Authorization": f"Bearer {tok}", "Origin": ORIGIN},
            timeout=10,
        )
        rl = httpx.get(
            srv.url("/api/v1/life/me"),
            headers={"Authorization": f"Bearer {data['targets'][0]['token']}", "Origin": ORIGIN},
            timeout=10,
        )
        hc = httpx.get(srv.url("/api/v1/health"), timeout=10)
        t.join()
        res["busy_response_core"] = {"status": r.status_code, "headers": dict(r.headers), "body": r.json()}
        res["busy_response_life"] = {"status": rl.status_code, "headers": dict(rl.headers)}
        res["health_while_full"] = {"status": hc.status_code, "ms": hc.elapsed.total_seconds() * 1000}
        res["recovery"] = recovery(srv, data)
        res["gate_after"] = wait_gate_idle(srv)
    # 正式端點本身排隊到逾時：等待上限 0.05 秒，野球人生 300 並行
    extra2 = {"DB_GATE_WAIT_TIMEOUT": "0.05", "CORS_ORIGINS": ORIGIN}
    with Server("busy503_life", env_info, port, life_on=True, league_id=data["league_id"], extra=extra2) as srv:
        bp.fire_batch(port, bp.life_plan(data, 6), 1, 30)
        b = bp.fire_batch(port, bp.life_plan(data, 300), 300, 30.0)
        res["life_c300_wait0.05"] = summarize(b)
        print(f"[t32g] busy503 life c=300 wait=0.05: {b['status_counts']} fail_ms={b['fail_ms_min']}..{b['fail_ms_max']}")
        res["life_recovery"] = recovery(srv, data)
        res["life_gate_after"] = wait_gate_idle(srv)
    save("busy503", res)


def sc_small(env_info, data, port) -> None:
    res: dict[str, Any] = {}
    cases = [
        ("small_5plus10", {"DB_POOL_SIZE": "5", "DB_MAX_OVERFLOW": "10"}, [("core", 100, 2), ("core", 300, 2), ("life", 300, 1)]),
        (
            "small_2plus0",
            {"DB_POOL_SIZE": "2", "DB_MAX_OVERFLOW": "0", "DB_GATE_RESERVED_CONNECTIONS": "0"},
            [("core", 100, 1), ("core", 300, 1), ("life", 100, 1)],
        ),
    ]
    for name, extra, batches in cases:
        with AppConnSampler(env_info["db_name"]) as cs:
            with Server(name, env_info, port, life_on=True, league_id=data["league_id"], extra=extra) as srv:
                bp.fire_batch(port, bp.life_plan(data, 6), 1, 30)
                out = run_batches(srv, data, batches)
                rec = recovery(srv, data)
                g = wait_gate_idle(srv)
        res[name] = {"env": extra, "batches": [summarize(b) for b in out], "recovery": rec, "gate_after": g, "conns": cs.report()}
    extra = {"DB_POOL_SIZE": "2", "DB_MAX_OVERFLOW": "0", "DB_GATE_RESERVED_CONNECTIONS": "0", "DB_GATE_WAIT_TIMEOUT": "0.3"}
    with Server("small_2plus0_wait03", env_info, port, life_on=False, league_id=None, extra=extra, t32_routes=True) as srv:
        plan = [("slowdb", "/__t32/slowdb?ms=100", data["admin_token"])] * 100
        b = bp.fire_batch(port, plan, 100, 30.0)
        print(f"[t32g] small 2+0 wait0.3 slowdb c=100: {b['status_counts']} fail_ms={b['fail_ms_min']}..{b['fail_ms_max']}")
        res["small_2plus0_wait0.3_slowdb100ms_c100"] = {
            "env": extra,
            "batch": summarize(b),
            "recovery": recovery(srv, data),
            "gate_after": wait_gate_idle(srv),
        }
    save("small", res)


def _pct(v: list[float], p: float) -> float:
    return bp.pct(v, p)


def _boot_diff(a: list[float], b: list[float], p: float, n: int = 5000) -> list[float]:
    rng = random.Random(32)
    diffs = []
    for _ in range(n):
        ra = [a[rng.randrange(len(a))] for _ in a]
        rb = [b[rng.randrange(len(b))] for _ in b]
        diffs.append((_pct(rb, p) - _pct(ra, p)) / _pct(ra, p) * 100.0)
    diffs.sort()
    return [round(diffs[int(0.025 * n)], 2), round(diffs[int(0.975 * n)], 2)]


def _boot_mean(v: list[float], n: int = 5000) -> list[float]:
    rng = random.Random(33)
    m = sorted(statistics.mean(v[rng.randrange(len(v))] for _ in v) for _ in range(n))
    return [round(m[int(0.025 * n)], 2), round(m[int(0.975 * n)], 2)]


def sc_finalize_and_chromium(only: set[str], port: int) -> None:
    blocks, warm, meas = FIN_BLOCKS, 2, 18  # 細分交錯：同一聯盟定稿越多越慢，區塊小才抵銷漂移
    per_side = blocks * (warm + meas)
    with isolated_temp_db("fin") as env_info:
        eng = create_engine(env_info["db_url"], future=True)
        from app.core.security import create_access_token

        with sessionmaker(bind=eng, future=True)() as db:
            info = seed_synthetic_season(
                db,
                seed=20263202,
                slug="t32fin",
                n_games=2 * per_side + 4,
                players_per_game=12,
                n_characters=0,
                initial_game_status="in_progress",
                life_enabled=False,
                with_challenges=False,
                with_ref_pool=False,
            )
            db.commit()
        tok = create_access_token(user_id=info["admin_id"], role="admin", league_id=info["league_id"])
        hdr = {"Authorization": f"Bearer {tok}"}
        gids = info["game_ids"]

        def finalize(cli: httpx.Client, gid: int, key: str) -> float:
            t0 = time.perf_counter()
            r = cli.post(
                f"/api/v1/games/{gid}/finalize", json={"data_version": 1, "force": True}, headers={**hdr, "Idempotency-Key": key}
            )
            ms = (time.perf_counter() - t0) * 1000.0
            assert r.status_code == 200 and r.json()["game"]["status"] == "final", r.text[:300]
            return ms

        if not only or "finalize" in only:
            sa: list[float] = []
            sb: list[float] = []
            blocks_out = []
            with (
                Server("fin_A_before", env_info, port, life_on=False, league_id=None, extra=OLD) as a,
                Server("fin_B_after", env_info, port + 1, life_on=False, league_id=None) as b,
                httpx.Client(base_url=a.url(""), timeout=30) as ca,
                httpx.Client(base_url=b.url(""), timeout=30) as cb,
            ):
                assert a.gate()["enabled"] is False and b.gate()["enabled"] is True
                for blk in range(blocks):
                    order = ("A", "B") if blk % 2 == 0 else ("B", "A")  # ABBAAB…
                    for side in order:
                        base = (0 if side == "A" else per_side) + blk * (warm + meas)
                        cli = ca if side == "A" else cb
                        ms = [finalize(cli, gids[base + i], f"t32-{side}-{blk}-{i}") for i in range(warm + meas)]
                        (sa if side == "A" else sb).extend(ms[warm:])
                        blocks_out.append(
                            {"block": blk + 1, "group": side, "p50_ms": _pct(ms[warm:], 50), "p95_ms": _pct(ms[warm:], 95)}
                        )
                        print(f"[t32g] finalize blk={blk + 1} {side}: p50={_pct(ms[warm:], 50):.2f} p95={_pct(ms[warm:], 95):.2f}")
                gate_after = b.gate()
            pair_p50 = []
            for blk in range(1, blocks + 1):
                pa = next(x for x in blocks_out if x["block"] == blk and x["group"] == "A")["p50_ms"]
                pb = next(x for x in blocks_out if x["block"] == blk and x["group"] == "B")["p50_ms"]
                pair_p50.append(round((pb - pa) / pa * 100, 2))
            save(
                "finalize",
                {
                    "A": "修改前：DB_GATE_ENABLED=false、5、10、30",
                    "B": "新預設：閘門開啟、10、30、10",
                    "report_image": "no-op（--disable-report-image）",
                    "n_A": len(sa),
                    "n_B": len(sb),
                    "A_p50_ms": _pct(sa, 50),
                    "A_p95_ms": _pct(sa, 95),
                    "B_p50_ms": _pct(sb, 50),
                    "B_p95_ms": _pct(sb, 95),
                    "B_vs_A_p50_pct": round((_pct(sb, 50) - _pct(sa, 50)) / _pct(sa, 50) * 100, 2),
                    "B_vs_A_p50_ci95_pct": _boot_diff(sa, sb, 50),
                    "B_vs_A_p95_pct": round((_pct(sb, 95) - _pct(sa, 95)) / _pct(sa, 95) * 100, 2),
                    "B_vs_A_p95_ci95_pct": _boot_diff(sa, sb, 95),
                    "paired_block_p50_diff_pct": pair_p50,
                    "paired_block_p50_diff_mean_pct": round(statistics.mean(pair_p50), 2),
                    "paired_block_p50_diff_mean_ci95_pct": _boot_mean(pair_p50),
                    "mean_A_ms": round(statistics.mean(sa), 3),
                    "mean_B_ms": round(statistics.mean(sb), 3),
                    "blocks": blocks_out,
                    "gate_after_B": gate_after,
                    "raw_A_ms": [round(x, 3) for x in sa],
                    "raw_B_ms": [round(x, 3) for x in sb],
                },
            )

        if not only or "chromium" in only:
            res: dict[str, Any] = {}
            data = {"game_ids": gids[:50], "admin_token": tok}
            with AppConnSampler(env_info["db_name"]) as cs:
                with Server("chromium", env_info, port, life_on=False, league_id=None, report_image=True) as srv:
                    with httpx.Client(base_url=srv.url(""), timeout=120) as cli:
                        fin_ms = [finalize(cli, gids[-4 + i], f"t32-chrome-{i}") for i in range(2)]
                        t_after = time.perf_counter()
                        g_during = srv.gate()
                        reads = bp.fire_batch(srv.port, bp.core_plan(data, 100), 100, 45.0)
                        g = srv.gate()
                        while g["in_use"] and time.perf_counter() - t_after < 120:
                            time.sleep(0.2)
                            g = srv.gate()
                        bg_s = round(time.perf_counter() - t_after, 2)
                        img = cli.get(f"/api/v1/games/{gids[-4]}/report/image", headers=hdr)
            with eng.connect() as conn:
                n_img = conn.execute(
                    text("SELECT count(*) FROM report_images WHERE game_id IN (:a, :b)"), {"a": gids[-4], "b": gids[-3]}
                ).scalar_one()
            eng.dispose()
            res.update(
                {
                    "finalize_ms_with_real_chromium": [round(x, 1) for x in fin_ms],
                    "gate_right_after_finalize": g_during,
                    "reads_c100_during_render": summarize(reads),
                    "slots_back_to_zero_after_s": bg_s,
                    "gate_after": g,
                    "report_images_rows_for_2_games": n_img,
                    "image_get_status": img.status_code,
                    "image_json": img.json() if img.status_code == 200 else img.text[:200],
                    "conns": cs.report(),
                }
            )
            print(f"[t32g] chromium: imgs={n_img} reads={reads['status_counts']} bg_s={bg_s} gate={g}")
            save("chromium", res)
        eng.dispose()


def sc_smoke(env_info, data, port) -> None:
    """閘門關閉與開啟（同一個連線池設定）逐一比對狀態碼與標頭；含登入、refresh、上傳。"""
    extra_common = {"CORS_ORIGINS": ORIGIN, "COOKIE_SAMESITE": "lax"}
    gid = data["game_ids"][0]
    life_tok = data["targets"][0]["token"]

    def run(srv: Server) -> list[dict[str, Any]]:
        out = []
        with httpx.Client(base_url=srv.url(""), timeout=30) as c:
            o = {"Origin": ORIGIN}

            def rec(label: str, r: httpx.Response) -> None:
                keep = {
                    k: v
                    for k, v in r.headers.items()
                    if k not in ("date", "server", "content-length", "set-cookie")
                }
                out.append(
                    {
                        "case": label,
                        "status": r.status_code,
                        "headers": keep,
                        "set_cookie_names": sorted({h.split("=", 1)[0] for h in r.headers.get_list("set-cookie")}),
                        "body_code": (r.json().get("code") if r.headers.get("content-type", "").startswith("application/json") and isinstance(r.json(), dict) else None),
                    }
                )

            rec("health", c.get("/api/v1/health", headers=o))
            rec("core_200", c.get(f"/api/v1/games/{gid}", headers={**o, "Authorization": f"Bearer {data['admin_token']}"}))
            rec("core_401", c.get(f"/api/v1/games/{gid}", headers=o))
            rec("not_found_404", c.get("/api/v1/no-such", headers=o))
            rec("life_me_200", c.get("/api/v1/life/me", headers={**o, "Authorization": f"Bearer {life_tok}"}))
            rec("life_401", c.get("/api/v1/life/me", headers=o))
            rec(
                "preflight",
                c.options(
                    f"/api/v1/games/{gid}",
                    headers={**o, "Access-Control-Request-Method": "GET", "Access-Control-Request-Headers": "authorization"},
                ),
            )
            rec("login_bad_401", c.post("/api/v1/auth/login", json={"email": data["admin_email"], "password": "wrong"}, headers=o))
            r = c.post(
                "/api/v1/auth/login",
                json={"email": data["admin_email"], "password": "SynthPass123!", "league_id": data["league_id"]},
                headers=o,
            )
            rec("login_200", r)
            access = r.json().get("access_token")
            rec("refresh_403_no_csrf", c.post("/api/v1/auth/refresh", headers=o))
            rec("refresh_200", c.post("/api/v1/auth/refresh", headers={**o, "X-Requested-With": "statscenter"}))
            rec(
                "upload_201",
                c.post(
                    "/api/v1/media",
                    data={"type": "photo", "game_id": str(gid)},
                    files={"file": ("p.png", PNG_1x1, "image/png")},
                    headers={**o, "Authorization": f"Bearer {access}"},
                ),
            )
            rec("export_stream", c.get(f"/api/v1/games/{gid}/boxscore.xlsx", headers={**o, "Authorization": f"Bearer {access}"}))
            rec("unhandled_exception_500", c.get("/__t32/boom", headers=o))
        return out

    res: dict[str, Any] = {}
    with Server("smoke_gate_off", env_info, port, life_on=True, league_id=data["league_id"], extra={**extra_common, "DB_GATE_ENABLED": "false"}, t32_routes=True) as s0:
        off = run(s0)
    with Server("smoke_gate_on", env_info, port, life_on=True, league_id=data["league_id"], extra=extra_common, t32_routes=True) as s1:
        on = run(s1)
        res["gate_after"] = wait_gate_idle(s1)
    diffs = []
    for a, b in zip(off, on):
        if a != b:
            diffs.append({"case": a["case"], "off": a, "on": b})
    res.update({"gate_off": off, "gate_on": on, "differences": diffs})
    print(f"[t32g] smoke: {len(off)} cases, differences={len(diffs)}; statuses={[(x['case'], x['status']) for x in on]}")
    save("smoke", res)


def sc_worker(port: int) -> None:
    """另建一個尚未結算的聯盟：網頁 300 並行讀取的同時，結算程序連續 --once。"""
    with isolated_temp_db("wrk") as env_info:
        eng = create_engine(env_info["db_url"], future=True)
        from app.core.security import create_access_token

        with sessionmaker(bind=eng, future=True)() as db:
            info = seed_synthetic_season(
                db,
                seed=20263203,
                slug="t32wrk",
                n_games=40,
                players_per_game=30,
                n_characters=36,
                initial_game_status="final",
                life_enabled=True,
                capabilities={"game_mvp": "complete", "batting_steals": "complete"},
                with_challenges=True,
                with_ref_pool=True,
            )
            db.commit()
        eng.dispose()
        data = {
            "game_ids": info["game_ids"],
            "admin_token": create_access_token(user_id=info["admin_id"], role="admin", league_id=info["league_id"]),
        }
        wenv = build_isolated_env(
            db_url=env_info["db_url"] + "?application_name=t32_worker",
            media_dir=env_info["media_dir"],
            life_enabled=True,
            pilot_league_ids=[info["league_id"]],
        )
        stop = threading.Event()
        runs: list[dict[str, Any]] = []

        def worker_loop() -> None:
            while not stop.is_set():
                t0 = time.perf_counter()
                p = subprocess.run(
                    [str(PYTHON_BIN), "-m", "app.life.worker", "--once"],
                    cwd=env_info["work_dir"],
                    env=wenv,
                    capture_output=True,
                    text=True,
                    timeout=300,
                )
                runs.append({"rc": p.returncode, "s": round(time.perf_counter() - t0, 2), "tail": p.stderr[-300:] if p.returncode else ""})

        with AppConnSampler(env_info["db_name"]) as cs:
            with Server("worker_web", env_info, port, life_on=False, league_id=None) as srv:
                wt = threading.Thread(target=worker_loop)
                wt.start()
                batches = []
                t_end = time.monotonic() + 25
                while time.monotonic() < t_end:
                    b = bp.fire_batch(port, bp.core_plan(data, 300), 300, 45.0)
                    batches.append(summarize(b))
                stop.set()
                wt.join()
                g = wait_gate_idle(srv)
        with psycopg.connect(env_info["libpq_url"]) as conn:
            n_cards = conn.execute("SELECT count(*) FROM life_game_results").fetchone()[0]
        res = {
            "web_batches_c300": [{k: b[k] for k in ("status_counts", "p50_ms", "p95_ms")} for b in batches],
            "worker_runs": runs,
            "life_game_results_after": n_cards,
            "gate_after": g,
            "conns": cs.report(),
        }
        print(f"[t32g] worker: runs={len(runs)} rc={Counter(r['rc'] for r in runs)} cards={n_cards} conns={cs.report()}")
        save("worker", res)


def sc_connstorm(env_info, data, port) -> None:
    """對照：不先建連線、300 個 TCP 同時連線時，用戶端在連線階段被重設的次數（作業系統 listen 佇列）。"""
    res: dict[str, Any] = {"somaxconn": subprocess.run(["sysctl", "-n", "kern.ipc.somaxconn"], capture_output=True, text=True).stdout.strip()}
    for name, extra, path in (
        ("health_c300", {}, "/api/v1/health"),
        ("slowdb200_c300_wait30", {"DB_GATE_WAIT_TIMEOUT": "30"}, "/__t32/slowdb?ms=200"),
        ("slowdb200_c300_wait05", {"DB_GATE_WAIT_TIMEOUT": "0.5"}, "/__t32/slowdb?ms=200"),
    ):
        with Server("connstorm_" + name, env_info, port, life_on=False, league_id=None, extra=extra, t32_routes=True):
            b = _fire_raw(port, [("x", path, data["admin_token"])] * 300, 300, 30.0, preconnect=False)
        errs = Counter(r["error"][:60] for r in b["raw"] if r["status"] == 0)
        res[name] = {"status_counts": b["status_counts"], "client_errors": dict(errs)}
        print(f"[t32g] connstorm {name}: {b['status_counts']} {dict(errs)}")
    save("connstorm", res)


def sc_soak(env_info, data, port, seconds: int = 130) -> None:
    extra = {"DB_GATE_WAIT_TIMEOUT": "1.0", "CORS_ORIGINS": ORIGIN}
    stats: Counter[str] = Counter()
    lock = threading.Lock()
    gate_samples: list[dict[str, Any]] = []
    with AppConnSampler(env_info["db_name"]) as cs:
        with Server("soak", env_info, port, life_on=True, league_id=data["league_id"], extra=extra, t32_routes=True) as srv:
            gate_before = srv.gate()
            stop = threading.Event()
            gids = data["game_ids"]

            def pick(rng: random.Random) -> tuple[str, str, str, float]:
                t = data["targets"][rng.randrange(len(data["targets"]))]
                adm = data["admin_token"]
                x = rng.random()
                if x < 0.28:
                    return ("core", f"/api/v1/games/{gids[rng.randrange(len(gids))]}", adm, 30)
                if x < 0.50:
                    ep, fn = bp.LIFE_EPS[rng.randrange(len(bp.LIFE_EPS))]
                    return ("life_" + ep, fn(t), t["token"], 30)
                if x < 0.58:
                    return ("slowdb", f"/__t32/slowdb?ms={rng.randint(20, 300)}", adm, 30)
                if x < 0.63:
                    return ("boom", "/__t32/boom", adm, 30)
                if x < 0.70:
                    return ("stream", "/__t32/stream", adm, 30)
                if x < 0.77:
                    return ("bg", "/__t32/bg", adm, 30)
                if x < 0.80:
                    return ("not_found", "/api/v1/no-such", adm, 30)
                if x < 0.83:
                    return ("unauth", f"/api/v1/games/{gids[0]}", "bad-token", 30)
                # 隨機斷線：用戶端在請求處理中或排隊中放棄
                return ("disconnect", f"/__t32/slowdb?ms={rng.randint(100, 600)}", adm, rng.uniform(0.005, 0.25))

            def user(i: int) -> None:
                rng = random.Random(i)
                while not stop.is_set():
                    kind, path, tok, to = pick(rng)
                    try:
                        with httpx.Client(base_url=srv.url(""), timeout=to) as c:
                            r = c.get(path, headers={"Authorization": f"Bearer {tok}", "Origin": ORIGIN})
                            key = f"{kind}:{r.status_code}"
                            if r.status_code == 503:
                                assert r.headers.get("access-control-allow-origin") == ORIGIN
                                assert r.headers.get("retry-after") == "1"
                    except httpx.TimeoutException:
                        key = f"{kind}:client_timeout"
                    except Exception as exc:
                        key = f"{kind}:{type(exc).__name__}"
                    with lock:
                        stats[key] += 1

            def burster() -> None:
                # 每 15 秒一波 300 並行的慢請求，逼出 503
                while not stop.wait(15):
                    plan = [("burst", "/__t32/slowdb?ms=250", data["admin_token"])] * 300
                    b = bp.fire_batch(srv.port, plan, 300, 30.0)
                    with lock:
                        for k, v in b["status_counts"].items():
                            stats[f"burst:{k}"] += v

            def sampler() -> None:
                while not stop.wait(0.5):
                    try:
                        gate_samples.append(srv.gate())
                    except Exception:
                        pass

            threads = [threading.Thread(target=user, args=(i,)) for i in range(120)]
            threads += [threading.Thread(target=burster), threading.Thread(target=sampler)]
            t0 = time.perf_counter()
            for t in threads:
                t.start()
            time.sleep(seconds)
            stop.set()
            for t in threads:
                t.join()
            dur = round(time.perf_counter() - t0, 1)
            time.sleep(1.0)
            gate_end = wait_gate_idle(srv, 30)
            rec = recovery(srv, {"game_ids": gids, "admin_token": data["admin_token"]})
            gate_final = srv.gate()
    res = {
        "duration_s": dur,
        "env": extra,
        "request_outcomes": dict(sorted(stats.items())),
        "total_requests": sum(stats.values()),
        "gate_before": gate_before,
        "gate_after_load": gate_end,
        "gate_after_recovery_check": gate_final,
        "max_in_use_sampled": max((g["in_use"] for g in gate_samples), default=0),
        "max_waiting_sampled": max((g["waiting"] for g in gate_samples), default=0),
        "recovery": rec,
        "conns": cs.report(),
    }
    print(f"[t32g] soak {dur}s: total={res['total_requests']} gate_end={gate_end} max_in_use={res['max_in_use_sampled']} max_wait={res['max_waiting_sampled']}")
    save("soak", res)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--port", type=int, default=18640)
    ap.add_argument("--soak-seconds", type=int, default=130)
    args = ap.parse_args()
    only = {x for x in args.only.split(",") if x}

    def want(n: str) -> bool:
        return not only or n in only

    if any(want(n) for n in ("accept", "busy503", "small", "smoke", "connstorm", "soak")):
        with isolated_temp_db("gate") as env_info:
            data = bp.seed(env_info)
            eng = create_engine(env_info["db_url"], future=True)
            with eng.connect() as conn:
                data["admin_email"] = conn.execute(
                    text("SELECT email FROM users WHERE email LIKE 'admin-%' ORDER BY id LIMIT 1")
                ).scalar_one()
            eng.dispose()
            print(f"[t32g] db={env_info['db_name']} seeded", flush=True)
            for n, fn in (
                ("accept", sc_accept),
                ("busy503", sc_busy503),
                ("small", sc_small),
                ("smoke", sc_smoke),
                ("connstorm", sc_connstorm),
            ):
                if want(n):
                    fn(env_info, data, args.port)
            if want("soak"):
                sc_soak(env_info, data, args.port, args.soak_seconds)
    if want("finalize") or want("chromium"):
        sc_finalize_and_chromium({x for x in only if x in ("finalize", "chromium")}, args.port)
    if want("worker"):
        sc_worker(args.port)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
