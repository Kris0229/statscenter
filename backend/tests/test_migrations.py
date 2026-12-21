import pytest
from alembic import command
from sqlalchemy import inspect, text

from tests.conftest import alembic_config

EXPECTED_TABLES = {
    "leagues", "users", "seasons", "teams", "players", "positions",
    "games", "season_rosters", "game_lineups", "game_innings", "game_team_totals",
    "batting_lines", "pitching_lines",
    "media", "reports", "report_images", "audit_logs", "league_memberships", "refresh_tokens",
    "invitations",
}

HEAD = "20261221_0024"


def _public_tables_without_rls(conn) -> set[str]:
    """Tables in public (alembic_version included) with RLS disabled.
    Every table must have it on: Supabase's PostgREST exposes the whole
    public schema to the anon key (see 20260903_0010)."""
    return set(conn.execute(text(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relkind IN ('r', 'p') AND NOT c.relrowsecurity"
    )).scalars())


def _public_tables_with_forced_rls(conn) -> set[str]:
    """FORCE would make RLS apply to the table owner, i.e. this backend."""
    return set(conn.execute(text(
        "SELECT c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace "
        "WHERE n.nspname = 'public' AND c.relforcerowsecurity"
    )).scalars())


def test_upgrade_head_on_empty_db(db_engine) -> None:
    with db_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    command.upgrade(alembic_config(), "head")

    with db_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == HEAD
        assert _public_tables_without_rls(conn) == set()
        assert _public_tables_with_forced_rls(conn) == set()
    assert EXPECTED_TABLES.issubset(tables)


def test_downgrade_base_then_upgrade_head_is_clean(db_engine) -> None:
    with db_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))

    cfg = alembic_config()
    command.upgrade(cfg, "head")

    command.downgrade(cfg, "base")
    with db_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
    assert not (EXPECTED_TABLES & tables)

    command.upgrade(cfg, "head")
    with db_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert _public_tables_without_rls(conn) == set()
    assert EXPECTED_TABLES.issubset(tables)


# --- 20261208_0014 league_memberships backfill / downgrade (SPEC §3.2) ---
# Pinned to explicit revisions (not head) and seeded with raw SQL, so later
# migrations / ORM columns don't change what these exercise.

def _reset_to(db_engine, revision: str) -> None:
    with db_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_config(), revision)


@pytest.fixture
def users_at_0013(db_engine):
    """1 super_admin + 2 regular accounts in different leagues (different
    roles, one inactive), created under the 0013 schema."""
    _reset_to(db_engine, "20261208_0013")
    try:
        with db_engine.begin() as conn:
            def insert(sql: str, **params) -> int:
                return conn.execute(text(sql + " RETURNING id"), params).scalar_one()

            league_a = insert("INSERT INTO leagues (name, slug) VALUES ('A', 'a')")
            league_b = insert("INSERT INTO leagues (name, slug) VALUES ('B', 'b')")
            users = {
                "super": insert(
                    "INSERT INTO users (email, password_hash, display_name, role) "
                    "VALUES ('sa@x.test', 'x', 'SA', 'super_admin')",
                ),
                "admin_a": insert(
                    "INSERT INTO users (league_id, email, password_hash, display_name, role) "
                    "VALUES (:l, 'a@x.test', 'x', 'A admin', 'admin')", l=league_a,
                ),
                "power_b": insert(
                    "INSERT INTO users (league_id, email, password_hash, display_name, role, status) "
                    "VALUES (:l, 'b@x.test', 'x', 'B power', 'power', 'inactive')", l=league_b,
                ),
            }
        yield users
    finally:
        _reset_to(db_engine, "head")  # leave a clean head schema for the rest of the session


def test_0014_backfills_one_membership_per_regular_user(db_engine, users_at_0013) -> None:
    command.upgrade(alembic_config(), "20261208_0014")
    with db_engine.connect() as conn:
        rows = conn.execute(text(
            "SELECT m.user_id, m.league_id, m.role::text, m.status::text, "
            "       u.league_id, u.role::text, u.status::text "
            "FROM league_memberships m JOIN users u ON u.id = m.user_id ORDER BY m.user_id"
        )).all()
    assert len(rows) == 2
    assert {r[0] for r in rows} == {users_at_0013["admin_a"], users_at_0013["power_b"]}
    for _uid, m_league, m_role, m_status, u_league, u_role, u_status in rows:
        assert (m_league, m_role, m_status) == (u_league, u_role, u_status)
    assert {(r[0], r[2], r[3]) for r in rows} == {
        (users_at_0013["admin_a"], "admin", "active"),
        (users_at_0013["power_b"], "power", "inactive"),
    }


def test_0014_downgrade_writes_membership_role_back_to_users(db_engine, users_at_0013) -> None:
    cfg = alembic_config()
    command.upgrade(cfg, "20261208_0014")
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE league_memberships SET role = 'admin' WHERE user_id = :u"),
            {"u": users_at_0013["power_b"]},
        )

    command.downgrade(cfg, "20261208_0013")
    with db_engine.connect() as conn:
        role = conn.execute(
            text("SELECT role::text FROM users WHERE id = :u"), {"u": users_at_0013["power_b"]},
        ).scalar_one()
        assert role == "admin"
        assert "league_memberships" not in set(inspect(conn).get_table_names())
        assert conn.execute(
            text("SELECT role::text FROM users WHERE id = :u"), {"u": users_at_0013["super"]},
        ).scalar_one() == "super_admin"


def test_0015_refresh_tokens_upgrade_rls_and_downgrade(db_engine) -> None:
    cfg = alembic_config()
    _reset_to(db_engine, "20261208_0014")
    try:
        command.upgrade(cfg, "20261208_0015")
        with db_engine.connect() as conn:
            assert "refresh_tokens" in set(inspect(conn).get_table_names())
            rls_enabled = conn.execute(
                text(
                    "SELECT relrowsecurity FROM pg_class "
                    "WHERE relname = 'refresh_tokens' AND relnamespace = 'public'::regnamespace"
                )
            ).scalar_one()
            assert rls_enabled is True
            idx_names = {idx["name"] for idx in inspect(conn).get_indexes("refresh_tokens")}
            assert {"idx_refresh_tokens_user", "idx_refresh_tokens_family"}.issubset(idx_names)

        command.downgrade(cfg, "20261208_0014")
        with db_engine.connect() as conn:
            assert "refresh_tokens" not in set(inspect(conn).get_table_names())
    finally:
        _reset_to(db_engine, "head")


# --- 20261208_0016 transfer constraints + MV unique index (SPEC §5.2) ---


def test_0016_upgrade_aborts_on_duplicate_player_user_and_preserves_data(db_engine) -> None:
    cfg = alembic_config()
    _reset_to(db_engine, "20261208_0015")
    try:
        with db_engine.begin() as conn:
            def ins(sql: str, **params) -> int:
                return conn.execute(text(sql + " RETURNING id"), params).scalar_one()

            league = ins("INSERT INTO leagues (name, slug) VALUES ('DupUser', 'dup-user')")
            team = ins("INSERT INTO teams (league_id, name) VALUES (:l, 'T1')", l=league)
            user = ins(
                "INSERT INTO users (league_id, email, password_hash, display_name, role) "
                "VALUES (:l, 'u@dup.test', 'x', 'U', 'user')", l=league,
            )
            ins(
                "INSERT INTO players (league_id, team_id, user_id, name, number) "
                "VALUES (:l, :t, :u, 'P1', 1)", l=league, t=team, u=user,
            )
            ins(
                "INSERT INTO players (league_id, team_id, user_id, name, number) "
                "VALUES (:l, :t, :u, 'P2', 2)", l=league, t=team, u=user,
            )

        with pytest.raises(RuntimeError, match=r"duplicate players\(league_id, user_id\)"):
            command.upgrade(cfg, "20261208_0016")

        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "20261208_0015"
            assert conn.execute(text("SELECT count(*) FROM players")).scalar() == 2
    finally:
        _reset_to(db_engine, "head")


def test_0016_upgrade_aborts_on_duplicate_active_season_rosters_and_preserves_data(db_engine) -> None:
    cfg = alembic_config()
    _reset_to(db_engine, "20261208_0015")
    try:
        with db_engine.begin() as conn:
            def ins(sql: str, **params) -> int:
                return conn.execute(text(sql + " RETURNING id"), params).scalar_one()

            league = ins("INSERT INTO leagues (name, slug) VALUES ('DupRoster', 'dup-roster')")
            season = ins("INSERT INTO seasons (league_id, year, name) VALUES (:l, 2026, '2026')", l=league)
            team_a = ins("INSERT INTO teams (league_id, name) VALUES (:l, 'TA')", l=league)
            team_b = ins("INSERT INTO teams (league_id, name) VALUES (:l, 'TB')", l=league)
            player = ins(
                "INSERT INTO players (league_id, team_id, name, number) VALUES (:l, :t, 'P', 1)",
                l=league, t=team_a,
            )
            ins(
                "INSERT INTO season_rosters (league_id, season_id, team_id, player_id, number, status) "
                "VALUES (:l, :s, :t, :p, 1, 'active')", l=league, s=season, t=team_a, p=player,
            )
            ins(
                "INSERT INTO season_rosters (league_id, season_id, team_id, player_id, number, status) "
                "VALUES (:l, :s, :t, :p, 1, 'active')", l=league, s=season, t=team_b, p=player,
            )

        with pytest.raises(RuntimeError, match=r"duplicate active season_rosters\(season_id, player_id\)"):
            command.upgrade(cfg, "20261208_0016")

        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "20261208_0015"
            assert conn.execute(text("SELECT count(*) FROM season_rosters WHERE status = 'active'")).scalar() == 2
    finally:
        _reset_to(db_engine, "head")


def test_0016_mv_refresh_fails_on_0015_succeeds_on_0016_and_blocks_downgrade(db_engine) -> None:
    """Confirms T17 criterion 1 & SPEC §5.2: under 0015, refreshing MVs when a
    player has finalized games for two teams in the same season fails on the
    old (player_id, season_id) unique index; under 0016 it succeeds, and
    downgrading back to 0015 refuses while multi-team MV rows exist."""
    from sqlalchemy.exc import IntegrityError

    cfg = alembic_config()
    _reset_to(db_engine, "20261208_0015")
    try:
        with db_engine.begin() as conn:
            def ins(sql: str, **params) -> int:
                return conn.execute(text(sql + " RETURNING id"), params).scalar_one()

            league = ins("INSERT INTO leagues (name, slug) VALUES ('SplitMV', 'split-mv')")
            season = ins("INSERT INTO seasons (league_id, year, name) VALUES (:l, 2026, '2026')", l=league)
            team_a = ins("INSERT INTO teams (league_id, name) VALUES (:l, 'TA')", l=league)
            team_b = ins("INSERT INTO teams (league_id, name) VALUES (:l, 'TB')", l=league)
            team_c = ins("INSERT INTO teams (league_id, name) VALUES (:l, 'TC')", l=league)
            player = ins(
                "INSERT INTO players (league_id, team_id, name, number) VALUES (:l, :t, 'Split', 9)",
                l=league, t=team_a,
            )
            r_a = ins(
                "INSERT INTO season_rosters (league_id, season_id, team_id, player_id, number, status) "
                "VALUES (:l, :s, :t, :p, 9, 'inactive')", l=league, s=season, t=team_a, p=player,
            )
            r_b = ins(
                "INSERT INTO season_rosters (league_id, season_id, team_id, player_id, number, status) "
                "VALUES (:l, :s, :t, :p, 9, 'active')", l=league, s=season, t=team_b, p=player,
            )
            g1 = ins(
                "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id, status) "
                "VALUES (:l, :s, '2026-04-01', :h, :a, 'final')", l=league, s=season, h=team_a, a=team_c,
            )
            g2 = ins(
                "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id, status) "
                "VALUES (:l, :s, '2026-05-01', :h, :a, 'final')", l=league, s=season, h=team_b, a=team_c,
            )
            lu1 = ins(
                "INSERT INTO game_lineups (league_id, game_id, team_id, roster_id, bat_order, number_snapshot) "
                "VALUES (:l, :g, :t, :r, 1, 9)", l=league, g=g1, t=team_a, r=r_a,
            )
            lu2 = ins(
                "INSERT INTO game_lineups (league_id, game_id, team_id, roster_id, bat_order, number_snapshot) "
                "VALUES (:l, :g, :t, :r, 1, 9)", l=league, g=g2, t=team_b, r=r_b,
            )
            ins("INSERT INTO batting_lines (league_id, lineup_id, ab, h) VALUES (:l, :lu, 4, 2)", l=league, lu=lu1)
            ins("INSERT INTO batting_lines (league_id, lineup_id, ab, h) VALUES (:l, :lu, 4, 1)", l=league, lu=lu2)

        # Under 0015, refreshing mv_batting_season fails due to ux_mv_batting_season_player_season.
        with pytest.raises(IntegrityError):
            with db_engine.begin() as conn:
                conn.execute(text("REFRESH MATERIALIZED VIEW mv_batting_season"))

        # Upgrade to 0016 -> MV refresh succeeds with 2 rows for the split player.
        command.upgrade(cfg, "20261208_0016")
        with db_engine.begin() as conn:
            conn.execute(text("REFRESH MATERIALIZED VIEW CONCURRENTLY mv_batting_season"))
            count = conn.execute(
                text("SELECT count(*) FROM mv_batting_season WHERE player_id = :p"), {"p": player},
            ).scalar_one()
            assert count == 2

        # Downgrading back to 0015 refuses while multi-team MV rows exist.
        with pytest.raises(RuntimeError, match=r"midseason multi-team rows exist"):
            command.downgrade(cfg, "20261208_0015")
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "20261208_0016"
    finally:
        _reset_to(db_engine, "head")


# --- 20261208_0017 leagues.public_enabled (SPEC §6.1) ---


def test_0017_league_public_enabled_defaults_false_and_downgrades_cleanly(db_engine) -> None:
    cfg = alembic_config()
    _reset_to(db_engine, "20261208_0016")
    try:
        with db_engine.begin() as conn:
            league_id = conn.execute(
                text("INSERT INTO leagues (name, slug) VALUES ('Existing', 'existing-0016') RETURNING id"),
            ).scalar_one()

        command.upgrade(cfg, "20261208_0017")
        with db_engine.connect() as conn:
            cols = {c["name"]: c for c in inspect(conn).get_columns("leagues")}
            assert "public_enabled" in cols
            assert cols["public_enabled"]["nullable"] is False
            val = conn.execute(
                text("SELECT public_enabled FROM leagues WHERE id = :id"), {"id": league_id},
            ).scalar_one()
            assert val is False

        command.downgrade(cfg, "20261208_0016")
        with db_engine.connect() as conn:
            cols = {c["name"] for c in inspect(conn).get_columns("leagues")}
            assert "public_enabled" not in cols
            assert conn.execute(text("SELECT count(*) FROM leagues WHERE id = :id"), {"id": league_id}).scalar_one() == 1
    finally:
        _reset_to(db_engine, "head")


# --- 20261220_0023 users.token_version (T38) ---


def test_0023_users_token_version_defaults_0_and_downgrades_cleanly(db_engine) -> None:
    cfg = alembic_config()
    _reset_to(db_engine, "20261219_0022")
    try:
        with db_engine.begin() as conn:
            league_id = conn.execute(
                text("INSERT INTO leagues (name, slug) VALUES ('Existing', 'existing-0022') RETURNING id"),
            ).scalar_one()
            user_id = conn.execute(
                text(
                    "INSERT INTO users (league_id, email, password_hash, display_name, role)"
                    " VALUES (:l, 'before@0022.test', 'h', 'Before', 'admin') RETURNING id"
                ),
                {"l": league_id},
            ).scalar_one()

        command.upgrade(cfg, "20261220_0023")
        with db_engine.begin() as conn:
            cols = {c["name"]: c for c in inspect(conn).get_columns("users")}
            assert cols["token_version"]["nullable"] is False
            assert conn.execute(
                text("SELECT token_version FROM users WHERE id = :id"), {"id": user_id},
            ).scalar_one() == 0
            # An INSERT that leaves the column out (code that predates it) still works.
            later = conn.execute(
                text(
                    "INSERT INTO users (league_id, email, password_hash, display_name, role)"
                    " VALUES (:l, 'after@0023.test', 'h', 'After', 'user') RETURNING token_version"
                ),
                {"l": league_id},
            ).scalar_one()
            assert later == 0

        command.downgrade(cfg, "20261219_0022")
        with db_engine.connect() as conn:
            assert "token_version" not in {c["name"] for c in inspect(conn).get_columns("users")}
            assert conn.execute(text("SELECT count(*) FROM users")).scalar_one() == 2

        command.upgrade(cfg, "20261220_0023")
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM users WHERE token_version = 0")).scalar_one() == 2
    finally:
        _reset_to(db_engine, "head")


# --- 20261221_0024 RLS on invitations (T51) ---


def _invitations_rls(conn) -> tuple[bool, bool]:
    return tuple(conn.execute(text(
        "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
        "WHERE relname = 'invitations' AND relnamespace = 'public'::regnamespace"
    )).one())


def test_0024_enables_rls_on_invitations_and_downgrades_cleanly(db_engine) -> None:
    cfg = alembic_config()
    _reset_to(db_engine, "20261220_0023")
    try:
        with db_engine.connect() as conn:
            # The gap this migration closes: invitations was the only table left without RLS.
            assert _public_tables_without_rls(conn) == {"invitations"}

        command.upgrade(cfg, "20261221_0024")
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20261221_0024"
            assert _invitations_rls(conn) == (True, False)
            assert _public_tables_without_rls(conn) == set()
            # The backend's own role owns the table, so RLS without FORCE doesn't restrict it.
            assert conn.execute(text(
                "SELECT tableowner = current_user FROM pg_tables "
                "WHERE schemaname = 'public' AND tablename = 'invitations'"
            )).scalar_one() is True
            assert conn.execute(text("SELECT count(*) FROM invitations")).scalar_one() == 0

        command.downgrade(cfg, "20261220_0023")
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "20261220_0023"
            assert _invitations_rls(conn) == (False, False)

        command.upgrade(cfg, "20261221_0024")
        with db_engine.connect() as conn:
            assert _invitations_rls(conn) == (True, False)
    finally:
        _reset_to(db_engine, "head")
