from tests.conftest import auth_headers, make_user
from tests.rtba_sample import build_rtba_game, finalize_rtba_game


def test_report_image_generates_and_caches(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Img")
    finalize_rtba_game(client, fixture)
    game_id = fixture["game"].id
    admin = fixture["admin"]

    resp = client.get(f"/api/v1/games/{game_id}/report/image", headers=auth_headers(admin))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["cached"] is False
    assert body["url"]
    assert body["template_version"] == "3"  # "2" by T03 (Ghost rows), "3" by T53 (bundled fonts)
    first_url = body["url"]

    # A second request with the same data_version reuses the cached PNG.
    resp2 = client.get(f"/api/v1/games/{game_id}/report/image", headers=auth_headers(admin))
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert body2["cached"] is True
    assert body2["url"] == first_url


def test_report_image_not_available_before_final(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "NotFinal")

    resp = client.get(
        f"/api/v1/games/{fixture['game'].id}/report/image", headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 422


def test_report_image_visible_to_power_and_user_roles(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Roles")
    finalize_rtba_game(client, fixture)
    league = fixture["league"]
    power = make_user(db_session, email="power@report-img.test", role="power", league_id=league.id)
    user = make_user(db_session, email="user@report-img.test", role="user", league_id=league.id)

    for account in (power, user):
        resp = client.get(
            f"/api/v1/games/{fixture['game'].id}/report/image", headers=auth_headers(account),
        )
        assert resp.status_code == 200


def test_report_image_regenerates_after_reopen_and_refinalize(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Reopen")
    finalize_rtba_game(client, fixture)
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])

    first = client.get(f"/api/v1/games/{game_id}/report/image", headers=headers).json()

    current_version = client.get(f"/api/v1/games/{game_id}", headers=headers).json()["data_version"]
    reopen = client.post(
        f"/api/v1/games/{game_id}/reopen",
        json={"reason": "correction", "data_version": current_version},
        headers=headers,
    )
    assert reopen.status_code == 200

    reopened_version = reopen.json()["data_version"]
    refinalize = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": reopened_version},
        headers={**headers, "Idempotency-Key": f"reopen-refinalize-{game_id}"},
    )
    assert refinalize.status_code == 200
    assert refinalize.json()["needs_confirmation"] is False

    second = client.get(f"/api/v1/games/{game_id}/report/image", headers=headers).json()
    assert second["cached"] is False
    assert second["data_version"] != first["data_version"]


def test_report_image_cross_tenant_is_404(client, db_session) -> None:
    fixture_a = build_rtba_game(client, db_session, "TenA")
    fixture_b = build_rtba_game(client, db_session, "TenB")
    finalize_rtba_game(client, fixture_b)

    resp = client.get(
        f"/api/v1/games/{fixture_b['game'].id}/report/image", headers=auth_headers(fixture_a["admin"]),
    )
    assert resp.status_code == 404
