"""資料庫名額閘門（T32）。

問題：每個請求在驗證身分時取得一條資料庫連線，持有到 get_db 收尾才歸還；期間它會多次
排隊等 AnyIO 執行緒（預設 40 條）。同時處理中的請求數達到「連線池上限＋執行緒數」時，
所有執行緒都卡在等連線，而所有連線都被在等執行緒的請求持有，就互相卡死到 pool_timeout。

做法：在任何同步處理（也就是任何資料庫工作）開始之前，先在事件迴圈上取得一個名額；
名額數＝連線池上限減去保留數。拿到名額的請求一定拿得到連線，執行緒也只會被拿到名額的
請求使用，就不會互等。拿不到名額的請求只在事件迴圈上等待（不占執行緒、不占連線），
超過等待上限回 503 並帶 Retry-After。

名額在下游 ASGI 應用整個結束時才歸還：串流回應送完、BackgroundTasks 執行完（Starlette
在同一次呼叫裡、回應送出後才執行背景工作，而 get_db 的收尾也在那之後）、或發生例外時。
用戶端中途斷線不會讓 uvicorn 取消請求，請求照常跑完後歸還；任務被取消時同樣在 finally 歸還。
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections import deque

from starlette.types import ASGIApp, Receive, Scope, Send

logger = logging.getLogger(__name__)

BUSY_BODY = json.dumps(
    {"detail": "Server is busy, please retry shortly", "code": "server_busy"},
).encode()


class DbGate:
    """先到先得的名額計數器；只在單一事件迴圈上使用。"""

    def __init__(self, limit: int, wait_timeout: float) -> None:
        if limit < 1:
            raise ValueError("DbGate limit must be at least 1")
        self.limit = limit
        self.wait_timeout = wait_timeout
        self._in_use = 0
        self._waiters: deque[asyncio.Future[None]] = deque()

    @property
    def in_use(self) -> int:
        return self._in_use

    @property
    def waiting(self) -> int:
        return sum(1 for f in self._waiters if not f.done())

    async def acquire(self, timeout: float) -> bool:
        """取得名額回 True；等待超過 timeout 秒回 False。被取消時不會留下名額。"""
        if self._in_use < self.limit and not self._waiters:
            self._in_use += 1
            return True
        fut: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._waiters.append(fut)
        try:
            async with asyncio.timeout(timeout):
                await fut
        except BaseException as exc:
            if fut.done() and not fut.cancelled():
                # 放棄的同時剛好被交接到名額：交給下一位（或歸還）。
                self.release()
            else:
                fut.cancel()
                try:
                    self._waiters.remove(fut)
                except ValueError:
                    pass
            if isinstance(exc, TimeoutError):
                return False
            raise
        return True

    def release(self) -> None:
        """歸還名額：有人在等就直接交接（使用數不變），否則使用數減一。"""
        while self._waiters:
            fut = self._waiters.popleft()
            if not fut.done():
                fut.set_result(None)
                return
        self._in_use -= 1


class DbGateMiddleware:
    """純 ASGI middleware（不緩衝回應）。exempt_paths 的請求不經過閘門。"""

    def __init__(
        self, app: ASGIApp, *, gate: DbGate, exempt_paths: frozenset[str], retry_after: int = 1
    ) -> None:
        self.app = app
        self.gate = gate
        self.exempt_paths = exempt_paths
        self.retry_after = retry_after

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or scope.get("path") in self.exempt_paths:
            await self.app(scope, receive, send)
            return
        if not await self.gate.acquire(self.gate.wait_timeout):
            logger.warning(
                "db gate: request rejected with 503 after waiting %.1fs (limit=%d, waiting=%d)",
                self.gate.wait_timeout,
                self.gate.limit,
                self.gate.waiting,
            )
            await send(
                {
                    "type": "http.response.start",
                    "status": 503,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(BUSY_BODY)).encode()),
                        (b"retry-after", str(self.retry_after).encode()),
                    ],
                }
            )
            await send({"type": "http.response.body", "body": BUSY_BODY})
            return
        try:
            await self.app(scope, receive, send)
        finally:
            self.gate.release()
