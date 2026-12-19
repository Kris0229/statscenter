"""BL10：migration 20261219_0019_life_settlement 的空庫、0018 舊庫升級、降版、再升版與 ORM 比對。

固定版本號 20261219_0018 / 20261219_0019，不綁定 head，避免未來 BL13/BL14 新增 migration 時誤敗。
每個測試結束後一律還原為乾淨的 head schema。
"""
from __future__ import annotations

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401
from app.db.base import Base
from tests.conftest import alembic_config

BEFORE = "20261219_0018"
SETTLEMENT = "20261219_0019"
CORE_0018_LIFE_TABLES = {
    "life_league_settings",
    "life_rulesets",
    "life_characters",
    "life_audit",
}
NEW_0019_TABLES = {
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


def _tables(db_engine) -> set[str]:
    with db_engine.connect() as conn:
        return set(inspect(conn).get_table_names())


def _non_0019_schema(db_engine) -> list[tuple]:
    """0018 以前全部表（含核心表與 0018 的四張 life_ 表）之欄位與約束快照。"""
    excluded = ", ".join(f"'{t}'" for t in sorted(NEW_0019_TABLES))
    with db_engine.connect() as conn:
        cols = conn.execute(
            text(
                "SELECT table_name, column_name, data_type, is_nullable, column_default "
                f"FROM information_schema.columns WHERE table_schema = 'public' AND table_name NOT IN ({excluded}) "
                "ORDER BY table_name, column_name"
            )
        ).all()
        cons = conn.execute(
            text(
                "SELECT rel.relname, con.conname, pg_get_constraintdef(con.oid) "
                "FROM pg_constraint con "
                "JOIN pg_class rel ON rel.oid = con.conrelid "
                "JOIN pg_namespace n ON n.oid = rel.relnamespace "
                f"WHERE n.nspname = 'public' AND rel.relname NOT IN ({excluded}) "
                "ORDER BY 1, 2"
            )
        ).all()
    return [tuple(r) for r in cols] + [tuple(r) for r in cons]


def _seed_0018_data(db_engine) -> dict[str, int]:
    with db_engine.begin() as conn:
        def ins(sql: str, **params) -> int:
            return int(conn.execute(text(sql + " RETURNING id"), params).scalar_one())

        league = ins("INSERT INTO leagues (name, slug) VALUES ('BL10 合成聯盟', 'bl10-mig')")
        user = ins(
            "INSERT INTO users (league_id, email, password_hash, display_name, role) "
            "VALUES (:l, 'u@bl10-mig.invalid', 'x', '合成管理員', 'admin')",
            l=league,
        )
        season = ins(
            "INSERT INTO seasons (league_id, year, name, is_current) VALUES (:l, 2026, '2026', true)",
            l=league,
        )
        home = ins("INSERT INTO teams (league_id, name) VALUES (:l, '合成紅隊')", l=league)
        away = ins("INSERT INTO teams (league_id, name) VALUES (:l, '合成藍隊')", l=league)
        player = ins(
            "INSERT INTO players (league_id, team_id, name, number, user_id) VALUES (:l, :t, '合成01', 1, :u)",
            l=league,
            t=home,
            u=user,
        )
        game = ins(
            "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id, status) "
            "VALUES (:l, :s, '2026-04-05', :h, :a, 'final')",
            l=league,
            s=season,
            h=home,
            a=away,
        )
        conn.execute(
            text("INSERT INTO life_league_settings (league_id, enabled) VALUES (:l, true)"),
            {"l": league},
        )
        ruleset = ins(
            "INSERT INTO life_rulesets (league_id, code, version, params, capabilities) "
            "VALUES (:l, 'R1', 1, '{}'::jsonb, '{}'::jsonb)",
            l=league,
        )
        char = ins(
            "INSERT INTO life_characters (league_id, season_id, player_id, status) "
            "VALUES (:l, :s, :p, 'active')",
            l=league,
            s=season,
            p=player,
        )
        audit = ins(
            "INSERT INTO life_audit (league_id, actor_id, entity, entity_id, action) "
            "VALUES (:l, :u, 'life_league_settings', :l, 'update')",
            l=league,
            u=user,
        )
        return {
            "league": league,
            "user": user,
            "season": season,
            "player": player,
            "game": game,
            "ruleset": ruleset,
            "char": char,
            "audit": audit,
        }


def _snapshot_0018_rows(db_engine) -> dict[str, list[tuple]]:
    tables = [
        "leagues",
        "seasons",
        "players",
        "games",
        "life_league_settings",
        "life_rulesets",
        "life_characters",
        "life_audit",
    ]
    with db_engine.connect() as conn:
        return {
            t: [tuple(r) for r in conn.execute(text(f"SELECT * FROM {t} ORDER BY 1")).all()]
            for t in tables
        }


def _assert_0019_tables_valid(db_engine) -> None:
    assert NEW_0019_TABLES <= _tables(db_engine)
    with db_engine.connect() as conn:
        # 1. RLS 啟用且無 policy，與 0018 一致
        rls_rows = conn.execute(
            text(
                "SELECT relname, relrowsecurity, relforcerowsecurity "
                "FROM pg_class WHERE relname = ANY(:names) AND relkind = 'r'"
            ),
            {"names": sorted(NEW_0019_TABLES)},
        ).all()
        assert {r[0]: (r[1], r[2]) for r in rls_rows} == {t: (True, False) for t in NEW_0019_TABLES}

        policy_cnt = conn.execute(
            text("SELECT count(*) FROM pg_policies WHERE tablename = ANY(:names)"),
            {"names": sorted(NEW_0019_TABLES)},
        ).scalar_one()
        assert policy_cnt == 0

        # 2. 無自訂 PostgreSQL enum
        life_enums = conn.execute(
            text("SELECT count(*) FROM pg_type WHERE typtype = 'e' AND typname ILIKE '%life%'")
        ).scalar_one()
        assert life_enums == 0

        # 3. 每張表都有 league_id 且為 NOT NULL + FK leagues.id
        insp = inspect(conn)
        for tbl in NEW_0019_TABLES:
            cols = {c["name"]: c for c in insp.get_columns(tbl)}
            assert "league_id" in cols and cols["league_id"]["nullable"] is False
            fks = insp.get_foreign_keys(tbl)
            assert any(
                fk["referred_table"] == "leagues" and fk["constrained_columns"] == ["league_id"]
                for fk in fks
            ), f"{tbl} missing FK league_id -> leagues.id"

        # 4. 狀態／代碼類欄位為 TEXT + CHECK
        for tbl, col in (
            ("life_jobs", "state"),
            ("life_jobs", "event_type"),
            ("life_game_sources", "status"),
            ("life_batches", "state"),
            ("life_game_results", "state"),
            ("life_game_results", "skip_growth_reason"),
            ("life_events", "attr_code"),
        ):
            dtype = conn.execute(
                text(
                    "SELECT data_type FROM information_schema.columns "
                    "WHERE table_schema = 'public' AND table_name = :t AND column_name = :c"
                ),
                {"t": tbl, "c": col},
            ).scalar_one()
            assert dtype == "text", (tbl, col, dtype)

        # 5. 確認新增 CHECK 約束與三條部分唯一索引皆存在
        check_names = {
            r[0]
            for r in conn.execute(
                text(
                    "SELECT con.conname FROM pg_constraint con "
                    "JOIN pg_class rel ON rel.oid = con.conrelid "
                    "WHERE rel.relname = ANY(:names) AND con.contype = 'c'"
                ),
                {"names": sorted(NEW_0019_TABLES)},
            ).all()
        }
        assert {
            "ck_life_game_sources_status",
            "ck_life_game_results_skip_growth_reason",
        } <= check_names

        idx_defs = dict(
            conn.execute(
                text(
                    "SELECT indexname, indexdef FROM pg_indexes "
                    "WHERE schemaname = 'public' AND tablename = ANY(:names)"
                ),
                {"names": sorted(NEW_0019_TABLES)},
            ).all()
        )
        for idx_name in (
            "uq_life_batches_character_active",
            "uq_life_jobs_open_character_replay",
            "uq_life_jobs_open_reconcile",
        ):
            assert idx_name in idx_defs, f"missing partial unique index {idx_name}"
            assert "CREATE UNIQUE INDEX" in idx_defs[idx_name]
            assert " WHERE " in idx_defs[idx_name]


def test_0019_upgrade_empty_db_to_head_and_compare_metadata(db_engine, clean_head_after) -> None:
    _reset(db_engine, None)
    command.upgrade(alembic_config(), "head")
    _assert_0019_tables_valid(db_engine)

    # 以 alembic compare_metadata 驗證 6 張新表 ORM 與 DDL 零差異
    with db_engine.connect() as conn:
        mc = MigrationContext.configure(
            conn,
            opts={
                "compare_type": True,
                "compare_server_default": True,
                "include_object": lambda obj, name, type_, reflected, compare_to: (
                    name in NEW_0019_TABLES
                    or getattr(getattr(obj, "table", None), "name", None) in NEW_0019_TABLES
                ),
            },
        )
        diffs = compare_metadata(mc, Base.metadata)
    assert diffs == [], f"ORM 與 migration 0019 有差異：{diffs}"


def test_0019_upgrade_over_0018_data_downgrade_and_reupgrade(db_engine, clean_head_after) -> None:
    cfg = alembic_config()
    _reset(db_engine, BEFORE)
    _seed_0018_data(db_engine)
    schema_before = _non_0019_schema(db_engine)
    rows_before = _snapshot_0018_rows(db_engine)
    assert not (NEW_0019_TABLES & _tables(db_engine))
    assert CORE_0018_LIFE_TABLES <= _tables(db_engine)

    # 1. 0018 -> 0019：0018 與核心表結構與資料全數不變
    command.upgrade(cfg, SETTLEMENT)
    _assert_0019_tables_valid(db_engine)
    assert _non_0019_schema(db_engine) == schema_before
    assert _snapshot_0018_rows(db_engine) == rows_before

    # 2. 0019 -> 0018：六張新表全數移除，0018 與核心資料完好
    command.downgrade(cfg, BEFORE)
    assert not (NEW_0019_TABLES & _tables(db_engine))
    assert _non_0019_schema(db_engine) == schema_before
    assert _snapshot_0018_rows(db_engine) == rows_before

    # 3. 0018 -> 0019 再次升級成功
    command.upgrade(cfg, SETTLEMENT)
    _assert_0019_tables_valid(db_engine)
    assert _snapshot_0018_rows(db_engine) == rows_before


def test_0019_partial_unique_indexes_and_check_constraints_enforced(db_engine, clean_head_after) -> None:
    """驗證 0019 新增的 CHECK 約束與三條部分唯一索引在 PostgreSQL 層級實際生效。"""
    _reset(db_engine, SETTLEMENT)
    ids = _seed_0018_data(db_engine)

    # 1. life_game_sources.status CHECK 拒收非法值
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_game_sources (game_id, league_id, season_id, status, fingerprint) "
                    "VALUES (:g, :l, :s, 'bogus_status', 'fp')"
                ),
                {"g": ids["game"], "l": ids["league"], "s": ids["season"]},
            )

    # 2. life_batches 部分唯一索引：同一角色不能有兩筆 active 批次，但先改 superseded 再建 active 成功
    with db_engine.begin() as conn:
        b1 = conn.execute(
            text(
                "INSERT INTO life_batches (league_id, character_id, ruleset_id, character_version, state) "
                "VALUES (:l, :c, :r, 1, 'active') RETURNING id"
            ),
            {"l": ids["league"], "c": ids["char"], "r": ids["ruleset"]},
        ).scalar_one()

    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_batches (league_id, character_id, ruleset_id, character_version, state) "
                    "VALUES (:l, :c, :r, 1, 'active')"
                ),
                {"l": ids["league"], "c": ids["char"], "r": ids["ruleset"]},
            )

    with db_engine.begin() as conn:
        conn.execute(text("UPDATE life_batches SET state = 'superseded' WHERE id = :b"), {"b": b1})
        b2 = conn.execute(
            text(
                "INSERT INTO life_batches (league_id, character_id, ruleset_id, character_version, state) "
                "VALUES (:l, :c, :r, 1, 'active') RETURNING id"
            ),
            {"l": ids["league"], "c": ids["char"], "r": ids["ruleset"]},
        ).scalar_one()

    # 3. life_game_results.skip_growth_reason CHECK 拒收非法值
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_game_results "
                    "(league_id, character_id, game_id, result_hash, batch_id, skip_growth_reason) "
                    "VALUES (:l, :c, :g, 'h', :b, 'not_a_valid_reason')"
                ),
                {"l": ids["league"], "c": ids["char"], "g": ids["game"], "b": b2},
            )

    # 4. life_jobs 部分唯一索引：character_replay 與 reconcile 同時各只能有一筆 pending/running
    with db_engine.begin() as conn:
        j_cr = conn.execute(
            text(
                "INSERT INTO life_jobs (league_id, season_id, event_type, character_id, state) "
                "VALUES (:l, :s, 'character_replay', :c, 'pending') RETURNING id"
            ),
            {"l": ids["league"], "s": ids["season"], "c": ids["char"]},
        ).scalar_one()
        j_rec = conn.execute(
            text(
                "INSERT INTO life_jobs (league_id, season_id, event_type, state) "
                "VALUES (:l, :s, 'reconcile', 'running') RETURNING id"
            ),
            {"l": ids["league"], "s": ids["season"]},
        ).scalar_one()

    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_jobs (league_id, season_id, event_type, character_id, state) "
                    "VALUES (:l, :s, 'character_replay', :c, 'running')"
                ),
                {"l": ids["league"], "s": ids["season"], "c": ids["char"]},
            )

    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_jobs (league_id, season_id, event_type, state) "
                    "VALUES (:l, :s, 'reconcile', 'pending')"
                ),
                {"l": ids["league"], "s": ids["season"]},
            )

    # 舊工作轉 done 後，新待辦可正常建立
    with db_engine.begin() as conn:
        conn.execute(text("UPDATE life_jobs SET state = 'done' WHERE id IN (:a, :b)"), {"a": j_cr, "b": j_rec})
        conn.execute(
            text(
                "INSERT INTO life_jobs (league_id, season_id, event_type, character_id, state) "
                "VALUES (:l, :s, 'character_replay', :c, 'pending')"
            ),
            {"l": ids["league"], "s": ids["season"], "c": ids["char"]},
        )
        conn.execute(
            text(
                "INSERT INTO life_jobs (league_id, season_id, event_type, state) "
                "VALUES (:l, :s, 'reconcile', 'pending')"
            ),
            {"l": ids["league"], "s": ids["season"]},
        )
