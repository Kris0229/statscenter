"""The only place that reads or writes league_memberships (SPEC §3.3)."""
from sqlalchemy.orm import Session

from app.models import LeagueMembership


def get_active_membership(db: Session, user_id: int, league_id: int) -> LeagueMembership | None:
    return db.query(LeagueMembership).filter(
        LeagueMembership.user_id == user_id,
        LeagueMembership.league_id == league_id,
        LeagueMembership.status == "active",
    ).one_or_none()


def list_active_memberships(db: Session, user_id: int) -> list[LeagueMembership]:
    return (
        db.query(LeagueMembership)
        .filter(LeagueMembership.user_id == user_id, LeagueMembership.status == "active")
        .order_by(LeagueMembership.league_id)
        .all()
    )


def is_member(db: Session, user_id: int, league_id: int) -> bool:
    """True only for an *active* membership."""
    return get_active_membership(db, user_id, league_id) is not None


def add_membership(db: Session, user_id: int, league_id: int, role: str) -> LeagueMembership:
    """Insert a new active membership. Flushes, so a duplicate
    (league_id, user_id) or role='super_admin' raises IntegrityError here."""
    membership = LeagueMembership(user_id=user_id, league_id=league_id, role=role)
    db.add(membership)
    db.flush()
    return membership


def set_role(db: Session, user_id: int, league_id: int, role: str) -> LeagueMembership:
    """Change the role of an existing membership (any status). Raises
    LookupError if the user has no membership in that league."""
    membership = db.query(LeagueMembership).filter(
        LeagueMembership.user_id == user_id, LeagueMembership.league_id == league_id,
    ).one_or_none()
    if membership is None:
        raise LookupError(f"user {user_id} has no membership in league {league_id}")
    membership.role = role
    db.flush()
    return membership
