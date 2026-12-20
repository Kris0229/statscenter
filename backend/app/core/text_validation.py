"""Request-wide rejection of NUL bytes and lone UTF-16 surrogates (T44).

PostgreSQL UTF-8 text columns reject NUL (`\\x00`) and lone surrogates
(`\\ud800`-`\\udfff`) with driver/encoding errors that otherwise surface as 500.
This module provides:
  - `has_invalid_text_chars` / `ensure_valid_text`: shared helpers for
    endpoint- and service-level checks (e.g. login email, CLI bootstrap).
  - `RejectInvalidTextMiddleware`: pure ASGI middleware mounted inside CORS
    and LifeNoStore (and outside DbGate) that rejects NUL / lone surrogates
    in URL path, query string, JSON bodies, and form-urlencoded bodies with
    422 `invalid_characters` before any database work runs.

Password fields (`password`, `current_password`, `new_password`) and the
top-level `email` field on `/api/v1/auth/login` are intentionally passed
through to the auth endpoints so existing security semantics stay intact:
  - login invalid email or password -> 401 `invalid_credentials` (rate-limited)
  - change-password invalid current_password -> 400 `invalid_current_password`
  - new password with invalid chars -> 422 `password_invalid_char`
"""
from __future__ import annotations

import json
import logging
from typing import Any
from urllib.parse import parse_qsl

import psycopg
from fastapi import Request
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DataError
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import ApiError

INVALID_CHARS_CODE = "invalid_characters"
INVALID_CHARS_DETAIL = "input contains invalid characters"

_PASSWORD_KEYS = frozenset({"password", "current_password", "new_password"})
_LOGIN_PATH = "/api/v1/auth/login"
_MAX_INSPECT_BYTES = 2 * 1024 * 1024  # 2 MiB safety cap for JSON inspection
_METHODS_WITHOUT_BODY = frozenset({"GET", "HEAD", "OPTIONS"})


def has_invalid_text_chars(value: str) -> bool:
    """Return True if `value` contains NUL or lone UTF-16 surrogates."""
    if "\x00" in value:
        return True
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return True
    return False


def ensure_valid_text(value: str | None, field: str = "input") -> None:
    """Raise 422 `invalid_characters` if `value` contains NUL or lone surrogates."""
    if value is not None and has_invalid_text_chars(value):
        raise ApiError(422, f"{field} contains invalid characters", INVALID_CHARS_CODE)


def _json_contains_invalid_text(
    obj: Any,
    *,
    is_login: bool,
    depth: int = 0,
) -> bool:
    if isinstance(obj, str):
        return has_invalid_text_chars(obj)
    if isinstance(obj, list):
        return any(
            _json_contains_invalid_text(item, is_login=False, depth=depth + 1)
            for item in obj
        )
    if isinstance(obj, dict):
        for key, val in obj.items():
            if isinstance(key, str) and has_invalid_text_chars(key):
                return True
            if isinstance(val, str):
                if key in _PASSWORD_KEYS:
                    continue
                if is_login and depth == 0 and key == "email":
                    continue
                if has_invalid_text_chars(val):
                    return True
            elif _json_contains_invalid_text(val, is_login=False, depth=depth + 1):
                return True
    return False


def _header_value(scope: Scope, name: bytes) -> str:
    for k, v in scope.get("headers") or ():
        if k.lower() == name:
            return v.decode("latin-1")
    return ""


def _should_inspect_json(content_type: str) -> bool:
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type in ("", "application/json") or media_type.endswith("+json")


def _should_inspect_urlencoded(content_type: str) -> bool:
    media_type = content_type.split(";", 1)[0].strip().lower()
    return media_type == "application/x-www-form-urlencoded"


def _reject_response() -> JSONResponse:
    return JSONResponse(
        status_code=422,
        content={"detail": INVALID_CHARS_DETAIL, "code": INVALID_CHARS_CODE},
    )


class RejectInvalidTextMiddleware:
    """Reject NUL bytes and lone Unicode surrogates across HTTP requests."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        if has_invalid_text_chars(path):
            await _reject_response()(scope, receive, send)
            return

        raw_qs: bytes = scope.get("query_string", b"")
        if raw_qs:
            try:
                qs_text = raw_qs.decode("utf-8")
            except UnicodeDecodeError:
                await _reject_response()(scope, receive, send)
                return
            for k, v in parse_qsl(qs_text, keep_blank_values=True):
                if has_invalid_text_chars(k) or has_invalid_text_chars(v):
                    await _reject_response()(scope, receive, send)
                    return

        method = scope.get("method", "GET").upper()
        content_type = _header_value(scope, b"content-type")
        inspect_json = method not in _METHODS_WITHOUT_BODY and _should_inspect_json(content_type)
        inspect_form = method not in _METHODS_WITHOUT_BODY and _should_inspect_urlencoded(content_type)

        if not inspect_json and not inspect_form:
            await self.app(scope, receive, send)
            return

        chunks: list[bytes] = []
        total = 0
        more_body = True
        overflowed = False

        while more_body:
            message = await receive()
            msg_type = message.get("type")
            if msg_type == "http.disconnect":
                await self.app(scope, receive, send)
                return
            if msg_type != "http.request":
                continue
            chunk = message.get("body", b"")
            if chunk:
                chunks.append(chunk)
                total += len(chunk)
            more_body = bool(message.get("more_body", False))
            if total > _MAX_INSPECT_BYTES:
                overflowed = True
                break

        buffered = b"".join(chunks)

        if not overflowed and buffered:
            try:
                text = buffered.decode("utf-8")
            except UnicodeDecodeError:
                await _reject_response()(scope, receive, send)
                return

            if inspect_json:
                # Fast path: valid UTF-8 JSON without literal NUL or \u escapes
                # cannot decode into strings containing NUL or lone surrogates.
                if "\x00" in text or "\\u" in text:
                    try:
                        parsed = json.loads(text)
                    except (ValueError, RecursionError):
                        parsed = None
                    if parsed is not None and _json_contains_invalid_text(
                        parsed, is_login=(path == _LOGIN_PATH),
                    ):
                        await _reject_response()(scope, receive, send)
                        return
            elif inspect_form:
                for k, v in parse_qsl(text, keep_blank_values=True):
                    if has_invalid_text_chars(k) or has_invalid_text_chars(v):
                        await _reject_response()(scope, receive, send)
                        return

        sent_buffered = False

        async def replay_receive() -> Message:
            nonlocal sent_buffered
            if not sent_buffered:
                sent_buffered = True
                return {
                    "type": "http.request",
                    "body": buffered,
                    "more_body": overflowed and more_body,
                }
            return await receive()

        await self.app(scope, replay_receive, send)


# --- Fallback for what the middleware cannot see (T46) ----------------------
# Multipart text fields, JSON bodies past the 2 MiB inspection cap and
# non-UTF-8 JSON (e.g. UTF-16LE) reach the endpoints unchecked; a NUL or lone
# surrogate in them only fails when the database driver encodes it. These
# handlers turn exactly those failures into the middleware's 422. Anything
# they cannot positively identify is re-raised, so it stays a logged 500.
# The request's session is rolled back by get_db closing it as the exception
# passes through the dependency, before the handler runs.

# character_not_in_repertoire ("invalid byte sequence for encoding") and
# untranslatable_character: the server rejecting the text's encoding.
_INVALID_TEXT_SQLSTATES = frozenset({"22021", "22P05"})
# psycopg refuses NUL on the client side, before sending, with no SQLSTATE.
_PSYCOPG_NUL_MESSAGE = "cannot contain NUL (0x00) bytes"

_log = logging.getLogger(__name__)


def is_invalid_text_db_error(exc: DataError) -> bool:
    orig = exc.orig
    sqlstate = getattr(orig, "sqlstate", None)
    if sqlstate in _INVALID_TEXT_SQLSTATES:
        return True
    return (
        sqlstate is None
        and isinstance(orig, psycopg.DataError)
        and _PSYCOPG_NUL_MESSAGE in str(orig)
    )


def is_invalid_text_encode_error(exc: UnicodeEncodeError) -> bool:
    # A lone surrogate being encoded as UTF-8 (what psycopg does with text).
    encoding = exc.encoding.lower().replace("-", "").replace("_", "")
    return encoding == "utf8" and exc.reason == "surrogates not allowed"


async def invalid_text_db_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, DataError) or not is_invalid_text_db_error(exc):
        raise exc
    _log.warning("invalid characters reached the database: %s %s", request.method, request.url.path)
    return _reject_response()


async def invalid_text_encode_error_handler(request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, UnicodeEncodeError) or not is_invalid_text_encode_error(exc):
        raise exc
    _log.warning("invalid characters reached the database: %s %s", request.method, request.url.path)
    return _reject_response()
