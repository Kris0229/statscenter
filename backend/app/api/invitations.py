"""Link-based onboarding: Admin invites a team's captain; a team's captain
invites their own already-rostered players. See app/models/invitation.py.

The preview/accept endpoints are intentionally public (no auth) — the whole
point is letting someone without an account yet join one.
"""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_league_id, get_current_user, require_role
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import (
    create_access_token,
    hash_password,
    set_refresh_cookie,
    validate_new_password,
    verify_password,
)
from app.db.session import get_db
from app.models import Invitation, League, Player, Team, User
from app.schemas.invitation import (
    InvitationAcceptRequest,
    InvitationAcceptResponse,
    InvitationOut,
    InvitationPreview,
    InvitationRecord,
)
from app.services import refresh_tokens
from app.services.memberships import add_membership
from app.services.rate_limit import extract_client_ip, login_limiter, rate_limited_response
from app.services.users import find_user_by_email, normalize_account_email

router = APIRouter(tags=["invitations"])

_require_admin = require_role("admin")


def _get_team_or_404(db: Session, team_id: int, league_id: int) -> Team:
    team = db.query(Team).filter(Team.id == team_id, Team.league_id == league_id).one_or_none()
    if team is None:
        raise ApiError(404, "team not found", "not_found")
    return team


def _require_admin_or_own_captain(user: Principal, team: Team) -> None:
    if user.role == "admin":
        return
    if user.role == "power" and team.captain_user_id == user.id:
        return
    raise ApiError(403, "must be this team's captain or the league admin", "forbidden")


def _new_expiry() -> datetime:
    return datetime.now(timezone.utc) + timedelta(days=get_settings().INVITATION_TTL_DAYS)


@router.post("/teams/{team_id}/invitations/captain", response_model=InvitationOut, status_code=201)
def create_captain_invitation(
    team_id: int,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Invitation:
    team = _get_team_or_404(db, team_id, league_id)
    if team.captain_user_id is not None:
        raise ApiError(409, "team already has a captain account", "conflict")

    invitation = Invitation(
        league_id=league_id, team_id=team.id, player_id=None, role="power",
        token=secrets.token_urlsafe(24), created_by_user_id=admin.id, expires_at=_new_expiry(),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return invitation


@router.post("/players/{player_id}/invitations", response_model=InvitationOut, status_code=201)
def create_player_invitation(
    player_id: int,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
    league_id: int = Depends(get_current_league_id),
) -> Invitation:
    player = (
        db.query(Player).filter(Player.id == player_id, Player.league_id == league_id).one_or_none()
    )
    if player is None:
        raise ApiError(404, "player not found", "not_found")
    if player.user_id is not None:
        raise ApiError(409, "player already has an account", "conflict")

    team = _get_team_or_404(db, player.team_id, league_id)
    _require_admin_or_own_captain(user, team)

    invitation = Invitation(
        league_id=league_id, team_id=team.id, player_id=player.id, role="user",
        token=secrets.token_urlsafe(24), created_by_user_id=user.id, expires_at=_new_expiry(),
    )
    db.add(invitation)
    db.commit()
    db.refresh(invitation)
    return invitation


@router.get("/teams/{team_id}/invitations", response_model=list[InvitationRecord])
def list_team_invitations(
    team_id: int,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
    league_id: int = Depends(get_current_league_id),
) -> list[dict]:
    team = _get_team_or_404(db, team_id, league_id)
    _require_admin_or_own_captain(user, team)
    rows = (
        db.query(Invitation, Player.name, User.display_name)
        .outerjoin(Player, Player.id == Invitation.player_id)
        .outerjoin(User, User.id == Invitation.created_by_user_id)
        .filter(Invitation.team_id == team_id, Invitation.league_id == league_id)
        .order_by(Invitation.id.desc())
        .all()
    )
    return [
        {
            "id": inv.id, "team_id": inv.team_id, "player_id": inv.player_id,
            "player_name": player_name, "role": inv.role, "status": inv.status,
            "expires_at": inv.expires_at, "created_at": inv.created_at,
            "accepted_at": inv.accepted_at, "created_by_name": creator_name,
        }
        for inv, player_name, creator_name in rows
    ]


@router.delete("/invitations/{invitation_id}", status_code=204)
def revoke_invitation(
    invitation_id: int,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
    league_id: int = Depends(get_current_league_id),
) -> None:
    # FOR UPDATE: serialised against accept_invitation, so a revoke can never
    # overwrite an acceptance (or be overtaken by one) — strictly one wins.
    invitation = db.get(Invitation, invitation_id, with_for_update=True, populate_existing=True)
    if invitation is None or invitation.league_id != league_id:
        raise ApiError(404, "invitation not found", "not_found")
    team = _get_team_or_404(db, invitation.team_id, league_id)
    _require_admin_or_own_captain(user, team)

    if invitation.status == "accepted":
        raise ApiError(409, "invitation has already been used", "conflict")
    invitation.status = "revoked"
    db.commit()


@router.get("/invitations/{token}/preview", response_model=InvitationPreview)
def preview_invitation(token: str, db: Session = Depends(get_db)) -> dict:
    invitation = db.query(Invitation).filter(Invitation.token == token).one_or_none()
    if invitation is None:
        return {"valid": False, "reason": "not_found"}
    if invitation.status == "accepted":
        return {"valid": False, "reason": "used"}
    if invitation.status == "revoked":
        return {"valid": False, "reason": "revoked"}
    if invitation.expires_at < datetime.now(timezone.utc):
        return {"valid": False, "reason": "expired"}

    team = db.get(Team, invitation.team_id)
    league = db.get(League, invitation.league_id)
    player_name = None
    if invitation.player_id is not None:
        player = db.get(Player, invitation.player_id)
        player_name = player.name if player else None

    return {
        "valid": True,
        "league_name": league.name if league else None,
        "team_name": team.name if team else None,
        "role": invitation.role,
        "player_name": player_name,
    }


@router.post("/invitations/{token}/accept", response_model=InvitationAcceptResponse)
def accept_invitation(
    token: str,
    payload: InvitationAcceptRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    # FOR UPDATE, held to commit: a concurrent revoke waits and then sees
    # 'accepted' (409), or commits first and this sees 'revoked' (409).
    # Lock order invitations -> users (FOR SHARE below) -> refresh_tokens;
    # revoke locks only invitations, change_password users -> refresh_tokens.
    invitation = (
        db.query(Invitation).filter(Invitation.token == token).with_for_update().one_or_none()
    )
    if invitation is None:
        raise ApiError(404, "invitation not found", "not_found")
    if invitation.status != "pending":
        raise ApiError(409, "invitation is no longer available", "conflict")
    if invitation.expires_at < datetime.now(timezone.utc):
        raise ApiError(409, "invitation has expired", "conflict")

    team = db.get(Team, invitation.team_id)
    player = db.get(Player, invitation.player_id) if invitation.player_id is not None else None
    if invitation.role == "power":
        if team is None or team.captain_user_id is not None:
            raise ApiError(409, "team already has a captain account", "conflict")
    else:
        if player is None or player.user_id is not None:
            raise ApiError(409, "player already has an account", "conflict")

    email = normalize_account_email(payload.email)

    # Enforce login rate limit for both branches: stops brute-forcing existing
    # accounts and also stops probing unregistered emails via invalid passwords.
    client_ip = extract_client_ip(request)
    retry_after = login_limiter.check_blocked(email, client_ip)
    if retry_after is not None:
        return rate_limited_response(retry_after)

    existing = find_user_by_email(db, email)
    if existing is None:
        try:
            validate_new_password(payload.password)
        except ApiError:
            login_limiter.record_failure(email, client_ip)
            raise
        display_name = payload.display_name or (player.name if player else email)
        account = User(
            league_id=invitation.league_id, email=email,
            password_hash=hash_password(payload.password),
            display_name=display_name, role=invitation.role,
        )
        db.add(account)
        try:
            db.flush()
        except IntegrityError as exc:  # lost a race on the same email
            db.rollback()
            raise ApiError(409, "a user with that email already exists", "conflict") from exc
        add_membership(db, account.id, invitation.league_id, invitation.role)
    else:
        # SPEC §3.5 / §4.5: an existing account joins this league with its own
        # password (no new-password policy applied).
        # FOR SHARE, as in login: ordered against a concurrent password change (T38).
        account = db.get(User, existing.id, with_for_update={"read": True}, populate_existing=True)
        if account.status != "active" or not verify_password(payload.password, account.password_hash):
            login_limiter.record_failure(email, client_ip)
            raise ApiError(401, "invalid email or password", "invalid_credentials")
        login_limiter.record_success(email)
        if account.role == "super_admin":
            raise ApiError(409, "super_admin cannot join a league", "conflict")
        try:
            add_membership(db, account.id, invitation.league_id, invitation.role)
        except IntegrityError as exc:  # any membership here, active or not
            db.rollback()
            raise ApiError(409, "already a member of this league", "already_member") from exc

    if invitation.role == "power":
        team.captain_user_id = account.id
    else:
        player.user_id = account.id

    invitation.status = "accepted"
    invitation.accepted_by_user_id = account.id
    invitation.accepted_at = datetime.now(timezone.utc)
    # Signed in like a login: refresh token in the cookie, never the body (SPEC §4.3).
    issued = refresh_tokens.issue(db, user_id=account.id, league_id=invitation.league_id)
    # The token's current league is the invitation's league. Signed before
    # commit: commit releases the row lock and expires the ORM objects, and a
    # later read could pick up a password change made in between (T38).
    body = {
        "access_token": create_access_token(
            user_id=account.id, role=invitation.role, league_id=invitation.league_id,
            token_version=account.token_version,
        ),
    }
    db.commit()
    set_refresh_cookie(response, issued.raw_token)
    return body
