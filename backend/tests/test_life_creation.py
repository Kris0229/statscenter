"""BL06：創角 API（設計文件 §6；規格 §2.3、§2.5、§13.1、§16.1、§17.1 C01/C02/P01）。

純邏輯測試不碰資料庫；API 測試用 conftest 的 rolled-back session；並發測試
（C01、同時確認）用兩條真正獨立的資料庫連線，資料自己清乾淨。全部合成資料。
"""
import contextlib
import json
import threading
import time
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event, text

from app.db.session import SessionLocal
from app.db.session import engine as app_engine
from app.life import creation
from app.life.creation import AllocationError, OriginCode, Placement
from app.life.models import LifeCharacter
from app.life.r1_params import AttributeCode
from app.main import app as fastapi_app
from app.models import Season
from tests.conftest import auth_headers, make_user
from tests.life_helpers import (
    add_pilot_leagues,
    committed_creation_world,
    fix_dice,
    make_character,
    make_life_league,
    make_member,
    make_player,
    set_league_enabled,
    set_life_enabled,
    set_pilot_leagues,
    token_headers,
)

ME = "/api/v1/life/me"
CHARS = "/api/v1/life/characters"
SPEC_DICE = [6, 4, 3, 2, 1]
SECOND_DICE = [5, 5, 5, 5, 5]
SPEC_ALLOCATION = [
    {"die": 1, "attribute": "CON"}, {"die": 2, "attribute": "POW"}, {"die": 3, "attribute": "EYE"},
    {"die": 4, "attribute": "SPD"}, {"die": 5, "attribute": "STA"},
]
SPEC_INITIAL = {"POW": 34, "CON": 42, "EYE": 37, "SPD": 32, "DEF": 30, "ARM": 30, "CTL": 30, "STA": 31}
ORDER = ["POW", "CON", "EYE", "SPD", "DEF", "ARM", "CTL", "STA"]
NO_STORE = "private, no-store"


def rolls(cid) -> str:
    return f"{CHARS}/{cid}/rolls"


def allocation(cid) -> str:
    return f"{CHARS}/{cid}/allocation"


def confirm(cid) -> str:
    return f"{CHARS}/{cid}/confirm"


# --- 純邏輯（creation.py，不碰資料庫） -----------------------------------------


def test_creation_module_has_no_database_access() -> None:
    import inspect

    source = inspect.getsource(creation)
    for forbidden in ("sqlalchemy", "app.db", "app.models", "Session"):
        assert forbidden not in source, forbidden


def _placements(pairs) -> list[Placement]:
    return [Placement(d, AttributeCode(a)) for d, a in pairs]


def test_spec_example_city_batter_totals_266() -> None:
    placements = creation.parse_allocation(SPEC_DICE, [(p["die"], p["attribute"]) for p in SPEC_ALLOCATION])
    values = creation.preview(OriginCode.CITY, SPEC_DICE, placements)
    assert list(values) == ORDER
    assert values == SPEC_INITIAL
    assert sum(values.values()) == 266
    assert creation.is_complete(SPEC_DICE, placements)
    assert creation.top_two(values) == ["CON", "EYE"]


@pytest.mark.parametrize(
    "origin, bonus",
    [
        (OriginCode.HARBOR, {"POW": 6, "ARM": 4}),
        (OriginCode.MOUNTAIN, {"SPD": 6, "DEF": 4}),
        (OriginCode.CITY, {"CON": 6, "EYE": 4}),
        (OriginCode.CAMPUS, {code: 2 for code in ORDER}),
        (OriginCode.TOWN, {"STA": 6, "CTL": 4}),
    ],
)
def test_origin_bonuses_match_spec_2_3(origin, bonus) -> None:
    values = creation.preview(origin, None, [])
    assert values == {code: 30 + bonus.get(code, 0) for code in ORDER}
    assert sum(values.values()) == 240 + sum(bonus.values())
    assert {c.value: v for c, v in creation.ORIGIN_BONUSES[origin].items()} == bonus


def test_origin_codes_are_the_five_designed() -> None:
    assert {o.value for o in OriginCode} == {"harbor", "mountain", "city", "campus", "town"}


@pytest.mark.parametrize(
    "pairs, code",
    [
        ([(0, "CON")], "invalid_die"),
        ([(6, "CON")], "invalid_die"),
        ([(1, "XYZ")], "invalid_attribute"),
        ([(1, "con")], "invalid_attribute"),
        ([(1, "CON"), (1, "POW")], "die_used_twice"),
        ([(1, "CON"), (1, "CON")], "die_used_twice"),
        ([(1, "CON"), (2, "CON"), (4, "CON"), (5, "CON")], "attribute_dice_cap"),  # 6+4+2+1 = 13
    ],
)
def test_parse_allocation_rejects(pairs, code) -> None:
    with pytest.raises(AllocationError) as exc:
        creation.parse_allocation(SPEC_DICE, pairs)
    assert exc.value.code == code


def test_parse_allocation_allows_partial_and_exactly_12() -> None:
    assert creation.parse_allocation(SPEC_DICE, []) == []
    placed = creation.parse_allocation(SPEC_DICE, [(4, "CON"), (1, "CON"), (2, "CON")])  # 2+6+4 = 12
    assert [p.die for p in placed] == [1, 2, 4]
    assert creation.dice_totals(SPEC_DICE, placed)[AttributeCode.CON] == 12
    assert not creation.is_complete(SPEC_DICE, placed)


def test_cap_error_explains_reason() -> None:
    with pytest.raises(AllocationError) as exc:
        creation.parse_allocation([6, 6, 1, 1, 1], [(1, "POW"), (2, "POW"), (3, "POW")])
    assert "POW" in exc.value.message and "13" in exc.value.message and "12" in exc.value.message


def test_dice_come_from_secrets(monkeypatch) -> None:
    assert creation.dice_source is creation.secure_die
    calls = []
    monkeypatch.setattr(creation.secrets, "randbelow", lambda n: calls.append(n) or 5)
    assert creation.roll_set() == [6, 6, 6, 6, 6]
    assert calls == [6] * 5


def test_secure_dice_stay_in_range() -> None:
    dice = [d for _ in range(200) for d in creation.roll_set()]
    assert set(dice) <= {1, 2, 3, 4, 5, 6}


def test_injected_source_fixes_dice_and_bad_values_rejected() -> None:
    it = iter(SPEC_DICE)
    assert creation.roll_set(lambda: next(it)) == SPEC_DICE
    with pytest.raises(ValueError):
        creation.roll_set(lambda: 7)


def test_roll_log_never_holds_a_third_set() -> None:
    now = datetime(2026, 12, 19, tzinfo=timezone.utc)
    log = creation.with_roll(creation.empty_log(), SPEC_DICE, now)
    log = creation.with_roll(log, SECOND_DICE, now, reroll_key="k")
    state = creation.read_log(log)
    assert (state.dice, state.rerolls_remaining, state.reroll_key) == (SECOND_DICE, 0, "k")
    with pytest.raises(ValueError):
        creation.with_roll(log, SPEC_DICE, now)


def test_top_two_tie_break_uses_standard_order() -> None:
    assert creation.top_two({c: 30 for c in ORDER}) == ["POW", "CON"]


# --- API：共用設定 ------------------------------------------------------------------


@pytest.fixture
def world(client, db_session, monkeypatch):
    """Global switch on, a pilot league switched on, one bound active player."""
    set_life_enabled(monkeypatch, True)
    w = make_life_league(db_session, "Create", enabled=True)
    add_pilot_leagues(monkeypatch, w.league.id)
    user = make_member(db_session, w, "u-create@life.test")
    player = make_player(db_session, w, 5, user=user)
    w.user, w.player, w.headers = user, player, auth_headers(user)
    return w


def _create(client, world, origin="city", lineage="batter"):
    return client.post(CHARS, json={"origin_code": origin, "lineage_code": lineage}, headers=world.headers)


def _draft(resp) -> dict:
    return resp.json()["draft"]


# --- 建立草稿、出身與流派鎖定（驗收 4） ------------------------------------------


def test_create_draft_in_current_season(client, db_session, world) -> None:
    resp = _create(client, world)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert (body["status"], body["version"], body["origin_code"], body["lineage_code"]) == (
        "draft", 1, "city", "batter",
    )
    assert body["draft"] == {
        "origin_code": "city", "lineage_code": "batter", "locked": False, "dice": None, "rerolls_remaining": 1,
        "allocation": [], "dice_totals": {c: 0 for c in ORDER},
        "preview": {c: 30 + {"CON": 6, "EYE": 4}.get(c, 0) for c in ORDER}, "total": 250, "can_confirm": False,
    }
    row = db_session.get(LifeCharacter, body["id"])
    assert (row.season_id, row.player_id, row.league_id) == (world.season.id, world.player.id, world.league.id)
    assert "roll_log" not in body


@pytest.mark.parametrize(
    "origin, bonus",
    [("harbor", {"POW": 6, "ARM": 4}), ("mountain", {"SPD": 6, "DEF": 4}), ("city", {"CON": 6, "EYE": 4}),
     ("campus", {c: 2 for c in ORDER}), ("town", {"STA": 6, "CTL": 4})],
)
def test_each_origin_preview_and_initial_values(client, world, monkeypatch, origin, bonus) -> None:
    fix_dice(monkeypatch, [1, 1, 1, 1, 1])
    cid = _create(client, world, origin=origin).json()["id"]
    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    spread = [{"die": i + 1, "attribute": c} for i, c in enumerate(["DEF", "ARM", "CTL", "STA", "POW"])]
    client.put(allocation(cid), json={"version": 2, "allocation": spread}, headers=world.headers)
    body = client.post(confirm(cid), json={"version": 3}, headers=world.headers).json()
    expected = {c: 30 + bonus.get(c, 0) + (1 if c in {"DEF", "ARM", "CTL", "STA", "POW"} else 0) for c in ORDER}
    assert body["initial_attributes"] == expected
    assert body["total"] == 245 + sum(bonus.values())


def test_origin_and_lineage_editable_before_first_roll_locked_after(client, world, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    same = _create(client, world)
    assert (same.status_code, same.json()["version"]) == (200, 1)  # same content: the same draft, no bump
    changed = _create(client, world, origin="harbor", lineage="pitcher")
    assert changed.status_code == 200
    assert (changed.json()["id"], changed.json()["version"], changed.json()["origin_code"]) == (cid, 2, "harbor")

    client.post(rolls(cid), json={"version": 2}, headers=world.headers)
    again = _create(client, world, origin="harbor", lineage="pitcher")
    assert (again.status_code, again.json()["id"], again.json()["version"]) == (200, cid, 3)
    locked = _create(client, world, origin="city", lineage="pitcher")
    assert locked.status_code == 409
    assert locked.json()["code"] == "origin_locked"
    assert locked.json()["character"]["draft"]["origin_code"] == "harbor"  # current draft returned


def test_unknown_origin_or_lineage_is_422(client, world) -> None:
    assert _create(client, world, origin="atlantis").status_code == 422
    assert _create(client, world, lineage="wizard").status_code == 422


# --- 規格算例（驗收 1）與確認（驗收 5、6） -----------------------------------------


def test_spec_example_end_to_end(client, db_session, world, monkeypatch) -> None:
    dice = fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    rolled = client.post(rolls(cid), json={"version": 1, "reroll": False}, headers=world.headers)
    assert rolled.status_code == 200, rolled.text
    assert (rolled.json()["version"], _draft(rolled)["dice"], _draft(rolled)["locked"]) == (2, SPEC_DICE, True)

    allocated = client.put(allocation(cid), json={"version": 2, "allocation": SPEC_ALLOCATION}, headers=world.headers)
    assert allocated.status_code == 200, allocated.text
    d = _draft(allocated)
    assert (allocated.json()["version"], d["preview"], d["total"], d["can_confirm"]) == (3, SPEC_INITIAL, 266, True)
    assert d["dice_totals"] == {"POW": 4, "CON": 6, "EYE": 3, "SPD": 2, "DEF": 0, "ARM": 0, "CTL": 0, "STA": 1}

    before = datetime.now(timezone.utc)
    done = client.post(confirm(cid), json={"version": 3}, headers=world.headers)
    after = datetime.now(timezone.utc)
    assert done.status_code == 200, done.text
    body = done.json()
    assert body["initial_attributes"] == SPEC_INITIAL and list(body["initial_attributes"]) == ORDER
    assert (body["total"], body["top_attributes"], body["locked_for_season"]) == (266, ["CON", "EYE"], True)
    assert body["character"]["status"] == "active" and body["character"]["version"] == 4
    assert body["character"]["draft"] is None
    activated = datetime.fromisoformat(body["activated_at"])
    assert before <= activated <= after  # server time

    row = db_session.get(LifeCharacter, cid)
    db_session.refresh(row)
    assert (row.status, row.initial_attributes, row.version) == ("active", SPEC_INITIAL, 4)
    assert row.roll_log["confirmed_at"] and dice.sets_drawn == 1


def test_confirm_requires_all_five_dice(client, world, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    resp = client.post(confirm(cid), json={"version": 1}, headers=world.headers)
    assert (resp.status_code, resp.json()["code"]) == (422, "allocation_incomplete")  # not rolled yet
    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    client.put(allocation(cid), json={"version": 2, "allocation": SPEC_ALLOCATION[:4]}, headers=world.headers)
    resp = client.post(confirm(cid), json={"version": 3}, headers=world.headers)
    assert (resp.status_code, resp.json()["code"]) == (422, "allocation_incomplete")


def _confirmed(client, world, monkeypatch) -> int:
    fix_dice(monkeypatch, SPEC_DICE, SECOND_DICE)
    cid = _create(client, world).json()["id"]
    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    client.put(allocation(cid), json={"version": 2, "allocation": SPEC_ALLOCATION}, headers=world.headers)
    assert client.post(confirm(cid), json={"version": 3}, headers=world.headers).status_code == 200
    return cid


def test_repeat_confirm_returns_same_character_and_everything_else_is_409(client, world, monkeypatch) -> None:
    cid = _confirmed(client, world, monkeypatch)
    first = client.post(confirm(cid), json={"version": 3}, headers=world.headers)  # stale version, resend
    second = client.post(confirm(cid), json={"version": 4}, headers=world.headers)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert first.json()["character"]["version"] == 4

    for method, path, payload, headers in [
        ("post", CHARS, {"origin_code": "city", "lineage_code": "batter"}, {}),
        ("post", rolls(cid), {"version": 4}, {}),
        ("post", rolls(cid), {"version": 4, "reroll": True}, {"Idempotency-Key": "k-after"}),
        ("put", allocation(cid), {"version": 4, "allocation": []}, {}),
    ]:
        resp = getattr(client, method)(path, json=payload, headers={**world.headers, **headers})
        assert resp.status_code == 409, (path, resp.text)
        assert resp.json()["code"] == "character_locked"
        assert resp.json()["character"]["status"] == "active"


# --- version（驗收 6） ------------------------------------------------------------


def test_stale_version_409_with_current_draft_and_same_allocation_is_a_noop(client, world, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    stale = client.post(rolls(cid), json={"version": 7}, headers=world.headers)
    assert (stale.status_code, stale.json()["code"]) == (409, "version_conflict")
    assert stale.json()["character"]["version"] == 1 and stale.json()["character"]["draft"]["dice"] is None

    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    part = SPEC_ALLOCATION[:2]
    ok = client.put(allocation(cid), json={"version": 2, "allocation": part}, headers=world.headers)
    assert ok.json()["version"] == 3
    # Same content again, even with an old version: current state, no bump.
    same = client.put(allocation(cid), json={"version": 2, "allocation": list(reversed(part))}, headers=world.headers)
    assert (same.status_code, same.json()["version"]) == (200, 3)
    # Different content with an old version: 409 and the current draft.
    other = client.put(allocation(cid), json={"version": 2, "allocation": SPEC_ALLOCATION}, headers=world.headers)
    assert (other.status_code, other.json()["code"]) == (409, "version_conflict")
    assert other.json()["character"]["draft"]["allocation"] == part
    # Withdrawing dice (partial allocation) is a normal change.
    back = client.put(allocation(cid), json={"version": 3, "allocation": []}, headers=world.headers)
    assert (back.status_code, back.json()["version"], _draft(back)["allocation"]) == (200, 4, [])
    stale_confirm = client.post(confirm(cid), json={"version": 1}, headers=world.headers)
    assert (stale_confirm.status_code, stale_confirm.json()["code"]) == (409, "version_conflict")


# --- 擲骰與重擲（驗收 2，單一連線部分） -------------------------------------------


def test_first_roll_resend_and_reroll_rules(client, world, monkeypatch) -> None:
    dice = fix_dice(monkeypatch, SPEC_DICE, SECOND_DICE)
    cid = _create(client, world).json()["id"]
    first = client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    resend = client.post(rolls(cid), json={"version": 1}, headers=world.headers)  # same request again
    assert first.json() == resend.json() and _draft(first)["dice"] == SPEC_DICE and dice.sets_drawn == 1

    client.put(allocation(cid), json={"version": 2, "allocation": SPEC_ALLOCATION[:3]}, headers=world.headers)
    no_key = client.post(rolls(cid), json={"version": 3, "reroll": True}, headers=world.headers)
    assert (no_key.status_code, no_key.json()["code"]) == (422, "idempotency_key_required")
    blank = client.post(rolls(cid), json={"version": 3, "reroll": True},
                        headers={**world.headers, "Idempotency-Key": "  "})
    assert blank.status_code == 422 and dice.sets_drawn == 1

    key = {**world.headers, "Idempotency-Key": "reroll-A"}
    rerolled = client.post(rolls(cid), json={"version": 3, "reroll": True}, headers=key)
    assert rerolled.status_code == 200
    d = _draft(rerolled)
    assert (d["dice"], d["allocation"], d["rerolls_remaining"], rerolled.json()["version"]) == (SECOND_DICE, [], 0, 4)
    resent = client.post(rolls(cid), json={"version": 3, "reroll": True}, headers=key)  # same key, old version
    assert resent.json() == rerolled.json()
    new_key = client.post(rolls(cid), json={"version": 4, "reroll": True},
                          headers={**world.headers, "Idempotency-Key": "reroll-B"})
    assert (new_key.status_code, new_key.json()["code"]) == (409, "reroll_used")
    plain = client.post(rolls(cid), json={"version": 4}, headers=world.headers)
    assert _draft(plain)["dice"] == SECOND_DICE
    assert dice.sets_drawn == 2  # never a third set


def test_reroll_before_first_roll_is_422(client, world, monkeypatch) -> None:
    dice = fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    resp = client.post(rolls(cid), json={"version": 1, "reroll": True},
                       headers={**world.headers, "Idempotency-Key": "k"})
    assert (resp.status_code, resp.json()["code"]) == (422, "not_rolled")
    assert dice.sets_drawn == 0


# --- 配點（驗收 3，C02） ------------------------------------------------------------


def test_c02_cap_12_then_move_back_and_confirm(client, world, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    twelve = [{"die": 1, "attribute": "CON"}, {"die": 2, "attribute": "CON"}, {"die": 4, "attribute": "CON"}]
    ok = client.put(allocation(cid), json={"version": 2, "allocation": twelve}, headers=world.headers)
    assert ok.status_code == 200 and _draft(ok)["dice_totals"]["CON"] == 12

    over = client.put(allocation(cid), json={"version": 3, "allocation": [*twelve, {"die": 5, "attribute": "CON"}]},
                      headers=world.headers)
    assert over.status_code == 422
    assert over.json()["code"] == "attribute_dice_cap"
    assert "CON" in over.json()["detail"] and "12" in over.json()["detail"]
    cannot = client.post(confirm(cid), json={"version": 3}, headers=world.headers)
    assert cannot.status_code == 422  # cap exceeded: never stored, still incomplete

    moved = client.put(allocation(cid), json={"version": 3, "allocation": SPEC_ALLOCATION}, headers=world.headers)
    assert moved.status_code == 200 and _draft(moved)["total"] == 266
    done = client.post(confirm(cid), json={"version": 4}, headers=world.headers)
    assert done.status_code == 200
    assert (done.json()["initial_attributes"], done.json()["total"]) == (SPEC_INITIAL, 266)


@pytest.mark.parametrize(
    "items, code",
    [
        ([{"die": 1, "attribute": "CON"}, {"die": 1, "attribute": "POW"}], "die_used_twice"),
        ([{"die": 0, "attribute": "CON"}], "invalid_die"),
        ([{"die": 6, "attribute": "CON"}], "invalid_die"),
        ([{"die": 1, "attribute": "LUCK"}], "invalid_attribute"),
    ],
)
def test_allocation_input_errors_are_422(client, world, monkeypatch, items, code) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    resp = client.put(allocation(cid), json={"version": 2, "allocation": items}, headers=world.headers)
    assert (resp.status_code, resp.json()["code"]) == (422, code)


def test_allocation_before_rolling_is_422(client, world) -> None:
    cid = _create(client, world).json()["id"]
    resp = client.put(allocation(cid), json={"version": 1, "allocation": SPEC_ALLOCATION}, headers=world.headers)
    assert (resp.status_code, resp.json()["code"]) == (422, "not_rolled")


# --- 草稿恢復（驗收 7） -------------------------------------------------------------


def test_me_restores_the_same_draft_without_roll_log(client, world, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE, SECOND_DICE)
    cid = _create(client, world).json()["id"]
    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    client.post(rolls(cid), json={"version": 2, "reroll": True}, headers={**world.headers, "Idempotency-Key": "k"})
    last = client.put(allocation(cid), json={"version": 3, "allocation": SPEC_ALLOCATION[:2]}, headers=world.headers)

    device_a = client.get(ME, headers=world.headers).json()["character"]
    device_b = client.get(ME, headers=auth_headers(world.user)).json()["character"]  # another login, same user
    assert device_a == device_b == last.json()
    draft = device_a["draft"]
    assert set(draft) == {
        "origin_code", "lineage_code", "locked", "dice", "rerolls_remaining", "allocation", "dice_totals",
        "preview", "total", "can_confirm",
    }
    assert (draft["dice"], draft["rerolls_remaining"], draft["can_confirm"]) == (SECOND_DICE, 0, False)
    assert draft["preview"] == {c: 30 + {"CON": 6 + 5, "EYE": 4, "POW": 5}.get(c, 0) for c in ORDER}
    body_text = client.get(ME, headers=world.headers).text
    for private in ('"roll_log"', '"rolls"', '"reroll_key"', '"rolled_at"', '"confirmed_at"'):
        assert private not in body_text


def _can_create(client, world) -> bool:
    return client.get(ME, headers=world.headers).json()["player"]["can_create"]


def test_me_player_can_create_follows_the_create_rules(client, db_session, world, monkeypatch) -> None:
    """BL07 A4：can_create 與建立／繼續創角的條件一致（設計 §6.2、§6.4）。"""
    assert _can_create(client, world) is True
    world.player.status = "left"
    db_session.flush()
    assert _can_create(client, world) is False
    world.player.status = "active"
    world.team.status = "inactive"
    db_session.flush()
    assert _can_create(client, world) is False
    world.team.status = "active"
    world.season.is_current = False
    db_session.flush()
    assert _can_create(client, world) is False
    world.season.is_current = True
    db_session.flush()
    assert _can_create(client, world) is True
    # It agrees with what creating actually does, with a draft in progress too.
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    assert _can_create(client, world) is True
    world.player.status = "left"
    db_session.flush()
    assert _can_create(client, world) is False
    resp = client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    assert (resp.status_code, resp.json()["code"]) == (403, "player_inactive")


def test_me_active_character_has_total_and_top_attributes_like_confirm(client, world, monkeypatch) -> None:
    """BL07 A4：重整後 /me 的 total 與 top_attributes 和剛確認時的回應相同。"""
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    draft = client.put(allocation(cid), json={"version": 2, "allocation": SPEC_ALLOCATION}, headers=world.headers)
    assert (draft.json()["total"], draft.json()["top_attributes"]) == (None, None)  # draft: not yet
    confirmed = client.post(confirm(cid), json={"version": 3}, headers=world.headers).json()
    me = client.get(ME, headers=world.headers).json()["character"]
    assert (me["total"], me["top_attributes"]) == (confirmed["total"], confirmed["top_attributes"]) == (266, ["CON", "EYE"])
    assert confirmed["character"] == me


def test_me_top_attributes_tie_break_matches_confirm(client, db_session, world) -> None:
    """同分時照標準順序 POW, CON, EYE, SPD, DEF, ARM, CTL, STA（與 creation.top_two 相同）。"""
    attrs = {c: 30 for c in ORDER} | {"STA": 40, "DEF": 40, "CON": 40}
    make_character(db_session, league_id=world.league.id, season_id=world.season.id, player_id=world.player.id,
                   status="active", origin_code="campus", lineage_code="batter", initial_attributes=attrs,
                   activated_at=datetime(2026, 12, 1, tzinfo=timezone.utc))
    me = client.get(ME, headers=world.headers).json()["character"]
    assert (me["total"], me["top_attributes"]) == (sum(attrs.values()), ["CON", "DEF"])


# --- 前端靜態對照（BL07 驗收 9） -------------------------------------------------------

SHARED_CATALOG = Path(__file__).resolve().parents[2] / "frontend/src/life/__fixtures__/creation-catalog.shared.json"


def test_frontend_shared_catalog_matches_backend() -> None:
    """前端 catalog.ts 由 catalog.test.ts 對這份 JSON 比對；這裡把同一份 JSON 對後端比對，
    兩邊任何一邊改數值都會有測試失敗。"""
    from app.life.engine import _lineage_weight
    from app.life.r1_params import LineageCode, R1Params

    shared = json.loads(SHARED_CATALOG.read_text(encoding="utf-8"))
    assert shared["attribute_order"] == [a.value for a in creation.ALL_ATTRIBUTES]
    assert (shared["base_value"], shared["dice_per_set"], shared["die_sides"]) == (
        creation.BASE_VALUE, creation.DICE_PER_SET, creation.DIE_SIDES)
    assert (shared["max_dice_per_attribute"], shared["max_roll_sets"]) == (
        creation.MAX_DICE_PER_ATTRIBUTE, creation.MAX_ROLL_SETS)
    assert shared["origins"] == {
        origin.value: {a.value: v for a, v in bonus.items()} for origin, bonus in creation.ORIGIN_BONUSES.items()
    }

    params = R1Params()
    lineages = shared["lineages"]
    assert set(lineages) == {code.value for code in LineageCode}
    for code in LineageCode:
        entry = lineages[code.value]
        cap = params.cap_two_way if code is LineageCode.TWO_WAY else params.cap_standard
        assert Decimal(entry["cap"]) == cap, code
        if code is LineageCode.ROOKIE:
            assert [Decimal(str(w)) for w in entry["phase_weights"]] == [
                params.rookie_early_weight, params.rookie_middle_weight, params.rookie_late_weight]
            continue
        for attr in creation.ALL_ATTRIBUTES:
            got = _lineage_weight(lineage=code, attr=attr, rookie_weight=Decimal("1"), params=params)
            assert Decimal(str(entry["weights"][attr.value])) == got, (code, attr)

    example = shared["spec_example"]
    placements = creation.parse_allocation(
        example["dice"], [(p["die"], p["attribute"]) for p in example["allocation"]])
    preview = creation.preview(OriginCode(example["origin"]), example["dice"], placements)
    assert preview == example["attributes"]
    assert sum(preview.values()) == example["total"]
    assert creation.top_two(preview) == example["top_attributes"]


# --- 授權（驗收 8，P01） ------------------------------------------------------------


def _id_routes(cid) -> list[tuple[str, str, dict]]:
    return [
        ("post", rolls(cid), {"version": 1}),
        ("put", allocation(cid), {"version": 1, "allocation": []}),
        ("post", confirm(cid), {"version": 1}),
    ]


def test_other_users_other_leagues_and_missing_characters_are_the_same_404(client, db_session, world) -> None:
    mine = _create(client, world).json()["id"]
    other_user = make_member(db_session, world, "u-other-create@life.test")
    theirs = make_character(db_session, league_id=world.league.id, season_id=world.season.id,
                            player_id=make_player(db_session, world, 6, user=other_user).id).id
    b = make_life_league(db_session, "CreateB", enabled=True)
    foreign = make_character(db_session, league_id=b.league.id, season_id=b.season.id,
                             player_id=make_player(db_session, b, 1, user=make_member(db_session, b, "ub@x.test")).id).id

    reference = None
    for cid in (theirs, foreign, 987_654_321, "99999999999999999999999", "abc", "-1", "0"):
        for method, path, payload in _id_routes(cid):
            resp = getattr(client, method)(path, json=payload, headers=world.headers)
            assert resp.status_code == 404, (cid, path, resp.text)
            assert resp.headers["cache-control"] == NO_STORE
            reference = reference or resp.content
            assert resp.content == reference, (cid, path)
    # Junk bodies don't change that (ownership is checked before the body).
    resp = client.post(rolls(theirs), json={"nonsense": True}, headers=world.headers)
    assert (resp.status_code, resp.content) == (404, reference)
    # The owner can use their own.
    assert client.post(rolls(mine), json={"version": 1}, headers=world.headers).status_code == 200


def test_player_id_and_user_id_are_not_accepted(client, db_session, world) -> None:
    other_user = make_member(db_session, world, "u-pid@life.test")
    other_player = make_player(db_session, world, 7, user=other_user)
    resp = client.post(
        CHARS, params={"player_id": other_player.id, "user_id": other_user.id},
        json={"origin_code": "city", "lineage_code": "batter", "player_id": other_player.id,
              "user_id": other_user.id, "season_id": 1},
        headers=world.headers,
    )
    assert resp.status_code == 201
    row = db_session.get(LifeCharacter, resp.json()["id"])
    assert (row.player_id, row.season_id) == (world.player.id, world.season.id)
    assert db_session.query(LifeCharacter).filter(LifeCharacter.player_id == other_player.id).count() == 0


def test_switch_layers_off_give_404_on_all_creation_routes(client, db_session, world, monkeypatch) -> None:
    cid = _create(client, world).json()["id"]
    routes = [("post", CHARS, {"origin_code": "city", "lineage_code": "batter"}), *_id_routes(cid)]

    # Invalid bodies too: the league switches are checked before the body (BL07 A2).
    junk = [("post", CHARS, {"origin_code": "nowhere", "lineage_code": "batter"}), ("post", CHARS, {}),
            ("post", CHARS, None), ("post", rolls(cid), {"version": "x"}), ("post", confirm(cid), {})]

    def all_404():
        for method, path, payload in [*routes, *junk]:
            resp = getattr(client, method)(path, json=payload, headers=world.headers)
            assert (resp.status_code, resp.json()) == (404, {"detail": "not found", "code": "not_found"}), path

    set_league_enabled(db_session, world.league.id, False)
    all_404()
    set_league_enabled(db_session, world.league.id, True)
    set_pilot_leagues(monkeypatch)
    all_404()
    add_pilot_leagues(monkeypatch, world.league.id)
    set_life_enabled(monkeypatch, False)
    all_404()


def test_super_admin_403_and_anonymous_401(client, db_session, world) -> None:
    cid = _create(client, world).json()["id"]
    sa = make_user(db_session, email="sa-create@life.test", role="super_admin", league_id=None)
    for method, path, payload in [("post", CHARS, {"origin_code": "city", "lineage_code": "batter"}),
                                  *_id_routes(cid)]:
        assert getattr(client, method)(path, json=payload, headers=auth_headers(sa)).status_code == 403
        assert getattr(client, method)(path, json=payload).status_code == 401


def test_cannot_create_unbound_inactive_or_without_current_season(client, db_session, world) -> None:
    unbound = make_member(db_session, world, "u-unbound-create@life.test")
    resp = client.post(CHARS, json={"origin_code": "city", "lineage_code": "batter"}, headers=auth_headers(unbound))
    assert (resp.status_code, resp.json()["code"]) == (403, "player_unbound")

    world.player.status = "left"
    db_session.flush()
    resp = _create(client, world)
    assert (resp.status_code, resp.json()["code"]) == (403, "player_inactive")
    assert "建立或繼續創角" in resp.json()["detail"]
    world.player.status = "active"
    world.team.status = "inactive"
    db_session.flush()
    resp = _create(client, world)
    assert (resp.status_code, resp.json()["code"]) == (403, "player_inactive")
    world.team.status = "active"
    world.season.is_current = False
    db_session.flush()
    resp = _create(client, world)
    assert (resp.status_code, resp.json()["code"]) == (422, "no_current_season")
    assert db_session.query(LifeCharacter).count() == 0


def test_only_current_season(client, db_session, world) -> None:
    world.season.is_current = False
    new = Season(league_id=world.league.id, year=2027, name="2027 合成季", innings_per_game=7, is_current=True)
    db_session.add(new)
    db_session.flush()
    body = _create(client, world).json()
    assert db_session.get(LifeCharacter, body["id"]).season_id == new.id


def test_draft_of_a_past_season_or_after_leaving_cannot_continue(client, db_session, world, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    cid = _create(client, world).json()["id"]
    world.player.status = "left"
    db_session.flush()
    resp = client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    assert (resp.status_code, resp.json()["code"]) == (403, "player_inactive")
    assert "建立或繼續創角" in resp.json()["detail"]
    world.player.status = "active"
    world.season.is_current = False
    db_session.add(Season(league_id=world.league.id, year=2027, name="2027", innings_per_game=7, is_current=True))
    db_session.flush()
    resp = client.post(rolls(cid), json={"version": 1}, headers=world.headers)
    assert (resp.status_code, resp.json()["code"]) == (422, "season_not_current")


# --- Cache-Control（驗收 9） --------------------------------------------------------


def test_creation_responses_are_no_store(client, db_session, world, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    created = _create(client, world)
    cid = created.json()["id"]
    responses = [
        created,  # 201
        _create(client, world, origin="town"),  # 200
        client.post(rolls(cid), json={"version": 9}, headers=world.headers),  # 409
        client.post(rolls(cid), json={"version": 2, "reroll": True}, headers=world.headers),  # 422
        client.post(rolls(987_654_321), json={"version": 1}, headers=world.headers),  # 404
        client.post(CHARS, json={"origin_code": "city", "lineage_code": "batter"}),  # 401
        client.post(CHARS, json={"origin_code": "city", "lineage_code": "batter"},
                    headers=auth_headers(make_member(db_session, world, "u-ns2@life.test"))),  # 403 unbound
    ]
    assert [r.status_code for r in responses] == [201, 200, 409, 422, 404, 401, 403]
    for r in responses:
        assert r.headers["cache-control"] == NO_STORE


# --- 並發：兩條獨立連線（驗收 2 的 C01、驗收 5 的同時確認） ------------------------


def _together(*calls):
    """Runs each call in its own thread (own TestClient, own DB session via the
    app's real get_db), released together."""
    barrier = threading.Barrier(len(calls))
    results: list = [None] * len(calls)

    def run(i, fn):
        client = TestClient(fastapi_app)
        barrier.wait()
        results[i] = fn(client)

    threads = [threading.Thread(target=run, args=(i, fn)) for i, fn in enumerate(calls)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    assert not any(t.is_alive() for t in threads), "concurrent request still blocked after 60s"
    return results


@pytest.fixture
def live(db_engine, migrated_schema, monkeypatch):
    set_life_enabled(monkeypatch, True)
    assert not fastapi_app.dependency_overrides  # real get_db: separate connections

    # 並發請求走 app 的連線池；每次取出連線都設 lock_timeout，搶不到鎖就報錯而不是無限等待。
    def _lock_timeout(dbapi_conn, _record, _proxy):
        with dbapi_conn.cursor() as cur:
            cur.execute("SET lock_timeout = '15s'")
        dbapi_conn.commit()

    event.listen(app_engine, "checkout", _lock_timeout)
    with app_engine.connect() as conn:
        assert conn.execute(text("SHOW lock_timeout")).scalar() == "15s"

    @contextlib.contextmanager
    def make(suffix):
        with committed_creation_world(db_engine, suffix) as w:
            add_pilot_leagues(monkeypatch, w.league_id)
            w.headers = token_headers(w.user, w.league_id)
            yield w

    try:
        yield make
    finally:
        event.remove(app_engine, "checkout", _lock_timeout)
        app_engine.dispose()  # 帶著 lock_timeout 的連線不留在池裡


@contextlib.contextmanager
def slow_commits():
    """Every app session waits 0.3 s just before committing, so two concurrent
    requests have both read the row before either writes: without the row
    lock or the advisory lock they would both act on the same state."""
    def hold(_session):
        time.sleep(0.3)

    event.listen(SessionLocal, "before_commit", hold)
    try:
        yield
    finally:
        event.remove(SessionLocal, "before_commit", hold)


@contextlib.contextmanager
def count_character_updates():
    """Counts UPDATE life_characters statements the app sends meanwhile."""
    seen: list[str] = []

    def after(_conn, _cursor, statement, *_args):
        if statement.lstrip().upper().startswith("UPDATE LIFE_CHARACTERS"):
            seen.append(statement)

    event.listen(app_engine, "after_cursor_execute", after)
    try:
        yield seen
    finally:
        event.remove(app_engine, "after_cursor_execute", after)


def _row(db_engine, cid):
    with db_engine.connect() as conn:
        return conn.execute(text("SELECT status, version, roll_log, activated_at FROM life_characters WHERE id = :i"),
                            {"i": cid}).one()


def test_c01_two_devices_resend_first_roll_and_reroll(db_engine, live, monkeypatch) -> None:
    dice = fix_dice(monkeypatch, SPEC_DICE, SECOND_DICE, [1, 1, 1, 1, 1], delay=0.3)
    with live("C01") as w:
        c = TestClient(fastapi_app)
        cid = c.post(CHARS, json={"origin_code": "city", "lineage_code": "batter"}, headers=w.headers).json()["id"]

        a, b = _together(*[lambda cl: cl.post(rolls(cid), json={"version": 1}, headers=w.headers)] * 2)
        assert (a.status_code, b.status_code) == (200, 200)
        assert a.json() == b.json() and a.json()["draft"]["dice"] == SPEC_DICE
        assert dice.sets_drawn == 1

        key = {**w.headers, "Idempotency-Key": "same-key"}
        a, b = _together(*[lambda cl: cl.post(rolls(cid), json={"version": 2, "reroll": True}, headers=key)] * 2)
        assert (a.status_code, b.status_code) == (200, 200)
        assert a.json() == b.json() and a.json()["draft"]["dice"] == SECOND_DICE
        assert dice.sets_drawn == 2

        late = c.post(rolls(cid), json={"version": 3, "reroll": True},
                      headers={**w.headers, "Idempotency-Key": "another-key"})
        assert (late.status_code, late.json()["code"]) == (409, "reroll_used")
        assert dice.sets_drawn == 2
        assert len(_row(db_engine, cid).roll_log["rolls"]) == 2


def test_c01_two_devices_reroll_with_different_keys(db_engine, live, monkeypatch) -> None:
    dice = fix_dice(monkeypatch, SPEC_DICE, SECOND_DICE, [1, 1, 1, 1, 1], delay=0.3)
    with live("C01B") as w:
        c = TestClient(fastapi_app)
        cid = c.post(CHARS, json={"origin_code": "city", "lineage_code": "batter"}, headers=w.headers).json()["id"]
        c.post(rolls(cid), json={"version": 1}, headers=w.headers)

        results = _together(*[
            (lambda k: lambda cl: cl.post(rolls(cid), json={"version": 2, "reroll": True},
                                          headers={**w.headers, "Idempotency-Key": k}))(k)
            for k in ("device-A", "device-B")
        ])
        assert sorted(r.status_code for r in results) == [200, 409]
        winner = next(r for r in results if r.status_code == 200)
        loser = next(r for r in results if r.status_code == 409)
        assert loser.json()["code"] == "reroll_used"
        assert loser.json()["character"]["draft"]["dice"] == winner.json()["draft"]["dice"] == SECOND_DICE
        assert dice.sets_drawn == 2
        assert len(_row(db_engine, cid).roll_log["rolls"]) == 2


def test_two_devices_confirm_at_once_only_one_takes_effect(db_engine, live, monkeypatch) -> None:
    fix_dice(monkeypatch, SPEC_DICE)
    with live("Confirm") as w:
        c = TestClient(fastapi_app)
        cid = c.post(CHARS, json={"origin_code": "city", "lineage_code": "batter"}, headers=w.headers).json()["id"]
        c.post(rolls(cid), json={"version": 1}, headers=w.headers)
        c.put(allocation(cid), json={"version": 2, "allocation": SPEC_ALLOCATION}, headers=w.headers)

        with slow_commits(), count_character_updates() as updates:
            a, b = _together(*[lambda cl: cl.post(confirm(cid), json={"version": 3}, headers=w.headers)] * 2)
        assert len(updates) == 1  # the second request saw the confirmed row and wrote nothing
        assert (a.status_code, b.status_code) == (200, 200)
        assert a.json() == b.json()
        assert a.json()["character"]["version"] == 4 and a.json()["total"] == 266
        status, version, log, activated_at = _row(db_engine, cid)
        assert (status, version) == ("active", 4)
        assert datetime.fromisoformat(a.json()["activated_at"]) == activated_at


def test_two_devices_create_at_once_one_draft(db_engine, live) -> None:
    with live("Create2") as w:
        with slow_commits():
            a, b = _together(*[
                lambda cl: cl.post(CHARS, json={"origin_code": "city", "lineage_code": "batter"}, headers=w.headers),
            ] * 2)
        assert sorted((a.status_code, b.status_code)) == [200, 201]
        assert a.json()["id"] == b.json()["id"]
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT count(*) FROM life_characters WHERE league_id = :l"),
                                {"l": w.league_id}).scalar_one() == 1

