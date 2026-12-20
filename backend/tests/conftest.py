from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

import app.models  # noqa: F401  (register models on Base.metadata)
from app.core.config import get_settings
from app.core.security import create_access_token, hash_password
from app.db.session import get_db as get_db_dependency
from app.main import app as fastapi_app
from app.models import BattingLine, GameLineup, League, PitchingLine, Player, SeasonRoster, User
from app.services import report_image
from app.services.memberships import add_membership
from app.services.position_seed import seed_default_positions
from app.services.rate_limit import login_limiter

BACKEND_DIR = Path(__file__).resolve().parent.parent


def alembic_config() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "app" / "migrations"))
    return cfg


@pytest.fixture(autouse=True)
def _reset_login_rate_limiter():
    login_limiter.reset()
    yield
    login_limiter.reset()


@pytest.fixture(autouse=True)
def _disable_report_image_pregen(monkeypatch):
    """Finalize queues a report-image render as a BackgroundTask, which
    TestClient runs synchronously before returning. Make it a no-op by
    default so finalizing doesn't launch Chromium and the first GET after
    finalize still reports `cached: false`; T31's tests
    (test_report_image_pregen.py) put the real job back (SPEC §9.5)."""
    monkeypatch.setattr(report_image, "generate_report_image_job", lambda _game_id: None)


@pytest.fixture(scope="session")
def db_engine():
    db_url = get_settings().DATABASE_URL
    engine = create_engine(db_url, future=True)
    try:
        with engine.connect():
            pass
    except Exception as exc:  # pragma: no cover - environment dependent
        pytest.skip(f"Postgres not reachable at {db_url}: {exc}")
    yield engine
    engine.dispose()


@pytest.fixture(scope="session")
def migrated_schema(db_engine):
    """Reset to a clean schema and run migrations to head, once per session.

    Only tests that need a real schema (via `db_session`) pull this in, so
    schema-less tests (e.g. the health check) don't require Postgres at all.
    """
    with db_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config(), "head")
    yield


@pytest.fixture
def db_session(db_engine, migrated_schema):
    """A DB session whose writes are rolled back after each test.

    Uses SAVEPOINTs for the session's own commits/rollbacks so a mid-test
    `session.rollback()` (e.g. after an expected IntegrityError) doesn't
    tear down the outer transaction the fixture relies on for cleanup.
    """
    connection = db_engine.connect()
    trans = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint", future=True)
    try:
        yield session
    finally:
        session.close()
        trans.rollback()
        connection.close()


@pytest.fixture
def client(db_session):
    """TestClient wired to the test's own rolled-back db_session, so writes
    made through ORM helpers in a test are visible to the API and vice versa.
    """

    def _override_get_db():
        yield db_session

    fastapi_app.dependency_overrides[get_db_dependency] = _override_get_db
    try:
        yield TestClient(fastapi_app)
    finally:
        fastapi_app.dependency_overrides.pop(get_db_dependency, None)


def make_league(
    db_session, name: str = "Test League", slug: str = "test-league", sport: str = "baseball",
) -> League:
    league = League(name=name, slug=slug, sport=sport)
    db_session.add(league)
    db_session.flush()
    seed_default_positions(db_session, league.id, sport)  # mirrors POST /admin/leagues (§6.2)
    db_session.flush()
    return league


def make_user(
    db_session,
    *,
    email: str,
    role: str,
    league_id: int | None,
    password: str = "TestPass123!",
    display_name: str = "Test User",
) -> User:
    user = User(
        email=email,
        role=role,
        league_id=league_id,
        password_hash=hash_password(password),
        display_name=display_name,
    )
    db_session.add(user)
    db_session.flush()
    if role != "super_admin":
        add_membership(db_session, user.id, league_id, role)
    return user


def auth_headers(user: User) -> dict[str, str]:
    token = create_access_token(
        user_id=user.id, role=user.role, league_id=user.league_id, token_version=user.token_version,
    )
    return {"Authorization": f"Bearer {token}"}


# --- game-data factories (season_rosters -> game_lineups -> batting/pitching_lines) ---
# Tests that need "player X batted/pitched Y in this game" build it through
# these rather than constructing BattingLine/PitchingLine directly, since
# those now key off game_lineups/season_rosters, not player_id (see
# app/models/game.py, app/services/roster_snapshot.py).

def make_season_roster(db_session, *, league_id: int, season, team, player: Player) -> SeasonRoster:
    """Get-or-create, mirroring app.services.roster_snapshot's real semantics
    — a player who appears in two games in the same season shares one row."""
    existing = (
        db_session.query(SeasonRoster)
        .filter(
            SeasonRoster.season_id == season.id,
            SeasonRoster.team_id == team.id,
            SeasonRoster.player_id == player.id,
        )
        .one_or_none()
    )
    if existing is not None:
        return existing
    roster = SeasonRoster(
        league_id=league_id, season_id=season.id, team_id=team.id, player_id=player.id,
        number=player.number, positions=player.positions,
    )
    db_session.add(roster)
    db_session.flush()
    return roster


def make_lineup(
    db_session, *, game, team, roster: SeasonRoster,
    bat_order: int = 1, sub_index: int = 0, is_pinch: bool = False, position_id: int | None = None,
) -> GameLineup:
    lineup = GameLineup(
        league_id=game.league_id, game_id=game.id, team_id=team.id, roster_id=roster.id,
        bat_order=bat_order, sub_index=sub_index, is_pinch=is_pinch,
        number_snapshot=roster.number, position_id=position_id,
    )
    db_session.add(lineup)
    db_session.flush()
    return lineup


def make_batting_line(db_session, *, lineup: GameLineup, **stats) -> BattingLine:
    line = BattingLine(league_id=lineup.league_id, lineup_id=lineup.id, **stats)
    db_session.add(line)
    db_session.flush()
    return line


def make_pitching_line(
    db_session, *, game, team, roster: SeasonRoster, seq: int = 1, **stats,
) -> PitchingLine:
    line = PitchingLine(
        league_id=game.league_id, game_id=game.id, team_id=team.id, roster_id=roster.id,
        seq=seq, **stats,
    )
    db_session.add(line)
    db_session.flush()
    return line


def make_batting_stat_line(
    db_session, *, game, season, team, player: Player, bat_order: int = 1, sub_index: int = 0,
    position_id: int | None = None, **stats,
) -> BattingLine:
    """One-call convenience: season_roster + lineup + batting_line for a
    single player's line in `game`."""
    roster = make_season_roster(
        db_session, league_id=game.league_id, season=season, team=team, player=player,
    )
    lineup = make_lineup(
        db_session, game=game, team=team, roster=roster,
        bat_order=bat_order, sub_index=sub_index, position_id=position_id,
    )
    return make_batting_line(db_session, lineup=lineup, **stats)
