from fastapi import APIRouter, Cookie, Depends, Header, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_user
from app.core.errors import ApiError
from app.core.security import (
    REFRESH_COOKIE_NAME,
    clear_refresh_cookie,
    create_access_token,
    set_refresh_cookie,
    verify_password,
)
from app.db.session import get_db
from app.models import League, LeagueMembership, User
from app.schemas.auth import (
    AccessTokenResponse,
    LoginRequest,
    MembershipOut,
    SwitchLeagueRequest,
    TokenResponse,
)
from app.schemas.user import UserOut
from app.services import refresh_tokens
from app.services.memberships import get_active_membership, list_active_memberships
from app.services.rate_limit import extract_client_ip, login_limiter, rate_limited_response
from app.services.refresh_tokens import RefreshTokenError

router = APIRouter(tags=["auth"])

CSRF_HEADER_VALUE = "statscenter"


def require_csrf_header(x_requested_with: str | None = Header(None)) -> None:
    """Every endpoint that reads the refresh cookie needs `X-Requested-With:
    statscenter` (SPEC §4.3): a custom header forces a CORS preflight, so a
    cross-site form/image can't ride the cookie."""
    if x_requested_with != CSRF_HEADER_VALUE:
        raise ApiError(403, "missing X-Requested-With header", "forbidden")


def _invalid_refresh(detail: str = "invalid or expired refresh token") -> JSONResponse:
    """401 invalid_token that also clears the cookie (ApiError can't set cookies)."""
    response = JSONResponse(status_code=401, content={"detail": detail, "code": "invalid_token"})
    clear_refresh_cookie(response)
    return response


def _league_role(db: Session, user: User, league_id: int | None) -> str | None:
    """The role a token for (user, league_id) would carry, or None if that
    token would be rejected — same rule as deps.get_current_user."""
    if user.status != "active":
        return None
    if user.role == "super_admin":
        return "super_admin" if league_id is None else None
    if league_id is None:
        return None
    membership = get_active_membership(db, user.id, league_id)
    league = db.get(League, league_id)
    if membership is None or league is None or league.status != "active":
        return None
    return membership.role


@router.post("/auth/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    client_ip = extract_client_ip(request)
    retry_after = login_limiter.check_blocked(payload.email, client_ip)
    if retry_after is not None:
        return rate_limited_response(retry_after)

    user = db.query(User).filter(User.email == payload.email).one_or_none()
    if (
        user is None
        or user.status != "active"
        or not verify_password(payload.password, user.password_hash)
    ):
        login_limiter.record_failure(payload.email, client_ip)
        raise ApiError(401, "invalid email or password", "invalid_credentials")

    login_limiter.record_success(payload.email)

    if user.role == "super_admin":
        role, league_id = "super_admin", None
    else:
        membership = _choose_login_membership(db, user, payload.league_id)
        role, league_id = membership.role, membership.league_id

    refresh_tokens.purge_expired(db, user_id=user.id)
    issued = refresh_tokens.issue(db, user_id=user.id, league_id=league_id)
    db.commit()
    set_refresh_cookie(response, issued.raw_token)

    return TokenResponse(
        access_token=create_access_token(user_id=user.id, role=role, league_id=league_id),
        active_league_id=league_id,
        memberships=_memberships_out(db, user.id, is_super_admin=user.role == "super_admin"),
    )


def _usable_memberships(db: Session, user_id: int) -> list[tuple[LeagueMembership, League]]:
    """Memberships a token can actually be used with: the membership *and*
    its league are both active — the same test get_current_user applies
    (deps.py), so login never hands out a token that 401s on first use."""
    result = []
    for m in list_active_memberships(db, user_id):
        league = db.get(League, m.league_id)
        if league is not None and league.status == "active":
            result.append((m, league))
    return result


def _choose_login_membership(
    db: Session, user: User, requested_league_id: int | None,
) -> LeagueMembership:
    """SPEC §3.4: the requested league (must be usable, else 403) -> the
    default league users.league_id if still usable -> the first usable
    membership -> 403 no_active_membership."""
    usable = {m.league_id: m for m, _league in _usable_memberships(db, user.id)}
    if requested_league_id is not None:
        if requested_league_id not in usable:
            raise ApiError(403, "no active membership in the requested league", "forbidden")
        return usable[requested_league_id]
    if user.league_id in usable:
        return usable[user.league_id]
    if not usable:
        raise ApiError(403, "account has no active league membership", "no_active_membership")
    return next(iter(usable.values()))


def _memberships_out(db: Session, user_id: int, *, is_super_admin: bool) -> list[MembershipOut]:
    if is_super_admin:
        return []
    return [
        MembershipOut(league_id=m.league_id, league_name=league.name, role=m.role)
        for m, league in _usable_memberships(db, user_id)
    ]


@router.post(
    "/auth/refresh", response_model=AccessTokenResponse, dependencies=[Depends(require_csrf_header)],
)
def refresh(
    response: Response,
    sc_refresh: str | None = Cookie(None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
):
    """Cookie-only. Rotates the refresh token (same family) and returns a new
    access token for the refresh token's league, after re-checking that the
    account can still use that league."""
    if not sc_refresh:
        return _invalid_refresh("no refresh cookie")
    try:
        issued = refresh_tokens.rotate(db, sc_refresh)
    except RefreshTokenError:
        # rotate() may have just revoked the family (reuse detected). get_db
        # never commits, so commit here or the revocation is rolled back.
        db.commit()
        return _invalid_refresh()

    record = issued.record
    user = db.get(User, record.user_id)
    role = _league_role(db, user, record.league_id) if user is not None else None
    if role is None:
        refresh_tokens.revoke_family(db, record.family_id)
        db.commit()
        return _invalid_refresh("account or league membership is no longer active")

    db.commit()
    set_refresh_cookie(response, issued.raw_token)
    return AccessTokenResponse(
        access_token=create_access_token(user_id=user.id, role=role, league_id=record.league_id),
    )


@router.post("/auth/logout", status_code=204, dependencies=[Depends(require_csrf_header)])
def logout(
    sc_refresh: str | None = Cookie(None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> Response:
    """Revoke the cookie's whole family and clear the cookie. Idempotent:
    no cookie / unknown token is still 204."""
    if refresh_tokens.revoke_by_token(db, sc_refresh):
        db.commit()
    response = Response(status_code=204)
    clear_refresh_cookie(response)
    return response


@router.post(
    "/auth/switch-league", response_model=TokenResponse, dependencies=[Depends(require_csrf_header)],
)
def switch_league(
    payload: SwitchLeagueRequest,
    response: Response,
    principal: Principal = Depends(get_current_user),
    sc_refresh: str | None = Cookie(None, alias=REFRESH_COOKIE_NAME),
    db: Session = Depends(get_db),
):
    """SPEC §3.4: new access token for another league the caller is an active
    member of (404 otherwise, so league existence isn't leaked); the refresh
    token is rotated and the new one is bound to the target league."""
    if principal.is_super_admin:
        raise ApiError(403, "super_admin has no league to switch", "forbidden")
    if not sc_refresh:
        return _invalid_refresh("no refresh cookie")
    user = db.get(User, principal.id)
    role = _league_role(db, user, payload.league_id)
    if role is None:
        raise ApiError(404, "league not found", "not_found")

    try:
        issued = refresh_tokens.rotate(db, sc_refresh, league_id=payload.league_id)
    except RefreshTokenError:
        db.commit()  # keep any reuse-triggered revocation (see refresh())
        return _invalid_refresh()
    if issued.record.user_id != principal.id:
        db.rollback()  # someone else's cookie: don't rotate it
        return _invalid_refresh("refresh cookie does not belong to this account")

    db.commit()
    set_refresh_cookie(response, issued.raw_token)
    return TokenResponse(
        access_token=create_access_token(user_id=user.id, role=role, league_id=payload.league_id),
        active_league_id=payload.league_id,
        memberships=_memberships_out(db, user.id, is_super_admin=False),
    )


@router.get("/me", response_model=UserOut)
def me(user: Principal = Depends(get_current_user), db: Session = Depends(get_db)) -> UserOut:
    league_name = None
    if user.league_id is not None:
        league = db.get(League, user.league_id)
        league_name = league.name if league else None
    return UserOut.model_validate(user).model_copy(update={
        "league_name": league_name,
        "memberships": _memberships_out(db, user.id, is_super_admin=user.is_super_admin),
    })
