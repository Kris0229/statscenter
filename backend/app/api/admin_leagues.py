from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal, require_role
from app.core.errors import ApiError
from app.core.security import hash_password, validate_new_password
from app.db.session import get_db
from app.models import League, LeagueMembership, User
from app.schemas.league import (
    LeagueAdminBootstrapRequest,
    LeagueAdminOut,
    LeagueAdminPromoteRequest,
    LeagueCreate,
    LeagueOut,
    LeagueUpdate,
    LeagueUserOut,
)
from app.services.memberships import add_membership, get_active_membership, set_role
from app.services.position_seed import seed_default_positions
from app.services.users import find_user_by_email, normalize_account_email

router = APIRouter(prefix="/admin/leagues", tags=["admin"])

_require_super_admin = require_role("super_admin")


def _get_league_or_404(db: Session, league_id: int) -> League:
    league = db.get(League, league_id)
    if league is None:
        raise ApiError(404, "league not found", "not_found")
    return league


@router.get("", response_model=list[LeagueOut])
def list_leagues(
    db: Session = Depends(get_db),
    _: Principal = Depends(_require_super_admin),
) -> list[League]:
    return db.query(League).order_by(League.id).all()


@router.post("", response_model=LeagueOut, status_code=201)
def create_league(
    payload: LeagueCreate,
    db: Session = Depends(get_db),
    _: Principal = Depends(_require_super_admin),
) -> League:
    league = League(name=payload.name, slug=payload.slug, sport=payload.sport, logo_url=payload.logo_url)
    db.add(league)
    try:
        db.flush()
        seed_default_positions(db, league.id, league.sport)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "a league with that slug already exists", "conflict") from exc
    db.refresh(league)
    return league


@router.patch("/{league_id}", response_model=LeagueOut)
def update_league(
    league_id: int,
    payload: LeagueUpdate,
    db: Session = Depends(get_db),
    _: Principal = Depends(_require_super_admin),
) -> League:
    league = _get_league_or_404(db, league_id)
    updates = payload.model_dump(exclude_unset=True)
    if "public_enabled" in updates and updates["public_enabled"] is None:
        raise ApiError(422, "public_enabled cannot be null", "invalid_input")
    for field, value in updates.items():
        setattr(league, field, value)
    db.commit()
    db.refresh(league)
    return league


def _member_out(user: User, membership: LeagueMembership) -> dict:
    return {
        "id": user.id, "email": user.email, "display_name": user.display_name,
        "role": membership.role, "league_id": membership.league_id,
    }


def _active_members(db: Session, league_id: int, roles: list[str]):
    """(User, LeagueMembership) for active members of `league_id` with one of
    `roles` — membership, not users.role/users.league_id, decides (SPEC §3.3)."""
    return (
        db.query(User, LeagueMembership)
        .join(LeagueMembership, LeagueMembership.user_id == User.id)
        .filter(
            LeagueMembership.league_id == league_id,
            LeagueMembership.status == "active",
            LeagueMembership.role.in_(roles),
        )
    )


@router.get("/{league_id}/admins", response_model=list[LeagueAdminOut])
def list_league_admins(
    league_id: int,
    db: Session = Depends(get_db),
    _: Principal = Depends(_require_super_admin),
) -> list[dict]:
    _get_league_or_404(db, league_id)
    rows = _active_members(db, league_id, ["admin"]).order_by(User.id).all()
    return [_member_out(user, m) for user, m in rows]


@router.post("/{league_id}/admins", response_model=LeagueAdminOut, status_code=201)
def bootstrap_league_admin(
    league_id: int,
    payload: LeagueAdminBootstrapRequest,
    db: Session = Depends(get_db),
    _: Principal = Depends(_require_super_admin),
) -> dict:
    _get_league_or_404(db, league_id)
    email = normalize_account_email(payload.email)
    validate_new_password(payload.password)
    if find_user_by_email(db, email) is not None:
        raise ApiError(
            409,
            "a user with that email already exists; use POST .../admins/promote with their email instead",
            "conflict",
        )

    admin = User(
        league_id=league_id,
        email=email,
        password_hash=hash_password(payload.password),
        display_name=payload.display_name,
        role="admin",
    )
    db.add(admin)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409,
            "a user with that email already exists; use POST .../admins/promote with their email instead",
            "conflict",
        ) from exc
    membership = add_membership(db, admin.id, league_id, "admin")
    db.commit()
    return _member_out(admin, membership)


@router.get("/{league_id}/users", response_model=list[LeagueUserOut])
def list_promotable_league_users(
    league_id: int,
    db: Session = Depends(get_db),
    _: Principal = Depends(_require_super_admin),
) -> list[dict]:
    """Team-captain and player logins already in the league — the pool a
    super_admin can promote to admin instead of minting a brand-new account."""
    _get_league_or_404(db, league_id)
    rows = _active_members(db, league_id, ["power", "user"]).order_by(User.display_name).all()
    return [_member_out(user, m) for user, m in rows]


@router.post("/{league_id}/admins/promote", response_model=LeagueAdminOut, status_code=201)
def promote_league_admin(
    league_id: int,
    payload: LeagueAdminPromoteRequest,
    db: Session = Depends(get_db),
    _: Principal = Depends(_require_super_admin),
) -> dict:
    """Make an existing account this league's admin — same email and
    password — instead of minting a duplicate through bootstrap (SPEC §3.5).
    By `user_id`: must already be an active member here; its role changes.
    By `email`: any non-super_admin account; it gains an admin membership
    here, or its existing membership's role changes. Its memberships in other
    leagues are untouched."""
    _get_league_or_404(db, league_id)
    if (payload.user_id is None) == (payload.email is None):
        raise ApiError(422, "give exactly one of user_id or email", "invalid_input")

    if payload.user_id is not None:
        user = db.get(User, payload.user_id)
        membership = get_active_membership(db, user.id, league_id) if user is not None else None
        if membership is None:
            raise ApiError(404, "user not found in this league", "not_found")
    else:
        user = db.query(User).filter(User.email == payload.email).one_or_none()
        if user is None:
            raise ApiError(404, "no account with that email", "not_found")
        if user.role == "super_admin":
            raise ApiError(409, "super_admin cannot be a league admin", "conflict")
        membership = get_active_membership(db, user.id, league_id)
        if membership is None:
            try:
                membership = add_membership(db, user.id, league_id, "admin")
            except IntegrityError as exc:  # an *inactive* membership already exists
                db.rollback()
                raise ApiError(
                    409, "this account's membership in this league is inactive", "conflict",
                ) from exc
            db.commit()
            return _member_out(user, membership)

    if membership.role == "admin":
        raise ApiError(409, "user is already an admin", "conflict")
    membership = set_role(db, user.id, league_id, "admin")
    db.commit()
    return _member_out(user, membership)
