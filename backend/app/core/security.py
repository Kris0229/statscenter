from datetime import datetime, timedelta, timezone

from fastapi import Response
from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import get_settings
from app.core.errors import ApiError

_pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

PASSWORD_MIN_LENGTH = 8
PASSWORD_MAX_BYTES = 72


def validate_new_password(password: str) -> None:
    """Validate a newly set password (T37): at least 8 characters, not all
    whitespace, no NUL or lone-surrogate characters, and at most 72 UTF-8 bytes
    (bcrypt's input limit). Preserves leading/trailing whitespace as entered.
    Never apply to login or existing-password verification so legacy passwords
    keep working."""
    if not password or not password.strip():
        raise ApiError(422, "password cannot be blank", "password_blank")
    if "\x00" in password:
        raise ApiError(422, "password cannot contain NUL characters", "password_invalid_char")
    try:
        encoded = password.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ApiError(422, "password contains invalid characters", "password_invalid_char") from exc
    if len(password) < PASSWORD_MIN_LENGTH:
        raise ApiError(
            422,
            f"password must be at least {PASSWORD_MIN_LENGTH} characters",
            "password_too_short",
        )
    if len(encoded) > PASSWORD_MAX_BYTES:
        raise ApiError(
            422,
            f"password must be at most {PASSWORD_MAX_BYTES} bytes",
            "password_too_long",
        )


def _bcrypt_secret(password: str) -> bytes:
    """Encode as UTF-8 and cap at bcrypt's 72-byte limit. Matches bcrypt
    4.0.1's silent truncation so legacy >72-byte hashes keep verifying and
    never raise ValueError on newer bcrypt versions."""
    return password.encode("utf-8")[:PASSWORD_MAX_BYTES]


def hash_password(password: str) -> str:
    return _pwd_context.hash(_bcrypt_secret(password))


def verify_password(password: str, password_hash: str) -> bool:
    # bcrypt/passlib rejects NUL bytes with PasswordValueError, and lone
    # Unicode surrogates fail UTF-8 encoding (UnicodeEncodeError); treat both
    # as a mismatch so login / current-password checks return 401/400, never 500.
    if "\x00" in password:
        return False
    try:
        secret = _bcrypt_secret(password)
    except UnicodeEncodeError:
        return False
    return _pwd_context.verify(secret, password_hash)


class TokenError(Exception):
    """Raised for any invalid, expired, or wrong-type JWT."""


def _create_token(
    *, user_id: int, role: str, league_id: int | None, ttl_seconds: int, token_type: str,
    extra_claims: dict | None = None,
) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "league_id": league_id,
        "type": token_type,
        "iat": now,
        "exp": now + timedelta(seconds=ttl_seconds),
        **(extra_claims or {}),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm="HS256")


# Claim carrying users.token_version (T38). Tokens issued before it existed
# have no such claim and count as version 0.
TOKEN_VERSION_CLAIM = "tv"


def create_access_token(*, user_id: int, role: str, league_id: int | None, token_version: int) -> str:
    settings = get_settings()
    return _create_token(
        user_id=user_id, role=role, league_id=league_id,
        ttl_seconds=settings.JWT_ACCESS_TTL, token_type="access",
        extra_claims={TOKEN_VERSION_CLAIM: token_version},
    )


def token_version_of(payload: dict) -> int | None:
    """The `tv` claim of a decoded access token; 0 when absent (older tokens),
    None when it isn't an integer — which never equals a users.token_version."""
    value = payload.get(TOKEN_VERSION_CLAIM, 0)
    return value if isinstance(value, int) and not isinstance(value, bool) else None


# --- refresh-token cookie (SPEC §4.3). The refresh token itself is an opaque
# string from app/services/refresh_tokens.py, not a JWT. ---

REFRESH_COOKIE_NAME = "sc_refresh"
REFRESH_COOKIE_PATH = "/api/v1/auth"


def set_refresh_cookie(response: Response, raw_token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        REFRESH_COOKIE_NAME, raw_token,
        max_age=settings.JWT_REFRESH_TTL, path=REFRESH_COOKIE_PATH,
        httponly=True, secure=settings.COOKIE_SECURE, samesite=settings.COOKIE_SAMESITE,
    )


def clear_refresh_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        REFRESH_COOKIE_NAME, path=REFRESH_COOKIE_PATH,
        httponly=True, secure=settings.COOKIE_SECURE, samesite=settings.COOKIE_SAMESITE,
    )


def decode_token(token: str, *, expected_type: str) -> dict:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
    except JWTError as exc:
        raise TokenError(str(exc)) from exc
    if payload.get("type") != expected_type:
        raise TokenError(f"expected a {expected_type} token, got {payload.get('type')!r}")
    return payload
