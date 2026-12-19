"""T31 / SPEC §9: report image pre-generated in the background on finalize,
and a process-wide render lock. Playwright is always mocked here — the real
Chromium path is covered by test_report_image.py and test_golden_dataset.py.
"""
import logging
import threading
import time

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.models import Game, ReportImage
from app.services import report_image, report_render
from app.services.report_image import generate_report_image_job as _real_job
from app.services.report_template import TEMPLATE_VERSION
from tests.conftest import auth_headers
from tests.rtba_sample import build_rtba_game, finalize_rtba_game

FAKE_PNG = b"\x89PNG\r\n\x1a\nfake"


class FakeStorage:
    def __init__(self) -> None:
        self.saved: list[str] = []
        self.deleted: list[str] = []
        self.fail_save = False

    def save(self, *, filename: str, content: bytes, content_type: str) -> str:
        if self.fail_save:
            raise RuntimeError("storage down")
        url = f"/media/fake-{len(self.saved)}.png"
        self.saved.append(url)
        return url

    def delete(self, url: str) -> None:
        self.deleted.append(url)


class Renders:
    """Stands in for report_render._render, so render_html_to_png's lock still applies."""

    def __init__(self) -> None:
        self.count = 0
        self.fail = False

    def __call__(self, _html: str) -> bytes:
        self.count += 1
        if self.fail:
            raise RuntimeError("chromium crashed")
        return FAKE_PNG


@pytest.fixture
def renders(monkeypatch) -> Renders:
    fake = Renders()
    monkeypatch.setattr(report_render, "_render", fake)
    return fake


@pytest.fixture
def storage(monkeypatch) -> FakeStorage:
    fake = FakeStorage()
    monkeypatch.setattr(report_image, "get_storage_backend", lambda: fake)
    return fake


@pytest.fixture
def job_sessions(db_session, monkeypatch) -> list[dict]:
    """Restore the real background job (conftest disables it) and give it
    sessions on the test's rolled-back connection, recording each one and
    whether it was closed."""
    monkeypatch.setattr(report_image, "generate_report_image_job", _real_job)
    created: list[dict] = []
    connection = db_session.get_bind()

    def _factory() -> Session:
        session = Session(bind=connection, join_transaction_mode="create_savepoint", future=True)
        record = {"session": session, "closed": False}
        original_close = session.close

        def _close() -> None:
            record["closed"] = True
            original_close()

        session.close = _close
        created.append(record)
        return session

    monkeypatch.setattr(report_image, "session_factory", _factory)
    return created


def _image_rows(db_session, game_id: int) -> list[ReportImage]:
    db_session.expire_all()
    return db_session.query(ReportImage).filter(ReportImage.game_id == game_id).all()


def _current_version(client, game_id: int, headers: dict) -> int:
    return client.get(f"/api/v1/games/{game_id}", headers=headers).json()["data_version"]


def _get_image(client, game_id: int, headers: dict):
    return client.get(f"/api/v1/games/{game_id}/report/image", headers=headers)


def _break_home_runs(client, fixture: dict) -> None:
    """Make the finalize checks fail (home batting r != line score), as in test_score_entry."""
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])
    team_id = fixture["home_team"].id
    batting = client.get(f"/api/v1/games/{game_id}/batting?team_id={team_id}", headers=headers).json()
    keys = {
        "lineup_id", "ab", "bb", "hp", "sh", "sf", "r", "h", "b2", "b3", "hr",
        "rbi", "so", "sb", "cs", "gidp", "e",
    }
    lines = [{k: v for k, v in line.items() if k in keys} for line in batting]
    lines[0]["r"] += 1
    resp = client.put(
        f"/api/v1/games/{game_id}/batting/{team_id}",
        json={"lines": lines, "data_version": _current_version(client, game_id, headers)},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text


# --- 1-3: finalize queues the job (and only then) ---

def test_finalize_pregenerates_image(client, db_session, renders, storage, job_sessions) -> None:
    fixture = build_rtba_game(client, db_session, "Pregen")
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])

    body = finalize_rtba_game(client, fixture)
    final_version = body["game"]["data_version"]

    rows = _image_rows(db_session, game_id)
    assert len(rows) == 1
    assert rows[0].data_version == final_version
    assert rows[0].template_version == TEMPLATE_VERSION
    assert rows[0].url
    assert renders.count == 1

    resp = _get_image(client, game_id, headers)
    assert resp.status_code == 200
    assert resp.json()["cached"] is True
    assert resp.json()["url"] == rows[0].url
    assert renders.count == 1


def test_forced_finalize_pregenerates_image(client, db_session, renders, storage, job_sessions) -> None:
    fixture = build_rtba_game(client, db_session, "PregenForce")
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])
    _break_home_runs(client, fixture)

    resp = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": _current_version(client, game_id, headers), "force": True},
        headers={**headers, "Idempotency-Key": f"force-{game_id}"},
    )
    assert resp.status_code == 200
    assert resp.json()["needs_confirmation"] is False
    assert resp.json()["game"]["status"] == "final"

    rows = _image_rows(db_session, game_id)
    assert len(rows) == 1
    assert rows[0].data_version == resp.json()["game"]["data_version"]
    assert renders.count == 1


def test_no_job_when_needs_confirmation(client, db_session, renders, storage, job_sessions) -> None:
    fixture = build_rtba_game(client, db_session, "PregenConfirm")
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])
    _break_home_runs(client, fixture)

    resp = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": _current_version(client, game_id, headers)},
        headers={**headers, "Idempotency-Key": f"confirm-{game_id}"},
    )
    assert resp.status_code == 200
    assert resp.json()["needs_confirmation"] is True
    assert renders.count == 0
    assert job_sessions == []
    assert _image_rows(db_session, game_id) == []


def test_no_job_on_idempotent_replay(client, db_session, renders, storage, job_sessions) -> None:
    fixture = build_rtba_game(client, db_session, "PregenReplay")
    finalize_rtba_game(client, fixture)
    assert renders.count == 1
    assert len(job_sessions) == 1

    # Same Idempotency-Key as finalize_rtba_game -> the replay branch.
    replay = finalize_rtba_game(client, fixture)
    assert replay["game"]["status"] == "final"
    assert renders.count == 1
    assert len(job_sessions) == 1


# --- 4: a failing job never affects finalize ---

def _leaderboard_rows(db_session, season_id: int) -> int:
    return db_session.execute(
        text("SELECT count(*) FROM mv_batting_season WHERE season_id = :sid"), {"sid": season_id},
    ).scalar_one()


@pytest.mark.parametrize("failure", ["render", "storage"])
def test_job_failure_does_not_affect_finalize(
    client, db_session, renders, storage, job_sessions, caplog, monkeypatch, failure,
) -> None:
    fixture = build_rtba_game(client, db_session, f"PregenFail{failure}")
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])
    version_before = fixture["data_version"]
    assert _leaderboard_rows(db_session, fixture["season"].id) == 0
    # conftest's in-process `alembic upgrade` runs logging.config.fileConfig,
    # which disables loggers that already exist; production runs alembic as a
    # separate command, so re-enable this one for the caplog assertion.
    monkeypatch.setattr(report_image.logger, "disabled", False)
    if failure == "render":
        renders.fail = True
    else:
        storage.fail_save = True

    with caplog.at_level(logging.ERROR, logger="app.services.report_image"):
        body = finalize_rtba_game(client, fixture)

    assert body["game"]["status"] == "final"
    assert body["game"]["data_version"] == version_before + 1
    db_session.expire_all()
    game = db_session.get(Game, game_id)
    assert game.status == "final"
    assert game.data_version == version_before + 1
    assert _leaderboard_rows(db_session, fixture["season"].id) > 0
    assert _image_rows(db_session, game_id) == []

    errors = [r for r in caplog.records if r.levelno == logging.ERROR and r.name == "app.services.report_image"]
    assert len(errors) == 1
    assert f"game_id={game_id}" in errors[0].getMessage()

    # The GET endpoint is still the fallback.
    renders.fail = False
    storage.fail_save = False
    resp = _get_image(client, game_id, headers)
    assert resp.status_code == 200
    assert resp.json()["cached"] is False


# --- 5: reopen + re-finalize replaces the image ---

def test_refinalize_replaces_image(client, db_session, renders, storage, job_sessions) -> None:
    fixture = build_rtba_game(client, db_session, "PregenReopen")
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])
    finalize_rtba_game(client, fixture)
    [first] = _image_rows(db_session, game_id)
    first_url, first_version = first.url, first.data_version

    reopen = client.post(
        f"/api/v1/games/{game_id}/reopen",
        json={"reason": "correction", "data_version": _current_version(client, game_id, headers)},
        headers=headers,
    )
    assert reopen.status_code == 200
    refinalize = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": reopen.json()["data_version"]},
        headers={**headers, "Idempotency-Key": f"refinalize-{game_id}"},
    )
    assert refinalize.status_code == 200

    rows = _image_rows(db_session, game_id)
    assert len(rows) == 1
    assert rows[0].data_version == refinalize.json()["game"]["data_version"] != first_version
    assert rows[0].url != first_url
    assert storage.deleted == [first_url]
    assert renders.count == 2


# --- 6: the job uses (and closes) its own session ---

@pytest.mark.parametrize("fail", [False, True])
def test_job_uses_own_session_and_closes_it(
    client, db_session, renders, storage, job_sessions, fail,
) -> None:
    fixture = build_rtba_game(client, db_session, f"PregenSession{int(fail)}")
    renders.fail = fail
    finalize_rtba_game(client, fixture)

    assert len(job_sessions) == 1
    assert job_sessions[0]["session"] is not db_session  # db_session is the request's session here
    assert job_sessions[0]["closed"] is True


# --- 7: the lock serializes concurrent renders ---

def test_render_lock_serializes_concurrent_calls(monkeypatch) -> None:
    active = 0
    max_active = 0
    counter_lock = threading.Lock()

    def _slow_render(html: str) -> bytes:
        nonlocal active, max_active
        with counter_lock:
            active += 1
            max_active = max(max_active, active)
        time.sleep(0.05)
        with counter_lock:
            active -= 1
        return html.encode()

    monkeypatch.setattr(report_render, "_render", _slow_render)
    results: dict[int, bytes] = {}

    def _call(i: int) -> None:
        results[i] = report_render.render_html_to_png(f"page-{i}")

    threads = [threading.Thread(target=_call, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=10)

    assert max_active == 1
    assert results == {i: f"page-{i}".encode() for i in range(6)}


# --- 8: cache hits neither render nor wait for the lock ---

def _final_game_with_image(client, db_session) -> Game:
    fixture = build_rtba_game(client, db_session, "PregenCache")
    finalize_rtba_game(client, fixture)  # background job disabled by conftest here
    game = db_session.get(Game, fixture["game"].id)
    db_session.refresh(game)
    db_session.add(ReportImage(
        league_id=game.league_id, game_id=game.id, variant="template",
        template_version=TEMPLATE_VERSION, data_version=game.data_version, url="/media/cached.png",
    ))
    db_session.commit()
    return game


def test_cache_hit_does_not_render(client, db_session, renders, storage) -> None:
    game = _final_game_with_image(client, db_session)

    row, generated = report_image.ensure_report_image(db_session, game)

    assert generated is False
    assert row.url == "/media/cached.png"
    assert renders.count == 0


def test_cache_hit_does_not_wait_for_lock(client, db_session, renders, storage) -> None:
    game = _final_game_with_image(client, db_session)
    holding = threading.Event()
    release = threading.Event()

    def _hold_lock() -> None:
        with report_render.render_lock:
            holding.set()
            release.wait(timeout=10)

    holder = threading.Thread(target=_hold_lock)
    holder.start()
    try:
        assert holding.wait(timeout=5)
        started = time.monotonic()
        row, generated = report_image.ensure_report_image(db_session, game)
        elapsed = time.monotonic() - started
    finally:
        release.set()
        holder.join(timeout=5)

    assert generated is False
    assert row.url == "/media/cached.png"
    assert elapsed < 1
    assert renders.count == 0


def test_recheck_under_lock_finds_image_rendered_meanwhile(
    client, db_session, renders, storage, monkeypatch,
) -> None:
    fixture = build_rtba_game(client, db_session, "PregenRecheck")
    finalize_rtba_game(client, fixture)
    game = db_session.get(Game, fixture["game"].id)
    db_session.refresh(game)
    assert db_session.query(ReportImage).filter(ReportImage.game_id == game.id).count() == 0

    real_lock = report_render.render_lock

    class _LockThatSomeoneElseRenderedBehind:
        """While "waiting" for the lock, another worker finishes the image."""

        def __enter__(self):
            real_lock.acquire()
            db_session.add(ReportImage(
                league_id=game.league_id, game_id=game.id, variant="template",
                template_version=TEMPLATE_VERSION, data_version=game.data_version,
                url="/media/other-worker.png",
            ))
            db_session.commit()
            db_session.expunge_all()  # the re-check must hit the DB, not the identity map
            return self

        def __exit__(self, *exc):
            real_lock.release()
            return False

    monkeypatch.setattr(report_render, "render_lock", _LockThatSomeoneElseRenderedBehind())

    row, generated = report_image.ensure_report_image(db_session, game)

    assert generated is False
    assert row.url == "/media/other-worker.png"
    assert renders.count == 0
    assert storage.saved == []
