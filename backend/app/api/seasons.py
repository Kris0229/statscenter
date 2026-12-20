"""Tenant-scoped season listing + creation.

GET was added because the frontend (Phase 6) needs a way to discover
season_id when creating a game; POST closes a gap found during account/
schedule-management work — a freshly created league had no way to get its
first season without going through the seed script.
"""
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_league_id, get_readable_league_id, require_role
from app.core.errors import ApiError
from app.db.session import get_db
from app.models import AuditLog, Game, GameInning, PitchingLine, Season
from app.schemas.season import SeasonCreate, SeasonOut, SeasonUpdate

router = APIRouter(tags=["seasons"])

_require_admin = require_role("admin")


@router.get("/seasons", response_model=list[SeasonOut])
def list_seasons(
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[Season]:
    return (
        db.query(Season)
        .filter(Season.league_id == league_id)
        .order_by(Season.year.desc(), Season.id.desc())
        .all()
    )


@router.post("/seasons", response_model=SeasonOut, status_code=201)
def create_season(
    payload: SeasonCreate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Season:
    duplicate = (
        db.query(Season.id)
        .filter(
            Season.league_id == league_id,
            Season.year == payload.year,
            func.trim(Season.name) == payload.name,
        )
        .first()
    )
    if duplicate is not None:
        raise ApiError(409, "這個年度已有同名賽季，請改用其他名稱。", "conflict")

    if payload.is_current:
        db.query(Season).filter(Season.league_id == league_id).update(
            {"is_current": False}, synchronize_session=False,
        )

    season = Season(
        league_id=league_id, year=payload.year, name=payload.name,
        innings_per_game=payload.innings_per_game,
        pa_qualifier_factor=payload.pa_qualifier_factor,
        ip_qualifier_factor=payload.ip_qualifier_factor,
        is_current=payload.is_current,
    )
    db.add(season)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(422, "invalid season data", "invalid_input") from exc
    db.refresh(season)
    return season


@router.post("/seasons/{season_id}/set-current", response_model=SeasonOut)
def set_current_season(
    season_id: int,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Season:
    """Switch the league's current season atomically within one transaction."""
    league_seasons = (
        db.query(Season)
        .filter(Season.league_id == league_id)
        .order_by(Season.id)
        .with_for_update()
        .all()
    )
    target = next((s for s in league_seasons if s.id == season_id), None)
    if target is None:
        raise ApiError(404, "season not found", "not_found")

    prev_current = next((s for s in league_seasons if s.is_current), None)
    prev_id = prev_current.id if prev_current is not None else None

    for s in league_seasons:
        s.is_current = s.id == target.id

    db.add(
        AuditLog(
            entity="season",
            entity_id=target.id,
            action="set_current",
            before={"previous_current_season_id": prev_id},
            after={"current_season_id": target.id},
            actor_id=admin.id,
        )
    )
    db.commit()
    db.refresh(target)
    return target


# A game counts as "has data" for innings purposes once it has inning scores or
# pitching lines, or has reached a status that implies scoring started. Changing
# innings_per_game then would (a) shrink the score-entry grid below innings
# already stored, so the next save silently drops them, and (b) retroactively
# change every ERA in the season while cached report images keep the old value.
_STARTED_STATUSES = ("in_progress", "final", "reopened")


def _season_has_scored_games(db: Session, season_id: int) -> bool:
    season_games = db.query(Game.id).filter(Game.season_id == season_id)
    return (
        db.query(Game.id)
        .filter(Game.season_id == season_id, Game.status.in_(_STARTED_STATUSES))
        .first() is not None
        or db.query(GameInning.id).filter(GameInning.game_id.in_(season_games)).first() is not None
        or db.query(PitchingLine.id).filter(PitchingLine.game_id.in_(season_games)).first() is not None
    )


@router.patch("/seasons/{season_id}", response_model=SeasonOut)
def update_season(
    season_id: int,
    payload: SeasonUpdate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Season:
    """Edit innings per game and the leaderboard qualifier factors.

    The factors are read at query time (leaderboards, exports), so changing
    them is always safe. innings_per_game is only editable while no game in
    the season has scoring data — see _season_has_scored_games.
    """
    season = (
        db.query(Season)
        .filter(Season.id == season_id, Season.league_id == league_id)
        .with_for_update()
        .one_or_none()
    )
    if season is None:
        raise ApiError(404, "season not found", "not_found")

    fields = ("innings_per_game", "pa_qualifier_factor", "ip_qualifier_factor")
    changes = {
        f: getattr(payload, f) for f in fields
        if getattr(payload, f) is not None and getattr(payload, f) != getattr(season, f)
    }
    if not changes:
        return season

    if "innings_per_game" in changes and _season_has_scored_games(db, season.id):
        raise ApiError(
            409,
            "這個賽季已有比賽輸入過比分或投手成績，無法修改每場局數。門檻係數仍可修改。",
            "conflict",
        )

    before = {f: _jsonable(getattr(season, f)) for f in changes}
    for f, v in changes.items():
        setattr(season, f, v)
    db.add(
        AuditLog(
            entity="season",
            entity_id=season.id,
            action="update_settings",
            before=before,
            after={f: _jsonable(v) for f, v in changes.items()},
            actor_id=admin.id,
        )
    )
    db.commit()
    db.refresh(season)
    return season


def _jsonable(value):
    return str(value) if not isinstance(value, int) else value
