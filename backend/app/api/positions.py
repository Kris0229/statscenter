"""Per-league position list (BUILD_SPEC §6.2, §5.2)."""
from fastapi import APIRouter, Depends
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_league_id, get_readable_league_id, require_role
from app.core.errors import ApiError
from app.db.session import get_db
from app.models import Position
from app.schemas.position import PositionCreate, PositionOut, PositionUpdate

router = APIRouter(tags=["positions"])

_require_admin = require_role("admin")


def _get_position_or_404(db: Session, position_id: int, league_id: int) -> Position:
    position = db.query(Position).filter(
        Position.id == position_id, Position.league_id == league_id,
    ).one_or_none()
    if position is None:
        raise ApiError(404, "position not found", "not_found")
    return position


@router.get("/positions", response_model=list[PositionOut])
def list_positions(
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> list[Position]:
    return (
        db.query(Position)
        .filter(Position.league_id == league_id, Position.status == "active")
        .order_by(Position.sort_order, Position.id)
        .all()
    )


@router.post("/positions", response_model=PositionOut, status_code=201)
def create_position(
    payload: PositionCreate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Position:
    position = Position(
        league_id=league_id, code=payload.code, name_zh=payload.name_zh,
        sort_order=payload.sort_order, is_custom=True,
    )
    db.add(position)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ApiError(409, "a position with that code already exists", "conflict") from exc
    db.refresh(position)
    return position


@router.patch("/positions/{position_id}", response_model=PositionOut)
def update_position(
    position_id: int,
    payload: PositionUpdate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Position:
    position = _get_position_or_404(db, position_id, league_id)
    if not position.is_custom:
        raise ApiError(422, "only custom positions can be edited", "invalid_input")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(position, field, value)
    db.commit()
    db.refresh(position)
    return position


@router.delete("/positions/{position_id}", status_code=204)
def delete_position(
    position_id: int,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> None:
    position = _get_position_or_404(db, position_id, league_id)
    if not position.is_custom:
        raise ApiError(422, "only custom positions can be deactivated", "invalid_input")

    position.status = "inactive"
    db.commit()
