"""Link-based onboarding: Admin invites a team's captain; a team's captain
invites their own already-rostered players. See app/models/invitation.py.

The preview/accept endpoints are intentionally public (no auth) — the whole
point is letting someone without an account yet join one.
"""
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import get_current_league_id, get_current_user, require_role
from app.core.config import get_settings
from app.core.errors import ApiError
from app.core.security import create_access_token, create_refresh_token, hash_password
from app.db.session import get_db
from app.models import Invitation, League, Player, Team, User
from app.schemas.invitation import (
    InvitationAcceptRequest,
    InvitationAcceptResponse,
    InvitationOut,
    InvitationPreview,
)

router = APIRouter(tags=["invitations"])

_require_admin = require_role("admin")


def _get_team_or_404(db: Session, team_id: int, league_id: int) -> Team:
    team = db.query(Team).filter(Team.id == team_id, Team.league_id == league_id).one_or_none()
    if team is None:
        raise ApiError(404, "team not found", "not_found")
    return team


def _require_admin_or_own_captain(user: User, team: Team) -> None:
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
    admin: User = Depends(_require_admin),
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
    user: User = Depends(get_current_user),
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


@router.get("/teams/{team_id}/invitations", response_model=list[InvitationOut])
def list_team_invitations(
    team_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    league_id: int = Depends(get_current_league_id),
) -> list[Invitation]:
    team = _get_team_or_404(db, team_id, league_id)
    _require_admin_or_own_captain(user, team)
    return (
        db.query(Invitation)
        .filter(Invitation.team_id == team_id)
        .order_by(Invitation.id.desc())
        .all()
    )


@router.delete("/invitations/{invitation_id}", status_code=204)
def revoke_invitation(
    invitation_id: int,
    db: Session = Depends(get_db),
    user: User = Depends(get_current_user),
    league_id: int = Depends(get_current_league_id),
) -> None:
    invitation = db.get(Invitation, invitation_id)
    if invitation is None or invitation.league_id != league_id:
        raise ApiError(404, "invitation not found", "not_found")
    team = _get_team_or_404(db, invitation.team_id, league_id)
    _require_admin_or_own_captain(user, team)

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
    token: str, payload: InvitationAcceptRequest, db: Session = Depends(get_db),
) -> dict:
    invitation = db.query(Invitation).filter(Invitation.token == token).one_or_none()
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

    display_name = payload.display_name or (player.name if player else payload.email)

    new_user = User(
        league_id=invitation.league_id, email=payload.email,
        password_hash=hash_password(payload.password),
        display_name=display_name, role=invitation.role,
    )
    db.add(new_user)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "a user with that email already exists", "conflict") from exc

    if invitation.role == "power":
        team.captain_user_id = new_user.id
    else:
        player.user_id = new_user.id

    invitation.status = "accepted"
    invitation.accepted_by_user_id = new_user.id
    invitation.accepted_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(new_user)

    return {
        "access_token": create_access_token(
            user_id=new_user.id, role=new_user.role, league_id=new_user.league_id,
        ),
        "refresh_token": create_refresh_token(
            user_id=new_user.id, role=new_user.role, league_id=new_user.league_id,
        ),
    }
