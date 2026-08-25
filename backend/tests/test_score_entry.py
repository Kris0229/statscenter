from app.models import AuditLog
from tests.conftest import auth_headers, make_user
from tests.rtba_sample import build_rtba_game, finalize_rtba_game


def test_rtba_sample_game_validates_and_finalizes_cleanly(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Happy")
    game_id = fixture["game"].id
    admin = fixture["admin"]

    validate_resp = client.post(
        f"/api/v1/games/{game_id}/validate", headers=auth_headers(admin),
    )
    assert validate_resp.status_code == 200
    body = validate_resp.json()
    assert body["ok"] is True
    checks_by_name = {c["name"]: c for c in body["checks"]}
    assert checks_by_name["batting_h_vs_opponent_pitching_h"]["ok"] is True
    assert checks_by_name["batting_r_vs_opponent_pitching_r_and_innings"]["ok"] is True
    assert checks_by_name["batting_so_vs_opponent_pitching_so"]["ok"] is True
    assert checks_by_name["batting_bbhp_vs_opponent_pitching_bbhp"]["ok"] is True
    # No per-player E entered -> the advisory error check is skipped, not warned (§4.4).
    assert "per_player_errors_vs_team_errors" not in checks_by_name

    finalize_body = finalize_rtba_game(client, fixture)
    finalized = finalize_body["game"]
    assert finalized["status"] == "final"
    assert finalized["finalized_at"] is not None

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.entity == "game", AuditLog.entity_id == game_id, AuditLog.action == "finalize")
        .one_or_none()
    )
    assert audit is not None
    assert audit.after == {"status": "final"}

    # Repeating finalize with the SAME idempotency key replays the result
    # (§6.4) rather than erroring, even though the game is already final.
    replay = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": fixture["data_version"]},
        headers={**auth_headers(admin), "Idempotency-Key": f"rtba-{game_id}"},
    )
    assert replay.status_code == 200
    assert replay.json()["needs_confirmation"] is False

    # A different idempotency key against an already-final game is a real conflict.
    again = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": fixture["data_version"]},
        headers={**auth_headers(admin), "Idempotency-Key": f"rtba-{game_id}-other"},
    )
    assert again.status_code == 409


def test_validate_fails_when_a_batter_run_breaks_line_score_total(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Broken")
    game_id = fixture["game"].id
    admin = fixture["admin"]
    headers = auth_headers(admin)

    # Bump one home batter's r by 1 -> home batting r sums to 4, but the
    # line_score/innings home total stays 3.
    batting = client.get(f"/api/v1/games/{game_id}/batting?team_id={fixture['home_team'].id}", headers=headers).json()
    game_state = client.get(f"/api/v1/games/{game_id}", headers=headers).json()
    corrected = [{**line, "r": line["r"] + 1} if line is batting[0] else line for line in batting]
    put_resp = client.put(
        f"/api/v1/games/{game_id}/batting/{fixture['home_team'].id}",
        json={
            "lines": [
                {k: v for k, v in line.items() if k in {
                    "lineup_id", "ab", "bb", "hp", "sh", "sf", "r", "h", "b2", "b3", "hr",
                    "rbi", "so", "sb", "cs", "gidp", "e",
                }}
                for line in corrected
            ],
            "data_version": game_state["data_version"],
        },
        headers=headers,
    )
    assert put_resp.status_code == 200, put_resp.text
    current_version = client.get(f"/api/v1/games/{game_id}", headers=headers).json()["data_version"]

    validate_resp = client.post(f"/api/v1/games/{game_id}/validate", headers=headers)
    assert validate_resp.status_code == 200
    body = validate_resp.json()
    assert body["ok"] is False
    checks_by_name = {c["name"]: c for c in body["checks"]}
    assert checks_by_name["batting_r_vs_opponent_pitching_r_and_innings"]["ok"] is False

    finalize_resp = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": current_version},
        headers={**headers, "Idempotency-Key": f"broken-{game_id}"},
    )
    assert finalize_resp.status_code == 200
    assert finalize_resp.json()["needs_confirmation"] is True

    get_resp = client.get(f"/api/v1/games/{game_id}", headers=headers)
    assert get_resp.json()["status"] == "scheduled"
    assert get_resp.json()["finalized_at"] is None

    audit_count = (
        db_session.query(AuditLog)
        .filter(AuditLog.entity == "game", AuditLog.entity_id == game_id)
        .count()
    )
    assert audit_count == 0

    # force=true finalizes anyway despite the warning.
    forced = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": current_version, "force": True},
        headers={**headers, "Idempotency-Key": f"broken-force-{game_id}"},
    )
    assert forced.status_code == 200
    assert forced.json()["needs_confirmation"] is False
    assert forced.json()["game"]["status"] == "final"


def test_power_and_user_cannot_enter_score_or_finalize(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Perm")
    league = fixture["league"]
    power = make_user(db_session, email="power@rtba-perm.test", role="power", league_id=league.id)
    game_id = fixture["game"].id

    put_resp = client.put(
        f"/api/v1/games/{game_id}/lineups/{fixture['home_team'].id}",
        json={"rows": [{"number": 1, "bat_order": 1}], "data_version": fixture["data_version"]},
        headers=auth_headers(power),
    )
    assert put_resp.status_code == 403

    finalize_resp = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": fixture["data_version"]},
        headers={**auth_headers(power), "Idempotency-Key": "perm-test"},
    )
    assert finalize_resp.status_code == 403


def test_cross_tenant_game_write_is_404(client, db_session) -> None:
    fixture_a = build_rtba_game(client, db_session, "CrossA")
    fixture_b = build_rtba_game(client, db_session, "CrossB")

    resp = client.put(
        f"/api/v1/games/{fixture_b['game'].id}/lineups/{fixture_b['home_team'].id}",
        json={"rows": [{"number": 1, "bat_order": 1}], "data_version": fixture_b["data_version"]},
        headers=auth_headers(fixture_a["admin"]),
    )
    assert resp.status_code == 404

    resp2 = client.post(
        f"/api/v1/games/{fixture_b['game'].id}/finalize",
        json={"data_version": fixture_b["data_version"]},
        headers={**auth_headers(fixture_a["admin"]), "Idempotency-Key": "cross-test"},
    )
    assert resp2.status_code == 404


def test_lineup_with_unknown_jersey_number_is_rejected(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Roster")

    resp = client.put(
        f"/api/v1/games/{fixture['game'].id}/lineups/{fixture['home_team'].id}",
        json={"rows": [{"number": 99, "bat_order": 1}], "data_version": fixture["data_version"]},
        headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 422


def test_patch_game_cannot_set_status_final_directly(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "DirectFinal")
    resp = client.patch(
        f"/api/v1/games/{fixture['game'].id}",
        json={"status": "final"},
        headers=auth_headers(fixture["admin"]),
    )
    assert resp.status_code == 422


def test_final_game_rejects_direct_edits_until_reopened(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Reopen")
    game_id = fixture["game"].id
    admin = fixture["admin"]
    headers = auth_headers(admin)

    finalize_rtba_game(client, fixture)
    current_version = client.get(f"/api/v1/games/{game_id}", headers=headers).json()["data_version"]

    patch_resp = client.patch(
        f"/api/v1/games/{game_id}", json={"venue": "Corrected Venue"}, headers=headers,
    )
    assert patch_resp.status_code == 409

    put_resp = client.put(
        f"/api/v1/games/{game_id}/lineups/{fixture['home_team'].id}",
        json={"rows": [{"number": 1, "bat_order": 1}], "data_version": current_version},
        headers=headers,
    )
    assert put_resp.status_code == 409

    # Reopen requires a reason and the current data_version.
    reopen_resp = client.post(
        f"/api/v1/games/{game_id}/reopen",
        json={"reason": "score correction", "data_version": current_version},
        headers=headers,
    )
    assert reopen_resp.status_code == 200
    assert reopen_resp.json()["status"] == "reopened"

    # Now editable again.
    patch_resp2 = client.patch(
        f"/api/v1/games/{game_id}", json={"venue": "Corrected Venue"}, headers=headers,
    )
    assert patch_resp2.status_code == 200
    assert patch_resp2.json()["venue"] == "Corrected Venue"

    audit_actions = {
        row.action
        for row in db_session.query(AuditLog).filter(
            AuditLog.entity == "game", AuditLog.entity_id == game_id,
        )
    }
    assert "finalize" in audit_actions
    assert "reopen" in audit_actions

    reopen_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.entity == "game", AuditLog.entity_id == game_id, AuditLog.action == "reopen")
        .one()
    )
    assert reopen_audit.reason == "score correction"
    assert reopen_audit.actor_id == admin.id


def test_void_excludes_game_but_keeps_data(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Void")
    game_id = fixture["game"].id
    headers = auth_headers(fixture["admin"])

    resp = client.post(
        f"/api/v1/games/{game_id}/void",
        json={"reason": "rained out, rescheduled", "data_version": fixture["data_version"]},
        headers=headers,
    )
    assert resp.status_code == 200
    assert resp.json()["status"] == "void"

    # Data itself is untouched — batting lines are still readable.
    batting_resp = client.get(f"/api/v1/games/{game_id}/batting", headers=headers)
    assert len(batting_resp.json()) == 18


def test_create_game_and_list_filters(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Create")
    admin = fixture["admin"]

    create_resp = client.post(
        "/api/v1/games",
        json={
            "season_id": fixture["season"].id, "game_date": "2026-05-02",
            "home_team_id": fixture["home_team"].id, "away_team_id": fixture["away_team"].id,
            "code": "G7",
        },
        headers=auth_headers(admin),
    )
    assert create_resp.status_code == 201
    new_game_id = create_resp.json()["id"]

    list_resp = client.get(
        f"/api/v1/games?season_id={fixture['season'].id}", headers=auth_headers(admin),
    )
    ids = {g["id"] for g in list_resp.json()}
    assert {fixture["game"].id, new_game_id} <= ids

    scheduled_resp = client.get("/api/v1/games?status=scheduled", headers=auth_headers(admin))
    assert all(g["status"] == "scheduled" for g in scheduled_resp.json())


def test_batting_and_pitching_lines_round_trip_via_get(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "ReadBack")
    game_id = fixture["game"].id
    admin = fixture["admin"]

    batting_resp = client.get(f"/api/v1/games/{game_id}/batting", headers=auth_headers(admin))
    assert batting_resp.status_code == 200
    batting_lines = batting_resp.json()
    assert len(batting_lines) == 18  # 9 home + 9 away
    home_player_ids = {p.id for p in fixture["home_players"]}
    away_player_ids = {p.id for p in fixture["away_players"]}
    assert {line["player_id"] for line in batting_lines} == home_player_ids | away_player_ids

    pitching_resp = client.get(f"/api/v1/games/{game_id}/pitching", headers=auth_headers(admin))
    assert pitching_resp.status_code == 200
    pitching_lines = pitching_resp.json()
    assert len(pitching_lines) == 2
    assert {line["is_win"] for line in pitching_lines} == {True, False}
    assert {line["is_loss"] for line in pitching_lines} == {True, False}


def test_get_batting_lines_cross_tenant_is_404(client, db_session) -> None:
    fixture_a = build_rtba_game(client, db_session, "ReadBackA")
    fixture_b = build_rtba_game(client, db_session, "ReadBackB")

    resp = client.get(
        f"/api/v1/games/{fixture_b['game'].id}/batting", headers=auth_headers(fixture_a["admin"]),
    )
    assert resp.status_code == 404
