"""Account email normalization and duplicate lookup helpers (T37, T44)."""
from sqlalchemy import Text, cast, func
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.text_validation import ensure_valid_text
from app.models import User

# Exact 29 Unicode whitespace characters removed by Python's `str.strip()`
# (ASCII whitespace + NEL, NBSP \u00a0, Ogham/En/Em/Thin/Hair spaces, line/
# paragraph separators, NNBSP \u202f, MMSP \u205f, ideographic space \u3000).
# Keeping PostgreSQL `btrim()` on the exact same set ensures legacy accounts
# with leading/trailing Unicode whitespace cannot be shadowed by trimmed twins
# sharing the same rate-limiter key.
_STRIP_CHARS = (
    "\t\n\x0b\x0c\r\x1c\x1d\x1e\x1f "
    "\x85\u00a0\u1680"
    "\u2000\u2001\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a"
    "\u2028\u2029\u202f\u205f\u3000"
)


def normalize_account_email(raw: str) -> str:
    """Strip leading/trailing Unicode whitespace and reject blank or invalid emails.

    Used by account-creation entry points so accounts cannot be created with
    leading/trailing spaces (ASCII, NBSP, full-width space, etc.) that would
    diverge from the rate limiter's `email.strip().lower()` key.
    """
    ensure_valid_text(raw, "email")
    email = raw.strip(_STRIP_CHARS)
    if not email:
        raise ApiError(422, "email is required", "invalid_input")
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
