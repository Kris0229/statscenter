"""BL15：野球人生管理端點、規則試算、失敗重排、稽核與監測（設計 §10）。

全部合成資料。API 與結算程序在同一個測試 Session 裡跑（run_worker_once_in_session），
需要真正的另一條連線時（等鎖逾時）另開連線，只持有諮詢鎖，不寫資料。
"""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from typing import Any

import pytest
from sqlalchemy import event, select, text

from app.life import admin as life_admin
from app.life import worker as life_worker
from app.life.models import (
    LifeAudit,
    LifeCharacter,
    LifeCharacterState,
    LifeGameResult,
    LifeJob,
    LifeRuleset,
)
from app.life.rulesets import create_ruleset_version
from app.life.settlement import ScanSummary, JobExecutionResult
from app.life.worker import WorkerCycleSummary, run_worker_once_in_session
from app.main import app as fastapi_app
from app.models import Game, GameInning, Team
from tests.conftest import auth_headers, make_batting_stat_line, make_user
from tests.life_helpers import (
    LifeLeague,
    add_pilot_leagues,
    make_life_league,
    make_member,
    make_player,
    set_life_enabled,
    set_pilot_leagues,
)

LIFE = "/api/v1/life"
ADMIN = f"{LIFE}/admin"
OVERVIEW = f"{ADMIN}/overview"
JOBS = f"{ADMIN}/jobs"
RULESETS = f"{ADMIN}/rulesets"
TRIAL = f"{ADMIN}/trial"
AUDIT = f"{ADMIN}/audit"
SETTINGS = f"{ADMIN}/settings"
SPEC_ATTRS = {"POW": "34", "CON": "42", "EYE": "37", "SPD": "32", "DEF": "30", "ARM": "30", "CTL": "30", "STA": "31"}
SPEC_TRIAL = {
    "lineage": "batter",
    "initial_attributes": {k: int(v) for k, v in SPEC_ATTRS.items()},
    "team_result": "loss",
    "batting": {"pa": 4, "ab": 3, "h": 2, "sh": 1, "r": 1},
}
SETTLEMENT_TABLES = ("life_characters", "life_character_state", "life_game_results", "life_events",
                     "life_batches", "life_jobs", "life_game_sources",
                     # BL13a：挑戰與徽章
                     "life_challenge_choices", "life_challenge_results", "life_badges",
                     # BL14a：封季與年度報告
                     "life_season_closures", "life_season_summaries")


def _ago(**kw) -> datetime:
    return datetime.now(timezone.utc) - timedelta(**kw)


def _key() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def _retry(client, headers, job_id, reason="資料已補齊，重新排入", key: dict | None = None):
    return client.post(f"{JOBS}/{job_id}/retry", json={"reason": reason}, headers={**headers, **(key or _key())})


class World:
    """一個開啟的試辦聯盟：一位綁定帳號的合成球員、一個 active 角色、一場已定稿比賽（尚未結算）。"""

    def __init__(self, db, monkeypatch, suffix: str, *, enabled: bool = True):
        self.db = db
        self.life: LifeLeague = make_life_league(db, suffix, enabled=enabled)
        add_pilot_leagues(monkeypatch, self.life.league.id)
        self.opponent = Team(league_id=self.league_id, name=f"合成{suffix}對手隊")
        db.add(self.opponent)
        db.flush()
        self.player_user = make_member(db, self.life, f"player@{suffix.lower()}.admin.test")
        self.player = make_player(db, self.life, 7, user=self.player_user)
        self.character = LifeCharacter(
            league_id=self.league_id, season_id=self.life.season.id, player_id=self.player.id, status="active",
            version=2, origin_code="city", lineage_code="batter", initial_attributes=dict(SPEC_ATTRS),
            activated_at=datetime(2026, 4, 1, 2, 0, tzinfo=timezone.utc),
        )
        db.add(self.character)
        db.flush()
        self.games: list[Game] = []
        self.add_final_game(date(2026, 4, 5))

    @property
    def league_id(self) -> int:
        return self.life.league.id

    @property
    def admin_headers(self) -> dict[str, str]:
        return auth_headers(self.life.admin)

    def add_final_game(self, game_date: date) -> Game:
        game = Game(
            league_id=self.league_id, season_id=self.life.season.id, game_date=game_date,
            home_team_id=self.life.team.id, away_team_id=self.opponent.id, status="final", data_version=1,
            code=f"ADM-{self.league_id}-{len(self.games) + 1}",
        )
        self.db.add(game)
        self.db.flush()
        self.db.add(GameInning(league_id=self.league_id, game_id=game.id, inning_no=1, away_runs=3, home_runs=1))
        make_batting_stat_line(
            self.db, game=game, season=self.life.season, team=self.life.team, player=self.player,
            ab=3, h=2, sh=1, r=1,
        )
        self.db.flush()
        self.games.append(game)
        return game

    def add_job(self, state: str, **fields) -> LifeJob:
        now = _ago(minutes=40)
        job = LifeJob(
            league_id=self.league_id, season_id=self.life.season.id,
            event_type=fields.pop("event_type", "character_replay"),
            character_id=fields.pop("character_id", self.character.id),
            data_version=fields.pop("data_version", 1), source_fingerprint=f"test:{uuid.uuid4()}",
            state=state, attempts=fields.pop("attempts", 4), next_run_at=fields.pop("next_run_at", now),
            last_error_code=fields.pop("last_error_code", "transient_error"), created_at=now, updated_at=now,
            **fields,
        )
        self.db.add(job)
        self.db.flush()
        return job


@pytest.fixture(autouse=True)
def _worker_logger_enabled(monkeypatch):
    # 先前 migration 測試的 Alembic fileConfig 會停用既有 logger（同 test_life_settlement 的做法）
    monkeypatch.setattr(life_worker.logger, "disabled", False)
    monkeypatch.setattr(life_worker.logger, "propagate", True)


@pytest.fixture
def life_on(monkeypatch):
    set_life_enabled(monkeypatch, True)
    set_pilot_leagues(monkeypatch)


@pytest.fixture
def world(db_session, monkeypatch, life_on) -> World:
    w = World(db_session, monkeypatch, "Adm")
    db_session.commit()  # 端點遇到 409／503 會 rollback；先把測試資料提交到外層交易
    return w


def _settle(db, when: datetime | None = None) -> WorkerCycleSummary:
    return run_worker_once_in_session(db, now=when or datetime.now(timezone.utc))


def _rows(db) -> dict[str, list[tuple]]:
    """角色與結算表的完整內容（比對「沒有被寫入」用）。"""
    return {t: [tuple(r) for r in db.execute(text(f"SELECT * FROM {t} ORDER BY 1")).all()] for t in SETTLEMENT_TABLES}


# --- 驗收 1：權限與 no-store ------------------------------------------------------------

ADMIN_CALLS = [
    ("get", OVERVIEW, None),
    ("get", JOBS, None),
    ("post", f"{JOBS}/1/retry", {"reason": "x"}),
    ("get", RULESETS, None),
    ("post", RULESETS, {"reason": "x"}),
    ("post", TRIAL, SPEC_TRIAL),
    ("get", AUDIT, None),
]


def _call(client, method, path, body, headers):
    kwargs: dict[str, Any] = {"headers": {**headers, **_key()}}
    if body is not None:
        kwargs["json"] = body
    return getattr(client, method)(path, **kwargs)


def test_unauthenticated_is_401_and_every_response_is_no_store(client, life_on) -> None:
    for method, path, body in ADMIN_CALLS:
        resp = _call(client, method, path, body, {})
        assert resp.status_code == 401, (path, resp.text)
        assert resp.headers["cache-control"] == "private, no-store"


def test_super_admin_403_even_when_global_switch_off(client, db_session, monkeypatch) -> None:
    sa = make_user(db_session, email="sa@bl15.test", role="super_admin", league_id=None)
    for on in (True, False):
        set_life_enabled(monkeypatch, on)
        for method, path, body in ADMIN_CALLS:
            resp = _call(client, method, path, body, auth_headers(sa))
            assert resp.status_code == 403, (on, path, resp.text)
            assert resp.headers["cache-control"] == "private, no-store"


@pytest.mark.parametrize("role", ["power", "user"])
def test_other_roles_get_404(client, db_session, world, role) -> None:
    member = make_member(db_session, world.life, f"{role}@bl15-role.test", role=role)
    for method, path, body in ADMIN_CALLS:
        resp = _call(client, method, path, body, auth_headers(member))
        assert resp.status_code == 404, (role, path, resp.text)
        assert resp.headers["cache-control"] == "private, no-store"


def test_global_switch_off_or_not_in_pilot_is_404(client, db_session, world, monkeypatch) -> None:
    set_life_enabled(monkeypatch, False)
    for method, path, body in ADMIN_CALLS:
        assert _call(client, method, path, body, world.admin_headers).status_code == 404, path
    set_life_enabled(monkeypatch, True)
    set_pilot_leagues(monkeypatch)  # 名單清空
    for method, path, body in ADMIN_CALLS:
        assert _call(client, method, path, body, world.admin_headers).status_code == 404, path
    assert db_session.query(LifeAudit).count() == 0


def test_other_leagues_job_is_404(client, db_session, world, monkeypatch) -> None:
    other = World(db_session, monkeypatch, "AdmOther")
    job = other.add_job("failed")
    db_session.commit()
    resp = _retry(client, world.admin_headers, job.id)
    assert resp.status_code == 404
    assert db_session.get(LifeJob, job.id).state == "failed"
    ids = [j["id"] for j in client.get(JOBS, headers=world.admin_headers).json()["items"]]
    assert job.id not in ids


def test_admin_endpoints_work_with_league_switch_off(client, db_session, monkeypatch, life_on) -> None:
    w = World(db_session, monkeypatch, "AdmOff", enabled=False)
    job = w.add_job("failed")
    db_session.commit()
    h = w.admin_headers
    body = client.get(OVERVIEW, headers=h).json()
    assert (body["enabled"], body["active"]) == (False, False)
    assert client.get(JOBS, headers=h).status_code == 200
    assert _retry(client, h, job.id).status_code == 202
    assert client.post(RULESETS, json={"reason": "建立第一版"}, headers=h).status_code == 201
    assert client.get(RULESETS, headers=h).status_code == 200
    assert client.post(TRIAL, json=SPEC_TRIAL, headers=h).status_code == 200
    assert client.get(AUDIT, headers=h).status_code == 200


# --- 驗收 2：不含私人內容；沒有改點的端點 -------------------------------------------------

PRIVATE_KEYS = {
    "pinned", "seen", "seen_at", "before_attrs", "after_attrs", "current_attributes", "initial_attributes",
    "season_peaks", "roll_log", "dice", "stat_snapshot", "detail", "attributes", "player_id", "player",
    "name", "player_name", "display_name", "email", "unread_count", "latest_card", "origin_code",
    "lineage_code", "top_attributes", "hidden", "paused",
}


def _walk(value: Any, path: str = "$"):
    if isinstance(value, dict):
        for k, v in value.items():
            yield f"{path}.{k}", k, v
            yield from _walk(v, f"{path}.{k}")
    elif isinstance(value, list):
        for i, v in enumerate(value):
            yield from _walk(v, f"{path}[{i}]")


def test_admin_responses_contain_no_private_content(client, db_session, world) -> None:
    _settle(db_session)
    card = db_session.execute(select(LifeGameResult)).scalars().first()
    assert card is not None
    card.pinned = True
    card.seen_at = datetime.now(timezone.utc)
    world.add_job("failed")
    db_session.commit()
    state = db_session.get(LifeCharacterState, world.character.id)
    private_values = {str(v) for v in state.current_attributes.values()} | {
        str(v) for v in state.season_peaks.values()
    } | {world.player.name}
    h = world.admin_headers
    client.put(SETTINGS, json={"capabilities": {"batting_sacrifices": "complete"}}, headers=h)
    client.post(RULESETS, json={"reason": "犧牲打已確認完整記錄"}, headers=h)
    failed = db_session.execute(select(LifeJob).where(LifeJob.state == "failed")).scalars().first()
    responses = {
        "overview": client.get(OVERVIEW, headers=h).json(),
        "jobs": client.get(JOBS, headers=h).json(),
        "jobs_failed": client.get(JOBS, params={"state": "failed"}, headers=h).json(),
        "retry": _retry(client, h, failed.id).json(),
        "rulesets": client.get(RULESETS, headers=h).json(),
        "audit": client.get(AUDIT, headers=h).json(),
    }
    for name, body in responses.items():
        for path, key, value in _walk(body):
            assert key not in PRIVATE_KEYS, (name, path)
            if isinstance(value, str):
                assert value not in private_values, (name, path, value)
                assert world.player.name not in value, (name, path)
    # 規則試算的輸出是假想值；起始屬性用預設值時不會帶出這位球員的任何數值。
    trial = client.post(TRIAL, json={**SPEC_TRIAL, "initial_attributes": None}, headers=h).json()
    for _path, _key, value in _walk(trial):
        if isinstance(value, str):
            assert world.player.name not in value


EXPECTED_WRITE_ROUTES = {
    ("PUT", f"{ADMIN}/settings"),
    ("POST", f"{ADMIN}/jobs/{{job_id}}/retry"),
    ("POST", f"{ADMIN}/rulesets"),
    ("POST", f"{ADMIN}/trial"),
    ("POST", f"{LIFE}/characters"),
    ("POST", f"{LIFE}/characters/{{character_id}}/rolls"),
    ("PUT", f"{LIFE}/characters/{{character_id}}/allocation"),
    ("POST", f"{LIFE}/characters/{{character_id}}/confirm"),
    ("PATCH", f"{LIFE}/characters/{{character_id}}/games/{{game_id}}"),
    ("PATCH", f"{LIFE}/characters/{{character_id}}/preferences"),
    ("PUT", f"{LIFE}/characters/{{character_id}}/challenge"),  # BL13a 本人端點
    ("POST", f"{ADMIN}/seasons/{{season_id}}/close"),  # BL14a 封季端點
}


def _life_routes() -> set[tuple[str, str]]:
    """與 test_life_core 相同的列法（含掛在子路由下的路徑）。"""
    found = set()
    for route in fastapi_app.routes:
        if hasattr(route, "effective_route_contexts"):
            for ctx in route.effective_route_contexts():
                if ctx.path.startswith(LIFE):
                    found |= {(m, ctx.path) for m in ctx.methods}
        else:
            path = getattr(route, "path", None)
            if path and path.startswith(LIFE):
                found |= {(m, path) for m in route.methods}
    return found


def _life_write_routes() -> set[tuple[str, str]]:
    return {(m, p) for m, p in _life_routes() if m not in ("GET", "HEAD", "OPTIONS")}


def test_admin_has_no_endpoint_that_changes_character_points_or_attributes(client, db_session, world) -> None:
    """規格 §8：逐一列出 /life 底下所有寫入端點，以 admin 身分呼叫，角色與結算表都不變。"""
    assert _life_write_routes() == EXPECTED_WRITE_ROUTES
    _settle(db_session)
    job = world.add_job("failed")
    db_session.commit()
    before = _rows(db_session)
    cid, gid = world.character.id, world.games[0].id
    h = {**world.admin_headers, **_key()}
    calls = {
        ("PUT", f"{ADMIN}/settings"): lambda: client.put(SETTINGS, json={"timezone": "Asia/Taipei"}, headers=h),
        ("POST", f"{ADMIN}/rulesets"): lambda: client.post(RULESETS, json={"reason": "r"}, headers=h),
        ("POST", f"{ADMIN}/trial"): lambda: client.post(TRIAL, json=SPEC_TRIAL, headers=h),
        ("POST", f"{LIFE}/characters"): lambda: client.post(
            f"{LIFE}/characters", json={"origin_code": "city", "lineage_code": "batter"}, headers=h),
        ("POST", f"{LIFE}/characters/{{character_id}}/rolls"): lambda: client.post(
            f"{LIFE}/characters/{cid}/rolls", json={"version": 2, "reroll": False}, headers=h),
        ("PUT", f"{LIFE}/characters/{{character_id}}/allocation"): lambda: client.put(
            f"{LIFE}/characters/{cid}/allocation", json={"version": 2, "allocation": []}, headers=h),
        ("POST", f"{LIFE}/characters/{{character_id}}/confirm"): lambda: client.post(
            f"{LIFE}/characters/{cid}/confirm", json={"version": 2}, headers=h),
        ("PATCH", f"{LIFE}/characters/{{character_id}}/games/{{game_id}}"): lambda: client.patch(
            f"{LIFE}/characters/{cid}/games/{gid}", json={"pinned": True}, headers=h),
        ("PATCH", f"{LIFE}/characters/{{character_id}}/preferences"): lambda: client.patch(
            f"{LIFE}/characters/{cid}/preferences", json={"hidden": True}, headers=h),
        ("PUT", f"{LIFE}/characters/{{character_id}}/challenge"): lambda: _admin_challenge_attempts(client, cid, h),
        ("POST", f"{ADMIN}/seasons/{{season_id}}/close"): lambda: client.post(
            f"{ADMIN}/seasons/{world.life.season.id}/close",
            json={"reason": "試跑封季", "accepted_exceptions": []},
            headers={**world.admin_headers, **_key()},
        ),
    }
    for route in sorted(EXPECTED_WRITE_ROUTES - {("POST", f"{ADMIN}/jobs/{{job_id}}/retry")}):
        resp = calls[route]()
        if route[1].startswith(f"{LIFE}/characters"):
            # admin 沒有綁定球員：別人的角色一律 404；建立角色時是 403（未綁定）
            assert resp.status_code in (403, 404, 422), (route, resp.status_code, resp.text)
        else:
            assert resp.status_code < 500, (route, resp.text)
        assert _rows(db_session) == before, route
    # BL13a & BL14a：玩家的挑戰、徽章與年度報告，admin 也讀不到（與其他本人端點相同的 404）
    for path in (
        f"{LIFE}/characters/{cid}/challenge",
        f"{LIFE}/characters/{cid}/badges",
        f"{LIFE}/characters/{cid}/summary",
    ):
        resp = client.get(path, headers=world.admin_headers)
        assert resp.status_code == 404, (path, resp.text)
        assert resp.json()["code"] == "not_found"
        assert resp.headers["cache-control"] == "private, no-store"
    # 對照：玩家本人讀得到，表示 404 不是端點本身壞掉
    player_h = auth_headers(world.player_user)
    for path in (f"{LIFE}/characters/{cid}/challenge", f"{LIFE}/characters/{cid}/badges"):
        assert client.get(path, headers=player_h).status_code == 200, path
    assert _rows(db_session) == before
    # 重排只改那一筆工作的排程欄位，不動角色與其他結算表。
    assert _retry(client, world.admin_headers, job.id).status_code == 202
    after = _rows(db_session)
    assert {t: v for t, v in after.items() if t != "life_jobs"} == {t: v for t, v in before.items() if t != "life_jobs"}


def _admin_challenge_attempts(client, cid: int, headers: dict[str, str]):
    """admin 替玩家選擇、改選、略過挑戰：每一次都要 404（not_found），且不帶出任何挑戰內容。"""
    last = None
    for target in ("hit", "walk", None):  # 選擇 → 改選 → 略過
        last = client.put(f"{LIFE}/characters/{cid}/challenge", json={"target_code": target},
                          headers={**headers, **_key()})
        assert last.status_code == 404, (target, last.text)
        assert last.json()["code"] == "not_found", last.text
        assert last.headers["cache-control"] == "private, no-store"
    return last


# --- 驗收 3、4：工作列表與重排 -----------------------------------------------------------


def test_jobs_list_filters_by_state_and_pages_with_cursor(client, db_session, world) -> None:
    for state in ("failed", "needs_review", "done", "pending", "failed"):
        world.add_job(state, data_version=len(state), event_type="reconcile" if state == "done" else "character_replay",
                      character_id=None if state == "done" else world.character.id)
    db_session.commit()
    h = world.admin_headers
    failed = client.get(JOBS, params={"state": "failed"}, headers=h).json()
    assert [j["state"] for j in failed["items"]] == ["failed", "failed"]
    assert all(j["retryable"] for j in failed["items"])
    ids, cursor = [], None
    while True:
        page = client.get(JOBS, params={"limit": 2, **({"cursor": cursor} if cursor else {})}, headers=h).json()
        ids += [j["id"] for j in page["items"]]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert ids == sorted(ids, reverse=True) and len(ids) == len(set(ids)) == 5
    assert client.get(JOBS, params={"state": "bogus"}, headers=h).status_code == 422
    assert client.get(JOBS, params={"cursor": "abc"}, headers=h).status_code == 422
    assert client.get(JOBS, params={"limit": 51}, headers=h).status_code == 422


@pytest.mark.parametrize("state", ["pending", "running", "done"])
def test_retry_only_failed_or_needs_review(client, db_session, world, state) -> None:
    job = world.add_job(state)
    db_session.commit()
    resp = _retry(client, world.admin_headers, job.id)
    assert resp.status_code == 409
    assert resp.json()["code"] == "job_not_retryable"
    assert db_session.query(LifeAudit).count() == 0


def test_retry_requires_reason_and_idempotency_key(client, db_session, world) -> None:
    job = world.add_job("failed")
    db_session.commit()
    h = world.admin_headers
    for reason in ("", "   "):
        assert _retry(client, h, job.id, reason=reason).status_code == 422
    resp = client.post(f"{JOBS}/{job.id}/retry", json={"reason": "ok"}, headers=h)
    assert resp.status_code == 422 and resp.json()["code"] == "idempotency_key_required"
    assert client.post(f"{JOBS}/{job.id}/retry", json={}, headers={**h, **_key()}).status_code == 422
    assert db_session.get(LifeJob, job.id).state == "failed"


def test_retry_then_worker_completes_it_with_audit_and_idempotent_replay(client, db_session, world) -> None:
    job = world.add_job("failed", attempts=4, last_error_code="transient_error")
    db_session.commit()
    h = world.admin_headers
    key = _key()
    first = _retry(client, h, job.id, reason="已確認暫時性錯誤", key=key)
    assert first.status_code == 202, first.text
    body = first.json()
    assert (body["job_id"], body["state"], body["attempts"]) == (job.id, "pending", 0)
    db_session.expire_all()
    job = db_session.get(LifeJob, job.id)
    assert (job.state, job.attempts, job.lease_until, job.last_error_code) == ("pending", 0, None, None)
    assert job.next_run_at <= datetime.now(timezone.utc)

    again = _retry(client, h, job.id, reason="已確認暫時性錯誤", key=key)
    assert (again.status_code, again.json()) == (202, body)  # 首次結果
    other_reason = _retry(client, h, job.id, reason="不同的原因", key=key)
    assert (other_reason.status_code, other_reason.json()["code"]) == (409, "idempotency_conflict")
    second_job = world.add_job("needs_review")
    db_session.commit()
    other_job = _retry(client, h, second_job.id, reason="已確認暫時性錯誤", key=key)
    assert (other_job.status_code, other_job.json()["code"]) == (409, "idempotency_conflict")

    audits = db_session.query(LifeAudit).filter(LifeAudit.action == "retry_job").all()
    assert len(audits) == 1
    audit = audits[0]
    assert (audit.actor_id, audit.entity, audit.entity_id, audit.reason) == (
        world.life.admin.id, "life_job", job.id, "已確認暫時性錯誤")
    assert audit.before["state"] == "failed" and audit.after["state"] == "pending"
    assert audit.after["idempotency_key_sha256"] == hashlib.sha256(key["Idempotency-Key"].encode()).hexdigest()

    summary = _settle(db_session)  # 真正的掃描程序函式跑一輪
    assert any(r.job_id == job.id and r.outcome == "done" for r in summary.results)
    db_session.expire_all()
    assert db_session.get(LifeJob, job.id).state == "done"
    assert db_session.get(LifeCharacterState, world.character.id) is not None


def test_retry_busy_returns_503_with_retry_after(client, db_session, world, db_engine, monkeypatch) -> None:
    job = world.add_job("failed")
    db_session.commit()
    monkeypatch.setattr(life_admin, "RETRY_LOCK_TIMEOUT_MS", 200)
    key = _key()
    digest = hashlib.sha256(key["Idempotency-Key"].encode()).hexdigest()
    with db_engine.connect() as other:
        other.execute(text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"),
                      {"k": f"life_admin_retry:{world.league_id}:{world.life.admin.id}:{digest}"})
        try:
            resp = _retry(client, world.admin_headers, job.id, key=key)
        finally:
            other.execute(text("SELECT pg_advisory_unlock_all()"))
    assert resp.status_code == 503
    assert (resp.json()["code"], resp.headers["retry-after"]) == ("busy", "5")
    assert resp.headers["cache-control"] == "private, no-store"
    db_session.expire_all()
    assert db_session.get(LifeJob, job.id).state == "failed"


# --- 驗收 5、6：規則集版本與「已儲存、尚未生效」 ---------------------------------------------


def test_capability_change_is_pending_until_a_version_is_created(client, db_session, world) -> None:
    h = world.admin_headers
    v1 = create_ruleset_version(db_session, world.league_id, params={"p": 1}, effective_at=_ago(days=1))
    db_session.commit()
    assert client.get(OVERVIEW, headers=h).json()["settings_pending"] is False

    resp = client.put(SETTINGS, json={"capabilities": {"batting_sacrifices": "complete"}}, headers=h)
    assert resp.status_code == 200
    put_body = resp.json()  # 設計 §10.5：PUT 的回應直接帶「已儲存但尚未生效」，既有欄位不變
    assert put_body["settings_pending"] is True
    assert put_body["pending_changes"] == [
        {"key": "capabilities.batting_sacrifices", "before": "undetermined", "after": "complete"}]
    assert {"league_id", "enabled", "timezone", "capabilities", "capability_overrides", "pilot_allowed",
            "updated_at", "updated_by"} <= put_body.keys()
    assert put_body["capabilities"]["batting_sacrifices"] == "complete"
    assert resp.headers["cache-control"] == "private, no-store"
    assert db_session.query(LifeRuleset).filter_by(league_id=world.league_id).count() == 1  # 不自動建立
    overview = client.get(OVERVIEW, headers=h).json()
    assert overview["settings_pending"] is True
    assert overview["pending_changes"] == [
        {"key": "capabilities.batting_sacrifices", "before": "undetermined", "after": "complete"}]
    assert "settings_pending" in overview["warnings"]
    assert overview["ruleset"]["version"] == 1
    listed = client.get(RULESETS, headers=h).json()
    assert listed["settings_pending"] is True and [r["version"] for r in listed["items"]] == [1]

    assert client.post(RULESETS, json={"reason": " "}, headers=h).status_code == 422
    created = client.post(RULESETS, json={"reason": "聯盟確認犧牲打完整記錄"}, headers=h)
    assert created.status_code == 201, created.text
    body = created.json()
    assert (body["version"], body["is_current"], body["created_by_you"]) == (2, True, True)
    assert body["capability_changes"] == overview["pending_changes"]
    effective_at = datetime.fromisoformat(body["effective_at"])
    assert abs((effective_at - datetime.now(timezone.utc)).total_seconds()) < 30  # 生效時間是當下
    v2 = db_session.query(LifeRuleset).filter_by(league_id=world.league_id, version=2).one()
    assert v2.params == v1.params  # 參數沿用；M1 不開放編輯
    assert v2.capabilities["batting_sacrifices"] == "complete"

    overview = client.get(OVERVIEW, headers=h).json()
    assert (overview["settings_pending"], overview["ruleset"]["version"]) == (False, 2)
    same = client.put(SETTINGS, json={"capabilities": {"batting_sacrifices": "complete"}}, headers=h).json()
    assert (same["settings_pending"], same["pending_changes"]) == (False, [])  # 沒有變更的 PUT 也回提示欄位
    listed = client.get(RULESETS, headers=h).json()["items"]
    assert [(r["version"], r["is_current"]) for r in listed] == [(2, True), (1, False)]

    audit = db_session.query(LifeAudit).filter_by(action="create_ruleset_version").one()
    assert (audit.actor_id, audit.entity_id, audit.reason) == (world.life.admin.id, v2.id, "聯盟確認犧牲打完整記錄")
    assert audit.after["changes"] == overview_changes(body)


def test_put_settings_before_any_version_is_not_pending(client, db_session, world) -> None:
    # 還沒有任何版本：第一次結算會以當時的設定建立第 1 版，所以沒有「尚未生效」可言
    body = client.put(SETTINGS, json={"capabilities": {"batting_rbi": "complete"}}, headers=world.admin_headers).json()
    assert (body["settings_pending"], body["pending_changes"]) == (False, [])
    assert db_session.query(LifeRuleset).filter_by(league_id=world.league_id).count() == 0


def test_timezone_is_locked_once_the_league_has_a_version(client, db_session, world) -> None:
    """設計 §11.7：有規則集版本後不可再改時區（409 timezone_locked）；送相同時區不算修改；沒有版本時可改。"""
    h = world.admin_headers
    overview = client.get(OVERVIEW, headers=h).json()
    assert (overview["timezone"], overview["timezone_locked"]) == ("Asia/Taipei", False)
    assert client.put(SETTINGS, json={"timezone": "Asia/Tokyo"}, headers=h).status_code == 200  # 沒有版本：可改

    create_ruleset_version(db_session, world.league_id, params={"p": 1}, effective_at=_ago(days=1))
    db_session.commit()
    overview = client.get(OVERVIEW, headers=h).json()
    assert (overview["timezone"], overview["timezone_locked"]) == ("Asia/Tokyo", True)
    audits = db_session.query(LifeAudit).filter_by(league_id=world.league_id).count()

    resp = client.put(SETTINGS, json={"timezone": "Asia/Taipei", "enabled": False}, headers=h)
    assert (resp.status_code, resp.json()["code"]) == (409, "timezone_locked")
    assert "時區" in resp.json()["detail"]
    assert resp.headers["cache-control"] == "private, no-store"
    db_session.expire_all()
    got = client.get(SETTINGS, headers=h).json()
    assert (got["timezone"], got["enabled"]) == ("Asia/Tokyo", True)  # 整筆不寫入
    assert db_session.query(LifeAudit).filter_by(league_id=world.league_id).count() == audits

    same = client.put(SETTINGS, json={"timezone": "Asia/Tokyo", "enabled": False}, headers=h)  # 相同時區不算修改
    assert same.status_code == 200 and (same.json()["timezone"], same.json()["enabled"]) == ("Asia/Tokyo", False)
    assert client.put(SETTINGS, json={"capabilities": {"batting_rbi": "complete"}}, headers=h).status_code == 200


@pytest.mark.parametrize("key", ["season_frozen_dates", "game_available_roster"])
def test_m1_unsupported_capabilities_cannot_be_set_complete(client, db_session, world, key) -> None:
    h = world.admin_headers
    resp = client.put(SETTINGS, json={"capabilities": {key: "complete", "batting_rbi": "complete"}}, headers=h)
    assert (resp.status_code, resp.json()["code"]) == (422, "capability_unsupported")
    assert key in resp.json()["detail"] and "M1 尚未支援" in resp.json()["detail"]
    assert resp.headers["cache-control"] == "private, no-store"
    db_session.expire_all()
    assert client.get(SETTINGS, headers=h).json()["capabilities"]["batting_rbi"] != "complete"  # 整筆不寫入
    assert db_session.query(LifeAudit).filter_by(league_id=world.league_id).count() == 0
    for value in ("not_recorded", "undetermined"):  # 其他值照常接受
        assert client.put(SETTINGS, json={"capabilities": {key: value}}, headers=h).status_code == 200


def overview_changes(body: dict) -> list[dict]:
    return body["capability_changes"] + body["param_changes"]


def test_same_content_as_current_version_is_409_and_creates_nothing(client, db_session, world) -> None:
    create_ruleset_version(db_session, world.league_id, params={"p": 1}, effective_at=_ago(days=1))
    db_session.commit()
    resp = client.post(RULESETS, json={"reason": "沒有變更"}, headers=world.admin_headers)
    assert (resp.status_code, resp.json()["code"]) == (409, "ruleset_unchanged")
    assert db_session.query(LifeRuleset).filter_by(league_id=world.league_id).count() == 1
    assert db_session.query(LifeAudit).count() == 0


def test_first_version_can_be_created_when_league_has_none(client, db_session, world) -> None:
    resp = client.post(RULESETS, json={"reason": "建立第一版"}, headers=world.admin_headers)
    assert resp.status_code == 201
    v1 = db_session.query(LifeRuleset).filter_by(league_id=world.league_id).one()
    assert v1.version == 1 and v1.params  # R1 預設參數
    assert client.post(RULESETS, json={"reason": "再一次"}, headers=world.admin_headers).status_code == 409


def test_ruleset_lock_timeout_is_503_busy(client, db_session, world, db_engine, monkeypatch) -> None:
    monkeypatch.setattr(life_admin, "RULESET_LOCK_TIMEOUT_MS", 200)
    with db_engine.connect() as other:  # 模擬掃描程序第一次結算時持有同一把鎖
        other.execute(text("SELECT pg_advisory_lock(hashtextextended(:k, 0))"),
                      {"k": f"life_rulesets:{world.league_id}:R1"})
        try:
            resp = client.post(RULESETS, json={"reason": "r"}, headers=world.admin_headers)
        finally:
            other.execute(text("SELECT pg_advisory_unlock_all()"))
    assert resp.status_code == 503
    assert (resp.json()["code"], resp.headers["retry-after"]) == ("busy", "5")
    assert db_session.query(LifeRuleset).filter_by(league_id=world.league_id).count() == 0


def test_concurrent_version_created_while_waiting_for_the_lock_is_never_500(
    client, db_engine, monkeypatch, life_on,
) -> None:
    """審查 1 必修 1：請求 A 進來時，另一方（別的管理員或掃描程序第一次結算）正持有同一把鎖，
    並在 A 之後才取時間、建立版本後提交。A 取得鎖後只能得到 201 或 409，不可 500。"""
    from app.core.security import create_access_token
    from app.life.access import league_capabilities
    from app.life.r1_params import DEFAULT_R1_PARAMS
    from app.services.memberships import add_membership
    from sqlalchemy.orm import Session
    from tests.life_helpers import committed_league

    with committed_league(db_engine, "RsRace", admins=1) as (league_id, (admin_id,)):
        add_pilot_leagues(monkeypatch, league_id)
        with Session(bind=db_engine) as s:
            add_membership(s, admin_id, league_id, "admin")
            s.commit()
        try:
            headers = {"Authorization": f"Bearer {create_access_token(user_id=admin_id, role='admin', league_id=league_id, token_version=0)}"}
            results: list = []
            with Session(bind=db_engine) as other:
                other.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
                              {"k": f"life_rulesets:{league_id}:R1"})
                thread = threading.Thread(target=lambda: results.append(
                    client.post(RULESETS, json={"reason": "並發建版"}, headers=headers)))
                thread.start()
                time.sleep(0.5)  # A 已在等鎖；舊寫法此時已取好「現在時間」
                other.add(LifeRuleset(
                    league_id=league_id, code="R1", version=1, params=DEFAULT_R1_PARAMS.to_json_dict(),
                    capabilities=league_capabilities(None).to_dict(), effective_at=datetime.now(timezone.utc),
                ))
                other.commit()  # 釋放鎖：A 接著取得鎖
                thread.join(timeout=30)
            resp = results[0]
            assert resp.status_code in (201, 409), resp.text
            assert resp.status_code == 409 and resp.json()["code"] == "ruleset_unchanged"  # 能力與參數都與第 1 版相同
            assert resp.headers["cache-control"] == "private, no-store"
            with db_engine.connect() as conn:
                assert conn.execute(text("SELECT count(*) FROM life_rulesets WHERE league_id = :l"),
                                    {"l": league_id}).scalar_one() == 1
        finally:
            with db_engine.begin() as conn:
                conn.execute(text("DELETE FROM league_memberships WHERE league_id = :l"), {"l": league_id})


def test_ruleset_value_error_is_an_explicit_409_not_500(client, db_session, world, monkeypatch) -> None:
    def refuse(*_args, **_kwargs):
        raise ValueError("new ruleset effective_at cannot be earlier than the latest version")

    monkeypatch.setattr(life_admin, "create_ruleset_version", refuse)
    resp = client.post(RULESETS, json={"reason": "r"}, headers=world.admin_headers)
    assert (resp.status_code, resp.json()["code"]) == (409, "ruleset_conflict")
    assert resp.headers["cache-control"] == "private, no-store"
    assert db_session.query(LifeAudit).filter_by(action="create_ruleset_version").count() == 0


def test_no_endpoint_edits_or_deletes_versions_or_audit() -> None:
    for method, path in _life_write_routes():
        if "rulesets" in path or "audit" in path:
            assert (method, path) == ("POST", RULESETS), (method, path)
    paths = {p for _m, p in _life_routes()}
    assert not [p for p in paths if p.startswith((f"{RULESETS}/", f"{AUDIT}/"))]


def test_league_switch_off_and_back_on_per_league(client, db_session, monkeypatch, life_on) -> None:
    a = World(db_session, monkeypatch, "AdmA")
    b = World(db_session, monkeypatch, "AdmB")
    db_session.commit()
    _settle(db_session)
    for w in (a, b):
        assert db_session.query(LifeGameResult).filter_by(league_id=w.league_id).count() == 1

    assert client.put(SETTINGS, json={"enabled": False}, headers=a.admin_headers).json()["enabled"] is False
    a2, b2 = a.add_final_game(date(2026, 4, 8)), b.add_final_game(date(2026, 4, 8))
    db_session.commit()
    player_a = auth_headers(a.player_user)
    assert client.get(f"{LIFE}/me", headers=player_a).json() == {"enabled": False}
    assert client.get(f"{LIFE}/characters/{a.character.id}/games", headers=player_a).status_code == 404
    assert client.get(f"{LIFE}/me", headers=auth_headers(b.player_user)).json()["enabled"] is True
    assert client.get(OVERVIEW, headers=a.admin_headers).json()["active"] is False

    _settle(db_session)
    assert db_session.query(LifeJob).filter_by(league_id=a.league_id, game_id=a2.id).count() == 0  # 不處理 A
    assert db_session.query(LifeGameResult).filter_by(league_id=a.league_id, game_id=a2.id).count() == 0
    assert db_session.query(LifeGameResult).filter_by(league_id=b.league_id, game_id=b2.id).count() == 1

    assert client.put(SETTINGS, json={"enabled": True}, headers=a.admin_headers).json()["enabled"] is True
    _settle(db_session)  # 恢復後自動補上停用期間定稿的比賽
    assert db_session.query(LifeGameResult).filter_by(league_id=a.league_id, game_id=a2.id).count() == 1
    assert client.get(f"{LIFE}/me", headers=player_a).json()["enabled"] is True
    actions = [(r.before["enabled"], r.after["enabled"]) for r in db_session.query(LifeAudit)
               .filter_by(league_id=a.league_id, action="update_settings").order_by(LifeAudit.id)]
    assert actions == [(True, False), (False, True)]


# --- 設計 §10.5：結算程序可能沒有在執行 -----------------------------------------------


def _scan_warning(client, headers: dict[str, str]) -> tuple[bool, int]:
    body = client.get(OVERVIEW, headers=headers).json()
    return "scan_possibly_stopped" in body["warnings"], body["unscanned_final_games"]


def _enabled_long_ago(db, league_id: int) -> None:
    db.execute(text("UPDATE life_league_settings SET updated_at = :t WHERE league_id = :l"),
               {"t": _ago(hours=3), "l": league_id})


def _turned_on_minutes_ago(db, league_id: int, minutes: int) -> None:
    db.execute(text(
        "UPDATE life_audit SET occurred_at = :t WHERE league_id = :l AND action = 'update_settings' "
        "AND after->>'enabled' = 'true' AND coalesce(before->>'enabled', 'false') <> 'true'"
    ), {"t": _ago(minutes=minutes), "l": league_id})


def test_unscanned_final_game_over_10_minutes_warns_until_scanned(client, db_session, world) -> None:
    game = world.games[0]
    _enabled_long_ago(db_session, world.league_id)
    game.finalized_at = _ago(minutes=9)
    db_session.commit()
    assert _scan_warning(client, world.admin_headers) == (False, 0)  # 還沒超過 10 分鐘

    game.finalized_at = _ago(minutes=11)
    db_session.commit()
    assert _scan_warning(client, world.admin_headers) == (True, 1)
    _settle(db_session)
    assert _scan_warning(client, world.admin_headers) == (False, 0)  # 掃描過（有 life_game_sources 紀錄）就不提醒

    # 改判後再定稿（data_version 遞增）：最新的版本還沒被掃描，又會提醒
    game.data_version = 2
    game.finalized_at = _ago(minutes=12)
    db_session.commit()
    assert _scan_warning(client, world.admin_headers) == (True, 1)
    _scan_only(db_session)
    assert _scan_warning(client, world.admin_headers) == (False, 0)  # 已建立工作（尚未處理）也算掃描過，交給「最老待辦」提醒


def _scan_only(db) -> None:
    from app.life.settlement import scan_pending_work

    scan_pending_work(db)
    db.commit()


def test_games_finalized_while_league_disabled_do_not_warn_on_restore(client, db_session, monkeypatch, life_on) -> None:
    w = World(db_session, monkeypatch, "AdmScan")
    db_session.commit()
    _settle(db_session)
    h = w.admin_headers
    assert client.put(SETTINGS, json={"enabled": False}, headers=h).status_code == 200
    late = w.add_final_game(date(2026, 4, 9))
    late.finalized_at = _ago(hours=2)
    db_session.commit()
    assert _scan_warning(client, h) == (False, 0)  # 停用中：不判斷

    assert client.put(SETTINGS, json={"enabled": True}, headers=h).status_code == 200
    assert _scan_warning(client, h) == (False, 0)  # 剛恢復：停用期間累積的比賽不算逾時
    _turned_on_minutes_ago(db_session, w.league_id, 11)
    db_session.commit()
    assert _scan_warning(client, h) == (True, 1)  # 恢復 10 分鐘後仍沒有掃描：結算程序可能沒有在執行
    _settle(db_session)
    assert _scan_warning(client, h) == (False, 0)


def test_newly_opened_league_without_characters(client, db_session, monkeypatch, life_on) -> None:
    life = make_life_league(db_session, "AdmFresh")
    add_pilot_leagues(monkeypatch, life.league.id)
    opponent = Team(league_id=life.league.id, name="合成新開對手隊")
    db_session.add(opponent)
    db_session.flush()
    old = Game(
        league_id=life.league.id, season_id=life.season.id, game_date=date(2026, 3, 20),
        home_team_id=life.team.id, away_team_id=opponent.id, status="final", data_version=1,
        code="FRESH-1", finalized_at=_ago(days=30),
    )
    db_session.add(old)
    db_session.commit()
    h = auth_headers(life.admin)
    assert _scan_warning(client, h) == (False, 0)  # 還沒開啟：不判斷
    assert client.put(SETTINGS, json={"enabled": True}, headers=h).status_code == 200
    body = client.get(OVERVIEW, headers=h).json()
    assert (body["active"], body["active_characters"], body["unscanned_final_games"]) == (True, 0, 0)
    assert body["warnings"] == []  # 剛開放：開放前的舊比賽不會立刻提醒

    _turned_on_minutes_ago(db_session, life.league.id, 11)
    db_session.commit()
    assert _scan_warning(client, h) == (True, 1)  # 沒有角色也一樣：掃描程序仍會掃比賽
    _settle(db_session)
    body = client.get(OVERVIEW, headers=h).json()
    assert (body["unscanned_final_games"], body["warnings"]) == (0, [])
    assert body["queue"]["jobs_by_state"]["failed"] == 0


# --- 驗收 7：規則試算 ------------------------------------------------------------------


def test_trial_compares_effective_version_with_draft_settings(client, db_session, world) -> None:
    create_ruleset_version(db_session, world.league_id, params=None, effective_at=_ago(days=1))
    db_session.commit()
    h = world.admin_headers
    client.put(SETTINGS, json={"capabilities": {"batting_sacrifices": "complete"}}, headers=h)
    # 版本 1 存的 params 是空的：試算用 R1 預設參數。
    body = client.post(TRIAL, json=SPEC_TRIAL, headers=h).json()
    eff = {a["code"]: a for a in body["effective"]["attributes"]}
    draft = {a["code"]: a for a in body["draft"]["attributes"]}
    assert body["effective"]["ruleset_version"] == 1 and body["draft"]["ruleset_version"] is None
    # 規格算例：犧牲打記錄完整時 CON 42.00 → 45.51（+3.51）；生效版本未記錄犧牲打時 +2.47。
    assert (draft["CON"]["before"], draft["CON"]["delta"], draft["CON"]["after"]) == ("42.00", "3.51", "45.51")
    assert eff["CON"]["delta"] == "2.47" and "sacrifice" in eff["CON"]["skipped_events"]
    assert "CON" in body["differs"] and "STA" in body["differs"] and "POW" not in body["differs"]


def test_trial_is_pure_computation(client, db_session, world) -> None:
    _settle(db_session)
    db_session.commit()
    before = _rows(db_session)
    statements: list[str] = []

    def capture(_conn, _cursor, statement, *_args) -> None:
        statements.append(statement.lower())

    engine = db_session.get_bind().engine
    event.listen(engine, "before_cursor_execute", capture)
    try:
        resp = client.post(TRIAL, json={**SPEC_TRIAL, "initial_attributes": None}, headers=world.admin_headers)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert resp.status_code == 200
    assert statements, "沒有攔到查詢"
    for sql in statements:
        assert not any(t in sql for t in SETTLEMENT_TABLES), sql
        assert not sql.lstrip().startswith(("insert", "update", "delete")), sql
    assert _rows(db_session) == before
    assert resp.json()["initial_attributes"] == {k: 40 for k in SPEC_ATTRS}


@pytest.mark.parametrize("patch", [
    {"batting": {"pa": 3, "ab": 3, "h": 4}},  # 安打多於打數
    {"batting": {"pa": 2, "ab": 3}},  # 打數多於打席
    {"batting": {"pa": 100}},  # 超過上限
    {"batting": {"pa": 1, "position_codes": ["ZZ"]}},
    {"batting": {"pa": 1, "position_codes": ["LF"] * 6}},
    {"pitching": {"outs": 61}},
    {"pitching": {"outs": 3, "r": 1, "er": 2}},
    {"batting": {"pa": 0}},  # 沒有出賽
    {"initial_attributes": {"POW": 30}},  # 缺項
    {"initial_attributes": {k: 100 for k in SPEC_ATTRS}},
    {"lineage": "bogus"},
    {"team_result": "draw"},
    {"extra": 1},
])
def test_trial_validates_input(client, world, patch) -> None:
    body = {**SPEC_TRIAL, **patch}
    resp = client.post(TRIAL, json=body, headers=world.admin_headers)
    assert resp.status_code == 422, (patch, resp.text)


# --- 驗收 8：稽核 ---------------------------------------------------------------------


def test_audit_lists_every_admin_action_newest_first_with_cursor(client, db_session, world) -> None:
    h = world.admin_headers
    client.put(SETTINGS, json={"enabled": False}, headers=h)
    client.put(SETTINGS, json={"enabled": True, "capabilities": {"batting_rbi": "complete"}}, headers=h)
    client.post(RULESETS, json={"reason": "打點已確認完整記錄"}, headers=h)
    job = world.add_job("failed")
    db_session.commit()
    _retry(client, h, job.id, reason="重新排入")

    items, cursor = [], None
    while True:
        page = client.get(AUDIT, params={"limit": 2, **({"cursor": cursor} if cursor else {})}, headers=h).json()
        items += page["items"]
        cursor = page["next_cursor"]
        if cursor is None:
            break
    assert [i["action"] for i in items] == [
        "retry_job", "create_ruleset_version", "update_settings", "update_settings"]
    assert all(i["actor_id"] == world.life.admin.id and i["actor_is_you"] for i in items)
    retry, version, caps, off = items
    assert retry["reason"] == "重新排入" and {"key": "state", "before": "failed", "after": "pending"} in retry["changes"]
    assert version["reason"] == "打點已確認完整記錄"
    assert {"key": "version", "before": None, "after": "1"} in version["changes"]  # 第 1 版沒有前一版
    assert not [c for c in version["changes"] if c["key"].startswith("capabilities.")]
    assert {"key": "enabled", "before": "false", "after": "true"} in caps["changes"]
    assert {"key": "capabilities.batting_rbi", "before": "undetermined", "after": "complete"} in caps["changes"]
    assert off["changes"] == [{"key": "enabled", "before": "true", "after": "false"}]
    assert [datetime.fromisoformat(i["occurred_at"]) for i in items] == sorted(
        (datetime.fromisoformat(i["occurred_at"]) for i in items), reverse=True)


def test_audit_table_cannot_be_changed_through_the_api() -> None:
    for method, path in _life_write_routes():
        assert "audit" not in path, (method, path)


# --- 驗收 9：監測 ---------------------------------------------------------------------


def _summary(results: list[JobExecutionResult], scan: ScanSummary | None = None) -> WorkerCycleSummary:
    return WorkerCycleSummary(
        global_enabled=True,
        scan=scan if scan is not None else ScanSummary((1,), 0, 0, 0),
        results=tuple(results),
    )


def test_cycle_log_levels_and_warning_conditions() -> None:
    quiet = life_admin.QueueMetricsOut(jobs_by_state={}, oldest_pending_wait_seconds=30, last_job_finished_at=None)
    level, rec = life_admin.cycle_log_record(_summary([JobExecutionResult(1, "game_changed", "done")]), quiet)
    assert level == logging.INFO and rec["warnings"] == [] and rec["processed"] == 1 and rec["failed"] == 0
    slow = quiet.model_copy(update={"oldest_pending_wait_seconds": 601})
    assert life_admin.cycle_log_record(_summary([]), slow)[1]["warnings"] == ["oldest_pending_over_threshold"]
    failed = [JobExecutionResult(2, "character_replay", "failed", error_code="transient_error"),
              JobExecutionResult(3, "character_replay", "needs_review", error_code="character_data_incomplete")]
    level, rec = life_admin.cycle_log_record(_summary(failed), quiet)
    assert level == logging.WARNING and rec["warnings"] == ["terminal_failure"] and rec["failed"] == 2
    assert rec["error_codes"] == {"character_data_incomplete": 1, "transient_error": 1}
    stale = [JobExecutionResult(4, "game_changed", "discarded_stale")]
    assert life_admin.cycle_log_record(_summary(stale), quiet)[1]["warnings"] == ["version_mismatch"]
    aborted = WorkerCycleSummary(global_enabled=True, scan=None, results=())
    assert life_admin.cycle_log_record(aborted, None)[1]["warnings"] == ["scan_aborted"]


def test_worker_log_matches_overview_and_has_no_private_content(client, db_session, world, caplog) -> None:
    summary = _settle(db_session)
    world.add_job("pending", next_run_at=_ago(minutes=20), attempts=0, last_error_code=None, data_version=9)
    world.add_job("failed")
    db_session.commit()

    @contextmanager
    def same_session():
        yield db_session

    caplog.set_level(logging.INFO, logger="app.life.worker")
    life_admin.log_worker_cycle(summary, same_session)
    records = [r for r in caplog.records if r.getMessage().startswith("life_worker_cycle ")]
    assert len(records) == 1 and records[0].levelno == logging.WARNING
    logged = json.loads(records[0].getMessage().removeprefix("life_worker_cycle "))
    overview = client.get(OVERVIEW, headers=world.admin_headers).json()
    assert logged["jobs_by_state"] == overview["queue"]["jobs_by_state"]
    assert abs(logged["oldest_pending_wait_seconds"] - overview["queue"]["oldest_pending_wait_seconds"]) <= 5
    assert logged["oldest_pending_wait_seconds"] > 600
    assert "oldest_pending_over_threshold" in logged["warnings"]
    assert "oldest_pending_over_threshold" in overview["warnings"] and "jobs_failed" in overview["warnings"]
    text_out = records[0].getMessage()
    assert world.player.name not in text_out
    state = db_session.get(LifeCharacterState, world.character.id)
    for value in state.current_attributes.values():
        assert f'"{value}"' not in text_out
    assert set(logged) == {"leagues", "scan_completed", "enqueued", "processed", "failed", "outcomes",
                           "error_codes", "oldest_pending_wait_seconds", "jobs_by_state", "warnings"}


def test_overview_counts_and_last_finished_time(client, db_session, world) -> None:
    h = world.admin_headers
    empty = client.get(OVERVIEW, headers=h).json()
    assert empty["queue"]["last_job_finished_at"] is None and empty["active_characters"] == 1
    _settle(db_session)
    db_session.commit()
    body = client.get(OVERVIEW, headers=h).json()
    done = db_session.query(LifeJob).filter_by(league_id=world.league_id, state="done").count()
    assert done >= 1 and body["queue"]["jobs_by_state"]["done"] == done
    assert body["queue"]["last_job_finished_at"] is not None
    assert body["queue"]["oldest_pending_wait_seconds"] is None and body["warnings"] == []


def test_worker_main_writes_the_cycle_log(monkeypatch, caplog, life_on) -> None:
    monkeypatch.setattr(life_worker, "run_worker_once", lambda: _summary([]))
    caplog.set_level(logging.INFO, logger="app.life.worker")
    assert life_worker.main(["--once"]) == 0
    assert any(r.getMessage().startswith("life_worker_cycle ") for r in caplog.records)



@pytest.mark.parametrize("broken", ["logger.log", "cycle_log_record"])
def test_log_failure_never_breaks_the_worker(monkeypatch, life_on, broken) -> None:
    """審查 1 必修 2：組日誌或寫日誌失敗時，log_worker_cycle 正常返回，--once 仍回 0，循環模式也不結束。"""
    from app.db.session import SessionLocal

    def boom(*_args, **_kwargs):
        raise OSError("disk full")

    if broken == "logger.log":
        monkeypatch.setattr(life_admin.logger, "log", boom)
    else:
        monkeypatch.setattr(life_admin, "cycle_log_record", boom)

    assert life_admin.log_worker_cycle(_summary([]), SessionLocal) is None
    monkeypatch.setattr(life_worker, "run_worker_once", lambda: _summary([]))
    assert life_worker.main(["--once"]) == 0

    # 循環模式：日誌每輪都失敗，仍跑滿三輪，之後才因全域開關關閉而正常結束
    calls = {"n": 0}
    real_settings = life_worker.get_settings()

    class Settings:
        LIFE_WORKER_POLL_SECONDS = 1

        @property
        def LIFE_ENABLED(self) -> bool:  # noqa: N802
            return calls["n"] < 3

    def run_once():
        calls["n"] += 1
        return _summary([])

    assert real_settings.LIFE_ENABLED is True
    monkeypatch.setattr(life_worker, "get_settings", lambda: Settings())
    monkeypatch.setattr(life_worker, "run_worker_once", run_once)
    monkeypatch.setattr(life_worker.time, "sleep", lambda _s: None)
    monkeypatch.setattr(life_worker.signal, "signal", lambda *_a: None)
    assert life_worker.main([]) == 0
    assert calls["n"] == 3
