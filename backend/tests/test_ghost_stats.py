"""Ghost Player statistical rules (SPEC §2.5, TASKS T04).

Pins every row of the SPEC §2.5 table through the real scoring/query APIs:
1. Team runs & standings W/L include Ghost runs (consistent across standings,
   boxscore, and report highlights).
2. Batting & pitching leaderboards exclude all Ghost rows.
3. Official players' `qualified` flag and rate stats are identical whether or
   not their team uses Ghosts.
4. Opponent stats recorded against Ghosts (pitcher SO vs Ghost batters; batter
   H vs Ghost pitchers) remain intact in leaderboards.
5. Four-check game validation passes when Ghost lines balance out.
6. Player endpoints (roster, stats, gamelog) never expose Ghosts.
7. Multiple games each having `Ghost #1` never accumulate cross-game Ghost
   totals anywhere in the API.
"""
from datetime import date

from app.models import Game, Player, Season, Team
from tests.conftest import auth_headers, make_league, make_user


def _make_league_setup(db_session, *, suffix: str, innings_per_game: int = 7):
    league = make_league(db_session, name=f"GhostStats {suffix}", slug=f"ghost-stats-{suffix.lower()}")
    admin = make_user(
        db_session, email=f"admin@ghost-stats-{suffix.lower()}.test", role="admin", league_id=league.id,
    )
    season = Season(
        league_id=league.id, year=2026, name="2026", innings_per_game=innings_per_game, is_current=True,
    )
    home = Team(league_id=league.id, name=f"{suffix} Home")
    away = Team(league_id=league.id, name=f"{suffix} Away")
    db_session.add_all([season, home, away])
    db_session.flush()
    return {
        "league": league,
        "admin": admin,
        "headers": auth_headers(admin),
        "season": season,
        "home": home,
        "away": away,
    }


def _add_players(db_session, league_id: int, team_id: int, specs: list[tuple[int, str]]) -> dict[int, Player]:
    players: dict[int, Player] = {}
    for number, name in specs:
        p = Player(league_id=league_id, team_id=team_id, name=name, number=number)
        db_session.add(p)
        players[number] = p
    db_session.flush()
    return players


def _enter_and_finalize_game(
    client,
    db_session,
    env: dict,
    *,
    code: str,
    game_date: date,
    home_lineup_rows: list[dict],
    away_lineup_rows: list[dict],
    home_batting_stats: list[dict],
    away_batting_stats: list[dict],
    home_pitching_lines: list[dict],
    away_pitching_lines: list[dict],
    innings: list[dict],
    finalize_game: bool = True,
    force: bool = False,
) -> dict:
    game = Game(
        league_id=env["league"].id,
        season_id=env["season"].id,
        game_date=game_date,
        home_team_id=env["home"].id,
        away_team_id=env["away"].id,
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

    home_lu = put(f"lineups/{env['home'].id}", {"rows": home_lineup_rows})
    away_lu = put(f"lineups/{env['away'].id}", {"rows": away_lineup_rows})

    put(
        f"batting/{env['home'].id}",
        {"lines": [{"lineup_id": row["id"], **stats} for row, stats in zip(home_lu, home_batting_stats)]},
    )
    put(
        f"batting/{env['away'].id}",
        {"lines": [{"lineup_id": row["id"], **stats} for row, stats in zip(away_lu, away_batting_stats)]},
    )
    put(f"pitching/{env['home'].id}", {"lines": home_pitching_lines})
    put(f"pitching/{env['away'].id}", {"lines": away_pitching_lines})
    put("innings", {"innings": innings})
    put("team-totals", {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}})

    if finalize_game:
        resp = client.post(
            f"/api/v1/games/{game.id}/finalize",
            json={"data_version": dv, "force": force},
            headers={**headers, "Idempotency-Key": f"ghost-stats-{game.id}"},
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        if not force:
            assert body["needs_confirmation"] is False, body["checks"]
        db_session.refresh(game)
        assert game.status == "final"

    return {"game": game, "data_version": dv}


def _seven_innings_3_to_1() -> list[dict]:
    return [
        {"inning_no": 1, "away_runs": 0, "home_runs": 1},
        {"inning_no": 2, "away_runs": 0, "home_runs": 2},
        {"inning_no": 3, "away_runs": 1, "home_runs": 0},
        {"inning_no": 4, "away_runs": 0, "home_runs": 0},
        {"inning_no": 5, "away_runs": 0, "home_runs": 0},
        {"inning_no": 6, "away_runs": 0, "home_runs": 0},
        {"inning_no": 7, "away_runs": 0, "home_runs": None},
    ]


def test_leaderboards_exclude_ghost_batters_and_pitchers(client, db_session) -> None:
    env = _make_league_setup(db_session, suffix="ExcludeLB")
    home_p = _add_players(db_session, env["league"].id, env["home"].id, [(1, "主正式打"), (2, "主正式投")])
    away_p = _add_players(db_session, env["league"].id, env["away"].id, [(1, "客正式打"), (2, "客正式投")])
    db_session.commit()

    _enter_and_finalize_game(
        client, db_session, env,
        code="EX1", game_date=date(2026, 5, 1),
        home_lineup_rows=[
            {"number": 1, "bat_order": 1},
            {"ghost_no": 1, "bat_order": 2},
            {"ghost_no": 2, "bat_order": 3},
        ],
        away_lineup_rows=[{"number": 1, "bat_order": 1}],
        home_batting_stats=[
            {"ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"ab": 3, "h": 2, "hr": 1, "r": 2, "rbi": 2, "so": 1},
            {"ab": 3, "h": 0, "r": 0, "so": 1},
        ],
        away_batting_stats=[{"ab": 4, "h": 2, "r": 1, "rbi": 1, "so": 2}],
        home_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 15, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 3, "gs": True, "is_win": True},
            {"ghost_no": 1, "seq": 2, "outs": 6, "h": 1, "r": 0, "er": 0, "so": 1, "ab": 1},
        ],
        away_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 3, "r": 3, "er": 3, "hr": 1, "so": 2, "ab": 9,
             "gs": True, "cg": True, "is_loss": True},
        ],
        innings=_seven_innings_3_to_1(),
    )

    bat_lb = client.get(
        f"/api/v1/leaderboards/batting?season_id={env['season'].id}&qualified=false&limit=100",
        headers=env["headers"],
    )
    assert bat_lb.status_code == 200
    bat_rows = bat_lb.json()
    assert {r["player_id"] for r in bat_rows} == {home_p[1].id, away_p[1].id}
    assert all("Ghost" not in r["player_name"] for r in bat_rows)
    home_bat = next(r for r in bat_rows if r["player_id"] == home_p[1].id)
    assert home_bat["g"] == 1 and home_bat["pa"] == 3 and home_bat["h"] == 1 and home_bat["r"] == 1

    pit_lb = client.get(
        f"/api/v1/leaderboards/pitching?season_id={env['season'].id}&qualified=false&limit=100",
        headers=env["headers"],
    )
    assert pit_lb.status_code == 200
    pit_rows = pit_lb.json()
    assert {r["player_id"] for r in pit_rows} == {home_p[2].id, away_p[2].id}
    assert all("Ghost" not in r["player_name"] for r in pit_rows)
    home_pit = next(r for r in pit_rows if r["player_id"] == home_p[2].id)
    assert home_pit["g"] == 1 and home_pit["outs"] == 15


def test_qualified_and_rates_unchanged_with_or_without_ghosts(client, db_session) -> None:
    """Same official player lines in two leagues: one without Ghosts, one with
    extra Ghost batters & a Ghost pitcher. Every official player's `qualified`
    flag and rate stats must be identical."""

    def _run_league(suffix: str, *, include_ghosts: bool):
        env = _make_league_setup(db_session, suffix=suffix)
        _add_players(
            db_session, env["league"].id, env["home"].id,
            [(1, "主達標打"), (2, "主未達標打"), (3, "主達標投"), (4, "主未達標投")],
        )
        _add_players(
            db_session, env["league"].id, env["away"].id,
            [(1, "客達標打"), (2, "客達標投")],
        )
        db_session.commit()

        home_lineup = [{"number": 1, "bat_order": 1}, {"number": 2, "bat_order": 2}]
        home_bat = [
            {"ab": 4, "bb": 1, "h": 2, "b2": 1, "r": 2, "rbi": 2, "so": 1},  # PA=5 (qualified for 1 game, factor 2.0)
            {"ab": 1, "h": 1, "r": 0, "so": 0},  # PA=1 (unqualified)
        ]
        home_pit = [
            {"number": 3, "seq": 1, "outs": 15, "h": 2, "bb": 1, "r": 1, "er": 1, "so": 2, "ab": 4,
             "gs": True, "is_win": True},  # 5.0 IP (qualified: >= 1.0 * 1 game)
            {"number": 4, "seq": 2, "outs": 2, "h": 0, "bb": 0, "r": 0, "er": 0, "so": 1, "ab": 1},  # 0.2 IP (unqualified)
        ]
        away_lineup = [{"number": 1, "bat_order": 1}]
        away_bat = [{"ab": 4, "bb": 1, "h": 2, "r": 1, "rbi": 1, "so": 3}]
        away_pit = [
            {"number": 2, "seq": 1, "outs": 18, "h": 3, "bb": 1, "r": 2, "er": 2, "so": 1, "ab": 5,
             "gs": True, "cg": True, "is_loss": True},
        ]
        if include_ghosts:
            home_lineup += [{"ghost_no": 1, "bat_order": 3}, {"ghost_no": 2, "bat_order": 4}]
            home_bat += [
                {"ab": 4, "h": 3, "hr": 2, "r": 2, "rbi": 2, "so": 1},
                {"ab": 3, "bb": 1, "h": 1, "r": 1, "rbi": 1, "so": 1},
            ]
            home_pit.append({"ghost_no": 1, "seq": 3, "outs": 4, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 2})
            # Balance extra Ghost lines with Away Ghosts so both leagues pass all 4 cross-checks cleanly.
            away_lineup.append({"ghost_no": 1, "bat_order": 2})
            away_bat.append({"ab": 2, "h": 1, "r": 1, "rbi": 1, "so": 1})
            away_pit.append(
                {"ghost_no": 1, "seq": 2, "outs": 3, "h": 4, "bb": 1, "r": 3, "er": 3, "hr": 2, "so": 2, "ab": 7},
            )
            innings = [
                {"inning_no": 1, "away_runs": 1, "home_runs": 2},
                {"inning_no": 2, "away_runs": 1, "home_runs": 3},
                *({"inning_no": i, "away_runs": 0, "home_runs": 0} for i in range(3, 7)),
                {"inning_no": 7, "away_runs": 0, "home_runs": None},
            ]
        else:
            innings = [
                {"inning_no": 1, "away_runs": 1, "home_runs": 2},
                *({"inning_no": i, "away_runs": 0, "home_runs": 0} for i in range(2, 7)),
                {"inning_no": 7, "away_runs": 0, "home_runs": None},
            ]

        _enter_and_finalize_game(
            client, db_session, env,
            code="Q1", game_date=date(2026, 5, 2),
            home_lineup_rows=home_lineup,
            away_lineup_rows=away_lineup,
            home_batting_stats=home_bat,
            away_batting_stats=away_bat,
            home_pitching_lines=home_pit,
            away_pitching_lines=away_pit,
            innings=innings,
        )

        bat = client.get(
            f"/api/v1/leaderboards/batting?season_id={env['season'].id}&qualified=false&limit=100",
            headers=env["headers"],
        ).json()
        pit = client.get(
            f"/api/v1/leaderboards/pitching?season_id={env['season'].id}&qualified=false&limit=100",
            headers=env["headers"],
        ).json()
        return bat, pit

    base_bat, base_pit = _run_league("QualBase", include_ghosts=False)
    ghost_bat, ghost_pit = _run_league("QualGhost", include_ghosts=True)

    bat_fields = ("qualified", "g", "pa", "ab", "h", "avg", "obp", "slg", "ops")
    base_bat_map = {r["player_name"]: {k: r[k] for k in bat_fields} for r in base_bat}
    ghost_bat_map = {r["player_name"]: {k: r[k] for k in bat_fields} for r in ghost_bat}
    assert ghost_bat_map == base_bat_map
    assert base_bat_map["主達標打"]["qualified"] is True
    assert base_bat_map["主未達標打"]["qualified"] is False

    pit_fields = ("qualified", "g", "outs", "era", "whip", "oppavg")
    base_pit_map = {r["player_name"]: {k: r[k] for k in pit_fields} for r in base_pit}
    ghost_pit_map = {r["player_name"]: {k: r[k] for k in pit_fields} for r in ghost_pit}
    assert ghost_pit_map == base_pit_map
    assert base_pit_map["主達標投"]["qualified"] is True
    assert base_pit_map["主未達標投"]["qualified"] is False


def test_opponent_stats_against_ghosts_are_counted(client, db_session) -> None:
    """Away pitcher records 2 SO against Home's Ghost batter (plus 1 vs real
    batter -> total SO=3); Away batter records 2 hits off Home's Ghost pitcher
    (plus 1 off real pitcher -> total H=3). Both stay counted in leaderboards."""
    env = _make_league_setup(db_session, suffix="OppCredit")
    _add_players(db_session, env["league"].id, env["home"].id, [(1, "主正式打"), (2, "主正式投")])
    away_p = _add_players(db_session, env["league"].id, env["away"].id, [(1, "客正式打"), (2, "客正式投")])
    db_session.commit()

    _enter_and_finalize_game(
        client, db_session, env,
        code="OPP1", game_date=date(2026, 5, 3),
        home_lineup_rows=[
            {"number": 1, "bat_order": 1},
            {"ghost_no": 1, "bat_order": 2},
        ],
        away_lineup_rows=[{"number": 1, "bat_order": 1}],
        home_batting_stats=[
            {"ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
            {"ab": 3, "h": 1, "r": 2, "rbi": 1, "so": 2},  # 2 Ks against Ghost #1
        ],
        away_batting_stats=[
            {"ab": 4, "h": 3, "r": 1, "rbi": 1, "so": 1},  # 2 hits vs Ghost pitcher + 1 hit vs real pitcher
        ],
        home_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 12, "h": 1, "r": 0, "er": 0, "so": 1, "ab": 2, "gs": True, "is_win": True},
            {"ghost_no": 1, "seq": 2, "outs": 9, "h": 2, "r": 1, "er": 1, "so": 0, "ab": 2},
        ],
        away_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 2, "r": 3, "er": 3, "so": 3, "ab": 6,
             "gs": True, "cg": True, "is_loss": True},
        ],
        innings=_seven_innings_3_to_1(),
    )

    pit_rows = client.get(
        f"/api/v1/leaderboards/pitching?season_id={env['season'].id}&qualified=false&limit=100",
        headers=env["headers"],
    ).json()
    away_pitcher = next(r for r in pit_rows if r["player_id"] == away_p[2].id)
    assert away_pitcher["so"] == 3

    bat_rows = client.get(
        f"/api/v1/leaderboards/batting?season_id={env['season'].id}&qualified=false&limit=100",
        headers=env["headers"],
    ).json()
    away_batter = next(r for r in bat_rows if r["player_id"] == away_p[1].id)
    assert away_batter["h"] == 3


def test_standings_boxscore_and_highlights_agree_on_ghost_runs(client, db_session) -> None:
    """Home wins 3-1 with 2 of its 3 runs scored by Ghost #1; standings W/L and
    RF/RA, boxscore line_score totals, and report highlights must all agree."""
    env = _make_league_setup(db_session, suffix="Standings")
    _add_players(db_session, env["league"].id, env["home"].id, [(1, "主打"), (2, "主投")])
    _add_players(db_session, env["league"].id, env["away"].id, [(1, "客打"), (2, "客投")])
    db_session.commit()

    res = _enter_and_finalize_game(
        client, db_session, env,
        code="ST1", game_date=date(2026, 5, 4),
        home_lineup_rows=[{"number": 1, "bat_order": 1}, {"ghost_no": 1, "bat_order": 2}],
        away_lineup_rows=[{"number": 1, "bat_order": 1}],
        home_batting_stats=[
            {"ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"ab": 3, "h": 2, "hr": 1, "r": 2, "rbi": 2},
        ],
        away_batting_stats=[{"ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1}],
        home_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 21, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 3,
             "gs": True, "cg": True, "is_win": True},
        ],
        away_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 3, "r": 3, "er": 3, "hr": 1, "ab": 6,
             "gs": True, "cg": True, "is_loss": True},
        ],
        innings=_seven_innings_3_to_1(),
    )
    game_id = res["game"].id

    standings = client.get(
        f"/api/v1/standings?season_id={env['season'].id}", headers=env["headers"],
    ).json()
    by_team = {row["team_id"]: row for row in standings["groups"][0]["teams"]}
    assert by_team[env["home"].id]["wins"] == 1
    assert by_team[env["home"].id]["losses"] == 0
    assert by_team[env["home"].id]["runs_for"] == 3
    assert by_team[env["home"].id]["runs_against"] == 1
    assert by_team[env["away"].id]["wins"] == 0
    assert by_team[env["away"].id]["losses"] == 1
    assert by_team[env["away"].id]["runs_for"] == 1
    assert by_team[env["away"].id]["runs_against"] == 3

    boxscore = client.get(f"/api/v1/games/{game_id}/boxscore", headers=env["headers"]).json()
    assert boxscore["line_score"]["home_totals"]["r"] == 3
    assert boxscore["line_score"]["away_totals"]["r"] == 1

    highlights = client.get(f"/api/v1/games/{game_id}/report-highlights", headers=env["headers"]).json()
    assert highlights["home_score"] == 3
    assert highlights["away_score"] == 1


def test_validate_four_checks_all_ok_with_ghosts(client, db_session) -> None:
    env = _make_league_setup(db_session, suffix="Validate")
    _add_players(db_session, env["league"].id, env["home"].id, [(1, "主打"), (2, "主投")])
    _add_players(db_session, env["league"].id, env["away"].id, [(1, "客打"), (2, "客投")])
    db_session.commit()

    res = _enter_and_finalize_game(
        client, db_session, env,
        code="VAL1", game_date=date(2026, 5, 5),
        home_lineup_rows=[
            {"number": 1, "bat_order": 1},
            {"ghost_no": 1, "bat_order": 2},
            {"ghost_no": 2, "bat_order": 3},
        ],
        away_lineup_rows=[{"number": 1, "bat_order": 1}],
        home_batting_stats=[
            {"ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"ab": 3, "h": 2, "r": 2, "rbi": 2, "so": 1},
            {"ab": 2, "h": 0, "r": 0, "so": 1},
        ],
        away_batting_stats=[{"ab": 4, "h": 2, "r": 1, "rbi": 1, "so": 2}],
        home_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 15, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 2, "gs": True, "is_win": True},
            {"ghost_no": 1, "seq": 2, "outs": 6, "h": 1, "r": 0, "er": 0, "so": 1, "ab": 2},
        ],
        away_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 3, "r": 3, "er": 3, "so": 2, "ab": 8,
             "gs": True, "cg": True, "is_loss": True},
        ],
        innings=_seven_innings_3_to_1(),
        finalize_game=False,
    )

    resp = client.post(f"/api/v1/games/{res['game'].id}/validate", headers=env["headers"])
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is True
    assert len(body["checks"]) == 4
    assert all(check["ok"] is True for check in body["checks"])


def test_ghost_does_not_accumulate_across_games_or_appear_in_player_apis(client, db_session) -> None:
    """Two finalized games both include `Ghost #1` on Home. Neither player APIs
    nor leaderboards expose any Ghost identity or cross-game Ghost total, and
    each game's boxscore keeps Ghost #1 isolated with avg=None."""
    env = _make_league_setup(db_session, suffix="NoCross")
    home_p = _add_players(db_session, env["league"].id, env["home"].id, [(1, "主正式打"), (2, "主正式投")])
    away_p = _add_players(db_session, env["league"].id, env["away"].id, [(1, "客正式打"), (2, "客正式投")])
    db_session.commit()

    g1 = _enter_and_finalize_game(
        client, db_session, env,
        code="NC1", game_date=date(2026, 5, 6),
        home_lineup_rows=[{"number": 1, "bat_order": 1}, {"ghost_no": 1, "bat_order": 2}],
        away_lineup_rows=[{"number": 1, "bat_order": 1}],
        home_batting_stats=[
            {"ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"ab": 3, "h": 2, "r": 2, "rbi": 2},
        ],
        away_batting_stats=[{"ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1}],
        home_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 2, "gs": True, "is_win": True},
            {"ghost_no": 1, "seq": 2, "outs": 3, "h": 0, "r": 0, "er": 0, "so": 0, "ab": 1},
        ],
        away_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 3, "r": 3, "er": 3, "ab": 6,
             "gs": True, "cg": True, "is_loss": True},
        ],
        innings=_seven_innings_3_to_1(),
    )
    g2 = _enter_and_finalize_game(
        client, db_session, env,
        code="NC2", game_date=date(2026, 5, 7),
        home_lineup_rows=[{"number": 1, "bat_order": 1}, {"ghost_no": 1, "bat_order": 2}],
        away_lineup_rows=[{"number": 1, "bat_order": 1}],
        home_batting_stats=[
            {"ab": 4, "h": 1, "r": 1, "rbi": 1},
            {"ab": 4, "h": 1, "r": 2, "rbi": 2},
        ],
        away_batting_stats=[{"ab": 4, "h": 1, "r": 1, "rbi": 1, "so": 1}],
        home_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 3, "gs": True, "is_win": True},
            {"ghost_no": 1, "seq": 2, "outs": 3, "h": 0, "r": 0, "er": 0, "so": 0, "ab": 1},
        ],
        away_pitching_lines=[
            {"number": 2, "seq": 1, "outs": 18, "h": 2, "r": 3, "er": 3, "ab": 8,
             "gs": True, "cg": True, "is_loss": True},
        ],
        innings=_seven_innings_3_to_1(),
    )

    # Team roster API has only real players — no Ghost player rows exist.
    home_roster = client.get(f"/api/v1/teams/{env['home'].id}/players", headers=env["headers"]).json()
    assert {p["id"] for p in home_roster} == {home_p[1].id, home_p[2].id}
    assert all("Ghost" not in p["name"] for p in home_roster)

    # Leaderboards contain zero Ghost rows and no Ghost-accumulated numbers.
    bat_lb = client.get(
        f"/api/v1/leaderboards/batting?season_id={env['season'].id}&qualified=false&limit=100",
        headers=env["headers"],
    ).json()
    pit_lb = client.get(
        f"/api/v1/leaderboards/pitching?season_id={env['season'].id}&qualified=false&limit=100",
        headers=env["headers"],
    ).json()
    assert {r["player_id"] for r in bat_lb} == {home_p[1].id, away_p[1].id}
    assert {r["player_id"] for r in pit_lb} == {home_p[2].id, away_p[2].id}
    assert all("Ghost" not in r["player_name"] for r in bat_lb + pit_lb)

    # Real player's /stats and /gamelog reflect only their own 2 games (no Ghost leakage).
    stats_body = client.get(f"/api/v1/players/{home_p[1].id}/stats", headers=env["headers"]).json()
    assert stats_body["career"]["batting"]["g"] == 2
    assert stats_body["career"]["batting"]["ab"] == 7
    assert stats_body["career"]["batting"]["h"] == 2
    assert len(stats_body["gamelog"]) == 2
    gamelog_body = client.get(f"/api/v1/players/{home_p[1].id}/gamelog", headers=env["headers"]).json()
    assert [entry["game_id"] for entry in gamelog_body] == [g1["game"].id, g2["game"].id]

    # Each game's boxscore reports only that single game's Ghost #1 stats and avg=None (never cumulative).
    box1 = client.get(f"/api/v1/games/{g1['game'].id}/boxscore", headers=env["headers"]).json()
    box2 = client.get(f"/api/v1/games/{g2['game'].id}/boxscore", headers=env["headers"]).json()
    g1_ghost = next(r for r in box1["home"]["batting"] if r["name"] == "Ghost #1")
    g2_ghost = next(r for r in box2["home"]["batting"] if r["name"] == "Ghost #1")
    assert g1_ghost["ab"] == 3 and g1_ghost["h"] == 2 and g1_ghost["avg"] is None and g1_ghost["player_id"] is None
    assert g2_ghost["ab"] == 4 and g2_ghost["h"] == 1 and g2_ghost["avg"] is None and g2_ghost["player_id"] is None
