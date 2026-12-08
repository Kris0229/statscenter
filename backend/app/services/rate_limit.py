"""In-memory sliding-window login rate limiter (SPEC §4.5).

Tracks failed login attempts per normalized email (default: 10 failures within
15 minutes -> 429 `rate_limited` with `Retry-After`) and optionally per client
IP from `X-Forwarded-For` when `RATE_LIMIT_TRUST_XFF=true` (default: 50
failures within 15 minutes).

Time source is injectable (`login_limiter.clock`) so tests advance time
deterministically without `sleep()`.
"""
from collections import deque
from collections.abc import Callable
import math
import threading
import time

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.config import get_settings


class LoginRateLimiter:
    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self._default_clock: Callable[[], float] = clock or time.monotonic
        self.clock: Callable[[], float] = self._default_clock
        self._email_failures: dict[str, deque[float]] = {}
        self._ip_failures: dict[str, deque[float]] = {}
        self._lock = threading.Lock()

    def reset(self) -> None:
        with self._lock:
            self._email_failures.clear()
            self._ip_failures.clear()
            self.clock = self._default_clock

    @staticmethod
    def _normalize_email(email: str) -> str:
        return email.strip().lower()

    @staticmethod
    def _prune(bucket: deque[float], cutoff: float) -> None:
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()

    def check_blocked(self, email: str, ip: str | None = None) -> int | None:
        """Return `Retry-After` seconds (>= 1) if blocked, or None if allowed."""
        settings = get_settings()
        window = settings.RATE_LIMIT_WINDOW_SECONDS
        now = self.clock()
        cutoff = now - window
        email_key = self._normalize_email(email)

        with self._lock:
            retry_after = 0

            email_bucket = self._email_failures.get(email_key)
            if email_bucket is not None:
                self._prune(email_bucket, cutoff)
                if not email_bucket:
                    del self._email_failures[email_key]
                elif len(email_bucket) >= settings.RATE_LIMIT_EMAIL_MAX_FAILURES:
                    retry_after = max(retry_after, max(1, math.ceil(email_bucket[0] + window - now)))

            if settings.RATE_LIMIT_TRUST_XFF and ip:
                ip_bucket = self._ip_failures.get(ip)
                if ip_bucket is not None:
                    self._prune(ip_bucket, cutoff)
                    if not ip_bucket:
                        del self._ip_failures[ip]
                    elif len(ip_bucket) >= settings.RATE_LIMIT_IP_MAX_FAILURES:
                        retry_after = max(retry_after, max(1, math.ceil(ip_bucket[0] + window - now)))

            return retry_after if retry_after > 0 else None

    def record_failure(self, email: str, ip: str | None = None) -> None:
        settings = get_settings()
        window = settings.RATE_LIMIT_WINDOW_SECONDS
        now = self.clock()
        cutoff = now - window
        email_key = self._normalize_email(email)

        with self._lock:
            email_bucket = self._email_failures.setdefault(email_key, deque())
            self._prune(email_bucket, cutoff)
            email_bucket.append(now)

            if settings.RATE_LIMIT_TRUST_XFF and ip:
                ip_bucket = self._ip_failures.setdefault(ip, deque())
                self._prune(ip_bucket, cutoff)
                ip_bucket.append(now)

    def record_success(self, email: str) -> None:
        email_key = self._normalize_email(email)
        with self._lock:
            self._email_failures.pop(email_key, None)


login_limiter = LoginRateLimiter()


def extract_client_ip(request: Request) -> str | None:
    """Client IP for rate limiting; only trusts X-Forwarded-For when enabled."""
    if not get_settings().RATE_LIMIT_TRUST_XFF:
        return None
    xff = request.headers.get("x-forwarded-for")
    if xff:
        first = xff.split(",")[0].strip()
        if first:
            return first
    return request.client.host if request.client else None


def rate_limited_response(retry_after: int) -> JSONResponse:
    return JSONResponse(
        status_code=429,
        content={
            "detail": "too many failed login attempts, please try again later",
            "code": "rate_limited",
        },
        headers={"Retry-After": str(retry_after)},
    )
