"""T46: what RejectInvalidTextMiddleware cannot see (multipart text fields,
JSON past its 2 MiB cap, UTF-16 JSON) used to reach Postgres and 500. The
fallback handlers turn exactly those driver errors into the middleware's 422
`invalid_characters`; any other DataError / UnicodeEncodeError stays a 500.
Also: GET /games?status=<unknown> is a 422 from parameter validation, not a
failed enum cast."""
import json
import secrets
from contextlib import contextmanager

import psycopg
import pytest
from fastapi import Depends
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import DataError
from sqlalchemy.orm import Session

from app.core.security import create_access_token
from app.db.session import get_db
from app.core.text_validation import is_invalid_text_db_error, is_invalid_text_encode_error
from app.main import app as fastapi_app
from app.models import League, Media, Player, Team, User
from app.services.memberships import add_membership
from tests.conftest import auth_headers, make_league, make_user

INVALID = {"detail": "input contains invalid characters", "code": "invalid_characters"}
OVER_CAP = "x" * (3 * 1024 * 1024)  # past the middleware's 2 MiB inspection cap


def _world(db_session):
    league = make_league(db_session, name="T46 兜底", slug="t46-fallback")
    admin = make_user(db_session, email="admin@t46.test", role="admin", league_id=league.id)
    team = Team(league_id=league.id, name="原隊名")
    db_session.add(team)
    db_session.flush()
    player = Player(league_id=league.id, team_id=team.id, name="球員", number=1)
    db_session.add(player)
    db_session.commit()
    return admin, team, player


def _patch_raw(client, team, admin, body: bytes, **headers):
    return client.patch(
        f"/api/v1/teams/{team.id}", content=body,
        headers={**auth_headers(admin), "Content-Type": "application/json", **headers},
    )


# --- the three paths the middleware lets through ---------------------------

def test_multipart_text_field_with_nul_is_422(client, db_session) -> None:
    admin, _team, player = _world(db_session)
    fields = {"type": (None, "link"), "player_id": (None, str(player.id))}

    bad = client.post("/api/v1/media", files={**fields, "url": (None, "https://x.test/a\x00b")},
                      headers=auth_headers(admin))
    assert bad.status_code == 422, bad.text
    assert bad.json() == INVALID
    db_session.rollback()
    assert db_session.query(Media).filter(Media.player_id == player.id).count() == 0

    ok = client.post("/api/v1/media", files={**fields, "url": (None, "https://x.test/ok")},
                     headers=auth_headers(admin))
    assert ok.status_code == 201, ok.text
    assert ok.json()["url"] == "https://x.test/ok"


@pytest.mark.parametrize("bad_name", ["a\\u0000b", "a\\ud800b"], ids=["nul", "lone-surrogate"])
def test_json_over_the_inspection_cap_with_invalid_chars_is_422(client, db_session, bad_name) -> None:
    admin, team, _player = _world(db_session)
    body = ('{"pad": "' + OVER_CAP + '", "name": "' + bad_name + '"}').encode()
    resp = _patch_raw(client, team, admin, body)
    assert resp.status_code == 422, resp.text[:200]
    assert resp.json() == INVALID
    db_session.rollback()
    db_session.refresh(team)
    assert team.name == "原隊名"


def test_json_over_the_inspection_cap_still_works_when_valid(client, db_session) -> None:
    admin, team, _player = _world(db_session)
    body = json.dumps({"pad": OVER_CAP, "name": "新隊名 ⚾"}).encode()
    resp = _patch_raw(client, team, admin, body)
    assert resp.status_code == 200, resp.text[:200]
    assert resp.json()["name"] == "新隊名 ⚾"


def test_utf16le_json_with_nul_is_422(client, db_session) -> None:
    admin, team, _player = _world(db_session)
    resp = _patch_raw(client, team, admin, '{"name": "a\\u0000b"}'.encode("utf-16-le"))
    assert resp.status_code == 422, resp.text
    assert resp.json() == INVALID
    db_session.rollback()
    db_session.refresh(team)
    assert team.name == "原隊名"

    ok = _patch_raw(client, team, admin, '{"name": "改名"}'.encode())
    assert ok.status_code == 200 and ok.json()["name"] == "改名"


def test_fallback_422_keeps_cors_headers(client, db_session) -> None:
    admin, team, _player = _world(db_session)
    body = ('{"pad": "' + OVER_CAP + '", "name": "a\\u0000"}').encode()
    resp = _patch_raw(client, team, admin, body, Origin="https://app.example.test")
    assert resp.status_code == 422
    assert resp.headers.get("access-control-allow-origin")


# --- only positively identified errors become 422 --------------------------

def test_other_data_errors_stay_500(client, db_session) -> None:
    """A failed enum cast is a DataError too, but not about characters: it
    must not be dressed up as invalid_characters. (Request bodies can no
    longer reach one since T47 validates enum fields, so a throwaway route
    runs the cast against the real database.)"""
    before = list(fastapi_app.router.routes)

    def bad_cast(db: Session = Depends(get_db)):
        db.execute(text("SELECT 'foo'::game_status"))

    fastapi_app.add_api_route("/api/v1/__t46_enum_cast", bad_cast, methods=["GET"])
    try:
        raw = TestClient(fastapi_app, raise_server_exceptions=False)
        resp = raw.get("/api/v1/__t46_enum_cast")
    finally:
        fastapi_app.router.routes[:] = before
        db_session.rollback()
    assert resp.status_code == 500


def _data_error(orig: Exception) -> DataError:
    return DataError("SELECT 1", {}, orig)


def test_classification() -> None:
    assert is_invalid_text_db_error(
        _data_error(psycopg.DataError("PostgreSQL text fields cannot contain NUL (0x00) bytes")))
    for sqlstate_cls in (psycopg.errors.CharacterNotInRepertoire, psycopg.errors.UntranslatableCharacter):
        assert is_invalid_text_db_error(_data_error(sqlstate_cls("invalid byte sequence")))
    assert not is_invalid_text_db_error(
        _data_error(psycopg.errors.InvalidTextRepresentation('invalid input value for enum x: "foo"')))
    assert not is_invalid_text_db_error(_data_error(psycopg.errors.NumericValueOutOfRange("out of range")))
    assert not is_invalid_text_db_error(_data_error(psycopg.DataError("some other client-side problem")))

    def encode_error(text_: str, encoding: str) -> UnicodeEncodeError:
        try:
            text_.encode(encoding)
        except UnicodeEncodeError as exc:
            return exc
        raise AssertionError("expected an encode error")

    assert is_invalid_text_encode_error(encode_error("a\ud800", "utf-8"))
    assert not is_invalid_text_encode_error(encode_error("中文", "latin-1"))
    assert not is_invalid_text_encode_error(encode_error("a\ud800", "latin-1"))


@contextmanager
def _temporary_routes(*routes):
    """Add throwaway routes to the real app (so its middleware applies),
    removed afterwards."""
    before = list(fastapi_app.router.routes)
    for path, exc in routes:
        def endpoint(exc=exc):
            raise exc
        fastapi_app.add_api_route(path, endpoint, methods=["GET"])
    try:
        yield
    finally:
        fastapi_app.router.routes[:] = before


def test_handlers_answer_inside_the_middleware_stack() -> None:
    nul = _data_error(psycopg.DataError("PostgreSQL text fields cannot contain NUL (0x00) bytes"))
    latin = UnicodeEncodeError("latin-1", "中", 0, 1, "ordinal not in range(256)")
    with _temporary_routes(
        ("/api/v1/life/__t46_nul", nul),
        ("/api/v1/__t46_surrogate", UnicodeEncodeError("utf-8", "\ud800", 0, 1, "surrogates not allowed")),
        ("/api/v1/__t46_latin", latin),
    ):
        raw = TestClient(fastapi_app, raise_server_exceptions=False)
        life = raw.get("/api/v1/life/__t46_nul", headers={"Origin": "https://app.example.test"})
        assert life.status_code == 422 and life.json() == INVALID
        assert life.headers["cache-control"] == "private, no-store"
        assert life.headers.get("access-control-allow-origin")

        surrogate = raw.get("/api/v1/__t46_surrogate")
        assert surrogate.status_code == 422 and surrogate.json() == INVALID

        assert raw.get("/api/v1/__t46_latin").status_code == 500


# --- the real session dependency rolls back and frees the connection -------

@contextmanager
def _committed_team(db_engine):
    suffix = secrets.token_hex(4)
    with Session(bind=db_engine) as s:
        league = League(name=f"T46 rollback {suffix}", slug=f"t46-rb-{suffix}")
        s.add(league)
        s.flush()
        admin = User(email=f"admin-{suffix}@t46.test", role="admin", league_id=league.id,
                     password_hash="!", display_name="T46")
        s.add(admin)
        s.flush()
        add_membership(s, admin.id, league.id, "admin")
        team = Team(league_id=league.id, name="原隊名")
        s.add(team)
        s.commit()
        world = {
            "team": team.id,
            "headers": {"Authorization": "Bearer " + create_access_token(
                user_id=admin.id, role="admin", league_id=league.id, token_version=admin.token_version)},
            "ids": (league.id, admin.id),
        }
    try:
        yield world
    finally:
        league_id, admin_id = world["ids"]
        with db_engine.begin() as conn:
            conn.execute(text("DELETE FROM teams WHERE league_id = :l"), {"l": league_id})
            conn.execute(text("DELETE FROM league_memberships WHERE user_id = :u"), {"u": admin_id})
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": admin_id})
            conn.execute(text("DELETE FROM leagues WHERE id = :l"), {"l": league_id})


def test_real_session_is_rolled_back_and_connection_reusable(db_engine, migrated_schema) -> None:
    with _committed_team(db_engine) as w:
        app_client = TestClient(fastapi_app)
        url = f"/api/v1/teams/{w['team']}"
        headers = {**w["headers"], "Content-Type": "application/json"}

        bad = app_client.patch(url, content=('{"pad": "' + OVER_CAP + '", "name": "a\\u0000"}').encode(),
                               headers=headers)
        assert bad.status_code == 422

        with db_engine.connect() as conn:
            stuck = conn.execute(text(
                "SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
                " AND state LIKE 'idle in transaction%'")).scalar_one()
            name = conn.execute(text("SELECT name FROM teams WHERE id = :t"), {"t": w["team"]}).scalar_one()
        assert stuck == 0
        assert name == "原隊名"

        ok = app_client.patch(url, content=json.dumps({"name": "之後正常"}).encode(), headers=headers)
        assert ok.status_code == 200 and ok.json()["name"] == "之後正常"


# --- (2) enum-typed query parameter -----------------------------------------

def test_games_status_filter_rejects_unknown_values_with_422(client, db_session) -> None:
    admin, _team, _player = _world(db_session)
    h = auth_headers(admin)
    bad = client.get("/api/v1/games", params={"status": "foo"}, headers=h)
    assert bad.status_code == 422, bad.text
    assert bad.json()["detail"][0]["loc"] == ["query", "status"]

    for status in ("scheduled", "in_progress", "final", "reopened", "postponed", "cancelled", "void"):
        assert client.get("/api/v1/games", params={"status": status}, headers=h).status_code == 200
    assert client.get("/api/v1/games", headers=h).status_code == 200
