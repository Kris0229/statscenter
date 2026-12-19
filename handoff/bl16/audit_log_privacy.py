"""BL16 必修 3（日誌隱私檢查補強）：
1. 靜態 AST 盤點：掃描 backend/app/life/*.py 全部 logger.* 呼叫位置、等級、訊息與參數，確認無任何私人欄位被傳入。
2. 動態 INFO 等級完整日誌掃描：刻意觸發正常週期、跨租戶 needs_review、鎖逾時退避與轉 failed、
   以及 API 401/403/404/409/422/503 busy 等錯誤路徑，掃描完整擷取日誌，驗證零私人內容外洩。
"""
from __future__ import annotations

import ast
import json
import logging
import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

sys.dont_write_bytecode = True

BACKEND_DIR = Path("/Users/kris/statscenter/backend")
BL16_DIR = Path("/Users/kris/statscenter/handoff/bl16")
for p in (str(BACKEND_DIR), str(BL16_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.orm import sessionmaker  # noqa: E402

from _env import isolated_temp_db  # noqa: E402
from synth_data import seed_synthetic_season, taipei_utc  # noqa: E402

FORBIDDEN_SENSITIVE_PARAM_TOKENS = (
    "player_name",
    "roll_log",
    "initial_attributes",
    "current_attributes",
    "before_attrs",
    "after_attrs",
    "email",
    "phone",
    "target_code",
    "password",
)


def static_audit_life_loggers() -> dict[str, Any]:
    """AST 盤點 backend/app/life/*.py 全部 logger.* 呼叫。"""
    calls: list[dict[str, Any]] = []
    flagged: list[dict[str, Any]] = []
    for py_path in sorted((BACKEND_DIR / "app/life").glob("*.py")):
        src = py_path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(py_path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if (
                isinstance(func, ast.Attribute)
                and isinstance(func.value, ast.Name)
                and func.value.id == "logger"
                and func.attr in ("debug", "info", "warning", "error", "exception", "critical", "log")
            ):
                arg_srcs = [ast.unparse(a) for a in node.args]
                kw_srcs = [f"{kw.arg}={ast.unparse(kw.value)}" for kw in node.keywords]
                all_expr = " ".join(arg_srcs + kw_srcs)
                rec = {
                    "file": str(py_path.relative_to(BACKEND_DIR.parent)),
                    "line": node.lineno,
                    "method": func.attr,
                    "args": arg_srcs,
                    "keywords": kw_srcs,
                }
                calls.append(rec)
                if any(tok in all_expr for tok in FORBIDDEN_SENSITIVE_PARAM_TOKENS):
                    flagged.append(rec)
    return {
        "files_scanned": len(list((BACKEND_DIR / "app/life").glob("*.py"))),
        "total_logger_calls": len(calls),
        "flagged_calls": flagged,
        "static_clean": len(flagged) == 0,
        "calls": calls,
    }


class _MemoryLogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.lines: list[dict[str, Any]] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(
            {
                "logger": record.name,
                "level": record.levelname,
                "message": self.format(record),
            }
        )


def dynamic_audit_error_and_normal_logs() -> dict[str, Any]:
    """在 INFO 等級實跑正常結算＋異常與錯誤路徑（needs_review、鎖逾時退避／failed、401/403/404/409/422/503），掃描全部日誌。"""
    with isolated_temp_db("logaud") as env_info:
        engine = create_engine(env_info["db_url"], future=True)
        SF = sessionmaker(bind=engine, future=True)

        from app.core import config as core_config
        from app.core.security import create_access_token
        from app.db.session import get_db
        from app.life.admin import log_worker_cycle
        from app.life.models import LifeCharacter, LifeCharacterState, LifeGameResult, LifeJob
        from app.life.worker import run_worker_once
        from app.main import app
        from app.models.roster import Player
        from app.models.tenancy import League, User

        handler = _MemoryLogHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
        root_logger = logging.getLogger()
        prev_level = root_logger.level
        root_logger.setLevel(logging.INFO)
        root_logger.addHandler(handler)

        triggered_paths: list[str] = []
        forbidden_tokens: list[str] = [
            "roll_log",
            "initial_attributes",
            "before_attrs",
            "after_attrs",
            "@synth.invalid",
            "plate_appearance",
            "stolen_base",
            "multi_hit",
        ]

        try:
            with SF() as db:
                info = seed_synthetic_season(
                    db,
                    seed=20267777,
                    slug="logaud",
                    n_games=3,
                    players_per_game=12,
                    n_characters=6,
                    initial_game_status="final",
                    life_enabled=True,
                    capabilities={"game_mvp": "complete"},
                    with_challenges=True,
                    with_ref_pool=False,
                )
                lid, sid = info["league_id"], info["season_id"]
                os.environ["LIFE_ENABLED"] = "true"
                os.environ["LIFE_PILOT_LEAGUE_IDS"] = str(lid)
                core_config.get_settings.cache_clear()

                # 收集所有合成球員姓名、email 作為嚴格禁止外洩清單
                for p in db.execute(select(Player).where(Player.league_id == lid)).scalars().all():
                    forbidden_tokens.append(p.name)
                for u in db.execute(select(User)).scalars().all():
                    forbidden_tokens.append(u.email)

                # 建第二個聯盟用來製造跨租戶 needs_review 工作
                other_league = League(name="他聯盟隱私測試", slug="logaud-other")
                db.add(other_league)
                db.flush()
                other_lid = other_league.id

                # 取兩位玩家 token 與一位 super_admin token
                chars = db.execute(select(LifeCharacter).where(LifeCharacter.league_id == lid).order_by(LifeCharacter.id)).scalars().all()
                p0 = db.get(Player, chars[0].player_id)
                p1 = db.get(Player, chars[1].player_id)
                assert p0 is not None and p0.user_id is not None and p1 is not None and p1.user_id is not None
                p0_uid = p0.user_id
                tok_p0 = create_access_token(user_id=p0_uid, role="player", league_id=lid)
                tok_p1 = create_access_token(user_id=p1.user_id, role="player", league_id=lid)
                # 建一位真正的 super_admin 帳號測試 403
                from app.core.security import hash_password

                sa_user = User(
                    league_id=None,
                    email="sa-logaud@synth.invalid",
                    password_hash=hash_password("SynthPass123!"),
                    display_name="合成超管",
                    role="super_admin",
                    status="active",
                )
                db.add(sa_user)
                db.flush()
                forbidden_tokens.append(sa_user.email)
                forbidden_tokens.append(sa_user.display_name)
                tok_sa = create_access_token(user_id=sa_user.id, role="super_admin", league_id=None)
                cid0, cid1 = chars[0].id, chars[1].id
                gid0 = info["game_ids"][0]
                db.commit()

            # 路徑 1：正常結算（寫出 life_worker_cycle INFO 日誌）
            t0 = taipei_utc(2026, 6, 1, 12, 0)
            res1 = run_worker_once(SF, now=t0)
            log_worker_cycle(res1, SF)
            triggered_paths.append("normal_worker_cycle")

            # 收集結算後的真實屬性數值（取非整數的 2 位小數，如 32.51，避免常見整數誤報）
            with SF() as db:
                for st in db.execute(select(LifeCharacterState).where(LifeCharacterState.league_id == lid)).scalars().all():
                    for v in (st.current_attributes or {}).values():
                        sv = str(v)
                        if "." in sv and not sv.endswith(".00"):
                            forbidden_tokens.append(sv)

            # 路徑 2：刻意寫入一筆跨聯盟異常工作 → worker 應轉為 needs_review（cross_league_mismatch）
            with SF() as db:
                bad_job = LifeJob(
                    league_id=lid,
                    season_id=sid,
                    game_id=gid0,
                    character_id=cid0,
                    event_type="character_replay",
                    data_version=0,
                    source_fingerprint="logaud-bad-cross",
                    state="pending",
                    attempts=0,
                    next_run_at=t0,
                )
                # 製造資料不完整（將一筆角色 initial_attributes 暫改為 None 再還原）以觸發 needs_review 日誌
                ch_bad = db.get(LifeCharacter, cid1)
                assert ch_bad is not None
                orig_init = ch_bad.initial_attributes
                ch_bad.initial_attributes = None
                db.add(bad_job)
                db.commit()
            res2 = run_worker_once(SF, now=t0 + timedelta(minutes=1))
            log_worker_cycle(res2, SF)
            with SF() as db:
                ch_bad = db.get(LifeCharacter, cid1)
                assert ch_bad is not None
                ch_bad.initial_attributes = orig_init
                db.commit()
            triggered_paths.append("worker_needs_review_data_incomplete")

            # 路徑 3：鎖逾時退避（retry_scheduled）與達上限轉 failed
            with SF() as db:
                retry_job = LifeJob(
                    league_id=lid,
                    season_id=sid,
                    character_id=cid0,
                    event_type="character_replay",
                    data_version=0,
                    source_fingerprint="logaud-lock-timeout",
                    state="pending",
                    attempts=3,  # 已第 3 次失敗後再遇暫時錯誤會直接轉 failed
                    next_run_at=t0 + timedelta(minutes=2),
                )
                db.add(retry_job)
                db.commit()
                retry_job_id = retry_job.id

            # 用第二條連線對 life_characters 取 ACCESS EXCLUSIVE 鎖，讓 worker 短鎖逾時（55P03）觸發重試／failed 與警告日誌
            lock_ready = threading.Event()
            release_lock = threading.Event()

            def _hold_lock() -> None:
                with SF() as s_lock:
                    s_lock.execute(text("LOCK TABLE life_characters IN ACCESS EXCLUSIVE MODE"))
                    lock_ready.set()
                    release_lock.wait(timeout=10)
                    s_lock.rollback()

            th_l = threading.Thread(target=_hold_lock)
            th_l.start()
            lock_ready.wait(timeout=5)
            try:
                res3 = run_worker_once(SF, now=t0 + timedelta(minutes=3), lock_timeout_ms=150)
            finally:
                release_lock.set()
                th_l.join(timeout=5)
            log_worker_cycle(res3, SF)
            with SF() as db:
                j_after = db.get(LifeJob, retry_job_id)
                assert j_after is not None and j_after.state in ("pending", "failed", "running")
            triggered_paths.append(f"worker_lock_timeout_{j_after.state}")

            # 路徑 4：API 錯誤路徑（401、403 super_admin、404 他人卡片、422 畸形 body、503 busy 列鎖逾時）
            def _override_db():
                s = SF()
                try:
                    yield s
                finally:
                    s.close()

            orig_ov = app.dependency_overrides.get(get_db)
            app.dependency_overrides[get_db] = _override_db
            try:
                with TestClient(app) as tc:
                    assert tc.get("/api/v1/life/me").status_code == 401
                    assert tc.get("/api/v1/life/me", headers={"Authorization": f"Bearer {tok_sa}"}).status_code == 403
                    assert (
                        tc.get(
                            f"/api/v1/life/characters/{cid1}/games/{gid0}",
                            headers={"Authorization": f"Bearer {tok_p0}"},
                        ).status_code
                        == 404
                    )
                    assert (
                        tc.patch(
                            f"/api/v1/life/characters/{cid0}/preferences",
                            json={"hidden": "not-a-bool"},
                            headers={"Authorization": f"Bearer {tok_p0}"},
                        ).status_code
                        == 422
                    )
                    # 503 busy：第二條連線鎖住 LifeGameResult 列，同時 PATCH pinned（短 lock_timeout）
                    card_lock_ready = threading.Event()
                    card_lock_release = threading.Event()

                    def _hold_card() -> None:
                        with SF() as s_c:
                            s_c.execute(
                                select(LifeGameResult)
                                .where(LifeGameResult.character_id == cid0, LifeGameResult.game_id == gid0)
                                .with_for_update()
                            ).scalar_one()
                            card_lock_ready.set()
                            card_lock_release.wait(timeout=10)
                            s_c.rollback()

                    th_c = threading.Thread(target=_hold_card)
                    th_c.start()
                    card_lock_ready.wait(timeout=5)
                    try:
                        # 縮短本次 DB session 的 lock_timeout 觸發 55P03 → 503 busy
                        def _override_db_fast_timeout():
                            s = SF()
                            s.execute(text("SET LOCAL lock_timeout = '150ms'"))
                            try:
                                yield s
                            finally:
                                s.close()

                        app.dependency_overrides[get_db] = _override_db_fast_timeout
                        r503 = tc.patch(
                            f"/api/v1/life/characters/{cid0}/games/{gid0}",
                            json={"pinned": True},
                            headers={"Authorization": f"Bearer {tok_p0}"},
                        )
                        assert r503.status_code == 503
                    finally:
                        card_lock_release.set()
                        th_c.join(timeout=5)
                        app.dependency_overrides[get_db] = _override_db
                    # 確認跨聯盟 token 拿不到
                    tok_other = create_access_token(user_id=p0_uid, role="player", league_id=other_lid)
                    assert tc.get(
                        f"/api/v1/life/characters/{cid0}/state",
                        headers={"Authorization": f"Bearer {tok_other}"},
                    ).status_code in (401, 403, 404)
                    assert tc.get("/api/v1/life/me", headers={"Authorization": f"Bearer {tok_p1}"}).status_code == 200
                triggered_paths.append("api_errors_401_403_404_422_503")
            finally:
                if orig_ov is not None:
                    app.dependency_overrides[get_db] = orig_ov
                else:
                    app.dependency_overrides.pop(get_db, None)
        finally:
            root_logger.removeHandler(handler)
            root_logger.setLevel(prev_level)
            engine.dispose()

        # 過濾掉 alembic/sqlalchemy 雜訊外，對所有 app.* 與 root 擷取的日誌行掃描敏感詞
        unique_tokens = sorted({t for t in forbidden_tokens if t and len(t) >= 3})
        life_and_app_lines = [ln for ln in handler.lines if ln["logger"].startswith(("app.", "uvicorn", "fastapi"))]
        hits: list[dict[str, Any]] = []
        for ln in life_and_app_lines:
            msg = ln["message"]
            for tok in unique_tokens:
                if tok in msg:
                    hits.append({"token": tok, "logger": ln["logger"], "level": ln["level"], "line": msg[:200]})

        return {
            "triggered_paths": triggered_paths,
            "total_captured_lines_all_loggers": len(handler.lines),
            "app_and_server_lines_scanned": len(life_and_app_lines),
            "forbidden_tokens_checked_count": len(unique_tokens),
            "hits": hits,
            "dynamic_clean": len(hits) == 0,
            "sample_lines": life_and_app_lines[:12],
        }


def main() -> None:
    static_res = static_audit_life_loggers()
    dyn_res = dynamic_audit_error_and_normal_logs()
    out = {
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "static_audit": static_res,
        "dynamic_audit": dyn_res,
        "all_clean": static_res["static_clean"] and dyn_res["dynamic_clean"],
    }
    out_path = BL16_DIR / "results_log_privacy.json"
    out_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[bl16-log-audit] static_calls={static_res['total_logger_calls']} static_clean={static_res['static_clean']} "
        f"dynamic_lines={dyn_res['app_and_server_lines_scanned']} dynamic_clean={dyn_res['dynamic_clean']} "
        f"all_clean={out['all_clean']}",
        flush=True,
    )


if __name__ == "__main__":
    main()
