"""BL13a：migration 20261219_0021_life_milestones_challenges_badges 測試。

驗證：
1. 空庫升到 head（0021）：三張新表、life_game_results.revision、RLS（已啟用且零 policy）、
   ORM 與 migration 用 alembic compare_metadata 比對 13 張 life_* 表零差異。
2. CHECK 約束、唯一索引與部分唯一索引（uq_life_badges_char_code_scope_active）。
3. 0020 既有資料升級（detail._revision / _revision_anchor 自動搬移至 revision 獨立欄位且從 detail 移除）
   → 降版回 0020（還原至 detail 且三張新表移除）→ 再升級回 0021。
"""
from __future__ import annotations

import json

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

import app.models  # noqa: F401
from app.db.base import Base
from tests.conftest import alembic_config

BEFORE = "20261219_0020"
TARGET = "20261219_0021"

NEW_0021_TABLES = {
    "life_challenge_choices",
    "life_challenge_results",
    "life_badges",
}
ALL_LIFE_TABLES = {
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
    *NEW_0021_TABLES,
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


def _untouched_tables_schema(db_engine) -> list[tuple]:
    excluded = ", ".join(f"'{t}'" for t in sorted(NEW_0021_TABLES | {"life_game_results"}))
    with db_engine.connect() as conn:
        cols = conn.execute(
            text(
                "SELECT table_name, column_name, data_type, is_nullable, column_default "
                "FROM information_schema.columns "
                f"WHERE table_schema = 'public' AND table_name NOT IN ({excluded}) "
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


def _seed_0020_world(db_engine) -> dict[str, int]:
    """於 0020 結構寫入兩張卡片（一張含舊版 detail._revision 與 _revision_anchor，一張無修訂）。"""
    with db_engine.begin() as conn:
        def ins(sql: str, **params) -> int:
            return int(conn.execute(text(sql + " RETURNING id"), params).scalar_one())

        league = ins("INSERT INTO leagues (name, slug) VALUES ('BL13 遷移聯盟', 'bl13-mig')")
        season = ins(
            "INSERT INTO seasons (league_id, year, name, is_current) VALUES (:l, 2026, '2026', true)",
            l=league,
        )
        home = ins("INSERT INTO teams (league_id, name) VALUES (:l, '合成紅隊')", l=league)
        away = ins("INSERT INTO teams (league_id, name) VALUES (:l, '合成藍隊')", l=league)
        player = ins(
            "INSERT INTO players (league_id, team_id, name, number) VALUES (:l, :t, '合成球員01', 1)",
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
        char = ins(
            "INSERT INTO life_characters (league_id, season_id, player_id, status) "
            "VALUES (:l, :s, :p, 'active')",
            l=league,
            s=season,
            p=player,
        )
        batch = ins(
            "INSERT INTO life_batches (league_id, character_id, ruleset_id, character_version, state) "
            "VALUES (:l, :c, :r, 1, 'active')",
            l=league,
            c=char,
            r=rs1,
        )
        legacy_detail_1 = {
            "ruleset_code": "R1",
            "params_version": "r1-v1.2",
            "attributes": [],
            "_revision": {
                "revised_at": "2026-04-06T08:00:00+00:00",
                "reason": "game_revised",
                "previous_data_version": 1,
                "previous_after_attrs": {"CON": "45.51"},
                "after_diffs": {"CON": "-1.04"},
            },
            "_revision_anchor": {
                "data_version": 1,
                "after_attrs": {"CON": "45.51"},
            },
        }
        legacy_detail_2 = {
            "ruleset_code": "R1",
            "params_version": "r1-v1.2",
            "attributes": [],
        }
        card1 = ins(
            "INSERT INTO life_game_results "
            "(league_id, character_id, game_id, ruleset_id, result_hash, batch_id, detail, pinned) "
            "VALUES (:l, :c, :g, :r, 'h1', :b, CAST(:d AS jsonb), true)",
            l=league,
            c=char,
            g=g1,
            r=rs1,
            b=batch,
            d=json.dumps(legacy_detail_1),
        )
        card2 = ins(
            "INSERT INTO life_game_results "
            "(league_id, character_id, game_id, ruleset_id, result_hash, batch_id, detail, pinned) "
            "VALUES (:l, :c, :g, :r, 'h2', :b, CAST(:d AS jsonb), false)",
            l=league,
            c=char,
            g=g2,
            r=rs1,
            b=batch,
            d=json.dumps(legacy_detail_2),
        )
        return {
            "league": league,
            "season": season,
            "char": char,
            "batch": batch,
            "g1": g1,
            "g2": g2,
            "card1": card1,
            "card2": card2,
        }


def test_0021_empty_db_upgrade_to_head_rls_and_compare_metadata(db_engine, clean_head_after) -> None:
    _reset(db_engine, None)
    command.upgrade(alembic_config(), "head")

    with db_engine.connect() as conn:
        insp = inspect(conn)
        tables = set(insp.get_table_names())
        assert ALL_LIFE_TABLES.issubset(tables)

        card_cols = {c["name"]: c for c in insp.get_columns("life_game_results")}
        assert "revision" in card_cols
        assert card_cols["revision"]["nullable"] is True

        # 三張新表皆須啟用 RLS 且無任何 policy（與 0018/0019 一致）
        for tbl in sorted(NEW_0021_TABLES):
            rls_enabled = conn.execute(
                text(
                    "SELECT c.relrowsecurity FROM pg_class c "
                    "JOIN pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = 'public' AND c.relname = :t"
                ),
                {"t": tbl},
            ).scalar_one()
            policy_cnt = conn.execute(
                text("SELECT count(*) FROM pg_policies WHERE schemaname = 'public' AND tablename = :t"),
                {"t": tbl},
            ).scalar_one()
            assert rls_enabled is True, f"{tbl} 未啟用 RLS"
            assert policy_cnt == 0, f"{tbl} 不應有 RLS policy"

        mc = MigrationContext.configure(
            conn,
            opts={
                "compare_type": True,
                "compare_server_default": True,
                "include_object": lambda obj, name, type_, reflected, compare_to: (
                    name in ALL_LIFE_TABLES
                    or getattr(getattr(obj, "table", None), "name", None) in ALL_LIFE_TABLES
                ),
            },
        )
        diffs = compare_metadata(mc, Base.metadata)
    assert diffs == [], f"ORM 與 migration 0021 有差異：{diffs}"


def test_0021_constraints_and_partial_unique_indexes(db_engine, clean_head_after) -> None:
    _reset(db_engine, BEFORE)
    ids = _seed_0020_world(db_engine)
    command.upgrade(alembic_config(), TARGET)

    # 1. target_code CHECK 拒絕非法值
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_challenge_choices "
                    "(league_id, character_id, target_code, idempotency_key) "
                    "VALUES (:l, :c, 'homerun', 'k-bad')"
                ),
                {"l": ids["league"], "c": ids["char"]},
            )

    # 2. (character_id, idempotency_key) 唯一約束
    with db_engine.begin() as conn:
        choice_id = int(
            conn.execute(
                text(
                    "INSERT INTO life_challenge_choices "
                    "(league_id, character_id, target_code, idempotency_key) "
                    "VALUES (:l, :c, 'hit', 'k-dup') RETURNING id"
                ),
                {"l": ids["league"], "c": ids["char"]},
            ).scalar_one()
        )
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_challenge_choices "
                    "(league_id, character_id, target_code, idempotency_key) "
                    "VALUES (:l, :c, 'walk', 'k-dup')"
                ),
                {"l": ids["league"], "c": ids["char"]},
            )

    # 3. life_challenge_results.status CHECK 與 choice_id 唯一約束
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_challenge_results "
                    "(league_id, character_id, choice_id, status, batch_id, result_hash) "
                    "VALUES (:l, :c, :cid, 'unknown_state', :b, 'rh')"
                ),
                {"l": ids["league"], "c": ids["char"], "cid": choice_id, "b": ids["batch"]},
            )
    with db_engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO life_challenge_results "
                "(league_id, character_id, choice_id, status, batch_id, result_hash) "
                "VALUES (:l, :c, :cid, 'selected', :b, 'rh1')"
            ),
            {"l": ids["league"], "c": ids["char"], "cid": choice_id, "b": ids["batch"]},
        )
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_challenge_results "
                    "(league_id, character_id, choice_id, status, batch_id, result_hash) "
                    "VALUES (:l, :c, :cid, 'achieved', :b, 'rh2')"
                ),
                {"l": ids["league"], "c": ids["char"], "cid": choice_id, "b": ids["batch"]},
            )

    # 4. life_badges.badge_code 值域 CHECK 拒絕非法徽章代碼
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_badges "
                    "(league_id, character_id, badge_code, scope_key, game_id, data_version, batch_id) "
                    "VALUES (:l, :c, 'season_hits_50', 'season:1', :g, 1, :b)"
                ),
                {"l": ids["league"], "c": ids["char"], "g": ids["g1"], "b": ids["batch"]},
            )

    # 5. life_badges 部分唯一索引：同 (character, badge_code, scope_key) 同時只能有一筆有效列
    with db_engine.begin() as conn:
        b1_id = int(
            conn.execute(
                text(
                    "INSERT INTO life_badges "
                    "(league_id, character_id, badge_code, scope_key, game_id, data_version, batch_id) "
                    "VALUES (:l, :c, 'season_hits_20', 'season:1', :g, 1, :b) RETURNING id"
                ),
                {"l": ids["league"], "c": ids["char"], "g": ids["g1"], "b": ids["batch"]},
            ).scalar_one()
        )
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_badges "
                    "(league_id, character_id, badge_code, scope_key, game_id, data_version, batch_id) "
                    "VALUES (:l, :c, 'season_hits_20', 'season:1', :g, 1, :b)"
                ),
                {"l": ids["league"], "c": ids["char"], "g": ids["g2"], "b": ids["batch"]},
            )
    # 標記舊列 superseded 後可寫入新有效列
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE life_badges SET superseded_at = now() WHERE id = :id"),
            {"id": b1_id},
        )
        conn.execute(
            text(
                "INSERT INTO life_badges "
                "(league_id, character_id, badge_code, scope_key, game_id, data_version, batch_id) "
                "VALUES (:l, :c, 'season_hits_20', 'season:1', :g, 1, :b)"
            ),
            {"l": ids["league"], "c": ids["char"], "g": ids["g2"], "b": ids["batch"]},
        )


def test_0021_upgrade_backfill_downgrade_and_reupgrade(db_engine, clean_head_after) -> None:
    cfg = alembic_config()
    _reset(db_engine, BEFORE)
    ids = _seed_0020_world(db_engine)
    untouched_before = _untouched_tables_schema(db_engine)

    # 1. 0020 -> 0021：搬移 detail._revision / _revision_anchor 至獨立欄位 revision
    command.upgrade(cfg, TARGET)
    assert _untouched_tables_schema(db_engine) == untouched_before

    with db_engine.connect() as conn:
        c1_detail, c1_rev, c1_pin = conn.execute(
            text("SELECT detail, revision, pinned FROM life_game_results WHERE id = :id"),
            {"id": ids["card1"]},
        ).one()
        c2_detail, c2_rev, c2_pin = conn.execute(
            text("SELECT detail, revision, pinned FROM life_game_results WHERE id = :id"),
            {"id": ids["card2"]},
        ).one()

    assert "_revision" not in c1_detail and "_revision_anchor" not in c1_detail
    assert c1_detail["ruleset_code"] == "R1"
    assert c1_rev["reason"] == "game_revised"
    assert c1_rev["previous_after_attrs"] == {"CON": "45.51"}
    assert c1_rev["_anchor"] == {"data_version": 1, "after_attrs": {"CON": "45.51"}}
    assert c1_pin is True
    assert c2_rev is None and c2_pin is False and c2_detail["ruleset_code"] == "R1"

    # 2. 0021 -> 0020：三張新表移除、revision 還原回 detail._revision / _revision_anchor
    command.downgrade(cfg, BEFORE)
    assert _untouched_tables_schema(db_engine) == untouched_before

    with db_engine.connect() as conn:
        tables = set(inspect(conn).get_table_names())
        assert NEW_0021_TABLES.isdisjoint(tables)
        cols = {c["name"] for c in inspect(conn).get_columns("life_game_results")}
        assert "revision" not in cols
        c1_detail_down, c1_pin_down = conn.execute(
            text("SELECT detail, pinned FROM life_game_results WHERE id = :id"),
            {"id": ids["card1"]},
        ).one()
    assert c1_detail_down["_revision"]["reason"] == "game_revised"
    assert c1_detail_down["_revision_anchor"] == {"data_version": 1, "after_attrs": {"CON": "45.51"}}
    assert c1_pin_down is True

    # 3. 0020 -> 0021 再升級：搬移再次成立
    command.upgrade(cfg, TARGET)
    with db_engine.connect() as conn:
        c1_detail_re, c1_rev_re = conn.execute(
            text("SELECT detail, revision FROM life_game_results WHERE id = :id"),
            {"id": ids["card1"]},
        ).one()
    assert "_revision" not in c1_detail_re and "_revision_anchor" not in c1_detail_re
    assert c1_rev_re["reason"] == "game_revised"
    assert c1_rev_re["_anchor"] == {"data_version": 1, "after_attrs": {"CON": "45.51"}}
