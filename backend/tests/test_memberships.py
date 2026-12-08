"""league_memberships table constraints, RLS, and app/services/memberships.py (SPEC §3.2–3.3, TASKS T07)."""
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.models import LeagueMembership
from app.services.memberships import (
    add_membership,
    get_active_membership,
    is_member,
    list_active_memberships,
    set_role,
)
from tests.conftest import make_league, make_user


def test_make_user_creates_membership_except_for_super_admin(db_session) -> None:
    league = make_league(db_session)
    admin = make_user(db_session, email="a@m.test", role="admin", league_id=league.id)
    sa = make_user(db_session, email="sa@m.test", role="super_admin", league_id=None)
    m = get_active_membership(db_session, admin.id, league.id)
    assert m is not None and m.role == "admin"
    assert list_active_memberships(db_session, sa.id) == []


def test_super_admin_membership_is_rejected(db_session) -> None:
    league = make_league(db_session)
    user = make_user(db_session, email="u@m.test", role="user", league_id=league.id)
    other = make_league(db_session, name="Other", slug="other")
    with pytest.raises(IntegrityError):
        add_membership(db_session, user.id, other.id, "super_admin")
    db_session.rollback()


def test_duplicate_league_user_membership_is_rejected(db_session) -> None:
    league = make_league(db_session)
    user = make_user(db_session, email="u@m.test", role="user", league_id=league.id)
    with pytest.raises(IntegrityError):
        add_membership(db_session, user.id, league.id, "power")
    db_session.rollback()


def test_league_memberships_has_rls_enabled(db_session) -> None:
    enabled = db_session.execute(text(
        "SELECT relrowsecurity FROM pg_class WHERE relname = 'league_memberships'"
    )).scalar_one()
    assert enabled is True


def test_membership_service_functions(db_session) -> None:
    a = make_league(db_session, name="A", slug="a")
    b = make_league(db_session, name="B", slug="b")
    c = make_league(db_session, name="C", slug="c")
    user = make_user(db_session, email="u@m.test", role="user", league_id=a.id)

    add_membership(db_session, user.id, b.id, "power")
    inactive = add_membership(db_session, user.id, c.id, "admin")
    inactive.status = "inactive"
    db_session.flush()

    assert [m.league_id for m in list_active_memberships(db_session, user.id)] == [a.id, b.id]
    assert is_member(db_session, user.id, b.id) is True
    assert is_member(db_session, user.id, c.id) is False  # inactive doesn't count
    assert get_active_membership(db_session, user.id, c.id) is None

    set_role(db_session, user.id, b.id, "admin")
    assert get_active_membership(db_session, user.id, b.id).role == "admin"
    with pytest.raises(LookupError):
        set_role(db_session, user.id, 999_999, "admin")

    assert db_session.query(LeagueMembership).filter(LeagueMembership.user_id == user.id).count() == 3
