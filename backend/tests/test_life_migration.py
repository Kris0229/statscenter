"""BL05：migration 20261219_0018_life_core 的空庫、舊庫升級、降版、再升版。

比照 test_migrations.py：固定版本號、用 raw SQL 塞資料，之後的 migration 或
ORM 變動不影響這裡測的東西。每個測試結束都把 schema 還原成乾淨的 head，
不留資料給後面的測試。
"""
import pytest
from alembic import command
from sqlalchemy import inspect, text

from tests.conftest import alembic_config

BEFORE = "20261208_0017"
LIFE = "20261219_0018"
LIFE_TABLES = {"life_league_settings", "life_rulesets", "life_characters", "life_audit"}
CORE_TABLES = ["leagues", "users", "seasons", "teams", "players", "games", "league_memberships"]


def _reset(db_engine, revision: str | None) -> None:
    with db_engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    if revision is not None:
        command.upgrade(alembic_config(), revision)


@pytest.fixture
def clean_head_after(db_engine):
    yield
    _reset(db_engine, "head")


def _tables(db_engine) -> set[str]:
    with db_engine.connect() as conn:
        return set(inspect(conn).get_table_names())


def _core_schema(db_engine) -> list[tuple]:
    """Every column and constraint of every non-life table."""
    with db_engine.connect() as conn:
        cols = conn.execute(text(
            "SELECT table_name, column_name, data_type, is_nullable, column_default "
            "FROM information_schema.columns WHERE table_schema = 'public' AND table_name NOT LIKE 'life\\_%' "
            "ORDER BY table_name, column_name",
        )).all()
        cons = conn.execute(text(
            "SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid) FROM pg_constraint con "
            "JOIN pg_class rel ON rel.oid = con.conrelid JOIN pg_namespace n ON n.oid = rel.relnamespace "
            "WHERE n.nspname = 'public' AND rel.relname NOT LIKE 'life\\_%' ORDER BY 1, 2",
        )).all()
    return [tuple(r) for r in cols] + [tuple(r) for r in cons]


def _core_rows(db_engine) -> dict[str, list]:
    with db_engine.connect() as conn:
        return {
            t: [tuple(r) for r in conn.execute(text(f"SELECT * FROM {t} ORDER BY 1")).all()] for t in CORE_TABLES
        }


def _seed_core_at_0017(db_engine) -> None:
    with db_engine.begin() as conn:
        def insert(sql: str, **params) -> int:
            return conn.execute(text(sql + " RETURNING id"), params).scalar_one()

        league = insert("INSERT INTO leagues (name, slug) VALUES ('合成聯盟', 'synth')")
        user = insert(
            "INSERT INTO users (league_id, email, password_hash, display_name, role) "
            "VALUES (:l, 'u@synth.test', 'x', '合成使用者', 'user')", l=league,
        )
        conn.execute(text(
            "INSERT INTO league_memberships (user_id, league_id, role) VALUES (:u, :l, 'user')",
        ), {"u": user, "l": league})
        season = insert(
            "INSERT INTO seasons (league_id, year, name, is_current) VALUES (:l, 2026, '2026', true)", l=league,
        )
        home = insert("INSERT INTO teams (league_id, name) VALUES (:l, '合成主隊')", l=league)
        away = insert("INSERT INTO teams (league_id, name) VALUES (:l, '合成客隊')", l=league)
        insert(
            "INSERT INTO players (league_id, team_id, name, number, user_id) VALUES (:l, :t, '合成01', 1, :u)",
            l=league, t=home, u=user,
        )
        insert("INSERT INTO players (league_id, team_id, name, number) VALUES (:l, :t, '合成02', 2)", l=league, t=away)
        insert(
            "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id) "
            "VALUES (:l, :s, '2026-12-01', :h, :a)", l=league, s=season, h=home, a=away,
        )


def _assert_life_tables_present(db_engine) -> None:
    assert LIFE_TABLES <= _tables(db_engine)
    with db_engine.connect() as conn:
        rls = dict(conn.execute(text(
            "SELECT relname, relrowsecurity FROM pg_class WHERE relname LIKE 'life\\_%' AND relkind = 'r'",
        )).all())
        status_type = conn.execute(text(
            "SELECT data_type FROM information_schema.columns "
            "WHERE table_name = 'life_characters' AND column_name = 'status'",
        )).scalar_one()
        checks = {r[0] for r in conn.execute(text(
            "SELECT conname FROM pg_constraint WHERE conrelid = 'life_characters'::regclass AND contype IN ('c', 'u')",
        ))}
        life_enums = conn.execute(text(
            "SELECT count(*) FROM pg_type WHERE typtype = 'e' AND typname ILIKE '%life%'",
        )).scalar_one()
        version = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
    assert rls == {t: True for t in LIFE_TABLES}
    assert status_type == "text"
    assert {"ck_life_characters_status", "uq_life_characters_league_season_player"} <= checks
    assert life_enums == 0
    assert version == LIFE


def test_upgrade_empty_database_to_head(db_engine, clean_head_after) -> None:
    _reset(db_engine, None)
    command.upgrade(alembic_config(), LIFE)
    _assert_life_tables_present(db_engine)


def test_upgrade_existing_data_downgrade_and_upgrade_again(db_engine, clean_head_after) -> None:
    cfg = alembic_config()
    _reset(db_engine, BEFORE)
    _seed_core_at_0017(db_engine)
    schema_before = _core_schema(db_engine)
    rows_before = _core_rows(db_engine)
    assert not (LIFE_TABLES & _tables(db_engine))
    assert all(rows_before[t] for t in CORE_TABLES)

    # (b) upgrade over existing data: only life_ tables added, core untouched.
    command.upgrade(cfg, LIFE)
    _assert_life_tables_present(db_engine)
    assert _core_schema(db_engine) == schema_before
    assert _core_rows(db_engine) == rows_before

    # (c) downgrade back to 0017: life_ tables gone, core data unchanged.
    command.downgrade(cfg, BEFORE)
    assert not (LIFE_TABLES & _tables(db_engine))
    assert _core_schema(db_engine) == schema_before
    assert _core_rows(db_engine) == rows_before

    # (d) upgrade once more.
    command.upgrade(cfg, LIFE)
    _assert_life_tables_present(db_engine)
    assert _core_rows(db_engine) == rows_before
