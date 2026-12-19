"""BL12：migration 20261219_0020_life_card_ruleset 的升級、既有資料回填、降版與再升級驗證。

固定版本號 20261219_0019 / 20261219_0020，不影響既有表與資料；每個測試結束後還原為乾淨 head。
"""
from __future__ import annotations

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text

import app.models  # noqa: F401
from app.db.base import Base
from tests.conftest import alembic_config

BEFORE = "20261219_0019"
TARGET = "20261219_0020"
LIFE_TABLES = {
    "life_league_settings",
    "life_rulesets",
    "life_characters",
    "life_audit",
    "life_jobs",
    "life_game_sources",
    "life_batches",
    "life_character_state",
    "life_game_results",
    "life_events",
}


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


def _other_tables_schema(db_engine) -> list[tuple]:
    with db_engine.connect() as conn:
        cols = conn.execute(
            text(
                "SELECT table_name, column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                "WHERE table_schema = 'public' AND table_name != 'life_game_results' "
                "ORDER BY table_name, column_name"
            )
        ).all()
        cons = conn.execute(
            text(
                "SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid) "
                "FROM pg_constraint con "
                "JOIN pg_class rel ON rel.oid = con.conrelid "
                "JOIN pg_namespace n ON n.oid = rel.relnamespace "
                "WHERE n.nspname = 'public' AND rel.relname != 'life_game_results' "
                "ORDER BY 1, 2"
            )
        ).all()
    return [tuple(r) for r in cols] + [tuple(r) for r in cons]


def _seed_0019_cards(db_engine) -> dict[str, int]:
    """於 0019 結構下寫入兩版規則集、兩個批次與兩張卡片，驗證 0020 回填精確對應各自批次。"""
    with db_engine.begin() as conn:
        def ins(sql: str, **params) -> int:
            return int(conn.execute(text(sql + " RETURNING id"), params).scalar_one())

        league = ins("INSERT INTO leagues (name, slug) VALUES ('BL12 回填聯盟', 'bl12-mig')")
        season = ins(
            "INSERT INTO seasons (league_id, year, name, is_current) VALUES (:l, 2026, '2026', true)",
            l=league,
        )
        home = ins("INSERT INTO teams (league_id, name) VALUES (:l, '合成紅隊')", l=league)
        away = ins("INSERT INTO teams (league_id, name) VALUES (:l, '合成藍隊')", l=league)
        p1 = ins(
            "INSERT INTO players (league_id, team_id, name, number) VALUES (:l, :t, '合成01', 1)",
            l=league,
            t=home,
        )
        p2 = ins(
            "INSERT INTO players (league_id, team_id, name, number) VALUES (:l, :t, '合成02', 2)",
            l=league,
            t=home,
        )
        g1 = ins(
            "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id, status) "
            "VALUES (:l, :s, '2026-04-05', :h, :a, 'final')",
            l=league,
            s=season,
            h=home,
            a=away,
        )
        g2 = ins(
            "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id, status) "
            "VALUES (:l, :s, '2026-04-12', :h, :a, 'final')",
            l=league,
            s=season,
            h=home,
            a=away,
        )
        rs1 = ins(
            "INSERT INTO life_rulesets (league_id, code, version, params, capabilities) "
            "VALUES (:l, 'R1', 1, '{}'::jsonb, '{}'::jsonb)",
            l=league,
        )
        rs2 = ins(
            "INSERT INTO life_rulesets (league_id, code, version, params, capabilities) "
            "VALUES (:l, 'R1', 2, '{}'::jsonb, '{}'::jsonb)",
            l=league,
        )
        c1 = ins(
            "INSERT INTO life_characters (league_id, season_id, player_id, status) "
            "VALUES (:l, :s, :p, 'active')",
            l=league,
            s=season,
            p=p1,
        )
        c2 = ins(
            "INSERT INTO life_characters (league_id, season_id, player_id, status) "
            "VALUES (:l, :s, :p, 'active')",
            l=league,
            s=season,
            p=p2,
        )
        b1 = ins(
            "INSERT INTO life_batches (league_id, character_id, ruleset_id, character_version, state) "
            "VALUES (:l, :c, :r, 1, 'active')",
            l=league,
            c=c1,
            r=rs1,
        )
        b2 = ins(
            "INSERT INTO life_batches (league_id, character_id, ruleset_id, character_version, state) "
            "VALUES (:l, :c, :r, 1, 'active')",
            l=league,
            c=c2,
            r=rs2,
        )
        card1 = ins(
            "INSERT INTO life_game_results "
            "(league_id, character_id, game_id, result_hash, batch_id, pinned) "
            "VALUES (:l, :c, :g, 'h1', :b, true)",
            l=league,
            c=c1,
            g=g1,
            b=b1,
        )
        card2 = ins(
            "INSERT INTO life_game_results "
            "(league_id, character_id, game_id, result_hash, batch_id, pinned) "
            "VALUES (:l, :c, :g, 'h2', :b, false)",
            l=league,
            c=c2,
            g=g2,
            b=b2,
        )
        return {
            "rs1": rs1,
            "rs2": rs2,
            "card1": card1,
            "card2": card2,
        }


def test_0020_empty_db_upgrade_to_head_and_compare_metadata(db_engine, clean_head_after) -> None:
    _reset(db_engine, None)
    command.upgrade(alembic_config(), "head")

    with db_engine.connect() as conn:
        insp = inspect(conn)
        cols = {c["name"]: c for c in insp.get_columns("life_game_results")}
        assert "ruleset_id" in cols
        assert cols["ruleset_id"]["nullable"] is True
        fks = insp.get_foreign_keys("life_game_results")
        assert any(
            fk["referred_table"] == "life_rulesets" and fk["constrained_columns"] == ["ruleset_id"]
            for fk in fks
        )

        mc = MigrationContext.configure(
            conn,
            opts={
                "compare_type": True,
                "compare_server_default": True,
                "include_object": lambda obj, name, type_, reflected, compare_to: (
                    name in LIFE_TABLES
                    or getattr(getattr(obj, "table", None), "name", None) in LIFE_TABLES
                ),
            },
        )
        diffs = compare_metadata(mc, Base.metadata)
    assert diffs == [], f"ORM 與 migration 0020 有差異：{diffs}"


def test_0020_upgrade_backfill_downgrade_and_reupgrade(db_engine, clean_head_after) -> None:
    cfg = alembic_config()
    _reset(db_engine, BEFORE)
    ids = _seed_0019_cards(db_engine)
    other_schema_before = _other_tables_schema(db_engine)

    with db_engine.connect() as conn:
        cols_0019 = {c["name"] for c in inspect(conn).get_columns("life_game_results")}
        assert "ruleset_id" not in cols_0019

    # 1. 0019 -> 0020：自動回填為各卡片批次的 ruleset_id，其餘表結構與資料不變
    command.upgrade(cfg, TARGET)
    assert _other_tables_schema(db_engine) == other_schema_before
    with db_engine.connect() as conn:
        rows = dict(
            conn.execute(text("SELECT id, ruleset_id FROM life_game_results ORDER BY id")).all()
        )
        pinned = dict(
            conn.execute(text("SELECT id, pinned FROM life_game_results ORDER BY id")).all()
        )
    assert rows == {ids["card1"]: ids["rs1"], ids["card2"]: ids["rs2"]}
    assert pinned == {ids["card1"]: True, ids["card2"]: False}

    # 2. 0020 -> 0019：移除 ruleset_id 欄位，卡片與 pinned 保留
    command.downgrade(cfg, BEFORE)
    assert _other_tables_schema(db_engine) == other_schema_before
    with db_engine.connect() as conn:
        cols_down = {c["name"] for c in inspect(conn).get_columns("life_game_results")}
        assert "ruleset_id" not in cols_down
        pinned_down = dict(
            conn.execute(text("SELECT id, pinned FROM life_game_results ORDER BY id")).all()
        )
    assert pinned_down == {ids["card1"]: True, ids["card2"]: False}

    # 3. 0019 -> 0020 再次升級：回填再次精確成立
    command.upgrade(cfg, TARGET)
    with db_engine.connect() as conn:
        rows_re = dict(
            conn.execute(text("SELECT id, ruleset_id FROM life_game_results ORDER BY id")).all()
        )
    assert rows_re == {ids["card1"]: ids["rs1"], ids["card2"]: ids["rs2"]}
