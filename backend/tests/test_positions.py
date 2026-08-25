from tests.conftest import auth_headers, make_league, make_user
from tests.rtba_sample import build_rtba_game


def _setup(db_session, suffix: str):
    league = make_league(db_session, name=f"Pos {suffix}", slug=f"pos-{suffix.lower()}")
    admin = make_user(db_session, email=f"admin@pos-{suffix.lower()}.test", role="admin", league_id=league.id)
    return league, admin


def test_new_league_is_seeded_with_10_default_positions(client, db_session) -> None:
    league, admin = _setup(db_session, "Seed")

    resp = client.get("/api/v1/positions", headers=auth_headers(admin))
    assert resp.status_code == 200
    body = resp.json()
    assert len(body) == 10
    codes = {p["code"] for p in body}
    assert codes == {"P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH"}
    assert all(p["is_custom"] is False for p in body)
    # sorted by sort_order — P (投手) leads
    assert body[0]["code"] == "P"


def test_softball_league_gets_the_softball_position_list(client, db_session) -> None:
    league = make_league(db_session, name="Softball Pos", slug="pos-softball", sport="softball")
    admin = make_user(db_session, email="admin@pos-softball.test", role="admin", league_id=league.id)

    resp = client.get("/api/v1/positions", headers=auth_headers(admin))
    assert resp.status_code == 200
    body = resp.json()
    codes = {p["code"] for p in body}
    # 自由手 (SF, rover) instead of DH — no bare DH in a softball league's list
    assert codes == {"P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "SF"}
    assert "DH" not in codes
    assert next(p for p in body if p["code"] == "SF")["name_zh"] == "自由手"


def test_post_admin_leagues_seeds_the_right_sport_position_list(client, db_session) -> None:
    super_admin = make_user(db_session, email="super@pos-create.test", role="super_admin", league_id=None)

    resp = client.post(
        "/api/v1/admin/leagues",
        json={"name": "New Softball League", "slug": "new-softball-league", "sport": "softball"},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 201
    league_id = resp.json()["id"]
    assert resp.json()["sport"] == "softball"

    admin = make_user(
        db_session, email="admin@new-softball-league.test", role="admin", league_id=league_id,
    )
    positions_resp = client.get("/api/v1/positions", headers=auth_headers(admin))
    codes = {p["code"] for p in positions_resp.json()}
    assert "SF" in codes
    assert "DH" not in codes


def test_admin_can_create_custom_position(client, db_session) -> None:
    league, admin = _setup(db_session, "Custom")

    resp = client.post(
        "/api/v1/positions", json={"code": "UT", "name_zh": "工具人", "sort_order": 11},
        headers=auth_headers(admin),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["code"] == "UT"
    assert body["is_custom"] is True

    list_resp = client.get("/api/v1/positions", headers=auth_headers(admin))
    assert len(list_resp.json()) == 11


def test_power_cannot_create_position(client, db_session) -> None:
    league, _admin = _setup(db_session, "Perm")
    power = make_user(db_session, email="power@pos-perm.test", role="power", league_id=league.id)

    resp = client.post(
        "/api/v1/positions", json={"code": "UT", "name_zh": "工具人"}, headers=auth_headers(power),
    )
    assert resp.status_code == 403


def test_default_position_cannot_be_edited_or_deleted(client, db_session) -> None:
    league, admin = _setup(db_session, "Guard")
    headers = auth_headers(admin)
    positions = client.get("/api/v1/positions", headers=headers).json()
    default_position = next(p for p in positions if p["code"] == "P")

    patch_resp = client.patch(
        f"/api/v1/positions/{default_position['id']}", json={"name_zh": "改名"}, headers=headers,
    )
    assert patch_resp.status_code == 422

    delete_resp = client.delete(f"/api/v1/positions/{default_position['id']}", headers=headers)
    assert delete_resp.status_code == 422


def test_custom_position_can_be_edited_and_deactivated(client, db_session) -> None:
    league, admin = _setup(db_session, "Edit")
    headers = auth_headers(admin)
    created = client.post(
        "/api/v1/positions", json={"code": "UT", "name_zh": "工具人"}, headers=headers,
    ).json()

    patch_resp = client.patch(
        f"/api/v1/positions/{created['id']}", json={"name_zh": "備用"}, headers=headers,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["name_zh"] == "備用"

    delete_resp = client.delete(f"/api/v1/positions/{created['id']}", headers=headers)
    assert delete_resp.status_code == 204

    active_positions = client.get("/api/v1/positions", headers=headers).json()
    assert created["id"] not in {p["id"] for p in active_positions}


def test_positions_cross_tenant_is_404(client, db_session) -> None:
    _league_a, admin_a = _setup(db_session, "TenA")
    league_b, _admin_b = _setup(db_session, "TenB")
    positions_b = client.get("/api/v1/positions", headers=auth_headers(_admin_b)).json()

    resp = client.patch(
        f"/api/v1/positions/{positions_b[0]['id']}", json={"name_zh": "x"}, headers=auth_headers(admin_a),
    )
    assert resp.status_code == 404


def test_lineup_rejects_unknown_position_id(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "BadPos")

    resp = client.put(
        f"/api/v1/games/{fixture['game'].id}/lineups/{fixture['home_team'].id}",
        json={
            "rows": [{"number": 1, "bat_order": 1, "position_id": 999999}],
            "data_version": fixture["data_version"],
        },
        headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 422


def test_lineup_position_resolves_in_boxscore(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "BoxPos")
    from tests.rtba_sample import finalize_rtba_game

    finalize_rtba_game(client, fixture)

    resp = client.get(
        f"/api/v1/games/{fixture['game'].id}/boxscore", headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 200
    body = resp.json()
    # batter #1 on both teams was assigned "P" (pitcher) by the fixture's position rotation
    home_row1 = next(r for r in body["home"]["batting"] if r["order"] == 1)
    assert home_row1["pos"] == "P"
