"""T32 真實 uvicorn 啟動包裝腳本（改寫自 handoff/bl16/uvicorn_entry.py；不改任何產品程式）。

量測用的附加功能（只存在於這個量測行程，產品不會有）：
- --limit-concurrency：傳給 uvicorn。
- --t32-routes：在產品 app 上加幾條量測路由（經過閘門與所有 middleware）：
  /__t32/boom（未處理例外）、/__t32/stream（慢串流）、/__t32/bg（背景工作使用資料庫）、
  /__t32/slowdb?ms=（持有連線 ms 毫秒）。
- 外包一層只回應 /__t32/gate 的 ASGI（不經過閘門），回報閘門的 in_use / waiting / limit 與峰值。
"""

import argparse
import json
import sys
import time

sys.dont_write_bytecode = True

import uvicorn  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--disable-report-image", action="store_true")
    parser.add_argument("--limit-concurrency", type=int, default=None)
    parser.add_argument("--t32-routes", action="store_true")
    args = parser.parse_args()

    from app.main import app

    if args.disable_report_image:
        from app.services import report_image

        report_image.generate_report_image_job = lambda _game_id: None  # type: ignore[assignment]

    peak = {"in_use": 0, "waiting": 0}

    if args.t32_routes:
        from fastapi import BackgroundTasks, Depends
        from fastapi.responses import StreamingResponse
        from sqlalchemy import text
        from sqlalchemy.orm import Session

        from app.db.session import SessionLocal, get_db

        def boom() -> dict:
            raise RuntimeError("t32 boom")

        def stream() -> StreamingResponse:
            def gen():
                for i in range(5):
                    time.sleep(0.02)
                    yield f"{i}\n".encode()

            return StreamingResponse(gen(), media_type="text/plain")

        def _bg_job() -> None:
            with SessionLocal() as s:
                s.execute(text("SELECT pg_sleep(0.1)"))

        def bg(background_tasks: BackgroundTasks, db: Session = Depends(get_db)) -> dict:  # noqa: B008
            db.execute(text("SELECT 1"))
            background_tasks.add_task(_bg_job)
            return {"ok": True}

        def slowdb(ms: int = 100, db: Session = Depends(get_db)) -> dict:
            db.execute(text("SELECT pg_sleep(:s)"), {"s": ms / 1000.0})
            return {"ok": True}

        app.add_api_route("/__t32/boom", boom, methods=["GET"])
        app.add_api_route("/__t32/stream", stream, methods=["GET"])
        app.add_api_route("/__t32/bg", bg, methods=["GET"])
        app.add_api_route("/__t32/slowdb", slowdb, methods=["GET"])

    gate = getattr(app.state, "db_gate", None)
    if gate is not None:
        orig_acquire = gate.acquire

        async def acquire_tracked(timeout: float) -> bool:
            peak["waiting"] = max(peak["waiting"], gate.waiting + 1)
            ok = await orig_acquire(timeout)
            peak["in_use"] = max(peak["in_use"], gate.in_use)
            return ok

        gate.acquire = acquire_tracked  # type: ignore[method-assign]

    async def outer(scope, receive, send):
        if scope["type"] == "http" and scope.get("path") == "/__t32/gate":
            body = json.dumps(
                {"enabled": False}
                if gate is None
                else {
                    "enabled": True,
                    "limit": gate.limit,
                    "wait_timeout": gate.wait_timeout,
                    "in_use": gate.in_use,
                    "waiting": gate.waiting,
                    "queue_len": len(gate._waiters),
                    "peak_in_use": peak["in_use"],
                    "peak_waiting": peak["waiting"],
                }
            ).encode()
            await send(
                {"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"application/json")]}
            )
            await send({"type": "http.response.body", "body": body})
            return
        await app(scope, receive, send)

    uvicorn.run(
        outer,
        host=args.host,
        port=args.port,
        log_level="warning",
        access_log=False,
        limit_concurrency=args.limit_concurrency,
    )


if __name__ == "__main__":
    main()
