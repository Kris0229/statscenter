"""Player transfer API + season_rosters snapshot behavior (SPEC §5.3, §5.4, TASKS T18)."""
from datetime import date

import pytest

from app.models import AuditLog, Game, GameLineup, PitchingLine, Player, Season, SeasonRoster, Team
from tests.conftest import auth_headers, make_league, make_season_roster, make_user


@pytest.fixture
def env(db_session):
    league_a = make_league(db_session, name="Transfer A", slug="transfer-a")
    league_b = make_league(db_session, name="Transfer B", slug="transfer-b")

    admin_a = make_user(db_session, email="admin@ta.test", role="admin", league_id=league_a.id)
    power_a = make_user(db_session, email="power@ta.test", role="power", league_id=league_a.id)
    user_a = make_user(db_session, email="user@ta.test", role="user", league_id=league_a.id)
    super_admin = make_user(db_session, email="sa@ta.test", role="super_admin", league_id=None)

    past_season = Season(
        league_id=league_a.id, year=2025, name="2025", innings_per_game=7, is_current=False,
    )
    curr_season = Season(
        league_id=league_a.id, year=2026, name="2026", innings_per_game=7, is_current=True,
    )
    team_1 = Team(league_id=league_a.id, name="Team One")
    team_2 = Team(league_id=league_a.id, name="Team Two")
    team_3 = Team(league_id=league_a.id, name="Team Three")
    team_inactive = Team(league_id=league_a.id, name="Team Retired", status="inactive")
    team_other_league = Team(league_id=league_b.id, name="Foreign Team")
    db_session.add_all([
        past_season, curr_season, team_1, team_2, team_3, team_inactive, team_other_league,
    ])
    db_session.flush()

    mover = Player(league_id=league_a.id, team_id=team_1.id, name="林轉隊", number=15)
    blocker = Player(league_id=league_a.id, team_id=team_2.id, name="背號佔用者", number=15)
    inactive_player = Player(
        league_id=league_a.id, team_id=team_1.id, name="已離隊", number=88, status="left",
    )
    opp_player = Player(league_id=league_a.id, team_id=team_3.id, name="對手", number=1)
    foreign_player = Player(
        league_id=league_b.id, team_id=team_other_league.id, name="他聯盟球員", number=15,
    )
    db_session.add_all([mover, blocker, inactive_player, opp_player, foreign_player])
    db_session.commit()

    return {
        "league_a": league_a,
        "league_b": league_b,
        "admin": admin_a,
        "power": power_a,
        "user": user_a,
        "super_admin": super_admin,
        "headers": auth_headers(admin_a),
        "past_season": past_season,
        "curr_season": curr_season,
        "team_1": team_1,
        "team_2": team_2,
        "team_3": team_3,
        "team_inactive": team_inactive,
        "team_other_league": team_other_league,
        "mover": mover,
        "blocker": blocker,
        "inactive_player": inactive_player,
        "opp_player": opp_player,
        "foreign_player": foreign_player,
    }


def _play_and_finalize(
    client, db_session, env, *, code: str, game_date: date, home_team: Team, away_team: Team,
    home_num: int, away_num: int, home_h: int = 2, home_r: int = 1,
    home_pitcher_num: int | None = None,
) -> Game:
    game = Game(
        league_id=env["league_a"].id,
        season_id=env["curr_season"].id,
        game_date=game_date,
        home_team_id=home_team.id,
        away_team_id=away_team.id,
        code=code,
    )
    db_session.add(game)
    db_session.commit()
    headers = env["headers"]
    dv = 0

    def put(path: str, body: dict):
        nonlocal dv
        resp = client.put(f"/api/v1/games/{game.id}/{path}", json={**body, "data_version": dv}, headers=headers)
        assert resp.status_code == 200, resp.text
        dv += 1
        return resp.json()

    h_lu = put(f"lineups/{home_team.id}", {"rows": [{"number": home_num, "bat_order": 1}]})
    a_lu = put(f"lineups/{away_team.id}", {"rows": [{"number": away_num, "bat_order": 1}]})
    put(f"batting/{home_team.id}", {"lines": [{"lineup_id": h_lu[0]["id"], "ab": 4, "h": home_h, "r": home_r, "rbi": home_r}]})
    put(f"batting/{away_team.id}", {"lines": [{"lineup_id": a_lu[0]["id"], "ab": 4, "h": 1, "r": 0}]})
    home_pitcher = home_num if home_pitcher_num is None else home_pitcher_num
    put(f"pitching/{home_team.id}", {"lines": [{"number": home_pitcher, "seq": 1, "outs": 21, "h": 1, "r": 0, "er": 0, "ab": 4, "gs": True, "cg": True, "is_win": True}]})
    put(f"pitching/{away_team.id}", {"lines": [{"number": away_num, "seq": 1, "outs": 18, "h": home_h, "r": home_r, "er": home_r, "ab": 4, "gs": True, "cg": True, "is_loss": True}]})
    put("innings", {"innings": [{"inning_no": 1, "away_runs": 0, "home_runs": home_r}]})
    put("team-totals", {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}})

    fin = client.post(
        f"/api/v1/games/{game.id}/finalize",
        json={"data_version": dv},
        headers={**headers, "Idempotency-Key": f"tr-{game.id}"},
    )
    assert fin.status_code == 200, fin.text
    assert fin.json()["needs_confirmation"] is False, fin.json()["checks"]
    db_session.refresh(game)
    return game


def test_transfer_validation_matrix_all_error_cases(client, db_session, env) -> None:
    headers = env["headers"]
    mover = env["mover"]

    # 404: player does not exist or belongs to another league
    assert client.post(
        "/api/v1/players/999999/transfer", json={"to_team_id": env["team_2"].id}, headers=headers,
    ).status_code == 404
    assert client.post(
        f"/api/v1/players/{env['foreign_player'].id}/transfer",
        json={"to_team_id": env["team_2"].id}, headers=headers,
    ).status_code == 404

    # 404: target team does not exist or belongs to another league (player stays unchanged)
    assert client.post(
        f"/api/v1/players/{mover.id}/transfer", json={"to_team_id": 999999}, headers=headers,
    ).status_code == 404
    cross = client.post(
        f"/api/v1/players/{mover.id}/transfer",
        json={"to_team_id": env["team_other_league"].id}, headers=headers,
    )
    assert cross.status_code == 404
    db_session.refresh(mover)
    assert mover.team_id == env["team_1"].id and mover.number == 15

    # 422: transferring to current team
    same_team = client.post(
        f"/api/v1/players/{mover.id}/transfer", json={"to_team_id": env["team_1"].id}, headers=headers,
    )
    assert same_team.status_code == 422 and same_team.json()["code"] == "invalid_input"

    # 422: inactive target team OR inactive player
    inactive_target = client.post(
        f"/api/v1/players/{mover.id}/transfer",
        json={"to_team_id": env["team_inactive"].id}, headers=headers,
    )
    assert inactive_target.status_code == 422 and inactive_target.json()["code"] == "invalid_input"

    inactive_src = client.post(
        f"/api/v1/players/{env['inactive_player'].id}/transfer",
        json={"to_team_id": env["team_2"].id}, headers=headers,
    )
    assert inactive_src.status_code == 422 and inactive_src.json()["code"] == "invalid_input"

    # 409: jersey number 15 already taken on team_2 (hinting to pass `number`)
    conflict = client.post(
        f"/api/v1/players/{mover.id}/transfer", json={"to_team_id": env["team_2"].id}, headers=headers,
    )
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "conflict"
    assert "number" in conflict.json()["detail"].lower()


def test_transfer_forbids_power_user_and_super_admin(client, env) -> None:
    payload = {"to_team_id": env["team_2"].id, "number": 25}
    for caller in (env["power"], env["user"], env["super_admin"]):
        resp = client.post(
            f"/api/v1/players/{env['mover'].id}/transfer",
            json=payload, headers=auth_headers(caller),
        )
        assert resp.status_code == 403


def test_transfer_updates_player_current_roster_only_and_logs_audit(client, db_session, env) -> None:
    mover = env["mover"]
    past_roster = make_season_roster(
        db_session, league_id=env["league_a"].id, season=env["past_season"],
        team=env["team_1"], player=mover,
    )
    curr_roster = make_season_roster(
        db_session, league_id=env["league_a"].id, season=env["curr_season"],
        team=env["team_1"], player=mover,
    )
    db_session.commit()

    resp = client.post(
        f"/api/v1/players/{mover.id}/transfer",
        json={"to_team_id": env["team_2"].id, "number": 25},
        headers=env["headers"],
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["team_id"] == env["team_2"].id
    assert body["number"] == 25

    db_session.refresh(mover)
    db_session.refresh(past_roster)
    db_session.refresh(curr_roster)
    assert mover.team_id == env["team_2"].id and mover.number == 25
    assert curr_roster.status == "inactive"  # current season snapshot deactivated
    assert past_roster.status == "active"    # other season untouched

    audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.entity == "player", AuditLog.entity_id == mover.id, AuditLog.action == "transfer")
        .one()
    )
    assert audit.before == {"team_id": env["team_1"].id, "number": 15}
    assert audit.after == {"team_id": env["team_2"].id, "number": 25}
    assert audit.actor_id == env["admin"].id


def test_midseason_transfer_preserves_old_stats_splits_rosters_and_reactivates_on_return(
    client, db_session, env,
) -> None:
    mover = env["mover"]
    headers = env["headers"]

    # 1. Play and finalize G1 for Team 1 (#15)
    g1 = _play_and_finalize(
        client, db_session, env, code="TR1", game_date=date(2026, 4, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1, home_h=3, home_r=2,
    )
    orig_roster_id = (
        db_session.query(SeasonRoster.id)
        .filter(
            SeasonRoster.season_id == env["curr_season"].id,
            SeasonRoster.team_id == env["team_1"].id,
            SeasonRoster.player_id == mover.id,
        )
        .scalar()
    )

    # 2. Transfer midseason to Team 2 (#25)
    t1 = client.post(
        f"/api/v1/players/{mover.id}/transfer",
        json={"to_team_id": env["team_2"].id, "number": 25},
        headers=headers,
    )
    assert t1.status_code == 200

    # Pre-transfer G1 boxscore & leaderboard still attribute old stats to Team 1
    box1 = client.get(f"/api/v1/games/{g1.id}/boxscore", headers=headers).json()
    assert box1["home"]["team"]["id"] == env["team_1"].id
    assert box1["home"]["batting"][0]["name"] == "林轉隊" and box1["home"]["batting"][0]["h"] == 3

    # 3. Play and finalize G2 for Team 2 (#25)
    _play_and_finalize(
        client, db_session, env, code="TR2", game_date=date(2026, 5, 1),
        home_team=env["team_2"], away_team=env["team_3"], home_num=25, away_num=1, home_h=1, home_r=1,
    )

    rosters = (
        db_session.query(SeasonRoster)
        .filter(SeasonRoster.season_id == env["curr_season"].id, SeasonRoster.player_id == mover.id)
        .order_by(SeasonRoster.id)
        .all()
    )
    assert len(rosters) == 2
    assert {(r.team_id, r.status) for r in rosters} == {
        (env["team_1"].id, "inactive"),
        (env["team_2"].id, "active"),
    }

    lb = client.get(
        f"/api/v1/leaderboards/batting?season_id={env['curr_season'].id}&qualified=false",
        headers=headers,
    ).json()
    mover_rows = {r["team_id"]: r for r in lb if r["player_id"] == mover.id}
    assert set(mover_rows) == {env["team_1"].id, env["team_2"].id}
    assert mover_rows[env["team_1"].id]["h"] == 3
    assert mover_rows[env["team_2"].id]["h"] == 1

    # 4. Reopen pre-transfer G1 while player is on Team 2, re-save Team 1 lineup with old #15 -> 200,
    #    and verify it still maps to the original Team 1 SeasonRoster row!
    reopen = client.post(
        f"/api/v1/games/{g1.id}/reopen",
        json={"reason": "fix pre-transfer lineup", "data_version": g1.data_version},
        headers=headers,
    )
    assert reopen.status_code == 200
    reopened_dv = reopen.json()["data_version"]
    resave = client.put(
        f"/api/v1/games/{g1.id}/lineups/{env['team_1'].id}",
        json={"rows": [{"number": 15, "bat_order": 1}], "data_version": reopened_dv},
        headers=headers,
    )
    assert resave.status_code == 200, resave.text
    assert resave.json()[0]["roster_id"] == orig_roster_id
    lu_row = db_session.query(GameLineup).filter(GameLineup.id == resave.json()[0]["id"]).one()
    assert lu_row.roster_id == orig_roster_id

    # 5. Transfer back to Team 1 in the SAME season and play G3 -> original inactive roster row
    #    flips back to active without inserting a third SeasonRoster row!
    t_back = client.post(
        f"/api/v1/players/{mover.id}/transfer",
        json={"to_team_id": env["team_1"].id, "number": 15},
        headers=headers,
    )
    assert t_back.status_code == 200

    _play_and_finalize(
        client, db_session, env, code="TR3", game_date=date(2026, 6, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1, home_h=2, home_r=1,
    )

    rosters_after_return = (
        db_session.query(SeasonRoster)
        .filter(SeasonRoster.season_id == env["curr_season"].id, SeasonRoster.player_id == mover.id)
        .order_by(SeasonRoster.id)
        .all()
    )
    assert len(rosters_after_return) == 2
    by_team = {r.team_id: r for r in rosters_after_return}
    assert by_team[env["team_1"].id].id == orig_roster_id
    assert by_team[env["team_1"].id].status == "active"
    assert by_team[env["team_2"].id].status == "inactive"


# ---------------------------------------------------------------------------
# T18b: falling back to an inactive roster row is only allowed for a roster_id
# the game already had for that team before this save (SPEC §5.4 revised).
# ---------------------------------------------------------------------------

@pytest.fixture
def teammate(db_session, env):
    """A second active Team One player so games can be played without the mover."""
    p = Player(league_id=env["league_a"].id, team_id=env["team_1"].id, name="隊友", number=7)
    db_session.add(p)
    db_session.commit()
    return p


def _mover_roster_id(db_session, env, team: Team) -> int:
    return (
        db_session.query(SeasonRoster.id)
        .filter(
            SeasonRoster.season_id == env["curr_season"].id,
            SeasonRoster.team_id == team.id,
            SeasonRoster.player_id == env["mover"].id,
        )
        .scalar()
    )


def _transfer_mover_to_team_2(client, env) -> None:
    resp = client.post(
        f"/api/v1/players/{env['mover'].id}/transfer",
        json={"to_team_id": env["team_2"].id, "number": 25},
        headers=env["headers"],
    )
    assert resp.status_code == 200, resp.text


def _reopen(client, env, game: Game) -> int:
    resp = client.post(
        f"/api/v1/games/{game.id}/reopen",
        json={"reason": "T18b re-save", "data_version": game.data_version},
        headers=env["headers"],
    )
    assert resp.status_code == 200, resp.text
    return resp.json()["data_version"]


def _new_draft_game(db_session, env, code: str) -> Game:
    game = Game(
        league_id=env["league_a"].id, season_id=env["curr_season"].id, game_date=date(2026, 7, 1),
        home_team_id=env["team_1"].id, away_team_id=env["team_3"].id, code=code,
    )
    db_session.add(game)
    db_session.commit()
    return game


def _pitching(num: int) -> dict:
    return {"number": num, "seq": 1, "outs": 21, "h": 1, "r": 0, "er": 0, "ab": 4, "gs": True}


def test_new_game_after_transfer_rejects_departed_players_number_in_lineup(
    client, db_session, env, teammate,
) -> None:
    _play_and_finalize(
        client, db_session, env, code="NB1", game_date=date(2026, 4, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1,
    )
    orig_roster_id = _mover_roster_id(db_session, env, env["team_1"])
    _transfer_mover_to_team_2(client, env)

    game = _new_draft_game(db_session, env, "NB2")
    resp = client.put(
        f"/api/v1/games/{game.id}/lineups/{env['team_1'].id}",
        json={"rows": [{"number": 7, "bat_order": 1}, {"number": 15, "bat_order": 2}], "data_version": 0},
        headers=env["headers"],
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "invalid_input"
    # The API shares this session in tests; in production get_db's close() drops
    # the failed request's uncommitted rows, so do the same before checking.
    db_session.rollback()
    assert db_session.query(GameLineup).filter(GameLineup.game_id == game.id).count() == 0
    assert (
        db_session.query(GameLineup)
        .filter(GameLineup.game_id == game.id, GameLineup.roster_id == orig_roster_id)
        .count()
    ) == 0


def test_new_game_after_transfer_rejects_departed_players_number_in_pitching(
    client, db_session, env, teammate,
) -> None:
    _play_and_finalize(
        client, db_session, env, code="NP1", game_date=date(2026, 4, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1,
    )
    _transfer_mover_to_team_2(client, env)

    game = _new_draft_game(db_session, env, "NP2")
    resp = client.put(
        f"/api/v1/games/{game.id}/pitching/{env['team_1'].id}",
        json={"lines": [_pitching(15)], "data_version": 0},
        headers=env["headers"],
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "invalid_input"
    # The API shares this session in tests; in production get_db's close() drops
    # the failed request's uncommitted rows, so do the same before checking.
    db_session.rollback()
    assert db_session.query(PitchingLine).filter(PitchingLine.game_id == game.id).count() == 0


def test_reopened_pre_transfer_game_resaves_lineup_and_pitching_to_original_roster(
    client, db_session, env,
) -> None:
    g1 = _play_and_finalize(
        client, db_session, env, code="RS1", game_date=date(2026, 4, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1,
    )
    orig_roster_id = _mover_roster_id(db_session, env, env["team_1"])
    _transfer_mover_to_team_2(client, env)

    dv = _reopen(client, env, g1)
    lu = client.put(
        f"/api/v1/games/{g1.id}/lineups/{env['team_1'].id}",
        json={"rows": [{"number": 15, "bat_order": 1}], "data_version": dv},
        headers=env["headers"],
    )
    assert lu.status_code == 200, lu.text
    assert lu.json()[0]["roster_id"] == orig_roster_id

    pi = client.put(
        f"/api/v1/games/{g1.id}/pitching/{env['team_1'].id}",
        json={"lines": [_pitching(15)], "data_version": dv + 1},
        headers=env["headers"],
    )
    assert pi.status_code == 200, pi.text
    assert pi.json()[0]["roster_id"] == orig_roster_id
    db_session.expire_all()
    rows = (
        db_session.query(PitchingLine.roster_id)
        .filter(PitchingLine.game_id == g1.id, PitchingLine.team_id == env["team_1"].id)
        .all()
    )
    assert rows == [(orig_roster_id,)]


def test_reopened_pre_transfer_game_without_the_player_rejects_his_old_number(
    client, db_session, env, teammate,
) -> None:
    # The mover's Team One roster row exists (he played G1), but not in G_absent.
    _play_and_finalize(
        client, db_session, env, code="AB1", game_date=date(2026, 4, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1,
    )
    g_absent = _play_and_finalize(
        client, db_session, env, code="AB2", game_date=date(2026, 4, 8),
        home_team=env["team_1"], away_team=env["team_3"], home_num=7, away_num=1,
    )
    _transfer_mover_to_team_2(client, env)

    dv = _reopen(client, env, g_absent)
    resp = client.put(
        f"/api/v1/games/{g_absent.id}/lineups/{env['team_1'].id}",
        json={"rows": [{"number": 7, "bat_order": 1}, {"number": 15, "bat_order": 2}], "data_version": dv},
        headers=env["headers"],
    )
    assert resp.status_code == 422, resp.text
    assert resp.json()["code"] == "invalid_input"


def test_roster_ids_from_lineup_count_for_pitching_resave(
    client, db_session, env, teammate,
) -> None:
    # Mover only batted in this game; #7 pitched. Lineup ∪ pitching is the allowed set.
    g1 = _play_and_finalize(
        client, db_session, env, code="UN1", game_date=date(2026, 4, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1,
        home_pitcher_num=7,
    )
    orig_roster_id = _mover_roster_id(db_session, env, env["team_1"])
    assert (
        db_session.query(PitchingLine)
        .filter(PitchingLine.game_id == g1.id, PitchingLine.roster_id == orig_roster_id)
        .count()
    ) == 0
    _transfer_mover_to_team_2(client, env)

    dv = _reopen(client, env, g1)
    resp = client.put(
        f"/api/v1/games/{g1.id}/pitching/{env['team_1'].id}",
        json={"lines": [_pitching(15)], "data_version": dv},
        headers=env["headers"],
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()[0]["roster_id"] == orig_roster_id


def test_new_active_player_reusing_number_takes_precedence(
    client, db_session, env,
) -> None:
    g1 = _play_and_finalize(
        client, db_session, env, code="RU1", game_date=date(2026, 4, 1),
        home_team=env["team_1"], away_team=env["team_3"], home_num=15, away_num=1,
    )
    orig_roster_id = _mover_roster_id(db_session, env, env["team_1"])
    _transfer_mover_to_team_2(client, env)
    newcomer = Player(league_id=env["league_a"].id, team_id=env["team_1"].id, name="新十五號", number=15)
    db_session.add(newcomer)
    db_session.commit()

    def newcomer_roster_id() -> int:
        return (
            db_session.query(SeasonRoster.id)
            .filter(SeasonRoster.season_id == env["curr_season"].id, SeasonRoster.player_id == newcomer.id)
            .scalar()
        )

    # New game: #15 is the newcomer.
    game = _new_draft_game(db_session, env, "RU2")
    new_lu = client.put(
        f"/api/v1/games/{game.id}/lineups/{env['team_1'].id}",
        json={"rows": [{"number": 15, "bat_order": 1}], "data_version": 0},
        headers=env["headers"],
    )
    assert new_lu.status_code == 200, new_lu.text
    assert new_lu.json()[0]["roster_id"] == newcomer_roster_id()

    # Known limitation (unchanged from T18): re-saving the old game maps #15 to the newcomer too.
    dv = _reopen(client, env, g1)
    old_lu = client.put(
        f"/api/v1/games/{g1.id}/lineups/{env['team_1'].id}",
        json={"rows": [{"number": 15, "bat_order": 1}], "data_version": dv},
        headers=env["headers"],
    )
    assert old_lu.status_code == 200, old_lu.text
    assert old_lu.json()[0]["roster_id"] == newcomer_roster_id()
    assert old_lu.json()[0]["roster_id"] != orig_roster_id
