from tests.conftest import auth_headers
from tests.rtba_sample import build_rtba_game, finalize_rtba_game


def test_admin_can_set_mvp_on_a_final_game_without_reopening(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Mvp")
    finalize_rtba_game(client, fixture)
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])

    lineup = client.get(
        f"/api/v1/games/{game_id}/lineups/{fixture['away_team'].id}", headers=headers,
    ).json()
    roster_id = lineup[0]["roster_id"]

    resp = client.patch(f"/api/v1/games/{game_id}", json={"mvp_roster_id": roster_id}, headers=headers)
    assert resp.status_code == 200
    assert resp.json()["mvp_roster_id"] == roster_id
    assert resp.json()["status"] == "final"  # setting MVP doesn't disturb game status


def test_mvp_must_belong_to_one_of_the_games_teams(client, db_session) -> None:
    fixture_a = build_rtba_game(client, db_session, "MvpBadA")
    finalize_rtba_game(client, fixture_a)
    fixture_b = build_rtba_game(client, db_session, "MvpBadB")
    finalize_rtba_game(client, fixture_b)
    headers = auth_headers(fixture_a["admin"])

    other_lineup = client.get(
        f"/api/v1/games/{fixture_b['game'].id}/lineups/{fixture_b['away_team'].id}",
        headers=auth_headers(fixture_b["admin"]),
    ).json()
    foreign_roster_id = other_lineup[0]["roster_id"]

    resp = client.patch(
        f"/api/v1/games/{fixture_a['game'].id}",
        json={"mvp_roster_id": foreign_roster_id},
        headers=headers,
    )
    assert resp.status_code == 422


def test_other_fields_still_blocked_on_final_game(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "MvpGuard")
    finalize_rtba_game(client, fixture)
    headers = auth_headers(fixture["admin"])

    resp = client.patch(
        f"/api/v1/games/{fixture['game'].id}", json={"venue": "New Venue"}, headers=headers,
    )
    assert resp.status_code == 409
