from dataclasses import dataclass

from fastapi import Depends, Query
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.core.security import TokenError, decode_token, token_version_of
from app.db.session import get_db
from app.models import League, User
from app.services.memberships import get_active_membership

_bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    """Who is calling, in which league, with which role (SPEC §3.1/§3.3).

    Field names match the old `User` usage (`.id`, `.role`, `.league_id`) so
    routes read it the same way. `role` is the caller's role in the *current*
    league, read from league_memberships on every request — never from the
    token's `role` claim or from users.role. super_admin has league_id None.
    """

    id: int
    email: str
    display_name: str
    status: str
    role: str
    league_id: int | None
    is_super_admin: bool


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> Principal:
    if credentials is None:
        raise ApiError(401, "not authenticated", "unauthenticated")
    try:
        payload = decode_token(credentials.credentials, expected_type="access")
    except TokenError as exc:
        raise ApiError(401, "invalid or expired token", "invalid_token") from exc

    user = db.get(User, int(payload["sub"]))
    if user is None or user.status != "active":
        raise ApiError(401, "user not found or inactive", "invalid_token")
    # The row is read here anyway, so this costs no extra query. A password
    # change bumps users.token_version, so other devices' tokens stop here (T38).
    if token_version_of(payload) != user.token_version:
        raise ApiError(401, "invalid or expired token", "invalid_token")

    if user.role == "super_admin":
        return Principal(
            id=user.id, email=user.email, display_name=user.display_name, status=user.status,
            role="super_admin", league_id=None, is_super_admin=True,
        )

    league_id = payload.get("league_id")
    membership = (
        get_active_membership(db, user.id, int(league_id)) if league_id is not None else None
    )
    league = db.get(League, membership.league_id) if membership is not None else None
    if membership is None or league is None or league.status != "active":
        raise ApiError(401, "no active membership in this token's league", "invalid_token")
    return Principal(
        id=user.id, email=user.email, display_name=user.display_name, status=user.status,
        role=membership.role, league_id=membership.league_id, is_super_admin=False,
    )


def require_role(*roles: str):
    """Dependency factory: 403s unless the caller's role is one of `roles`."""

    def _dependency(user: Principal = Depends(get_current_user)) -> Principal:
        if user.role not in roles:
            raise ApiError(403, "insufficient permissions", "forbidden")
        return user

    return _dependency


def get_current_league_id(user: Principal = Depends(get_current_user)) -> int:
    """Derive the tenant scope from the token — never from client input.

    super_admin carries no league_id and is rejected here: per §2 it does not
    do day-to-day league operations, so no league-scoped route is exposed to it.
    """
    if user.is_super_admin or user.league_id is None:
        raise ApiError(403, "super_admin has no league scope", "forbidden")
    return user.league_id


def get_readable_league_id(
    league_id: int | None = Query(None),
    user: Principal = Depends(get_current_user),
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
    if user.is_super_admin:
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
