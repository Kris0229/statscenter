from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.security import TokenError, decode_token
from app.db.session import get_db
from app.models import League, User

_bearer = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise ApiError(401, "not authenticated", "unauthenticated")
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
    except TokenError as exc:
        raise ApiError(401, "invalid or expired token", "invalid_token") from exc

    user = db.get(User, int(payload["sub"]))
    if user is None or user.status != "active":
        raise ApiError(401, "user not found or inactive", "invalid_token")
    return user


def require_role(*roles: str):
    """Dependency factory: 403s unless the caller's role is one of `roles`."""

    def _dependency(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise ApiError(403, "insufficient permissions", "forbidden")
        return user

    return _dependency


def get_current_league_id(user: User = Depends(get_current_user)) -> int:
    """Derive the tenant scope from the token — never from client input.

    super_admin carries no league_id and is rejected here: per §2 it does not
    do day-to-day league operations, so no league-scoped route is exposed to it.
    """
    if user.role == "super_admin" or user.league_id is None:
        raise ApiError(403, "super_admin has no league scope", "forbidden")
    return user.league_id


def get_readable_league_id(
    league_id: int | None = Query(None),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> int:
    """Like get_current_league_id, but for read-only routes: lets super_admin
    view any league's data (rosters, stats) by passing ?league_id= explicitly
    — for support/debugging, not day-to-day operations. Every write route
    still depends on get_current_league_id (or require_role), which keeps
    403ing super_admin outright, so this never grants super_admin a way to
    mutate league data. Every other role ignores the query param entirely
    and stays scoped to their own token-derived league_id, same as before.
    """
    if user.role == "super_admin":
        if league_id is None:
            raise ApiError(
                422, "league_id query parameter is required for super_admin", "invalid_input",
            )
        if db.get(League, league_id) is None:
            raise ApiError(404, "league not found", "not_found")
        return league_id
    if user.league_id is None:
        raise ApiError(403, "user has no league scope", "forbidden")
    return user.league_id
