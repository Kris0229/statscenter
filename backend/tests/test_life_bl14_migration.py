"""BL14a：migration 20261219_0022_life_season_closure_summaries 測試。

驗證：
1. 空庫升到 head（0022）與 0017 一次套用 0018–0022：三張新表、waiting_game 兩欄、
   life_ref_players 無 league_id 且預設為空、RLS（已啟用且零 policy）、
   alembic compare_metadata 比對 16 張 life_* 表零差異。
2. CHECK 與唯一約束檢查。
3. 0021 帶既有資料升級 → 降版回 0021 → 再升級回 0022，既有資料與非 life 表完全不動。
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

BEFORE_LIFE = "20261208_0017"
BEFORE = "20261219_0021"
TARGET = "20261219_0022"

NEW_0022_TABLES = {
    "life_season_closures",
    "life_season_summaries",
    "life_ref_players",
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
    "life_challenge_choices",
    "life_challenge_results",
    "life_badges",
    *NEW_0022_TABLES,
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
    excluded = ", ".join(f"'{t}'" for t in sorted(NEW_0022_TABLES | {"life_challenge_results"}))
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


def _seed_0021_data(db_engine) -> dict[str, int]:
    with db_engine.begin() as conn:
        def ins(sql: str, **params) -> int:
            return int(conn.execute(text(sql + " RETURNING id"), params).scalar_one())

        league = ins("INSERT INTO leagues (name, slug) VALUES ('BL14 遷移聯盟', 'bl14-mig')")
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
        choice = ins(
            "INSERT INTO life_challenge_choices (league_id, character_id, target_code, idempotency_key) "
            "VALUES (:l, :c, 'hit', 'mig-k1')",
            l=league,
            c=char,
        )
        ch_res = ins(
            "INSERT INTO life_challenge_results "
            "(league_id, character_id, choice_id, status, batch_id, result_hash) "
            "VALUES (:l, :c, :ch, 'selected', :b, 'rh1')",
            l=league,
            c=char,
            ch=choice,
            b=batch,
        )
        return {
            "league": league,
            "season": season,
            "home": home,
            "away": away,
            "char": char,
            "batch": batch,
            "g1": g1,
            "ch_res": ch_res,
        }


def test_0022_empty_and_0017_to_head_rls_and_compare_metadata(db_engine, clean_head_after) -> None:
    # 驗證 0017 一次套用 0018–0022
    _reset(db_engine, BEFORE_LIFE)
    command.upgrade(alembic_config(), "head")

    with db_engine.connect() as conn:
        insp = inspect(conn)
        tables = set(insp.get_table_names())
        assert ALL_LIFE_TABLES.issubset(tables)

        # life_ref_players 是全域參照池：無 league_id，正式預設 0 列
        ref_cols = {c["name"] for c in insp.get_columns("life_ref_players")}
        assert "league_id" not in ref_cols
        assert conn.execute(text("SELECT count(*) FROM life_ref_players")).scalar_one() == 0

        # life_challenge_results 新增 waiting_game_id / waiting_opponent_team_id
        cr_cols = {c["name"] for c in insp.get_columns("life_challenge_results")}
        assert {"waiting_game_id", "waiting_opponent_team_id"}.issubset(cr_cols)

        # 三張新表皆啟用 RLS 且零 policy
        for tbl in sorted(NEW_0022_TABLES):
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
    assert diffs == [], f"ORM 與 migration 0022 有差異：{diffs}"


def test_0022_constraints_and_0021_upgrade_downgrade_reupgrade(db_engine, clean_head_after) -> None:
    cfg = alembic_config()
    _reset(db_engine, BEFORE)
    ids = _seed_0021_data(db_engine)
    untouched_before = _untouched_tables_schema(db_engine)

    # 1. 0021 -> 0022：既有資料保留、非相關表結構不動
    command.upgrade(cfg, TARGET)
    assert _untouched_tables_schema(db_engine) == untouched_before

    with db_engine.connect() as conn:
        st, wg, wopp = conn.execute(
            text(
                "SELECT status, waiting_game_id, waiting_opponent_team_id "
                "FROM life_challenge_results WHERE id = :id"
            ),
            {"id": ids["ch_res"]},
        ).one()
    assert (st, wg, wopp) == ("selected", None, None)

    # 2. CHECK 與唯一約束驗證（含細節 7：template_refreshed 已移出值域）
    with pytest.raises(IntegrityError):
        with db_engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO life_ref_players (source, display_name, data_season, player_type) "
                    "VALUES ('synth', '合成範本', '2026', 'catcher')"
                )
            )
    for bad_reason in ("bad_reason", "template_refreshed"):
        with pytest.raises(IntegrityError):
            with db_engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO life_season_summaries "
                        "(league_id, season_id, character_id, version, content, content_hash, algorithm_version, trigger_reason) "
                        "VALUES (:l, :s, :c, 1, '{}'::jsonb, 'h', 'tm.v1', :r)"
                    ),
                    {"l": ids["league"], "s": ids["season"], "c": ids["char"], "r": bad_reason},
                )

    # 3. 0022 -> 0021 降版 → 0021 -> 0022 再升級
    command.downgrade(cfg, BEFORE)
    assert _untouched_tables_schema(db_engine) == untouched_before
    with db_engine.connect() as conn:
        assert NEW_0022_TABLES.isdisjoint(set(inspect(conn).get_table_names()))
        cr_cols_down = {c["name"] for c in inspect(conn).get_columns("life_challenge_results")}
        assert "waiting_game_id" not in cr_cols_down
        assert conn.execute(text("SELECT count(*) FROM life_challenge_results")).scalar_one() == 1

    command.upgrade(cfg, TARGET)
    with db_engine.connect() as conn:
        assert NEW_0022_TABLES.issubset(set(inspect(conn).get_table_names()))


def test_0022_cleans_json_null_revision_and_0021_downgrade_handles_non_object(
    db_engine, clean_head_after
) -> None:
    """細節 4：BL13a 時期以 JSON scalar 'null' 寫入 life_game_results.revision 時：
    1. 0021 降版至 0020 遇到 JSON 'null' 不得失敗，且正常 JSON object 仍還原回 detail._revision；
    2. 0021 升級至 0022 會將 JSON 'null' 清洗為 SQL NULL，正常 JSON object 維持不變。
    """
    cfg = alembic_config()
    _reset(db_engine, BEFORE)
    ids = _seed_0021_data(db_engine)

    with db_engine.begin() as conn:
        g2 = int(
            conn.execute(
                text(
                    "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id, status) "
                    "VALUES (:l, :s, '2026-04-06', :h, :a, 'final') RETURNING id"
                ),
                {"l": ids["league"], "s": ids["season"], "h": ids["home"], "a": ids["away"]},
            ).scalar_one()
        )
        # 一筆模擬 BL13a 遺留的 JSON scalar 'null'，一筆正常 JSON object
        r_null = int(
            conn.execute(
                text(
                    "INSERT INTO life_game_results "
                    "(league_id, character_id, game_id, data_version, state, counts_for_growth, "
                    " stat_snapshot, before_attrs, after_attrs, detail, revision, result_hash, batch_id) "
                    "VALUES (:l, :c, :g, 1, 'ready', true, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, "
                    "        '{}'::jsonb, 'null'::jsonb, 'rh-null', :b) RETURNING id"
                ),
                {"l": ids["league"], "c": ids["char"], "g": ids["g1"], "b": ids["batch"]},
            ).scalar_one()
        )
        r_obj = int(
            conn.execute(
                text(
                    "INSERT INTO life_game_results "
                    "(league_id, character_id, game_id, data_version, state, counts_for_growth, "
                    " stat_snapshot, before_attrs, after_attrs, detail, revision, result_hash, batch_id) "
                    "VALUES (:l, :c, :g, 2, 'ready', true, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, "
                    "        '{}'::jsonb, '{\"reason\":\"game_revised\"}'::jsonb, 'rh-obj', :b) RETURNING id"
                ),
                {"l": ids["league"], "c": ids["char"], "g": g2, "b": ids["batch"]},
            ).scalar_one()
        )

    # 1. 在 0021 狀態含 JSON 'null' 時直接降版到 0020：不可拋 cannot delete from scalar
    command.downgrade(cfg, "20261219_0020")
    with db_engine.connect() as conn:
        d_null = conn.execute(
            text("SELECT detail FROM life_game_results WHERE id = :id"), {"id": r_null}
        ).scalar_one()
        d_obj = conn.execute(
            text("SELECT detail FROM life_game_results WHERE id = :id"), {"id": r_obj}
        ).scalar_one()
        assert "_revision" not in d_null
        assert d_obj.get("_revision") == {"reason": "game_revised"}

    # 再升回 0021，重新寫回一筆 'null'::jsonb 測 0022 upgrade 自動清洗
    command.upgrade(cfg, BEFORE)
    with db_engine.begin() as conn:
        conn.execute(
            text("UPDATE life_game_results SET revision = 'null'::jsonb WHERE id = :id"),
            {"id": r_null},
        )

    # 2. 0021 -> 0022：'null'::jsonb 被洗成 SQL NULL，正常 object 不受影響
    command.upgrade(cfg, TARGET)
    with db_engine.connect() as conn:
        is_sql_null = conn.execute(
            text("SELECT revision IS NULL FROM life_game_results WHERE id = :id"),
            {"id": r_null},
        ).scalar_one()
        rev_obj = conn.execute(
            text("SELECT revision FROM life_game_results WHERE id = :id"),
            {"id": r_obj},
        ).scalar_one()
        assert is_sql_null is True
        assert rev_obj == {"reason": "game_revised"}
