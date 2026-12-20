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
from app.models import AuditLog, Season
from app.schemas.season import SeasonCreate, SeasonOut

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
