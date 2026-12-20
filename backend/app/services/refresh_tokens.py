"""Opaque refresh token lifecycle: issue, rotate (with reuse detection + grace),
revoke_family, and purge_expired (SPEC §4.2, §4.3).

All functions accept an injectable `now` timestamp so tests never sleep and
never touch global clock state. Callers own transaction commit/rollback;
functions only `flush()`.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import uuid

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models import RefreshToken

ROTATION_GRACE_SECONDS = 10
_TOKEN_BYTES = 48
_UNSET = object()


class RefreshTokenError(Exception):
    """Raised when a refresh token is missing, expired, revoked, or reused."""

    def __init__(self, reason: str, message: str | None = None) -> None:
        self.reason = reason
        super().__init__(message or f"invalid refresh token ({reason})")


@dataclass(frozen=True)
class IssuedRefreshToken:
    raw_token: str
    record: RefreshToken


def _resolve_now(now: datetime | None) -> datetime:
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        return now.replace(tzinfo=timezone.utc)
    return now.astimezone(timezone.utc)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def issue(
    db: Session,
    *,
    user_id: int,
    league_id: int | None,
    family_id: uuid.UUID | None = None,
    ttl_seconds: int | None = None,
    now: datetime | None = None,
) -> IssuedRefreshToken:
    """Mint a brand-new opaque refresh token (and new family unless given)."""
    ts = _resolve_now(now)
    ttl = get_settings().JWT_REFRESH_TTL if ttl_seconds is None else ttl_seconds
    raw_token = secrets.token_urlsafe(_TOKEN_BYTES)
    record = RefreshToken(
        user_id=user_id,
        league_id=league_id,
        family_id=family_id if family_id is not None else uuid.uuid4(),
        token_hash=hash_token(raw_token),
        expires_at=ts + timedelta(seconds=ttl),
        created_at=ts,
    )
    db.add(record)
    db.flush()
    return IssuedRefreshToken(raw_token=raw_token, record=record)


def revoke_family(
    db: Session,
    family_id: uuid.UUID,
    *,
    now: datetime | None = None,
) -> int:
    """Revoke every not-yet-revoked token in `family_id`. Returns updated row count."""
    ts = _resolve_now(now)
    count = (
        db.query(RefreshToken)
        .filter(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .update({"revoked_at": ts}, synchronize_session="fetch")
    )
    db.flush()
    return count


def find_by_token(db: Session, raw_token: str | None) -> RefreshToken | None:
    """The stored record for `raw_token` (any state), or None."""
    if not raw_token:
        return None
    return (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == hash_token(raw_token))
        .one_or_none()
    )


def revoke_user_tokens(
    db: Session,
    user_id: int,
    *,
    keep_family_id: uuid.UUID | None = None,
    now: datetime | None = None,
) -> int:
    """Revoke every not-yet-revoked token of `user_id` — every device — except
    the family `keep_family_id` (the caller's own session), if given."""
    ts = _resolve_now(now)
    query = db.query(RefreshToken).filter(
        RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None),
    )
    if keep_family_id is not None:
        query = query.filter(RefreshToken.family_id != keep_family_id)
    count = query.update({"revoked_at": ts}, synchronize_session="fetch")
    db.flush()
    return count


def revoke_by_token(
    db: Session,
    raw_token: str | None,
    *,
    now: datetime | None = None,
) -> bool:
    """Revoke the entire family owning `raw_token`, if it exists. Idempotent."""
    if not raw_token:
        return False
    record = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == hash_token(raw_token))
        .one_or_none()
    )
    if record is None:
        return False
    revoke_family(db, record.family_id, now=now)
    return True


def rotate(
    db: Session,
    raw_token: str,
    *,
    league_id: int | None | object = _UNSET,
    ttl_seconds: int | None = None,
    now: datetime | None = None,
    grace_seconds: int = ROTATION_GRACE_SECONDS,
) -> IssuedRefreshToken:
    """Validate and rotate an opaque refresh token.

    - Missing / revoked / expired -> raises RefreshTokenError.
    - Already rotated within `grace_seconds` (<= 10s by default) -> treated as
      a multi-tab concurrent refresh race; issues a fresh token in the same
      family without extending the original `rotated_at` timestamp.
    - Already rotated beyond `grace_seconds` (> 10s) -> suspected token theft;
      revokes the entire family and raises RefreshTokenError("reused").
    """
    if not raw_token:
        raise RefreshTokenError("not_found")

    ts = _resolve_now(now)
    record = (
        db.query(RefreshToken)
        .filter(RefreshToken.token_hash == hash_token(raw_token))
        .one_or_none()
    )
    if record is None:
        raise RefreshTokenError("not_found")

    if record.revoked_at is not None:
        raise RefreshTokenError("revoked")

    if record.expires_at <= ts:
        raise RefreshTokenError("expired")

    target_league_id = record.league_id if league_id is _UNSET else league_id

    if record.rotated_at is not None:
        elapsed = (ts - record.rotated_at).total_seconds()
        if elapsed <= grace_seconds:
            return issue(
                db,
                user_id=record.user_id,
                league_id=target_league_id,
                family_id=record.family_id,
                ttl_seconds=ttl_seconds,
                now=ts,
            )
        revoke_family(db, record.family_id, now=ts)
        raise RefreshTokenError("reused")

    record.rotated_at = ts
    db.flush()
    return issue(
        db,
        user_id=record.user_id,
        league_id=target_league_id,
        family_id=record.family_id,
        ttl_seconds=ttl_seconds,
        now=ts,
    )


def purge_expired(
    db: Session,
    *,
    user_id: int | None = None,
    now: datetime | None = None,
) -> int:
    """Delete refresh tokens whose `expires_at <= now`. Optionally scoped to one user."""
    ts = _resolve_now(now)
    query = db.query(RefreshToken).filter(RefreshToken.expires_at <= ts)
    if user_id is not None:
        query = query.filter(RefreshToken.user_id == user_id)
    count = query.delete(synchronize_session="fetch")
    db.flush()
    return count
