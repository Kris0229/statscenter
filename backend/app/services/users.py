"""Account email normalization and duplicate lookup helpers (T37)."""
from sqlalchemy import Text, cast, func
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.models import User

_STRIP_CHARS = " \t\r\n\v\f\u3000"


def normalize_account_email(raw: str) -> str:
    """Strip leading/trailing whitespace and reject blank or unencodable emails.

    Used by account-creation entry points so accounts cannot be created with
    leading/trailing spaces (which previously let `" victim@x"` diverge from
    the rate limiter's `email.strip().lower()` key).
    """
    email = raw.strip()
    if not email:
        raise ApiError(422, "email is required", "invalid_input")
    if "\x00" in email:
        raise ApiError(422, "invalid email", "invalid_input")
    try:
        email.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ApiError(422, "invalid email", "invalid_input") from exc
    return email


def find_user_by_email(db: Session, normalized_email: str) -> User | None:
    """Look up a User by normalized (stripped) email.

    Checks exact CITEXT match first (uses unique index), then falls back to
    trimmed case-insensitive match so any legacy account stored with
    leading/trailing whitespace is still recognized and cannot be shadowed by
    a newly created trimmed account.
    """
    user = db.query(User).filter(User.email == normalized_email).one_or_none()
    if user is not None:
        return user
    return (
        db.query(User)
        .filter(
            func.lower(func.btrim(cast(User.email, Text), _STRIP_CHARS))
            == normalized_email.lower(),
        )
        .order_by(User.id)
        .first()
    )
