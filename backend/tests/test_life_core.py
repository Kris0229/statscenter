"""BL05：life 模組開關、本人授權、GET /life/me、聯盟開關端點、規則集、角色約束。

對照 BASEBALL_LIFE_DESIGN §1.4、§2.1–§2.4 與規格 §17.1 P01。全部合成資料。
"""
from datetime import datetime, timedelta, timezone

from pydantic import ValidationError

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.life.capabilities import DEFAULT_PILOT_CAPABILITIES
from app.life.models import LifeAudit, LifeCharacter, LifeLeagueSettings, LifeRuleset
from app.api.deps import Principal
from app.core.config import Settings
from app.life.api import put_admin_settings
from app.life.rulesets import create_ruleset_version, current_ruleset
from app.life.schemas import UNBOUND_MESSAGE, LeagueSettingsIn
from app.main import app as fastapi_app
from app.models import Season
from tests.conftest import auth_headers, make_user
from tests.life_helpers import (
    add_pilot_leagues,
    committed_league,
    join_league,
    make_character,
    make_life_league,
    make_member,
    make_player,
    set_league_enabled,
    run_concurrently,
    set_life_enabled,
    set_pilot_leagues,
    token_headers,
)

ME = "/api/v1/life/me"
SETTINGS = "/api/v1/life/admin/settings"
DEFAULT_CAPS = DEFAULT_PILOT_CAPABILITIES.to_dict()
CHARACTER_KEYS = {
    "id", "status", "version", "origin_code", "lineage_code", "initial_attributes", "activated_at", "hidden", "paused",
    "draft",  # BL06：草稿狀態的 draft 物件，其他狀態為 null
    "total", "top_attributes",  # BL07 A4：只有 active 角色有值，其他狀態為 null
}


@pytest.fixture
def life_on(monkeypatch):
    set_life_enabled(monkeypatch, True)


@pytest.fixture
def new_league(db_session, monkeypatch, life_on):
    """Global switch on; new leagues are on the pilot list unless pilot=False."""

    def make(suffix: str, *, enabled: bool | None = None, pilot: bool = True):
        world = make_life_league(db_session, suffix, enabled=enabled)
        if pilot:
            add_pilot_leagues(monkeypatch, world.league.id)
        return world

    return make


# --- §1.4 全域開關 -----------------------------------------------------------


def test_life_enabled_defaults_to_false() -> None:
    from app.core.config import Settings

    assert Settings.model_fields["LIFE_ENABLED"].default is False


def test_global_switch_off_every_life_route_is_404(client, db_session, monkeypatch) -> None:
    """Logged-in, non-super_admin callers get 404 for every /life path."""
    set_life_enabled(monkeypatch, False)
    world = make_life_league(db_session, "Off", enabled=True)
    headers = auth_headers(world.admin)
    for method, path, kwargs in [
        ("get", ME, {"headers": headers}),
        ("get", ME, {"headers": auth_headers(make_member(db_session, world, "u-off@life.test"))}),
        ("get", SETTINGS, {"headers": headers}),
        ("put", SETTINGS, {"headers": headers, "json": {"enabled": False}}),
        ("post", "/api/v1/life/characters", {"headers": headers,
                                             "json": {"origin_code": "city", "lineage_code": "batter"}}),
        ("get", "/api/v1/life/no-such-route", {"headers": headers}),
    ]:
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == 404, (method, path, resp.text)
    # Nothing was written while the switch was off.
    assert db_session.query(LifeAudit).count() == 0


def test_core_routes_unaffected_by_life_switches(client, db_session, monkeypatch) -> None:
    world = make_life_league(db_session, "Core", enabled=False)
    headers = auth_headers(world.admin)
    for on in (False, True):
        set_life_enabled(monkeypatch, on)
        assert client.get("/api/v1/health").status_code == 200
        resp = client.get("/api/v1/seasons", headers=headers)
        assert resp.status_code == 200, resp.text
        assert [s["id"] for s in resp.json()] == [world.season.id]


def test_only_the_designed_life_routes_exist() -> None:
    """No route lists or reads characters by id, player or user (§2.2)."""
    routes = set()
    for route in fastapi_app.routes:
        if hasattr(route, "effective_route_contexts"):
            for ctx in route.effective_route_contexts():
                if ctx.path.startswith("/api/v1/life"):
                    routes |= {(m, ctx.path) for m in ctx.methods}
        else:
            path = getattr(route, "path", None)
            if path and path.startswith("/api/v1/life"):
                routes |= {(m, path) for m in route.methods}
    assert routes == {
        ("GET", ME), ("GET", SETTINGS), ("PUT", SETTINGS),
        # BL06 創角（設計 §6.3）
        ("POST", "/api/v1/life/characters"),
        ("POST", "/api/v1/life/characters/{character_id}/rolls"),
        ("PUT", "/api/v1/life/characters/{character_id}/allocation"),
        ("POST", "/api/v1/life/characters/{character_id}/confirm"),
        # BL11a 賽後卡片、角色現值與個人偏好（設計 §8）
        ("GET", "/api/v1/life/characters/{character_id}/state"),
        ("GET", "/api/v1/life/characters/{character_id}/games"),
        ("GET", "/api/v1/life/characters/{character_id}/games/{game_id}"),
        ("PATCH", "/api/v1/life/characters/{character_id}/games/{game_id}"),
        ("PATCH", "/api/v1/life/characters/{character_id}/preferences"),
        # BL13a 挑戰與徽章（設計 §11.5）
        ("GET", "/api/v1/life/characters/{character_id}/challenge"),
        ("PUT", "/api/v1/life/characters/{character_id}/challenge"),
        ("GET", "/api/v1/life/characters/{character_id}/badges"),
        # BL14a 歷代角色、年度球探報告與封季（設計 §12.5）
        ("GET", "/api/v1/life/characters"),
        ("GET", "/api/v1/life/characters/{character_id}/summary"),
        ("GET", "/api/v1/life/admin/seasons/{season_id}/close-check"),
        ("POST", "/api/v1/life/admin/seasons/{season_id}/close"),
        # BL15 管理端點（設計 §10.2）
        ("GET", "/api/v1/life/admin/overview"),
        ("GET", "/api/v1/life/admin/jobs"),
        ("POST", "/api/v1/life/admin/jobs/{job_id}/retry"),
        ("GET", "/api/v1/life/admin/rulesets"),
        ("POST", "/api/v1/life/admin/rulesets"),
        ("POST", "/api/v1/life/admin/trial"),
        ("GET", "/api/v1/life/admin/audit"),
    }


# --- §2.3 GET /life/me，一列一個測試 --------------------------------------------


@pytest.mark.parametrize("on", [True, False], ids=["global_on", "global_off"])
def test_me_unauthenticated_is_401(client, monkeypatch, on) -> None:
    """Order (§1.4): login is checked first, even with the global switch off."""
    set_life_enabled(monkeypatch, on)
    assert client.get(ME).status_code == 401
    assert client.put(SETTINGS, json={"enabled": True}).status_code == 401


def test_super_admin_is_403_even_with_global_switch_off(client, db_session, monkeypatch) -> None:
    set_life_enabled(monkeypatch, False)
    sa = make_user(db_session, email="sa-off@life.test", role="super_admin", league_id=None)
    headers = auth_headers(sa)
    for method, path in [("get", ME), ("get", SETTINGS), ("put", SETTINGS)]:
        kwargs = {"json": {"enabled": True}} if method == "put" else {}
        resp = getattr(client, method)(path, headers=headers, **kwargs)
        assert resp.status_code == 403, (method, path, resp.text)
    assert db_session.query(LifeAudit).count() == 0


def test_me_super_admin_is_403(client, db_session, life_on) -> None:
    sa = make_user(db_session, email="sa@life.test", role="super_admin", league_id=None)
    assert client.get(ME, headers=auth_headers(sa)).status_code == 403
    assert client.get(SETTINGS, headers=auth_headers(sa)).status_code == 403


@pytest.mark.parametrize("row", [None, False], ids=["no_settings_row", "settings_row_disabled"])
def test_me_league_disabled_returns_only_enabled_false(client, db_session, new_league, row) -> None:
    world = new_league(f"Dis{row}", enabled=row)
    user = make_member(db_session, world, f"u-dis-{row}@life.test")
    make_player(db_session, world, 7, user=user)
    resp = client.get(ME, headers=auth_headers(user))
    assert resp.status_code == 200
    assert resp.json() == {"enabled": False}
    assert resp.headers["cache-control"] == "private, no-store"


def test_me_unbound_has_guidance_and_no_character(client, db_session, new_league) -> None:
    world = new_league("Unbound", enabled=True)
    user = make_member(db_session, world, "u-unbound@life.test")
    resp = client.get(ME, headers=auth_headers(user))
    assert resp.status_code == 200
    assert resp.json() == {"enabled": True, "binding": {"state": "unbound", "message": UNBOUND_MESSAGE}}
    assert UNBOUND_MESSAGE == "尚未連結球員，請聯絡聯盟管理員"
    assert resp.headers["cache-control"] == "private, no-store"


def test_me_bound_without_character(client, db_session, new_league) -> None:
    world = new_league("Bound", enabled=True)
    user = make_member(db_session, world, "u-bound@life.test")
    player = make_player(db_session, world, 8, user=user)
    resp = client.get(ME, headers=auth_headers(user))
    assert resp.status_code == 200
    body = resp.json()
    assert body == {
        "enabled": True,
        "binding": {"state": "bound"},
        "player": {"id": player.id, "name": player.name, "team_name": world.team.name, "can_create": True},
        "season": {"id": world.season.id, "name": world.season.name, "year": 2026},
        "character": None,
        "capabilities": DEFAULT_CAPS,
        "latest_card": None,
        "unread_count": 0,
        "active_challenge": None,
        "next_milestone": None,
    }
    assert resp.headers["cache-control"] == "private, no-store"


def test_me_bound_with_character(client, db_session, new_league) -> None:
    world = new_league("HasChar", enabled=True)
    user = make_member(db_session, world, "u-char@life.test")
    player = make_player(db_session, world, 9, user=user)
    activated = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    character = make_character(
        db_session, league_id=world.league.id, season_id=world.season.id, player_id=player.id,
        status="active", version=3, origin_code="CITY", lineage_code="HITTER",
        initial_attributes={"POW": 34, "CON": 42}, activated_at=activated,
    )
    body = client.get(ME, headers=auth_headers(user)).json()
    assert body["binding"] == {"state": "bound"}
    assert set(body["character"]) == CHARACTER_KEYS
    assert body["character"] == {
        "id": character.id, "status": "active", "version": 3, "origin_code": "CITY", "lineage_code": "HITTER",
        "initial_attributes": {"POW": 34, "CON": 42}, "activated_at": "2026-12-01T12:00:00Z",
        "hidden": False, "paused": False, "draft": None, "total": None, "top_attributes": None,
    }
    # The private roll log is not part of /me.
    assert "roll_log" not in body["character"]


def test_me_season_param_own_league_other_league_and_missing(client, db_session, new_league) -> None:
    a = new_league("SeasonA", enabled=True)
    b = new_league("SeasonB", enabled=True)
    user = make_member(db_session, a, "u-season@life.test")
    player = make_player(db_session, a, 10, user=user)
    old = Season(league_id=a.league.id, year=2025, name="2025 合成季", innings_per_game=7, is_current=False)
    db_session.add(old)
    db_session.flush()
    old_char = make_character(db_session, league_id=a.league.id, season_id=old.id, player_id=player.id)
    headers = auth_headers(user)

    body = client.get(ME, params={"season_id": old.id}, headers=headers).json()
    assert body["season"]["id"] == old.id
    assert body["character"]["id"] == old_char.id
    assert client.get(ME, headers=headers).json()["character"] is None  # current season: no character

    assert client.get(ME, params={"season_id": b.season.id}, headers=headers).status_code == 404
    assert client.get(ME, params={"season_id": 999_999}, headers=headers).status_code == 404


def test_me_without_current_season_returns_null_season(client, db_session, new_league) -> None:
    world = new_league("NoCurrent", enabled=True)
    world.season.is_current = False
    user = make_member(db_session, world, "u-nocur@life.test")
    make_player(db_session, world, 11, user=user)
    db_session.flush()
    body = client.get(ME, headers=auth_headers(user)).json()
    assert body["season"] is None and body["character"] is None


def test_me_capabilities_merge_league_overrides(client, db_session, new_league) -> None:
    world = new_league("Caps", enabled=True)
    db_session.get(LifeLeagueSettings, world.league.id).capabilities = {"batting_rbi": "complete"}
    user = make_member(db_session, world, "u-caps@life.test")
    make_player(db_session, world, 12, user=user)
    db_session.flush()
    caps = client.get(ME, headers=auth_headers(user)).json()["capabilities"]
    assert caps == {**DEFAULT_CAPS, "batting_rbi": "complete"}


# --- §17.1 P01 私人資料不外洩 ---------------------------------------------------


def test_cross_league_same_account_sees_only_token_league(client, db_session, new_league) -> None:
    a = new_league("XA", enabled=True)
    b = new_league("XB", enabled=True)
    user = make_member(db_session, a, "u-cross@life.test")
    join_league(db_session, user, b)
    pa = make_player(db_session, a, 1, user=user)
    pb = make_player(db_session, b, 1, user=user)
    char_a = make_character(db_session, league_id=a.league.id, season_id=a.season.id, player_id=pa.id)
    char_b = make_character(db_session, league_id=b.league.id, season_id=b.season.id, player_id=pb.id)

    body_a = client.get(ME, headers=token_headers(user, a.league.id)).json()
    assert (body_a["player"]["id"], body_a["character"]["id"]) == (pa.id, char_a.id)
    assert char_a.id != char_b.id and str(char_b.id) not in _ids_in(body_a)
    body_b = client.get(ME, headers=token_headers(user, b.league.id)).json()
    assert (body_b["player"]["id"], body_b["character"]["id"]) == (pb.id, char_b.id)

    # A-scoped token asking for B's season: 404, not B's character.
    resp = client.get(ME, params={"season_id": b.season.id}, headers=token_headers(user, a.league.id))
    assert resp.status_code == 404
    assert str(char_b.id) not in resp.text


def _ids_in(body: dict) -> set[str]:
    out: set[str] = set()

    def walk(v):
        if isinstance(v, dict):
            for k, x in v.items():
                if k == "id":
                    out.add(str(x))
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)

    walk(body)
    return out


def test_unbinding_hides_character_and_rebinding_restores_same_one(client, db_session, new_league) -> None:
    world = new_league("Unbind", enabled=True)
    owner = make_member(db_session, world, "u-owner@life.test")
    other = make_member(db_session, world, "u-other@life.test")
    player = make_player(db_session, world, 21, user=owner)
    character = make_character(
        db_session, league_id=world.league.id, season_id=world.season.id, player_id=player.id, status="active",
    )
    assert client.get(ME, headers=auth_headers(owner)).json()["character"]["id"] == character.id

    # Cleared: owner is unbound at once; the row stays.
    player.user_id = None
    db_session.flush()
    assert client.get(ME, headers=auth_headers(owner)).json() == {
        "enabled": True, "binding": {"state": "unbound", "message": UNBOUND_MESSAGE},
    }
    assert db_session.get(LifeCharacter, character.id) is not None

    # Given to someone else: the original account still sees nothing of it.
    player.user_id = other.id
    db_session.flush()
    owner_body = client.get(ME, headers=auth_headers(owner)).json()
    assert owner_body["binding"]["state"] == "unbound" and "character" not in owner_body

    # Bound back to the same player: the very same character.
    player.user_id = owner.id
    db_session.flush()
    assert client.get(ME, headers=auth_headers(owner)).json()["character"]["id"] == character.id


def test_other_users_character_never_appears_and_id_params_are_ignored(client, db_session, new_league) -> None:
    world = new_league("Others", enabled=True)
    x = make_member(db_session, world, "u-x@life.test")
    y = make_member(db_session, world, "u-y@life.test")
    px = make_player(db_session, world, 31, user=x)
    py = make_player(db_session, world, 32, user=y)
    cx = make_character(db_session, league_id=world.league.id, season_id=world.season.id, player_id=px.id)
    cy = make_character(db_session, league_id=world.league.id, season_id=world.season.id, player_id=py.id)

    headers = auth_headers(x)
    plain = client.get(ME, headers=headers)
    assert plain.json()["character"]["id"] == cx.id
    assert str(cy.id) not in _ids_in(plain.json()) and str(py.id) not in _ids_in(plain.json())
    for params in ({"player_id": py.id}, {"user_id": y.id}, {"player_id": py.id, "user_id": y.id},
                   {"character_id": cy.id}):
        resp = client.get(ME, params=params, headers=headers)
        assert resp.status_code == 200
        assert resp.json() == plain.json(), params


def test_admin_cannot_read_others_and_is_unbound_without_own_player(client, db_session, new_league) -> None:
    world = new_league("AdminPeek", enabled=True)
    member = make_member(db_session, world, "u-member@life.test")
    p = make_player(db_session, world, 41, user=member)
    c = make_character(db_session, league_id=world.league.id, season_id=world.season.id, player_id=p.id)
    headers = auth_headers(world.admin)

    body = client.get(ME, headers=headers).json()
    assert body == {"enabled": True, "binding": {"state": "unbound", "message": UNBOUND_MESSAGE}}
    for params in ({"player_id": p.id}, {"user_id": member.id}):
        assert client.get(ME, params=params, headers=headers).json() == body
    settings = client.get(SETTINGS, headers=headers).json()
    assert set(settings) == SETTINGS_KEYS
    assert p.name not in str(settings) and c.id not in {v for v in settings.values() if isinstance(v, int)} - {
        world.league.id,
    }

    # With a player of their own, the admin sees only that one, as a player.
    own = make_player(db_session, world, 42, user=world.admin)
    body = client.get(ME, headers=headers).json()
    assert body["player"]["id"] == own.id and body["character"] is None


# --- §2.4 聯盟開關的管理端點 ------------------------------------------------------


SETTINGS_KEYS = {
    "league_id", "enabled", "timezone", "capabilities", "capability_overrides", "pilot_allowed", "updated_at",
    "updated_by",
}


def test_admin_settings_defaults_without_row(client, db_session, new_league) -> None:
    world = new_league("SetDefault")
    resp = client.get(SETTINGS, headers=auth_headers(world.admin))
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "private, no-store"
    assert resp.json() == {
        "league_id": world.league.id, "enabled": False, "timezone": "Asia/Taipei",
        "capabilities": DEFAULT_CAPS, "capability_overrides": {}, "pilot_allowed": True,
        "updated_at": None, "updated_by": None,
    }


@pytest.mark.parametrize("role", ["power", "user"])
def test_admin_settings_forbidden_for_non_admin_roles(client, db_session, new_league, role) -> None:
    world = new_league(f"Role{role}")
    member = make_member(db_session, world, f"{role}@life-role.test", role=role)
    headers = auth_headers(member)
    assert client.get(SETTINGS, headers=headers).status_code == 403
    assert client.put(SETTINGS, json={"enabled": True}, headers=headers).status_code == 403
    assert db_session.get(LifeLeagueSettings, world.league.id) is None


def test_admin_put_enables_league_and_writes_audit(client, db_session, new_league) -> None:
    world = new_league("Enable")
    other = new_league("EnableOther")
    member = make_member(db_session, world, "u-enable@life.test")
    headers = auth_headers(world.admin)
    assert client.get(ME, headers=auth_headers(member)).json() == {"enabled": False}

    resp = client.put(SETTINGS, json={"enabled": True, "timezone": "Asia/Tokyo"}, headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.headers["cache-control"] == "private, no-store"
    body = resp.json()
    assert set(body) == SETTINGS_KEYS | {"settings_pending", "pending_changes"}  # BL15：設計 §10.5 PUT 另加這兩欄
    assert (body["enabled"], body["timezone"], body["updated_by"]) == (True, "Asia/Tokyo", world.admin.id)

    audits = db_session.query(LifeAudit).filter(LifeAudit.league_id == world.league.id).all()
    assert len(audits) == 1
    audit = audits[0]
    assert (audit.actor_id, audit.entity, audit.entity_id, audit.action) == (
        world.admin.id, "life_league_settings", world.league.id, "update_settings",
    )
    assert audit.before == {"enabled": False, "timezone": "Asia/Taipei", "capabilities": {}}
    assert audit.after == {"enabled": True, "timezone": "Asia/Tokyo", "capabilities": {}}

    assert client.get(ME, headers=auth_headers(member)).json()["enabled"] is True
    # Scope comes from the token: the other league is untouched.
    assert db_session.get(LifeLeagueSettings, other.league.id) is None


def test_admin_put_capabilities_stores_only_non_defaults(client, db_session, new_league) -> None:
    world = new_league("CapsPut")
    headers = auth_headers(world.admin)
    resp = client.put(
        SETTINGS,
        json={"capabilities": {"batting_rbi": "complete", "batting_core": "complete"}},  # batting_core is default
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["capability_overrides"] == {"batting_rbi": "complete"}
    assert body["capabilities"] == {**DEFAULT_CAPS, "batting_rbi": "complete"}
    assert db_session.get(LifeLeagueSettings, world.league.id).capabilities == {"batting_rbi": "complete"}


@pytest.mark.parametrize(
    "payload",
    [
        {"capabilities": {"not_a_capability": "complete"}},
        {"capabilities": {"batting_rbi": "maybe"}},
        {"timezone": "Mars/Olympus_Mons"},
        {"enabled": True, "player_id": 1},
    ],
    ids=["unknown_key", "unknown_value", "bad_timezone", "unknown_field"],
)
def test_admin_put_rejects_unknown_input_with_422(client, db_session, new_league, payload) -> None:
    world = new_league("Bad")
    resp = client.put(SETTINGS, json=payload, headers=auth_headers(world.admin))
    assert resp.status_code == 422, resp.text
    assert db_session.get(LifeLeagueSettings, world.league.id) is None
    assert db_session.query(LifeAudit).count() == 0


def test_admin_put_each_change_audited_and_noop_is_not(client, db_session, new_league) -> None:
    world = new_league("Twice")
    headers = auth_headers(world.admin)
    client.put(SETTINGS, json={"enabled": True}, headers=headers)
    client.put(SETTINGS, json={"enabled": True}, headers=headers)  # no change
    client.put(SETTINGS, json={"enabled": False}, headers=headers)
    actions = db_session.query(LifeAudit).filter(LifeAudit.league_id == world.league.id).order_by(LifeAudit.id).all()
    assert [(a.before["enabled"], a.after["enabled"]) for a in actions] == [(False, True), (True, False)]


# --- §2.1 規則集 ------------------------------------------------------------------


def test_current_ruleset_creates_version_1_with_full_capabilities(db_session) -> None:
    world = make_life_league(db_session, "Rules", enabled=True)
    db_session.get(LifeLeagueSettings, world.league.id).capabilities = {"game_mvp": "complete"}
    db_session.flush()

    first = current_ruleset(db_session, world.league.id, created_by=world.admin.id)
    assert (first.code, first.version, first.params) == ("R1", 1, {})
    assert first.capabilities == {**DEFAULT_CAPS, "game_mvp": "complete"}
    assert set(first.capabilities) == set(DEFAULT_CAPS)
    assert current_ruleset(db_session, world.league.id).id == first.id
    assert db_session.query(LifeRuleset).filter(LifeRuleset.league_id == world.league.id).count() == 1


def test_current_ruleset_rereads_clock_after_lock(db_session, monkeypatch) -> None:
    """審查 2 細節 1：another request stamped version 1 after our first clock
    reading; after the lock we must read the clock again and find it."""
    from app.life import rulesets

    world = make_life_league(db_session, "Clock")
    t0 = datetime(2026, 12, 19, 6, 0, 0, tzinfo=timezone.utc)
    winner = create_ruleset_version(db_session, world.league.id, "R1", effective_at=t0 + timedelta(milliseconds=10))
    readings = iter([t0, t0 + timedelta(milliseconds=20)])

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return next(readings)

    monkeypatch.setattr(rulesets, "datetime", FakeDatetime)
    assert current_ruleset(db_session, world.league.id).id == winner.id


def test_ruleset_versions_increment_per_league_and_code(db_session) -> None:
    a = make_life_league(db_session, "RulesA")
    b = make_life_league(db_session, "RulesB")
    v1 = current_ruleset(db_session, a.league.id)
    v2 = create_ruleset_version(db_session, a.league.id, "R1", params={"k": 1})
    other_code = create_ruleset_version(db_session, a.league.id, "R2")
    other_league = current_ruleset(db_session, b.league.id)
    assert (v1.version, v2.version, other_code.version, other_league.version) == (1, 2, 1, 1)
    assert current_ruleset(db_session, a.league.id).id == v2.id

    # create_ruleset_version rejects future effective_at (BL12 細節 2);
    # a legacy row scheduled for later is still not in effect yet.
    future_ts = datetime.now(timezone.utc) + timedelta(days=1)
    with pytest.raises(ValueError, match="effective_at"):
        create_ruleset_version(db_session, a.league.id, "R1", effective_at=future_ts)

    later = LifeRuleset(
        league_id=a.league.id, code="R1", version=3, effective_at=future_ts, capabilities={}, params={},
    )
    db_session.add(later)
    db_session.flush()
    assert later.version == 3
    assert current_ruleset(db_session, a.league.id).id == v2.id

    db_session.add(LifeRuleset(league_id=a.league.id, code="R1", version=2, capabilities={}))
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


# --- §2.1 角色約束 ----------------------------------------------------------------


def test_character_unique_per_league_season_player(db_session) -> None:
    world = make_life_league(db_session, "Unique")
    player = make_player(db_session, world, 51)
    make_character(db_session, league_id=world.league.id, season_id=world.season.id, player_id=player.id)
    db_session.add(LifeCharacter(league_id=world.league.id, season_id=world.season.id, player_id=player.id))
    with pytest.raises(IntegrityError, match="uq_life_characters_league_season_player"):
        db_session.flush()
    db_session.rollback()


def test_character_status_check_rejects_unknown_status(db_session) -> None:
    world = make_life_league(db_session, "Status")
    player = make_player(db_session, world, 52)
    db_session.add(LifeCharacter(
        league_id=world.league.id, season_id=world.season.id, player_id=player.id, status="deleted",
    ))
    with pytest.raises(IntegrityError, match="ck_life_characters_status"):
        db_session.flush()
    db_session.rollback()


def test_character_scope_check_rejects_other_leagues_season_or_player(db_session) -> None:
    a = make_life_league(db_session, "ScopeA")
    b = make_life_league(db_session, "ScopeB")
    pa = make_player(db_session, a, 61)
    pb = make_player(db_session, b, 61)
    with pytest.raises(ValueError, match="season"):
        make_character(db_session, league_id=a.league.id, season_id=b.season.id, player_id=pa.id)
    with pytest.raises(ValueError, match="player"):
        make_character(db_session, league_id=a.league.id, season_id=a.season.id, player_id=pb.id)


def test_league_switch_row_defaults(db_session) -> None:
    world = make_life_league(db_session, "RowDefaults")
    row = set_league_enabled(db_session, world.league.id, False)
    db_session.refresh(row)
    assert (row.enabled, row.timezone, row.capabilities) == (False, "Asia/Taipei", {})


# --- §1.4 試辦名單 LIFE_PILOT_LEAGUE_IDS ----------------------------------------


def test_pilot_list_parsing_and_default_is_nobody() -> None:
    assert Settings.model_fields["LIFE_PILOT_LEAGUE_IDS"].default == ""
    assert Settings(LIFE_PILOT_LEAGUE_IDS="").life_pilot_league_ids == frozenset()
    assert Settings(LIFE_PILOT_LEAGUE_IDS="  ").life_pilot_league_ids == frozenset()
    assert Settings(LIFE_PILOT_LEAGUE_IDS=" 3, 7 ,12").life_pilot_league_ids == frozenset({3, 7, 12})


@pytest.mark.parametrize("raw", ["1,abc", "1,,2", "3,", "-1", "1.5", "all", "²", "1,٣"])
def test_pilot_list_bad_format_fails_at_startup(monkeypatch, raw) -> None:
    """Settings are built at app import (main.py), so this fails startup."""
    monkeypatch.setenv("LIFE_PILOT_LEAGUE_IDS", raw)
    with pytest.raises(ValidationError, match="LIFE_PILOT_LEAGUE_IDS must be comma-separated integer league ids"):
        Settings()


def test_me_league_not_in_pilot_list_is_disabled(client, db_session, new_league) -> None:
    world = new_league("NotPilot", enabled=True, pilot=False)
    user = make_member(db_session, world, "u-notpilot@life.test")
    player = make_player(db_session, world, 71, user=user)
    make_character(db_session, league_id=world.league.id, season_id=world.season.id, player_id=player.id)
    resp = client.get(ME, headers=auth_headers(user))
    assert resp.status_code == 200
    assert resp.json() == {"enabled": False}  # same as league switch off; the list is not revealed


def test_admin_cannot_enable_outside_pilot_list_but_may_change_other_fields(client, db_session, new_league) -> None:
    world = new_league("NoPilotAdmin", pilot=False)
    headers = auth_headers(world.admin)
    got = client.get(SETTINGS, headers=headers).json()
    assert (got["pilot_allowed"], got["enabled"]) == (False, False)

    for payload in ({"enabled": True}, {"enabled": True, "timezone": "Asia/Tokyo"}):
        resp = client.put(SETTINGS, json=payload, headers=headers)
        assert resp.status_code == 403, resp.text
        assert resp.json()["code"] == "forbidden"
        assert db_session.get(LifeLeagueSettings, world.league.id) is None
        assert db_session.query(LifeAudit).filter(LifeAudit.league_id == world.league.id).count() == 0

    assert client.put(SETTINGS, json={"timezone": "Asia/Tokyo"}, headers=headers).status_code == 200
    resp = client.put(SETTINGS, json={"capabilities": {"batting_rbi": "complete"}}, headers=headers)
    assert resp.status_code == 200
    resp = client.put(SETTINGS, json={"enabled": False}, headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert (body["enabled"], body["timezone"], body["capability_overrides"], body["pilot_allowed"]) == (
        False, "Asia/Tokyo", {"batting_rbi": "complete"}, False,
    )
    assert db_session.query(LifeAudit).filter(LifeAudit.league_id == world.league.id).count() == 2


def test_removed_from_pilot_list_counts_as_off_and_keeps_data(client, db_session, new_league, monkeypatch) -> None:
    world = new_league("Removed", enabled=True)
    user = make_member(db_session, world, "u-removed@life.test")
    player = make_player(db_session, world, 72, user=user)
    character = make_character(
        db_session, league_id=world.league.id, season_id=world.season.id, player_id=player.id,
    )
    assert client.get(ME, headers=auth_headers(user)).json()["character"]["id"] == character.id

    set_pilot_leagues(monkeypatch)  # nobody approved any more
    assert client.get(ME, headers=auth_headers(user)).json() == {"enabled": False}
    got = client.get(SETTINGS, headers=auth_headers(world.admin)).json()
    assert (got["enabled"], got["pilot_allowed"]) == (True, False)
    assert db_session.get(LifeLeagueSettings, world.league.id).enabled is True
    assert db_session.get(LifeCharacter, character.id) is not None

    set_pilot_leagues(monkeypatch, world.league.id)  # back on the list: same character again
    assert client.get(ME, headers=auth_headers(user)).json()["character"]["id"] == character.id


# --- §2.4 所有 /life 回應都帶 Cache-Control ---------------------------------------


def test_every_life_response_has_no_store_including_errors(client, db_session, new_league, monkeypatch) -> None:
    world = new_league("NoStore", enabled=True)
    not_pilot = new_league("NoStoreNP", pilot=False)
    sa = make_user(db_session, email="sa-nostore@life.test", role="super_admin", league_id=None)
    admin = auth_headers(world.admin)
    cases = [
        ("get", ME, {}, 401),
        ("put", SETTINGS, {}, 401),
        ("get", ME, {"headers": auth_headers(sa)}, 403),
        ("get", SETTINGS, {"headers": auth_headers(make_member(db_session, world, "u-ns@life.test"))}, 403),
        ("put", SETTINGS, {"headers": auth_headers(not_pilot.admin), "json": {"enabled": True}}, 403),
        ("put", SETTINGS, {"headers": admin, "json": {"capabilities": {"nope": "complete"}}}, 422),
        ("put", SETTINGS, {"headers": admin, "json": "not an object"}, 422),
        ("delete", ME, {"headers": admin}, 405),
        ("get", "/api/v1/life/no-such-route", {"headers": admin}, 404),
        ("get", ME, {"headers": admin}, 200),
        ("get", SETTINGS, {"headers": admin}, 200),
    ]
    for method, path, kwargs, status in cases:
        resp = getattr(client, method)(path, **kwargs)
        assert resp.status_code == status, (method, path, resp.text)
        assert resp.headers.get("cache-control") == "private, no-store", (method, path, status)

    set_life_enabled(monkeypatch, False)
    resp = client.get(ME, headers=admin)
    assert resp.status_code == 404
    assert resp.headers.get("cache-control") == "private, no-store"


def test_no_store_header_is_scoped_to_life_paths(client) -> None:
    for path in ("/api/v1/health", "/api/v1/lifestyle", "/api/v1/seasons"):
        resp = client.get(path)
        assert resp.headers.get("cache-control") != "private, no-store", path


# --- §2.4 並發：兩條獨立的資料庫連線 --------------------------------------------


def test_concurrent_current_ruleset_returns_the_same_version_1(db_engine, migrated_schema) -> None:
    with committed_league(db_engine, "RaceCur") as (league_id, _):
        results = run_concurrently(db_engine, lambda s, _i: (r := current_ruleset(s, league_id)) and (r.id, r.version))
        assert not [r for r in results if isinstance(r, Exception)], results
        assert results[0] == results[1] and results[0][1] == 1
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM life_rulesets WHERE league_id = :l"),
                                {"l": league_id}).scalar_one() == 1


def test_concurrent_create_ruleset_version_yields_1_and_2(db_engine, migrated_schema) -> None:
    with committed_league(db_engine, "RaceNew") as (league_id, _):
        results = run_concurrently(db_engine, lambda s, _i: create_ruleset_version(s, league_id, "R1").version)
        assert not [r for r in results if isinstance(r, Exception)], results
        assert sorted(results) == [1, 2]


def test_concurrent_first_settings_put_from_two_admins(db_engine, migrated_schema, monkeypatch) -> None:
    """Two admins PUT at once while no settings row exists yet: both succeed,
    neither change is lost, one audit row per actual change."""
    with committed_league(db_engine, "RacePut", admins=2) as (league_id, admin_ids):
        add_pilot_leagues(monkeypatch, league_id)
        bodies = [LeagueSettingsIn(enabled=True), LeagueSettingsIn(timezone="Asia/Tokyo")]

        def put(session, i):
            admin = Principal(id=admin_ids[i], email=f"race{i}@x", display_name="x", status="active", role="admin",
                              league_id=league_id, is_super_admin=False)
            return put_admin_settings(bodies[i], db=session, admin=admin).model_dump()

        results = run_concurrently(db_engine, put)
        assert not [r for r in results if isinstance(r, Exception)], results
        with db_engine.connect() as conn:
            row = conn.execute(text("SELECT enabled, timezone FROM life_league_settings WHERE league_id = :l"),
                               {"l": league_id}).one()
            audits = conn.execute(text("SELECT count(*) FROM life_audit WHERE league_id = :l"),
                                  {"l": league_id}).scalar_one()
        assert tuple(row) == (True, "Asia/Tokyo")
        assert audits == 2

        # Same payload twice at once: one row, one audit for the single real change.
        results = run_concurrently(
            db_engine,
            lambda s, i: put_admin_settings(
                LeagueSettingsIn(enabled=False), db=s,
                admin=Principal(id=admin_ids[i], email="x", display_name="x", status="active", role="admin",
                                league_id=league_id, is_super_admin=False),
            ).enabled,
        )
        assert results == [False, False]
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM life_audit WHERE league_id = :l"),
                                {"l": league_id}).scalar_one() == 3
