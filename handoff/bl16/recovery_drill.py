"""BL16 任務 5：完整可重跑復原演練（衍生表重建、O01 斷開補漏、0022→0017 逐級降版升回還原、單一角色事故處理）。

每一步都實際執行並量測耗時、驗證核心表列數與逐列雜湊完全不變、且還原後玩家看到的結果與操作前逐欄一致。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

BACKEND_DIR = Path("/Users/kris/statscenter/backend")
BL16_DIR = Path("/Users/kris/statscenter/handoff/bl16")
ROLLBACK_SH = BL16_DIR / "rollback_0022_to_0017.sh"
for p in (str(BACKEND_DIR), str(BL16_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from alembic import command  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, inspect, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from _env import build_isolated_env, isolated_temp_db, make_alembic_config  # noqa: E402
from synth_data import seed_synthetic_season, taipei_utc  # noqa: E402

CORE_TABLES = (
    "leagues",
    "seasons",
    "teams",
    "players",
    "season_rosters",
    "games",
    "game_innings",
    "game_lineups",
    "batting_lines",
    "pitching_lines",
    "users",
    "league_memberships",
)

IRREPLACEABLE_TABLES = (
    "life_league_settings",
    "life_rulesets",
    "life_characters",
    "life_audit",
    "life_challenge_choices",
    "life_ref_players",
    "life_season_closures",
)

SEQUENCE_TABLES = (
    "life_rulesets",
    "life_characters",
    "life_audit",
    "life_challenge_choices",
    "life_ref_players",
    "life_season_closures",
    "life_season_summaries",
)

DERIVED_TABLES = (
    "life_badges",
    "life_challenge_results",
    "life_events",
    "life_game_results",
    "life_character_state",
    "life_batches",
    "life_game_sources",
    "life_jobs",
)


def _core_tables_fingerprint(engine) -> dict[str, dict[str, Any]]:
    """計算 10 張核心正式成績表的列數與逐列 SHA-256 雜湊，確保任何回退操作對核心零影響。"""
    out: dict[str, dict[str, Any]] = {}
    with engine.connect() as conn:
        for tbl in CORE_TABLES:
            rows = conn.execute(text(f"SELECT * FROM {tbl} ORDER BY id ASC")).mappings().all()
            canonical = json.dumps(
                [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in dict(r).items()} for r in rows],
                ensure_ascii=False,
                sort_keys=True,
                default=str,
            )
            out[tbl] = {
                "count": len(rows),
                "sha256": hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16],
            }
    return out


def _player_view_snapshot(db, *, league_id: int) -> dict[str, Any]:
    """擷取玩家端可觀察到的完整狀態（屬性、卡片、置頂/已讀、有效徽章、挑戰結果、最新版報告內容）。"""
    from app.life.models import (
        LifeBadge,
        LifeChallengeResult,
        LifeCharacterState,
        LifeGameResult,
        LifeSeasonSummary,
    )

    states = sorted(
        (s.character_id, dict(s.current_attributes), dict(s.season_peaks))
        for s in db.execute(select(LifeCharacterState).where(LifeCharacterState.league_id == league_id)).scalars().all()
    )
    cards = sorted(
        (
            c.character_id,
            c.game_id,
            c.state,
            c.counts_for_growth,
            c.result_hash,
            bool(c.pinned),
            c.seen_at.isoformat() if c.seen_at else None,
        )
        for c in db.execute(select(LifeGameResult).where(LifeGameResult.league_id == league_id)).scalars().all()
    )
    badges = sorted(
        (b.character_id, b.badge_code, b.scope_key, b.game_id)
        for b in db.execute(
            select(LifeBadge).where(LifeBadge.league_id == league_id, LifeBadge.superseded_at.is_(None))
        ).scalars().all()
    )
    challenges = sorted(
        (r.choice_id, r.status, r.game_id, r.waiting_game_id, r.reason_code, r.result_hash)
        for r in db.execute(select(LifeChallengeResult).where(LifeChallengeResult.league_id == league_id)).scalars().all()
    )
    summaries = sorted(
        (s.character_id, s.version, s.content_hash, s.trigger_reason)
        for s in db.execute(select(LifeSeasonSummary).where(LifeSeasonSummary.league_id == league_id)).scalars().all()
    )
    return {
        "states": states,
        "cards": cards,
        "badges": badges,
        "challenges": challenges,
        "summaries": summaries,
    }


def _dump_table(conn, table: str) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(text(f"SELECT * FROM {table} ORDER BY 1 ASC")).mappings().all()]


def _restore_rows(conn, table: str, rows: list[dict[str, Any]]) -> None:
    if not rows:
        return
    cols = list(rows[0].keys())
    col_sql = ", ".join(cols)
    val_sql = ", ".join(f":{c}" for c in cols)
    # 處理 JSONB 欄位序列化
    insp_cols = {c["name"]: str(c["type"]).upper() for c in inspect(conn).get_columns(table)}
    stmt = text(f"INSERT INTO {table} ({col_sql}) VALUES ({val_sql})")
    for r in rows:
        params = {}
        for c in cols:
            v = r[c]
            if v is not None and "JSON" in insp_cols.get(c, "") and not isinstance(v, str):
                params[c] = json.dumps(v, ensure_ascii=False)
            else:
                params[c] = v
        conn.execute(stmt, params)
    # 重設 PostgreSQL SERIAL/IDENTITY sequence 避免後續 INSERT 撞主鍵
    if "id" in cols:
        conn.execute(
            text(
                f"SELECT setval(pg_get_serial_sequence('{table}', 'id'), "
                f"COALESCE((SELECT MAX(id) FROM {table}), 1), true)"
            )
        )


def drill_1_derived_rebuild() -> dict[str, Any]:
    """演練 1：清空衍生表後全季重建＋單一角色重建，驗證前後逐欄一致且報告不多出版本。"""
    with isolated_temp_db("rec1") as env_info:
        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.life.models import LifeJob
        from app.life.seasons import (
            compute_close_request_fingerprint,
            evaluate_season_close_check,
            execute_season_close,
            lock_season_for_close,
        )
        from app.life.worker import run_worker_once_in_session
        from app.models.roster import Season

        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20261111,
                slug="rec1",
                n_games=10,
                players_per_game=24,
                n_characters=24,
                initial_game_status="final",
                life_enabled=True,
                capabilities={"reliable_start_time": "complete", "reliable_doubleheader_order": "complete", "game_mvp": "complete"},
                with_challenges=True,
                with_ref_pool=False,
            )
            lid, sid = info["league_id"], info["season_id"]
            os.environ["LIFE_ENABLED"] = "true"
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
            core_config.get_settings.cache_clear()
            db.commit()

            t0 = taipei_utc(2026, 6, 1, 12, 0)
            run_worker_once_in_session(db, now=t0)
            db.commit()

            # 封季並產出 v1 報告
            season = db.get(Season, sid)
            lock_season_for_close(db, league_id=lid, season_id=sid)
            chk = evaluate_season_close_check(db, league_id=lid, season=season)
            execute_season_close(
                db,
                league_id=lid,
                season=season,
                actor_id=info["admin_id"],
                reason="演練 1 封季",
                accepted_exceptions=[],
                idempotency_key="rec1-close",
                request_fingerprint=compute_close_request_fingerprint(
                    season_id=sid, reason="演練 1 封季", accepted_exceptions=[]
                ),
                check=chk,
                now=t0 + timedelta(hours=1),
            )
            db.commit()
            run_worker_once_in_session(db, now=t0 + timedelta(hours=2))
            db.commit()

            snap_baseline = _player_view_snapshot(db, league_id=lid)

            # (A) 全季清空 8 張衍生表後重建（保留封季紀錄與報告版本歷史）
            t_full0 = time.perf_counter()
            for tbl in DERIVED_TABLES:
                db.execute(text(f"DELETE FROM {tbl} WHERE league_id = :lid"), {"lid": lid})
            db.commit()
            run_worker_once_in_session(db, now=t0 + timedelta(hours=4))
            db.commit()
            full_ms = round((time.perf_counter() - t_full0) * 1000.0, 2)
            snap_after_full = _player_view_snapshot(db, league_id=lid)

            # (B) 單一角色清空其衍生資料並派發 character_replay 重建
            target_cid = info["character_ids"][0]
            t_single0 = time.perf_counter()
            for tbl in ("life_badges", "life_challenge_results", "life_events", "life_game_results", "life_character_state", "life_batches"):
                db.execute(text(f"DELETE FROM {tbl} WHERE character_id = :cid"), {"cid": target_cid})
            db.add(
                LifeJob(
                    league_id=lid,
                    season_id=sid,
                    character_id=target_cid,
                    event_type="character_replay",
                    data_version=0,
                    source_fingerprint=f"manual-rebuild-{target_cid}",
                    state="pending",
                    attempts=0,
                    next_run_at=t0 + timedelta(hours=5),
                )
            )
            db.commit()
            run_worker_once_in_session(db, now=t0 + timedelta(hours=5, minutes=1))
            db.commit()
            single_ms = round((time.perf_counter() - t_single0) * 1000.0, 2)
            snap_after_single = _player_view_snapshot(db, league_id=lid)

        engine.dispose()
        return {
            "full_season_rebuild_ms": full_ms,
            "full_season_exact_match": snap_baseline == snap_after_full,
            "single_character_rebuild_ms": single_ms,
            "single_character_exact_match": snap_baseline == snap_after_single,
            "summary_versions_unchanged": (
                len(snap_baseline["summaries"]) == len(snap_after_full["summaries"]) == len(snap_after_single["summaries"])
            ),
            "passed": (snap_baseline == snap_after_full == snap_after_single),
        }


def drill_2_o01_switches_worker_and_report_failure() -> dict[str, Any]:
    """演練 2（O01）：逐一關閉三層開關、停用 worker、戰報產圖失敗時核心皆 200 定稿；恢復後補漏與未中斷一致。"""
    def _run_scenario(*, interrupt_mode: bool) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        tag = "rec2int" if interrupt_mode else "rec2ctl"
        with isolated_temp_db(tag) as env_info:
            engine = create_engine(env_info["db_url"], future=True)
            SF = sessionmaker(bind=engine, future=True)

            from app.core import config as core_config
            from app.core.security import create_access_token
            from app.db.session import get_db
            from app.life.models import LifeLeagueSettings
            from app.life.worker import run_worker_once_in_session
            from app.main import app
            from app.services import report_image

            with SF() as db:
                info = seed_synthetic_season(
                    db,
                    seed=20262222,
                    slug=tag,
                    n_games=5,
                    players_per_game=18,
                    n_characters=12,
                    initial_game_status="in_progress",
                    life_enabled=True,
                    capabilities={"game_mvp": "complete"},
                    with_challenges=False,
                    with_ref_pool=False,
                )
                lid = info["league_id"]
                adm_token = create_access_token(user_id=info["admin_id"], role="admin", league_id=lid)
                db.commit()

            def _override_db():
                s = SF()
                try:
                    yield s
                finally:
                    s.close()

            from app.services import report_render

            orig_override = app.dependency_overrides.get(get_db)
            orig_job = report_image.generate_report_image_job
            orig_sf = report_image.session_factory
            orig_render = report_render.render_html_to_png
            app.dependency_overrides[get_db] = _override_db
            report_image.session_factory = SF

            steps_log: list[dict[str, Any]] = []
            try:
                adm_h = {"Authorization": f"Bearer {adm_token}"}
                os.environ["LIFE_ENABLED"] = "true"
                os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
                core_config.get_settings.cache_clear()

                # 預先替換掉正常產圖（除非第 5 場模擬崩潰），避免本演練受外部渲染時間干擾
                report_image.generate_report_image_job = lambda _gid: None  # type: ignore[assignment]

                with TestClient(app) as tc:
                    scenarios = [
                        ("global_switch_off", info["game_ids"][0]),
                        ("removed_from_pilot", info["game_ids"][1]),
                        ("league_switch_off", info["game_ids"][2]),
                        ("worker_stopped", info["game_ids"][3]),
                        ("report_image_crash", info["game_ids"][4]),
                    ]
                    for mode_name, gid in scenarios:
                        if interrupt_mode:
                            if mode_name == "global_switch_off":
                                os.environ["LIFE_ENABLED"] = "false"
                                core_config.get_settings.cache_clear()
                            elif mode_name == "removed_from_pilot":
                                os.environ["LIFE_ENABLED"] = "true"
                                os.environ["LIFE_PILOT_LEAGUE_IDS"] = ""
                                core_config.get_settings.cache_clear()
                            elif mode_name == "league_switch_off":
                                os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
                                core_config.get_settings.cache_clear()
                                with SF() as db:
                                    st = db.get(LifeLeagueSettings, lid)
                                    st.enabled = False
                                    db.commit()
                            elif mode_name == "worker_stopped":
                                with SF() as db:
                                    st = db.get(LifeLeagueSettings, lid)
                                    st.enabled = True
                                    db.commit()
                            elif mode_name == "report_image_crash":
                                def _boom(_html: str) -> bytes:
                                    raise RuntimeError("simulated chromium crash")

                                report_image.generate_report_image_job = orig_job
                                report_render.render_html_to_png = _boom  # type: ignore[assignment]

                        r = tc.post(
                            f"/api/v1/games/{gid}/finalize",
                            json={"data_version": 1, "force": True},
                            headers={**adm_h, "Idempotency-Key": f"{tag}-{mode_name}"},
                        )
                        assert r.status_code == 200 and r.json()["game"]["status"] == "final", r.text
                        steps_log.append({"scenario": mode_name, "game_id": gid, "finalize_http": r.status_code})

                        if not interrupt_mode:
                            with SF() as db:
                                run_worker_once_in_session(db, now=taipei_utc(2026, 6, 1, 12, 0))
                                db.commit()

                # 全部恢復後跑一輪 worker 自動補漏
                os.environ["LIFE_ENABLED"] = "true"
                os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
                core_config.get_settings.cache_clear()
                with SF() as db:
                    st = db.get(LifeLeagueSettings, lid)
                    st.enabled = True
                    db.commit()
                    run_worker_once_in_session(db, now=taipei_utc(2026, 6, 1, 12, 0))
                    db.commit()
                    snap = _player_view_snapshot(db, league_id=lid)
            finally:
                report_image.generate_report_image_job = orig_job
                report_image.session_factory = orig_sf
                report_render.render_html_to_png = orig_render
                if orig_override is not None:
                    app.dependency_overrides[get_db] = orig_override
                else:
                    app.dependency_overrides.pop(get_db, None)
                engine.dispose()
            return snap, steps_log

    snap_interrupted, steps = _run_scenario(interrupt_mode=True)
    snap_control, _ = _run_scenario(interrupt_mode=False)
    return {
        "steps": steps,
        "all_core_finalizes_200": all(s["finalize_http"] == 200 for s in steps),
        "recovered_matches_uninterrupted_control": snap_interrupted == snap_control,
        "cards_recovered": len(snap_interrupted["cards"]),
        "passed": (all(s["finalize_http"] == 200 for s in steps) and snap_interrupted == snap_control),
    }


def _dump_core_schema(pg_url: str) -> str:
    """以 pg_dump --schema-only 匯出排除 life_* 與 alembic_version 後的核心結構，驗證降版不改核心 DDL。"""
    proc = subprocess.run(
        [
            "pg_dump",
            pg_url,
            "--schema-only",
            "--no-owner",
            "--no-privileges",
            "--exclude-table=life_*",
            "--exclude-table=alembic_version",
        ],
        capture_output=True,
        text=True,
        timeout=60,
        check=True,
    )
    # 過濾 PostgreSQL 17+ pg_dump 每次隨機生成的 \restrict / \unrestrict 行與純註解行
    lines = [
        ln
        for ln in proc.stdout.splitlines()
        if not ln.startswith(("\\restrict ", "\\unrestrict ", "--"))
    ]
    return "\n".join(lines)


def _canonical_table_rows(conn, table: str, *, exclude_cols: tuple[str, ...] = ()) -> list[dict[str, Any]]:
    rows = conn.execute(text(f"SELECT * FROM {table} ORDER BY 1 ASC")).mappings().all()
    excl = set(exclude_cols)
    out: list[dict[str, Any]] = []
    for r in rows:
        item = {}
        for k, v in dict(r).items():
            if k in excl:
                continue
            item[k] = v.isoformat() if hasattr(v, "isoformat") else v
        out.append(item)
    return out


def drill_3_migration_stepwise_0022_to_0017_and_restore() -> dict[str, Any]:
    """演練 3：實際執行 rollback_0022_to_0017.sh（pg_dump、psql、alembic、worker --once）
    完成 0022 → 0017 逐級降版、升回、還原與逐列比對（含多版報告歷史、多筆稽核、sequence 測試與核心結構比對）。"""
    with isolated_temp_db("rec3mig", upgrade_head=False) as env_info:
        cfg = make_alembic_config(env_info["db_url"])
        # 先升至 0017 記錄純核心結構基準，再升至 0022
        command.upgrade(cfg, "20261208_0017")
        core_schema_0017 = _dump_core_schema(env_info["libpq_url"])
        command.upgrade(cfg, "20261219_0022")

        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.life.models import LifeAudit, LifeGameResult, LifeSeasonSummary
        from app.life.rulesets import create_ruleset_version
        from app.life.seasons import (
            compute_close_request_fingerprint,
            evaluate_season_close_check,
            execute_season_close,
            lock_season_for_close,
        )
        from app.life.worker import run_worker_once_in_session
        from app.models.game import BattingLine, Game, GameLineup
        from app.models.roster import Season

        # 準備完整 0022 資料（含 2 版規則集、創角、多筆稽核、挑戰、多張置頂/已讀、封季、v1+v2 報告歷史、參照池）
        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20263333,
                slug="rec3mig",
                n_games=6,
                players_per_game=18,
                n_characters=12,
                initial_game_status="final",
                life_enabled=True,
                capabilities={
                    "reliable_start_time": "complete",
                    "reliable_doubleheader_order": "complete",
                    "game_mvp": "complete",
                },
                with_challenges=True,
                with_ref_pool=True,
            )
            lid, sid = info["league_id"], info["season_id"]
            create_ruleset_version(
                db, lid, "R1", effective_at=taipei_utc(2026, 4, 8, 0, 0), created_by=info["admin_id"]
            )
            # 補寫一筆設定稽核，確保 life_audit 至少有 2 筆（設定變更＋封季）
            db.add(
                LifeAudit(
                    league_id=lid,
                    actor_id=info["admin_id"],
                    entity="league_settings",
                    entity_id=lid,
                    action="settings_updated",
                    before={"enabled": False},
                    after={"enabled": True},
                    reason="演練 3 啟用試辦",
                )
            )
            os.environ["LIFE_ENABLED"] = "true"
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
            core_config.get_settings.cache_clear()
            db.commit()

            t0 = taipei_utc(2026, 6, 1, 12, 0)
            run_worker_once_in_session(db, now=t0)
            db.commit()

            # 標記 2 張卡的置頂與已讀（屬使用者不可重算狀態）
            top_cards = db.execute(
                select(LifeGameResult).where(LifeGameResult.league_id == lid).order_by(LifeGameResult.id.asc()).limit(2)
            ).scalars().all()
            top_cards[0].pinned = True
            top_cards[0].seen_at = t0 + timedelta(minutes=5)
            top_cards[1].pinned = False
            top_cards[1].seen_at = t0 + timedelta(minutes=8)
            db.commit()

            # 封季並產出 v1 報告
            season = db.get(Season, sid)
            lock_season_for_close(db, league_id=lid, season_id=sid)
            chk = evaluate_season_close_check(db, league_id=lid, season=season)
            execute_season_close(
                db,
                league_id=lid,
                season=season,
                actor_id=info["admin_id"],
                reason="演練 3 封季紀錄備份驗證",
                accepted_exceptions=[],
                idempotency_key="rec3-close",
                request_fingerprint=compute_close_request_fingerprint(
                    season_id=sid, reason="演練 3 封季紀錄備份驗證", accepted_exceptions=[]
                ),
                check=chk,
                now=t0 + timedelta(hours=1),
            )
            db.commit()
            run_worker_once_in_session(db, now=t0 + timedelta(hours=2))
            db.commit()

            # 封季後改判第 1 場安打數，讓受影響角色產出 v2 報告（驗證多版本報告歷史完整還原）
            g1 = db.get(Game, info["game_ids"][0])
            assert g1 is not None
            bl1 = db.execute(
                select(BattingLine)
                .join(GameLineup, GameLineup.id == BattingLine.lineup_id)
                .where(GameLineup.game_id == g1.id)
                .order_by(BattingLine.id.asc())
                .limit(1)
            ).scalar_one()
            if bl1.h < bl1.ab:
                bl1.h += 1
            else:
                bl1.ab += 1
                bl1.h += 1
            g1.data_version += 1
            db.commit()
            run_worker_once_in_session(db, now=t0 + timedelta(hours=3))
            db.commit()

            v2_before = int(
                db.execute(
                    select(text("COUNT(*)")).select_from(LifeSeasonSummary).where(LifeSeasonSummary.version >= 2)
                ).scalar_one()
            )
            assert v2_before >= 1, "演練 3 預期至少有 1 份 v2 報告歷史"
            snap_before = _player_view_snapshot(db, league_id=lid)

        core_before = _core_tables_fingerprint(engine)
        with engine.connect() as conn:
            irreplaceable_before = {tbl: _canonical_table_rows(conn, tbl) for tbl in IRREPLACEABLE_TABLES}
            summaries_before = _canonical_table_rows(conn, "life_season_summaries", exclude_cols=("batch_id",))
            card_prefs_before = [
                {
                    "character_id": r["character_id"],
                    "game_id": r["game_id"],
                    "pinned": r["pinned"],
                    "seen_at": r["seen_at"].isoformat() if r["seen_at"] is not None else None,
                }
                for r in conn.execute(
                    text(
                        "SELECT character_id, game_id, pinned, seen_at FROM life_game_results "
                        "WHERE pinned = true OR seen_at IS NOT NULL ORDER BY character_id, game_id"
                    )
                ).mappings().all()
            ]
        engine.dispose()

        # 準備與 README §6.3 前置條件完全一致的真實 CLI 環境（止血狀態：LIFE_ENABLED=false、無試辦名單）
        backup_dir = Path(env_info["work_dir"]) / "bl16_backup"
        cli_env_stopped = build_isolated_env(
            db_url=env_info["db_url"],
            media_dir=env_info["media_dir"],
            life_enabled=False,
            pilot_league_ids=[],
            extra={
                "BACKUP_DIR": str(backup_dir),
                "REPO_ROOT": str(BACKEND_DIR.parent),
                "ALEMBIC_BIN": str(BACKEND_DIR / ".venv/bin/alembic"),
                "PYTHON_BIN": str(BACKEND_DIR / ".venv/bin/python"),
            },
        )

        def _run_sh(*sh_args: str, env_override: dict[str, str] | None = None, expect_fail: bool = False) -> tuple[float, int, str]:
            run_env = dict(cli_env_stopped)
            if env_override:
                run_env.update(env_override)
            t_s = time.perf_counter()
            res = subprocess.run(
                ["bash", str(ROLLBACK_SH), *sh_args],
                cwd=env_info["work_dir"],
                env=run_env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            ms = round((time.perf_counter() - t_s) * 1000.0, 2)
            if expect_fail:
                if res.returncode == 0:
                    raise RuntimeError(
                        f"反向驗證失敗：rollback_0022_to_0017.sh {' '.join(sh_args)} 預期非 0 退出但回 0：\n{res.stdout}"
                    )
                return ms, res.returncode, res.stderr.strip()
            if res.returncode != 0:
                raise RuntimeError(
                    f"rollback_0022_to_0017.sh {' '.join(sh_args)} 失敗 (rc={res.returncode}):\n"
                    f"STDOUT:\n{res.stdout}\nSTDERR:\n{res.stderr}"
                )
            return ms, res.returncode, res.stdout.strip()

        # 1. 真實執行 pg_dump 與 psql \copy 備份（在 LIFE_ENABLED=false 止血環境）
        backup_ms, _, _ = _run_sh("backup")

        # 2. 真實執行逐級 alembic downgrade（0022 → 0017）
        downgrade_steps: list[dict[str, Any]] = []
        plan = [
            ("20261219_0022", "20261219_0021", "刪除封季紀錄、年度報告歷史、參照池及 waiting_game 兩欄"),
            ("20261219_0021", "20261219_0020", "刪除挑戰選擇歷程、挑戰結果、徽章表；revision 還原回 detail"),
            ("20261219_0020", "20261219_0019", "刪除 life_game_results.ruleset_id（衍生欄位，可重算）"),
            ("20261219_0019", "20261219_0018", "刪除六張結算表（須備份 life_game_results 的 pinned/seen_at）"),
            ("20261219_0018", "20261208_0017", "刪除聯盟設定、規則版本、創角紀錄、稽核紀錄"),
        ]
        engine = create_engine(env_info["db_url"], future=True)
        for from_rev, to_rev, loss_desc in plan:
            with engine.connect() as conn:
                tables_before = set(inspect(conn).get_table_names())
            engine.dispose()

            d_ms, _, _ = _run_sh("downgrade-step", to_rev)

            engine = create_engine(env_info["db_url"], future=True)
            with engine.connect() as conn:
                tables_after = set(inspect(conn).get_table_names())
            dropped = sorted(tables_before - tables_after)
            core_now = _core_tables_fingerprint(engine)
            assert core_now == core_before, f"{from_rev}->{to_rev} 降版影響了核心表！"
            step_rec: dict[str, Any] = {
                "step": f"{from_rev} -> {to_rev}",
                "elapsed_ms": d_ms,
                "tables_dropped": dropped,
                "loss_summary": loss_desc,
                "core_tables_intact": core_now == core_before,
            }
            if to_rev == "20261208_0017":
                core_schema_after_downgrade = _dump_core_schema(env_info["libpq_url"])
                step_rec["core_schema_matches_0017_baseline"] = core_schema_after_downgrade == core_schema_0017
                assert step_rec["core_schema_matches_0017_baseline"], "降版回 0017 後核心表 DDL 與原始 0017 不一致！"
            downgrade_steps.append(step_rec)
        engine.dispose()

        # 3. 真實執行 alembic upgrade 20261219_0022（在 LIFE_ENABLED=false 止血環境）
        upgrade_ms, _, _ = _run_sh("upgrade-head")

        # 4. 真實執行 psql 還原 7 張不可重算表＋完整多版報告歷史＋全部 7 個 sequence setval（在 LIFE_ENABLED=false 止血環境）
        restore_sql_ms, _, _ = _run_sh("restore")

        # 5. 驗證全部 7 個 sequence 已重設至 >= MAX(id)，且在 ROLLBACK 交易內實際 INSERT 角色草稿不撞主鍵
        engine = create_engine(env_info["db_url"], future=True)
        seq_checks: dict[str, bool] = {}
        with engine.connect() as conn:
            for tbl in SEQUENCE_TABLES:
                max_id = conn.execute(text(f"SELECT COALESCE(MAX(id), 0) FROM {tbl}")).scalar_one()
                seq_name = conn.execute(text(f"SELECT pg_get_serial_sequence('{tbl}', 'id')")).scalar_one()
                last_val = conn.execute(text(f"SELECT last_value FROM {seq_name}")).scalar_one()
                seq_checks[tbl] = int(last_val) >= int(max_id)
                assert seq_checks[tbl], f"{tbl} sequence 未正確重設：last_value={last_val} < max_id={max_id}"
            # 實際測試新創一筆角色草稿（隨即 rollback）確認不會觸發主鍵衝突
            try:
                unused_pid = conn.execute(
                    text(
                        "SELECT id FROM players WHERE league_id = :lid "
                        "AND id NOT IN (SELECT player_id FROM life_characters WHERE league_id = :lid) LIMIT 1"
                    ),
                    {"lid": lid},
                ).scalar_one()
                new_cid = conn.execute(
                    text(
                        "INSERT INTO life_characters (league_id, season_id, player_id, status, version) "
                        "VALUES (:lid, :sid, :pid, 'draft', 1) RETURNING id"
                    ),
                    {"lid": lid, "sid": sid, "pid": unused_pid},
                ).scalar_one()
                max_cid = conn.execute(text("SELECT MAX(id) FROM life_characters WHERE id <> :nc"), {"nc": new_cid}).scalar_one()
                assert int(new_cid) > int(max_cid)
            finally:
                conn.rollback()
        engine.dispose()

        # 5b. 反向驗證：在 LIFE_ENABLED=false（未設開關）下執行 replay-and-restore-prefs，腳本必須以非 0 退出且不靜默成功；
        # 另測 LIFE_ENABLED=true 但 LIFE_PILOT_LEAGUE_IDS 不含本聯盟時，worker 未處理任何工作也必須以非 0 退出
        _, neg_rc_off, neg_msg_off = _run_sh("replay-and-restore-prefs", expect_fail=True)
        _, neg_rc_wrong_pilot, neg_msg_wrong_pilot = _run_sh(
            "replay-and-restore-prefs",
            env_override={"LIFE_ENABLED": "true", "LIFE_PILOT_LEAGUE_IDS": "999999"},
            expect_fail=True,
        )

        # 6. 照 README §6.3 僅對本指令臨時設定 LIFE_ENABLED=true 與 LIFE_PILOT_LEAGUE_IDS=<lid>，
        # 執行真實 worker --once 重建衍生表並回寫 pinned / seen_at（外部止血環境仍保持 LIFE_ENABLED=false）
        replay_and_prefs_ms, _, replay_stdout = _run_sh(
            "replay-and-restore-prefs",
            env_override={"LIFE_ENABLED": "true", "LIFE_PILOT_LEAGUE_IDS": str(lid)},
        )

        # 7. 逐列比對：7 張不可重算表、多版報告歷史（含 generated_at/content/version）、pinned/seen_at、玩家視角、核心 12 表
        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)
        core_after = _core_tables_fingerprint(engine)
        with engine.connect() as conn:
            irreplaceable_after = {tbl: _canonical_table_rows(conn, tbl) for tbl in IRREPLACEABLE_TABLES}
            summaries_after = _canonical_table_rows(conn, "life_season_summaries", exclude_cols=("batch_id",))
            non_null_batch_cnt = int(
                conn.execute(text("SELECT COUNT(*) FROM life_season_summaries WHERE batch_id IS NOT NULL")).scalar_one()
            )
            card_prefs_after = [
                {
                    "character_id": r["character_id"],
                    "game_id": r["game_id"],
                    "pinned": r["pinned"],
                    "seen_at": r["seen_at"].isoformat() if r["seen_at"] is not None else None,
                }
                for r in conn.execute(
                    text(
                        "SELECT character_id, game_id, pinned, seen_at FROM life_game_results "
                        "WHERE pinned = true OR seen_at IS NOT NULL ORDER BY character_id, game_id"
                    )
                ).mappings().all()
            ]
        with SF() as db:
            snap_after = _player_view_snapshot(db, league_id=lid)
        engine.dispose()

        per_table_exact = {tbl: (irreplaceable_before[tbl] == irreplaceable_after[tbl]) for tbl in IRREPLACEABLE_TABLES}
        summaries_history_exact = summaries_before == summaries_after
        card_prefs_exact = card_prefs_before == card_prefs_after
        all_irreplaceable_exact = all(per_table_exact.values())

        passed = (
            core_before == core_after
            and all_irreplaceable_exact
            and summaries_history_exact
            and card_prefs_exact
            and snap_before == snap_after
            and all(seq_checks.values())
            and non_null_batch_cnt == 0
            and neg_rc_off != 0
            and neg_rc_wrong_pilot != 0
        )
        return {
            "executed_via_script": str(ROLLBACK_SH.relative_to(BACKEND_DIR.parent)),
            "precondition_env_life_enabled": False,
            "negative_tests": {
                "life_enabled_false_rejected": neg_rc_off != 0,
                "life_enabled_false_exit_code": neg_rc_off,
                "life_enabled_false_message": neg_msg_off,
                "wrong_pilot_zero_jobs_rejected": neg_rc_wrong_pilot != 0,
                "wrong_pilot_exit_code": neg_rc_wrong_pilot,
                "wrong_pilot_message": neg_msg_wrong_pilot,
            },
            "backup_ms": backup_ms,
            "downgrade_steps": downgrade_steps,
            "upgrade_0017_to_0022_ms": upgrade_ms,
            "restore_sql_ms": restore_sql_ms,
            "replay_and_restore_prefs_ms": replay_and_prefs_ms,
            "replay_stdout": replay_stdout,
            "irreplaceable_row_counts": {tbl: len(irreplaceable_after[tbl]) for tbl in IRREPLACEABLE_TABLES},
            "irreplaceable_exact_match": per_table_exact,
            "summaries_history_rows": len(summaries_after),
            "summaries_v2_plus_rows": v2_before,
            "summaries_history_exact_match": summaries_history_exact,
            "summaries_batch_id_all_null_after_restore": non_null_batch_cnt == 0,
            "card_prefs_restored_count": len(card_prefs_after),
            "card_prefs_exact_match": card_prefs_exact,
            "sequences_reset_ok": seq_checks,
            "core_tables_unchanged": core_before == core_after,
            "core_schema_matches_0017": downgrade_steps[-1]["core_schema_matches_0017_baseline"],
            "player_view_exact_match": snap_before == snap_after,
            "core_fingerprint_sample": {k: v["count"] for k, v in core_after.items()},
            "passed": passed,
        }


def drill_4_single_character_incident_runbook() -> dict[str, Any]:
    """演練 4（SPEC §17.2 #4）：單一角色出錯 → 關閉入口 → 保留紀錄 → 修復後單獨重播測試角色 → 恢復入口。"""
    with isolated_temp_db("rec4inc") as env_info:
        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.core.security import create_access_token
        from app.db.session import get_db
        from app.life.models import LifeCharacterState, LifeJob, LifeLeagueSettings
        from app.life.worker import run_worker_once_in_session
        from app.main import app

        with SF() as db:
            info = seed_synthetic_season(
                db,
                seed=20264444,
                slug="rec4inc",
                n_games=4,
                players_per_game=18,
                n_characters=6,
                initial_game_status="final",
                life_enabled=True,
                capabilities={"game_mvp": "complete"},
                with_challenges=False,
            )
            lid, sid = info["league_id"], info["season_id"]
            target_cid = info["character_ids"][0]
            user_token = create_access_token(user_id=info["user_ids"][0], role="user", league_id=lid)
            os.environ["LIFE_ENABLED"] = "true"
            os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
            core_config.get_settings.cache_clear()
            db.commit()

            t0 = taipei_utc(2026, 6, 1, 12, 0)
            run_worker_once_in_session(db, now=t0)
            db.commit()
            expected_attrs = dict(db.get(LifeCharacterState, target_cid).current_attributes)

        def _override_db():
            s = SF()
            try:
                yield s
            finally:
                s.close()

        orig = app.dependency_overrides.get(get_db)
        app.dependency_overrides[get_db] = _override_db
        try:
            u_h = {"Authorization": f"Bearer {user_token}"}
            with TestClient(app) as tc:
                # 1. 關閉聯盟入口（/me 回 enabled=false，資源端點回 404），確認比賽與工作紀錄仍保留
                with SF() as db:
                    st = db.get(LifeLeagueSettings, lid)
                    st.enabled = False
                    db.commit()
                r_me_off = tc.get("/api/v1/life/me", headers=u_h)
                r_off = tc.get(f"/api/v1/life/characters/{target_cid}/state", headers=u_h)
                assert r_me_off.status_code == 200 and r_me_off.json()["enabled"] is False
                assert r_off.status_code == 404

                # 2. 模擬僅重播單一測試角色（清除該角色衍生表並建立 character_replay；比賽與既有工作紀錄不動）
                with SF() as db:
                    jobs_before = db.execute(select(LifeJob).where(LifeJob.league_id == lid)).scalars().all()
                    for tbl in ("life_badges", "life_challenge_results", "life_events", "life_game_results", "life_character_state", "life_batches"):
                        db.execute(text(f"DELETE FROM {tbl} WHERE character_id = :cid"), {"cid": target_cid})
                    # 短暫單測（在試辦環境只重播目標角色）
                    st = db.get(LifeLeagueSettings, lid)
                    st.enabled = True
                    db.add(
                        LifeJob(
                            league_id=lid,
                            season_id=sid,
                            character_id=target_cid,
                            event_type="character_replay",
                            data_version=0,
                            source_fingerprint=f"inc-test-{target_cid}",
                            state="pending",
                            attempts=0,
                            next_run_at=t0 + timedelta(minutes=10),
                        )
                    )
                    db.commit()
                    run_worker_once_in_session(db, now=t0 + timedelta(minutes=11))
                    db.commit()
                    replayed_attrs = dict(db.get(LifeCharacterState, target_cid).current_attributes)
                    jobs_after = db.execute(select(LifeJob).where(LifeJob.league_id == lid)).scalars().all()

                # 3. 確認恢復入口後玩家端讀到完全正確的資料
                r_on = tc.get("/api/v1/life/me", headers=u_h)
                r_st = tc.get(f"/api/v1/life/characters/{target_cid}/state", headers=u_h)
                assert r_on.status_code == 200 and r_st.status_code == 200
        finally:
            if orig is not None:
                app.dependency_overrides[get_db] = orig
            else:
                app.dependency_overrides.pop(get_db, None)
            engine.dispose()

        return {
            "entry_closed_http": r_off.status_code,
            "entry_restored_http": r_on.status_code,
            "jobs_preserved": len(jobs_after) >= len(jobs_before),
            "replayed_attrs_match_expected": replayed_attrs == expected_attrs,
            "passed": (r_off.status_code == 404 and r_on.status_code == 200 and replayed_attrs == expected_attrs),
        }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=str, default=str(BL16_DIR / "results_recovery.json"))
    args = parser.parse_args()

    print("[bl16-recovery] 1/4: 清空衍生表重建（全季＋單一角色）...", flush=True)
    d1 = drill_1_derived_rebuild()
    print(f"  d1 passed={d1['passed']} full={d1['full_season_rebuild_ms']}ms single={d1['single_character_rebuild_ms']}ms", flush=True)

    print("[bl16-recovery] 2/4: O01 三層開關／停用 worker／戰報產圖崩潰與補漏...", flush=True)
    d2 = drill_2_o01_switches_worker_and_report_failure()
    print(f"  d2 passed={d2['passed']} cards={d2['cards_recovered']}", flush=True)

    print("[bl16-recovery] 3/4: Migration 0022 → 0017 逐級備份降版、升回還原與重播...", flush=True)
    d3 = drill_3_migration_stepwise_0022_to_0017_and_restore()
    print(f"  d3 passed={d3['passed']} core_intact={d3['core_tables_unchanged']} view_match={d3['player_view_exact_match']}", flush=True)

    print("[bl16-recovery] 4/4: 單一角色事故處理演練...", flush=True)
    d4 = drill_4_single_character_incident_runbook()
    print(f"  d4 passed={d4['passed']}", flush=True)

    out = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "drill_1_derived_rebuild": d1,
        "drill_2_o01_outage_recovery": d2,
        "drill_3_migration_0022_to_0017": d3,
        "drill_4_single_character_incident": d4,
        "all_passed": all(d["passed"] for d in (d1, d2, d3, d4)),
    }
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[bl16-recovery] 全部完成！all_passed={out['all_passed']}，結果已寫入 {args.out}")


if __name__ == "__main__":
    main()
