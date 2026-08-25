"""RTBA sample game fixture (運動家 vs 巨人, G6) used by score-entry tests.

Self-consistent 9-batter-per-team box: 運動家 (away) wins 5-3 over 巨人
(home). Every batting line's own breakdown is DB-CHECK-valid, and
team-level sums are engineered so the four finalize checks in
app/services/game_validation.py pass cleanly: home batting r=3 (matches
line_score), away batting r=5, away pitching r=3 (=home batting r), home
pitching r=5 (=away batting r), and both pitchers go the full 7 innings
(21 outs each, 42 total).

`build_rtba_game` drives the real API (lineups -> batting -> pitching ->
innings -> team-totals) via `client` rather than constructing ORM rows
directly, since season_rosters/game_lineups are meant to be created through
that flow (see app/services/roster_snapshot.py) — using it here is also
what keeps this fixture honest as an integration-level Golden Dataset.
"""
from datetime import date

from app.models import Game, Player, Position, Season, Team
from tests.conftest import auth_headers, make_league, make_user

# (number, name, ab, bb, h, b2, b3, hr, r, rbi, so)
_HOME_BATTERS = [
    (1, "巨人先發", 4, 0, 2, 1, 0, 0, 1, 1, 1),  # also pitches (two-way, see HOME_PITCHER)
    (2, "巨人2", 4, 0, 1, 0, 0, 0, 0, 0, 1),
    (3, "巨人3", 4, 0, 1, 0, 0, 0, 1, 1, 0),
    (4, "巨人4", 3, 1, 1, 0, 0, 1, 1, 2, 1),
    (5, "巨人5", 4, 0, 1, 0, 0, 0, 0, 0, 2),
    (6, "巨人6", 4, 0, 1, 0, 0, 0, 0, 0, 1),
    (7, "巨人7", 4, 0, 1, 0, 0, 0, 0, 0, 2),
    (8, "巨人8", 4, 0, 1, 0, 0, 0, 0, 0, 1),
    (9, "巨人9", 3, 1, 0, 0, 0, 0, 0, 0, 1),
]
_AWAY_BATTERS = [
    (1, "李耀明", 4, 0, 2, 1, 0, 0, 1, 1, 1),  # also pitches (two-way, see AWAY_PITCHER)
    (2, "運動家2", 4, 0, 1, 0, 0, 0, 1, 0, 0),
    (3, "運動家3", 4, 0, 2, 0, 0, 1, 1, 2, 1),
    (4, "運動家4", 4, 0, 1, 0, 0, 0, 0, 1, 1),
    (5, "運動家5", 3, 1, 1, 0, 0, 0, 1, 0, 0),
    (6, "運動家6", 4, 0, 1, 0, 0, 0, 0, 0, 2),
    (7, "運動家7", 4, 0, 1, 0, 0, 0, 0, 0, 1),
    (8, "運動家8", 4, 0, 1, 0, 0, 0, 1, 1, 1),
    (9, "運動家9", 3, 1, 1, 0, 0, 0, 0, 0, 0),
]

# home batting sums: ab=34 bb=2 h=9 r=3 so=10 hr=1
# away batting sums: ab=34 bb=2 h=11 r=5 so=7 hr=1

HOME_PITCHER = dict(
    outs=21, h=11, r=5, er=5, bb=2, so=7, hr=1, ab=34,
    is_win=False, is_loss=True, cg=True, gs=True, sho=False, is_save=False,
    is_hold=False, is_blown_save=False, is_save_opportunity=False, wp=0, hp=0, np=112,
)
AWAY_PITCHER = dict(
    outs=21, h=9, r=3, er=3, bb=2, so=10, hr=1, ab=34,
    is_win=True, is_loss=False, cg=True, gs=True, sho=False, is_save=False,
    is_hold=False, is_blown_save=False, is_save_opportunity=False, wp=0, hp=0, np=101,
)

INNINGS = [
    {"inning_no": 1, "away_runs": 1, "home_runs": 0},
    {"inning_no": 2, "away_runs": 0, "home_runs": 1},
    {"inning_no": 3, "away_runs": 2, "home_runs": 0},
    {"inning_no": 4, "away_runs": 0, "home_runs": 0},
    {"inning_no": 5, "away_runs": 0, "home_runs": 2},
    {"inning_no": 6, "away_runs": 2, "home_runs": 0},
    {"inning_no": 7, "away_runs": 0, "home_runs": 0},
]
LINE_SCORE = {
    "home": [i["home_runs"] for i in INNINGS],
    "away": [i["away_runs"] for i in INNINGS],
    "home_e": 1,
    "away_e": 0,
}


def build_rtba_game(client, db_session, suffix: str = "RTBA") -> dict:
    league = make_league(db_session, name=f"RTBA {suffix}", slug=f"rtba-{suffix.lower()}")
    admin = make_user(
        db_session, email=f"admin@rtba-{suffix.lower()}.test", role="admin", league_id=league.id,
    )
    headers = auth_headers(admin)
    season = Season(league_id=league.id, year=2026, name="2026", innings_per_game=7)
    home_team = Team(league_id=league.id, name="巨人")
    away_team = Team(league_id=league.id, name="運動家")
    db_session.add_all([season, home_team, away_team])
    db_session.flush()

    def _make_players(rows: list[tuple], team: Team) -> list[Player]:
        players = []
        for number, name, *_ in rows:
            p = Player(league_id=league.id, team_id=team.id, name=name, number=number)
            db_session.add(p)
            players.append(p)
        db_session.flush()
        return players

    home_players = _make_players(_HOME_BATTERS, home_team)
    away_players = _make_players(_AWAY_BATTERS, away_team)

    # Batting order 1-9 maps onto the 9 standard fielding positions, just for
    # a realistic, valid position_id per lineup row — no test asserts on it.
    position_id_by_code = {
        p.code: p.id for p in db_session.query(Position).filter(Position.league_id == league.id)
    }
    _FIELD_ORDER = ["P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF"]

    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1),
        home_team_id=home_team.id, away_team_id=away_team.id, code="G6",
    )
    db_session.add(game)
    db_session.commit()

    dv = 0

    def _put(path: str, body: dict) -> dict:
        nonlocal dv
        resp = client.put(f"/api/v1/games/{game.id}/{path}", json={**body, "data_version": dv}, headers=headers)
        assert resp.status_code == 200, resp.text
        dv += 1
        return resp.json()

    def _put_lineup(team: Team, rows: list[tuple]) -> dict[int, int]:
        body = {
            "rows": [
                {
                    "number": r[0], "bat_order": r[0],
                    "position_id": position_id_by_code[_FIELD_ORDER[(r[0] - 1) % len(_FIELD_ORDER)]],
                }
                for r in rows
            ],
        }
        result = _put(f"lineups/{team.id}", body)
        return {row["number"]: row["id"] for row in result}  # number -> lineup_id

    home_lineup_ids = _put_lineup(home_team, _HOME_BATTERS)
    away_lineup_ids = _put_lineup(away_team, _AWAY_BATTERS)

    def _put_batting(team: Team, rows: list[tuple], lineup_ids: dict[int, int]) -> None:
        lines = [
            {
                "lineup_id": lineup_ids[number], "ab": ab, "bb": bb, "h": h,
                "b2": b2, "b3": b3, "hr": hr, "r": r, "rbi": rbi, "so": so,
            }
            for number, _name, ab, bb, h, b2, b3, hr, r, rbi, so in rows
        ]
        _put(f"batting/{team.id}", {"lines": lines})

    _put_batting(home_team, _HOME_BATTERS, home_lineup_ids)
    _put_batting(away_team, _AWAY_BATTERS, away_lineup_ids)

    _put(f"pitching/{home_team.id}", {"lines": [{"number": 1, "seq": 1, **HOME_PITCHER}]})
    _put(f"pitching/{away_team.id}", {"lines": [{"number": 1, "seq": 1, **AWAY_PITCHER}]})

    _put("innings", {"innings": INNINGS})
    _put("team-totals", {
        "home": {"errors": LINE_SCORE["home_e"], "lob": None},
        "away": {"errors": LINE_SCORE["away_e"], "lob": None},
    })

    db_session.refresh(game)

    return {
        "league": league,
        "admin": admin,
        "season": season,
        "home_team": home_team,
        "away_team": away_team,
        "home_players": home_players,
        "away_players": away_players,
        "game": game,
        "data_version": dv,
        "line_score": LINE_SCORE,
    }


def finalize_rtba_game(client, fixture: dict) -> dict:
    """Finalize a fixture built by `build_rtba_game`. Returns the response
    JSON ({"needs_confirmation", "checks", "game"}) and asserts it actually
    finalized cleanly (no warnings) — callers that expect warnings/force
    should call POST .../finalize directly instead."""
    resp = client.post(
        f"/api/v1/games/{fixture['game'].id}/finalize",
        json={"data_version": fixture["data_version"]},
        headers={
            **auth_headers(fixture["admin"]), "Idempotency-Key": f"rtba-{fixture['game'].id}",
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["needs_confirmation"] is False, body
    return body
