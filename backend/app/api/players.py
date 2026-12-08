"""Player stats: career + per-season + game log (BUILD_SPEC §6.4)."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import (
    Principal,
    get_current_league_id,
    get_current_user,
    get_readable_league_id,
    require_role,
)
from app.core.errors import ApiError
from app.db.session import get_db
from app.models import AuditLog, Player, Season, SeasonRoster, Team
from app.schemas.player import PlayerOut, PlayerTransferRequest
from app.schemas.player_stats import GamelogEntry, PlayerStatsOut
from app.services.player_privacy import visible_pii
from app.services.player_stats import build_career_stats, build_gamelog, build_per_season_stats

router = APIRouter(tags=["players"])

_require_admin = require_role("admin")


def _get_player_or_404(db: Session, player_id: int, league_id: int) -> Player:
    player = db.query(Player).filter(Player.id == player_id, Player.league_id == league_id).one_or_none()
    if player is None:
        raise ApiError(404, "player not found", "not_found")
    return player


@router.get("/players/{player_id}", response_model=PlayerOut)
def get_player_detail(
    player_id: int,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
    league_id: int = Depends(get_readable_league_id),
) -> PlayerOut:
    """Viewable by any league role (batting/pitching records are public within
    the league) — but contact PII (email/phone) stays Admin/self-only."""
    player = _get_player_or_404(db, player_id, league_id)
    out = PlayerOut.model_validate(player)
    return out.model_copy(update=visible_pii(player, user))


@router.get("/players/{player_id}/stats", response_model=PlayerStatsOut)
def player_stats(
    player_id: int,
    season_id: int | None = Query(None),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> dict:
    player = _get_player_or_404(db, player_id, league_id)
    return {
        "career": build_career_stats(db, player),
        "per_season": build_per_season_stats(db, player),
        "gamelog": build_gamelog(db, player, season_id),
    }


@router.get("/players/{player_id}/gamelog", response_model=list[GamelogEntry])
def player_gamelog(
    player_id: int,
    season_id: int | None = Query(None),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[dict]:
    player = _get_player_or_404(db, player_id, league_id)
    return build_gamelog(db, player, season_id)


@router.post("/players/{player_id}/transfer", response_model=PlayerOut)
def transfer_player(
    player_id: int,
    payload: PlayerTransferRequest,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Player:
    """Transfer an active player to another active team in the same league (SPEC §5.3).

    In a single transaction:
    1. Update `players.team_id` and `players.number`.
    2. Mark any active `season_rosters` row for the current season inactive
       (preserving past-game snapshots and leaving other seasons untouched).
    3. Record an `AuditLog` entry (`entity="player"`, `action="transfer"`).
    """
    player = _get_player_or_404(db, player_id, league_id)
    target_team = (
        db.query(Team)
        .filter(Team.id == payload.to_team_id, Team.league_id == league_id)
        .one_or_none()
    )
    if target_team is None:
        raise ApiError(404, "target team not found", "not_found")
    if target_team.id == player.team_id:
        raise ApiError(422, "player is already on this team", "invalid_input")
    if target_team.status != "active" or player.status != "active":
        raise ApiError(422, "player and target team must both be active", "invalid_input")

    new_number = player.number if payload.number is None else payload.number
    conflict = (
        db.query(Player.id)
        .filter(Player.team_id == target_team.id, Player.number == new_number)
        .one_or_none()
    )
    if conflict is not None:
        raise ApiError(
            409,
            f"number {new_number} is already used on team '{target_team.name}'; "
            "specify 'number' to assign a new jersey number",
            "conflict",
        )

    before = {"team_id": player.team_id, "number": player.number}
    player.team_id = target_team.id
    player.number = new_number

    current_season_ids = [
        sid
        for (sid,) in db.query(Season.id).filter(
            Season.league_id == league_id, Season.is_current.is_(True),
        )
    ]
    if current_season_ids:
        db.query(SeasonRoster).filter(
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id.in_(current_season_ids),
            SeasonRoster.player_id == player.id,
            SeasonRoster.status == "active",
        ).update({"status": "inactive"}, synchronize_session="fetch")

    db.add(AuditLog(
        entity="player",
        entity_id=player.id,
        action="transfer",
        before=before,
        after={"team_id": player.team_id, "number": player.number},
        actor_id=admin.id,
    ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(
            409,
            f"number {new_number} is already used on target team; "
            "specify 'number' to assign a new jersey number",
            "conflict",
        ) from exc
    db.refresh(player)
    return player
