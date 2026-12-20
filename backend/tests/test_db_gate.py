"""T32：資料庫名額閘門（app/core/db_gate.py）。

名額不可洩漏：例外、用戶端斷線、逾時（503）、取消、串流、背景工作之後都要回到 0。
"""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi import BackgroundTasks, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.testclient import TestClient
from pydantic import ValidationError
from starlette.responses import StreamingResponse

from app.core.config import Settings, get_settings
from app.core.db_gate import DbGate, DbGateMiddleware
from app.main import app as fastapi_app

BACKEND_DIR = Path(__file__).resolve().parent.parent
HEALTH = frozenset({"/api/v1/health"})


def _scope(path: str = "/api/v1/games/1") -> dict:
    return {"type": "http", "method": "GET", "path": path, "headers": [], "query_string": b""}


async def _noop_receive() -> dict:
    return {"type": "http.request", "body": b"", "more_body": False}


class _Sent:
    def __init__(self) -> None:
        self.messages: list[dict] = []

    async def __call__(self, message: dict) -> None:
        self.messages.append(message)

    @property
    def status(self) -> int | None:
        return next(
            (m["status"] for m in self.messages if m["type"] == "http.response.start"), None
        )


async def _ok_app(scope, receive, send) -> None:
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


def _assert_idle(gate: DbGate) -> None:
    assert gate.in_use == 0
    assert gate.waiting == 0
    assert not gate._waiters


# ---- DbGate --------------------------------------------------------------


def test_gate_fifo_handoff_and_back_to_zero():
    async def main():
        gate = DbGate(2, wait_timeout=5)
        assert await gate.acquire(1) and await gate.acquire(1)
        order: list[int] = []

        async def waiter(i: int) -> None:
            assert await gate.acquire(5)
            order.append(i)

        tasks = [asyncio.create_task(waiter(i)) for i in range(3)]
        await asyncio.sleep(0)
        assert gate.waiting == 3 and gate.in_use == 2
        for _ in range(3):
            gate.release()
            await asyncio.sleep(0)
        await asyncio.gather(*tasks)
        assert order == [0, 1, 2]
        assert gate.in_use == 2  # 交接不改變使用數
        gate.release()
        gate.release()
        _assert_idle(gate)

    asyncio.run(main())


def test_gate_timeout_returns_false_without_leak():
    async def main():
        gate = DbGate(1, wait_timeout=5)
        assert await gate.acquire(1)
        assert await gate.acquire(0.02) is False
        assert gate.in_use == 1 and gate.waiting == 0
        gate.release()
        _assert_idle(gate)
        assert await gate.acquire(0.02)  # 立即恢復
        gate.release()
        _assert_idle(gate)

    asyncio.run(main())


def test_gate_cancel_while_waiting_without_leak():
    async def main():
        gate = DbGate(1, wait_timeout=5)
        assert await gate.acquire(1)
        t = asyncio.create_task(gate.acquire(5))
        await asyncio.sleep(0)
        assert gate.waiting == 1
        t.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t
        assert gate.waiting == 0 and gate.in_use == 1
        gate.release()
        _assert_idle(gate)

    asyncio.run(main())


def test_gate_handoff_racing_with_cancel_passes_slot_on():
    """名額剛交接給等待者、它卻在醒來前被取消：名額必須交給下一位，不可遺失。"""

    async def main():
        gate = DbGate(1, wait_timeout=5)
        assert await gate.acquire(1)
        t1 = asyncio.create_task(gate.acquire(5))
        t2 = asyncio.create_task(gate.acquire(5))
        await asyncio.sleep(0)
        gate.release()  # 交給 t1
        t1.cancel()  # t1 醒來前被取消
        with pytest.raises(asyncio.CancelledError):
            await t1
        assert await t2 is True  # 名額轉給 t2
        assert gate.in_use == 1
        gate.release()
        _assert_idle(gate)

    asyncio.run(main())


def test_gate_rejects_zero_limit():
    with pytest.raises(ValueError):
        DbGate(0, wait_timeout=1)


# ---- DbGateMiddleware（純 ASGI）---------------------------------------------


def test_middleware_releases_on_exception():
    async def boom(scope, receive, send):
        raise RuntimeError("boom")

    async def main():
        gate = DbGate(1, wait_timeout=1)
        mw = DbGateMiddleware(boom, gate=gate, exempt_paths=HEALTH)
        with pytest.raises(RuntimeError):
            await mw(_scope(), _noop_receive, _Sent())
        _assert_idle(gate)

    asyncio.run(main())


def test_middleware_503_with_retry_after_when_wait_times_out():
    called = []

    async def app(scope, receive, send):
        called.append(1)
        await _ok_app(scope, receive, send)

    async def main():
        gate = DbGate(1, wait_timeout=0.02)
        mw = DbGateMiddleware(app, gate=gate, exempt_paths=HEALTH)
        assert await gate.acquire(1)
        sent = _Sent()
        await mw(_scope(), _noop_receive, sent)
        assert sent.status == 503
        headers = dict(sent.messages[0]["headers"])
        assert headers[b"retry-after"] == b"1"
        assert headers[b"content-type"] == b"application/json"
        assert json.loads(sent.messages[1]["body"]) == {
            "detail": "Server is busy, please retry shortly",
            "code": "server_busy",
        }
        assert called == []
        gate.release()
        _assert_idle(gate)
        ok = _Sent()
        await mw(_scope(), _noop_receive, ok)  # 之後立即恢復
        assert ok.status == 200
        _assert_idle(gate)

    asyncio.run(main())


def test_middleware_holds_slot_until_stream_finishes():
    seen: list[int] = []

    async def main():
        gate = DbGate(2, wait_timeout=1)

        async def streaming(scope, receive, send):
            await send({"type": "http.response.start", "status": 200, "headers": []})
            for i in range(3):
                seen.append(gate.in_use)
                await send(
                    {"type": "http.response.body", "body": str(i).encode(), "more_body": True}
                )
                await asyncio.sleep(0)
            await send({"type": "http.response.body", "body": b"", "more_body": False})

        mw = DbGateMiddleware(streaming, gate=gate, exempt_paths=HEALTH)
        await mw(_scope(), _noop_receive, _Sent())
        _assert_idle(gate)

    asyncio.run(main())
    assert seen == [1, 1, 1]


def test_middleware_releases_after_client_disconnect():
    async def main():
        gate = DbGate(1, wait_timeout=5)

        async def disconnected():
            return {"type": "http.disconnect"}

        async def app(scope, receive, send):
            msg = await receive()
            assert msg["type"] == "http.disconnect"
            # uvicorn 會丟掉斷線後的 send；這裡照常結束

        mw = DbGateMiddleware(app, gate=gate, exempt_paths=HEALTH)
        await mw(_scope(), disconnected, _Sent())
        _assert_idle(gate)

        # 排隊中斷線：輪到時照常跑完並歸還
        assert await gate.acquire(1)
        t = asyncio.create_task(mw(_scope(), disconnected, _Sent()))
        await asyncio.sleep(0)
        assert gate.waiting == 1
        gate.release()
        await t
        _assert_idle(gate)

    asyncio.run(main())


def test_middleware_releases_when_request_task_cancelled():
    async def main():
        gate = DbGate(1, wait_timeout=5)
        started = asyncio.Event()

        async def slow(scope, receive, send):
            started.set()
            await asyncio.sleep(10)

        mw = DbGateMiddleware(slow, gate=gate, exempt_paths=HEALTH)
        running = asyncio.create_task(mw(_scope(), _noop_receive, _Sent()))
        await started.wait()
        queued = asyncio.create_task(mw(_scope(), _noop_receive, _Sent()))
        await asyncio.sleep(0)
        assert gate.in_use == 1 and gate.waiting == 1
        queued.cancel()
        running.cancel()
        for t in (queued, running):
            with pytest.raises(asyncio.CancelledError):
                await t
        _assert_idle(gate)

    asyncio.run(main())


def test_middleware_exempt_path_and_non_http_bypass_full_gate():
    async def main():
        gate = DbGate(1, wait_timeout=5)
        mw = DbGateMiddleware(_ok_app, gate=gate, exempt_paths=HEALTH)
        assert await gate.acquire(1)
        sent = _Sent()
        await asyncio.wait_for(mw(_scope("/api/v1/health"), _noop_receive, sent), 1)
        assert sent.status == 200
        seen = []

        async def lifespan_app(scope, receive, send):
            seen.append(scope["type"])

        await asyncio.wait_for(
            DbGateMiddleware(lifespan_app, gate=gate, exempt_paths=HEALTH)(
                {"type": "lifespan"}, None, None
            ),
            1,
        )
        assert seen == ["lifespan"]
        assert gate.in_use == 1
        gate.release()
        _assert_idle(gate)

    asyncio.run(main())


def _mini_app(gate: DbGate) -> FastAPI:
    app = FastAPI()
    app.add_middleware(DbGateMiddleware, gate=gate, exempt_paths=HEALTH)
    app.add_middleware(
        CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"]
    )
    return app


def test_background_task_runs_inside_the_slot():
    """BackgroundTasks 在回應送出後才執行，仍算在同一個名額裡；完成後才歸還。"""
    gate = DbGate(3, wait_timeout=1)
    app = _mini_app(gate)
    during: list[int] = []

    @app.get("/bg")
    def bg(background_tasks: BackgroundTasks) -> dict:
        background_tasks.add_task(lambda: during.append(gate.in_use))
        return {"ok": True}

    @app.get("/stream")
    def stream() -> StreamingResponse:
        return StreamingResponse(iter([b"a", b"b"]), media_type="text/plain")

    @app.get("/boom")
    def boom() -> dict:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as c:
        assert c.get("/bg").status_code == 200
        assert during == [1]
        assert c.get("/stream").text == "ab"
        assert c.get("/boom").status_code == 500
    _assert_idle(gate)


# ---- 掛在正式 app 上 --------------------------------------------------------


def test_app_mounts_gate_inside_cors():
    classes = [m.cls for m in fastapi_app.user_middleware]  # [0] 是最外層
    assert classes.index(CORSMiddleware) < classes.index(DbGateMiddleware)
    gate = fastapi_app.state.db_gate
    s = get_settings()
    assert gate.limit == s.db_gate_limit
    assert gate.wait_timeout == s.DB_GATE_WAIT_TIMEOUT


def test_app_503_carries_cors_and_no_store_and_health_bypasses(monkeypatch):
    gate: DbGate = fastapi_app.state.db_gate
    monkeypatch.setattr(gate, "_in_use", gate.limit)  # 名額全滿
    monkeypatch.setattr(gate, "wait_timeout", 0.02)
    origin = {"Origin": "http://localhost:5173"}
    with TestClient(fastapi_app) as c:
        r = c.get("/api/v1/games/1", headers=origin)
        assert r.status_code == 503
        assert r.headers["retry-after"] == "1"
        assert r.headers["access-control-allow-origin"] == "*"
        assert r.json()["code"] == "server_busy"
        life = c.get("/api/v1/life/me", headers=origin)
        assert life.status_code == 503
        assert life.headers["cache-control"] == "private, no-store"
        assert life.headers["access-control-allow-origin"] == "*"
        pre = c.options(
            "/api/v1/games/1", headers={**origin, "Access-Control-Request-Method": "GET"}
        )  # 預檢由外層 CORS 直接回應，不排隊
        assert pre.status_code == 200
        assert c.get("/api/v1/health").status_code == 200
    assert gate.waiting == 0


def test_app_errors_keep_cors_headers_and_gate_returns_to_zero(client):
    gate: DbGate = fastapi_app.state.db_gate
    origin = {"Origin": "http://localhost:5173"}
    r = client.get("/api/v1/games/1", headers=origin)  # 沒有登入
    assert r.status_code == 401
    assert r.headers["access-control-allow-origin"] == "*"
    assert client.get("/api/v1/no-such-path", headers=origin).status_code == 404
    _assert_idle(gate)


# ---- 設定 ------------------------------------------------------------------


@pytest.fixture
def clean_gate_env(monkeypatch):
    for name in (
        "DB_POOL_SIZE",
        "DB_MAX_OVERFLOW",
        "DB_GATE_ENABLED",
        "DB_GATE_RESERVED_CONNECTIONS",
        "DB_GATE_WAIT_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_gate_settings_defaults(clean_gate_env):
    s = Settings(_env_file=None)
    assert s.DB_GATE_ENABLED is True
    assert s.DB_GATE_RESERVED_CONNECTIONS == 2
    assert s.DB_GATE_WAIT_TIMEOUT == 10.0
    assert s.db_gate_limit == 38


def test_gate_settings_env_overrides(clean_gate_env):
    clean_gate_env.setenv("DB_POOL_SIZE", "5")
    clean_gate_env.setenv("DB_MAX_OVERFLOW", "10")
    clean_gate_env.setenv("DB_GATE_RESERVED_CONNECTIONS", "3")
    clean_gate_env.setenv("DB_GATE_WAIT_TIMEOUT", "2.5")
    clean_gate_env.setenv("DB_GATE_ENABLED", "false")
    s = Settings(_env_file=None)
    assert (s.db_gate_limit, s.DB_GATE_WAIT_TIMEOUT, s.DB_GATE_ENABLED) == (12, 2.5, False)


@pytest.mark.parametrize(
    "env",
    [
        {"DB_GATE_RESERVED_CONNECTIONS": "-1"},
        {"DB_GATE_RESERVED_CONNECTIONS": "40"},  # 10 + 30 - 40 = 0 個名額
        {"DB_POOL_SIZE": "2", "DB_MAX_OVERFLOW": "0"},  # 2 + 0 - 2 = 0
        {"DB_GATE_WAIT_TIMEOUT": "0"},
        {"DB_GATE_WAIT_TIMEOUT": "121"},
        {"DB_GATE_ENABLED": "maybe"},
    ],
)
def test_gate_settings_invalid(clean_gate_env, env):
    for k, v in env.items():
        clean_gate_env.setenv(k, v)
    with pytest.raises(ValidationError):
        Settings(_env_file=None)


def test_gate_disabled_allows_any_reserve(clean_gate_env):
    clean_gate_env.setenv("DB_GATE_ENABLED", "false")
    clean_gate_env.setenv("DB_GATE_RESERVED_CONNECTIONS", "40")
    assert Settings(_env_file=None).DB_GATE_ENABLED is False


def _import_app_in_fresh_process(tmp_path, extra: dict[str, str]) -> list:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(BACKEND_DIR),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DATABASE_URL": "postgresql+psycopg://u:p@127.0.0.1:1/not_used",
        "MEDIA_LOCAL_DIR": str(tmp_path / "media"),
        **extra,
    }
    code = (
        "import json; from app.main import app; g = getattr(app.state, 'db_gate', None); "
        "print(json.dumps([[m.cls.__name__ for m in app.user_middleware], "
        "None if g is None else [g.limit, g.wait_timeout]]))"
    )
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return json.loads(out.stdout.strip().splitlines()[-1])


def test_env_reaches_gate_in_fresh_process(tmp_path):
    names, gate = _import_app_in_fresh_process(
        tmp_path, {"DB_POOL_SIZE": "5", "DB_MAX_OVERFLOW": "10", "DB_GATE_WAIT_TIMEOUT": "3"}
    )
    assert names == [
        "LifeNoStoreMiddleware",
        "CORSMiddleware",
        "RejectInvalidTextMiddleware",
        "DbGateMiddleware",
    ]
    assert gate == [13, 3.0]


def test_gate_disabled_restores_original_middleware_stack(tmp_path):
    names, gate = _import_app_in_fresh_process(tmp_path, {"DB_GATE_ENABLED": "false"})
    assert names == ["LifeNoStoreMiddleware", "CORSMiddleware", "RejectInvalidTextMiddleware"]
    assert gate is None


def _import_app_stderr(tmp_path, extra: dict[str, str]) -> str:
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "PYTHONPATH": str(BACKEND_DIR),
        "PYTHONDONTWRITEBYTECODE": "1",
        "DATABASE_URL": "postgresql+psycopg://u:p@127.0.0.1:1/not_used",
        "MEDIA_LOCAL_DIR": str(tmp_path / "media"),
        **extra,
    }
    out = subprocess.run(
        [sys.executable, "-c", "import app.main"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    return out.stderr


def test_zero_reserved_connections_logs_a_startup_warning(tmp_path):
    err = _import_app_stderr(tmp_path, {"DB_GATE_RESERVED_CONNECTIONS": "0"})
    assert "DB_GATE_RESERVED_CONNECTIONS=0" in err


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"DB_GATE_RESERVED_CONNECTIONS": "1"},
        {"DB_GATE_ENABLED": "false", "DB_GATE_RESERVED_CONNECTIONS": "0"},
    ],
)
def test_no_reserved_warning_otherwise(tmp_path, extra):
    assert "DB_GATE_RESERVED_CONNECTIONS=0" not in _import_app_stderr(tmp_path, extra)
