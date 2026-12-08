"""RefreshToken model + refresh_tokens service tests (SPEC §4.2, §4.3, TASKS T11)."""
from datetime import datetime, timedelta, timezone
import hashlib

import pytest
from sqlalchemy import text

from app.models import RefreshToken
from app.services import refresh_tokens
from app.services.refresh_tokens import RefreshTokenError
from tests.conftest import make_league, make_user

T0 = datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)


@pytest.fixture
def accounts(db_session):
    league_a = make_league(db_session, name="RT League A", slug="rt-league-a")
    league_b = make_league(db_session, name="RT League B", slug="rt-league-b")
    user_a = make_user(db_session, email="a@rt.test", role="admin", league_id=league_a.id)
    user_b = make_user(db_session, email="b@rt.test", role="user", league_id=league_b.id)
    super_admin = make_user(db_session, email="sa@rt.test", role="super_admin", league_id=None)
    db_session.flush()
    return {
        "league_a": league_a,
        "league_b": league_b,
        "user_a": user_a,
        "user_b": user_b,
        "super_admin": super_admin,
    }


def test_issue_stores_only_sha256_hash(db_session, accounts) -> None:
    issued = refresh_tokens.issue(
        db_session, user_id=accounts["user_a"].id, league_id=accounts["league_a"].id, now=T0,
    )
    row = db_session.get(RefreshToken, issued.record.id)
    assert row is not None
    assert row.token_hash != issued.raw_token
    assert len(row.token_hash) == 64
    assert row.token_hash == hashlib.sha256(issued.raw_token.encode("utf-8")).hexdigest()
    assert row.user_id == accounts["user_a"].id
    assert row.league_id == accounts["league_a"].id
    assert row.rotated_at is None
    assert row.revoked_at is None

    # super_admin session has league_id=None.
    sa_issued = refresh_tokens.issue(
        db_session, user_id=accounts["super_admin"].id, league_id=None, now=T0,
    )
    assert sa_issued.record.league_id is None


def test_rotate_valid_token_marks_old_rotated_and_preserves_family(db_session, accounts) -> None:
    first = refresh_tokens.issue(
        db_session, user_id=accounts["user_a"].id, league_id=accounts["league_a"].id, now=T0,
    )
    t1 = T0 + timedelta(seconds=30)
    second = refresh_tokens.rotate(db_session, first.raw_token, now=t1)

    db_session.refresh(first.record)
    assert second.raw_token != first.raw_token
    assert second.record.token_hash != first.record.token_hash
    assert second.record.family_id == first.record.family_id
    assert second.record.league_id == accounts["league_a"].id
    assert first.record.rotated_at == t1
    assert first.record.revoked_at is None

    # Switching league passes an explicit league_id override into the new token.
    t2 = T0 + timedelta(seconds=60)
    switched = refresh_tokens.rotate(
        db_session, second.raw_token, league_id=accounts["league_b"].id, now=t2,
    )
    assert switched.record.family_id == first.record.family_id
    assert switched.record.league_id == accounts["league_b"].id


def test_reuse_within_10s_grace_succeeds_and_after_10s_revokes_entire_family(db_session, accounts) -> None:
    first = refresh_tokens.issue(
        db_session, user_id=accounts["user_a"].id, league_id=accounts["league_a"].id, now=T0,
    )
    t_rot = T0 + timedelta(seconds=20)
    second = refresh_tokens.rotate(db_session, first.raw_token, now=t_rot)

    # Reuse at +10s (inclusive grace boundary) -> succeeds in same family, does not slide rotated_at.
    t_grace = t_rot + timedelta(seconds=10)
    grace_token = refresh_tokens.rotate(db_session, first.raw_token, now=t_grace)
    assert grace_token.record.family_id == first.record.family_id
    assert grace_token.raw_token not in (first.raw_token, second.raw_token)
    db_session.refresh(first.record)
    assert first.record.rotated_at == t_rot

    # Reuse at +11s (> 10s after original rotated_at) -> fails and revokes EVERY token in the family.
    t_stolen = t_rot + timedelta(seconds=11)
    with pytest.raises(RefreshTokenError) as exc_info:
        refresh_tokens.rotate(db_session, first.raw_token, now=t_stolen)
    assert exc_info.value.reason == "reused"

    family_rows = (
        db_session.query(RefreshToken)
        .filter(RefreshToken.family_id == first.record.family_id)
        .all()
    )
    assert len(family_rows) == 3
    assert all(r.revoked_at == t_stolen for r in family_rows)

    # Even the newest tokens in that family are now unusable.
    for newest in (second.raw_token, grace_token.raw_token):
        with pytest.raises(RefreshTokenError) as err:
            refresh_tokens.rotate(db_session, newest, now=t_stolen + timedelta(seconds=1))
        assert err.value.reason == "revoked"


def test_rotate_rejects_expired_revoked_and_unknown_tokens(db_session, accounts) -> None:
    # Unknown / empty token
    for bad in ("does-not-exist", ""):
        with pytest.raises(RefreshTokenError) as err:
            refresh_tokens.rotate(db_session, bad, now=T0)
        assert err.value.reason == "not_found"

    # Expired token
    short_lived = refresh_tokens.issue(
        db_session, user_id=accounts["user_a"].id, league_id=accounts["league_a"].id,
        ttl_seconds=60, now=T0,
    )
    with pytest.raises(RefreshTokenError) as err:
        refresh_tokens.rotate(db_session, short_lived.raw_token, now=T0 + timedelta(seconds=60))
    assert err.value.reason == "expired"

    # Revoked token (even within 10s of rotated_at, revocation wins)
    tok = refresh_tokens.issue(
        db_session, user_id=accounts["user_a"].id, league_id=accounts["league_a"].id, now=T0,
    )
    nxt = refresh_tokens.rotate(db_session, tok.raw_token, now=T0 + timedelta(seconds=5))
    refresh_tokens.revoke_family(db_session, tok.record.family_id, now=T0 + timedelta(seconds=6))
    for candidate in (tok.raw_token, nxt.raw_token):
        with pytest.raises(RefreshTokenError) as err:
            refresh_tokens.rotate(db_session, candidate, now=T0 + timedelta(seconds=7))
        assert err.value.reason == "revoked"


def test_revoke_family_and_purge_expired(db_session, accounts) -> None:
    fam1 = refresh_tokens.issue(
        db_session, user_id=accounts["user_a"].id, league_id=accounts["league_a"].id,
        ttl_seconds=100, now=T0,
    )
    fam1_next = refresh_tokens.rotate(db_session, fam1.raw_token, ttl_seconds=100, now=T0 + timedelta(seconds=5))
    fam2 = refresh_tokens.issue(
        db_session, user_id=accounts["user_a"].id, league_id=accounts["league_a"].id,
        ttl_seconds=500, now=T0,
    )

    revoked_count = refresh_tokens.revoke_family(db_session, fam1.record.family_id, now=T0 + timedelta(seconds=10))
    assert revoked_count == 2
    with pytest.raises(RefreshTokenError):
        refresh_tokens.rotate(db_session, fam1_next.raw_token, now=T0 + timedelta(seconds=11))

    # Separate family for the same user stays active.
    fam2_next = refresh_tokens.rotate(db_session, fam2.raw_token, ttl_seconds=500, now=T0 + timedelta(seconds=12))
    assert fam2_next.record.family_id == fam2.record.family_id

    # revoke_by_token is idempotent for unknown tokens and revokes known families.
    assert refresh_tokens.revoke_by_token(db_session, "unknown-token", now=T0 + timedelta(seconds=13)) is False
    assert refresh_tokens.revoke_by_token(db_session, fam2_next.raw_token, now=T0 + timedelta(seconds=13)) is True

    # purge_expired removes only expired rows (and respects optional user_id filter).
    user_b_exp = refresh_tokens.issue(
        db_session, user_id=accounts["user_b"].id, league_id=accounts["league_b"].id,
        ttl_seconds=30, now=T0,
    )
    user_b_live = refresh_tokens.issue(
        db_session, user_id=accounts["user_b"].id, league_id=accounts["league_b"].id,
        ttl_seconds=300, now=T0,
    )

    # At T0 + 120s: user_a's fam1 & fam1_next (exp 100s/105s) and user_b_exp (exp 30s) are expired;
    # fam2 (500s), fam2_next (512s), and user_b_live (300s) are not expired.
    t_purge = T0 + timedelta(seconds=120)
    deleted_a = refresh_tokens.purge_expired(db_session, user_id=accounts["user_a"].id, now=t_purge)
    assert deleted_a == 2
    assert db_session.get(RefreshToken, user_b_exp.record.id) is not None  # untouched by user_a-scoped purge

    deleted_all = refresh_tokens.purge_expired(db_session, now=t_purge)
    assert deleted_all == 1
    assert db_session.get(RefreshToken, user_b_exp.record.id) is None
    assert db_session.get(RefreshToken, user_b_live.record.id) is not None
    assert db_session.get(RefreshToken, fam2.record.id) is not None
    assert db_session.get(RefreshToken, fam2_next.record.id) is not None


def test_refresh_tokens_table_has_rls_enabled(db_session) -> None:
    rls = db_session.execute(
        text(
            "SELECT relrowsecurity FROM pg_class "
            "WHERE relname = 'refresh_tokens' AND relnamespace = 'public'::regnamespace"
        )
    ).scalar_one()
    assert rls is True
