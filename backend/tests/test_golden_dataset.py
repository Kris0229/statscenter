"""BUILD_SPEC §9 Golden Dataset — 12 acceptance fixtures.

Each `test_golden_*` function builds one named scenario through the real
scoring API (via `tests/golden/builder.py`), drives whatever finalize/
reopen/import/cross-league action the scenario calls for, asserts the
scenario's defining property, and then writes the actual API responses
(four-check results, Boxscore JSON, leaderboard rows, report payload) to
`/fixtures/golden/<NN>_<slug>/` as the golden-master "expected output" —
so this file both verifies today's behavior and pins it for regression.

A couple of scenarios (transfer, cross-league) exercise real product gaps
that are already tracked in project memory rather than working around them
silently:
- No `PATCH /players/{id}` transfer endpoint exists yet, so scenario 09
  moves `Player.team_id` directly via the ORM, standing in for what an
  admin action would do once that endpoint ships.
- Scenario 08 ("player in two leagues under one user account") reflects
  BUILD_SPEC's original multi-league identity idea, but `User.league_id`
  is a single FK in the shipped schema (documented spec/code drift) — so
  it's built here as two independent per-league identities and asserts
  the isolation between them, which is the property actually worth
  regression-testing given the schema that exists.
"""
from app.services.report_template import build_report_data, render_report_html
from app.services.report_render import render_html_to_png
from tests.conftest import auth_headers, make_league, make_user
from tests.golden.builder import (
    build_game,
    finalize,
    get_boxscore,
    get_leaderboard,
    get_report_highlights,
    validate,
    write_golden_fixture,
)
from tests.rtba_sample import (
    AWAY_PITCHER,
    HOME_PITCHER,
    INNINGS,
    LINE_SCORE,
    _AWAY_BATTERS,
    _HOME_BATTERS,
    build_rtba_game,
    finalize_rtba_game,
)

_RTBA_BATTER_KEYS = ("number", "name", "ab", "bb", "h", "b2", "b3", "hr", "r", "rbi", "so")

_BAT_KEYS = ("ab", "bb", "hp", "sh", "sf", "r", "h", "b2", "b3", "hr", "rbi", "so", "sb", "cs", "gidp", "e")


def _batter_input(rows: list[dict]) -> list[dict]:
    """Trims a scenario's batter rows down to just the fields that belong
    in the fixture's recorded `input.json` (drops internal bookkeeping)."""
    return [
        {"number": r["number"], "name": r["name"], "bat_order": r["bat_order"],
         "sub_index": r.get("sub_index", 0), "is_pinch": r.get("is_pinch", False),
         **{k: r.get(k, 0) for k in _BAT_KEYS}}
        for r in rows
    ]


def _render_png(db_session, game) -> bytes:
    data = build_report_data(db_session, game)
    html = render_report_html(data)
    return render_html_to_png(html)


# --- 1. Standard 7-inning completed game ------------------------------------

def test_golden_01_standard_7inning_game(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Golden01")
    fixture["headers"] = auth_headers(fixture["admin"])
    result = finalize_rtba_game(client, fixture)
    assert result["game"]["status"] == "final"

    checks = validate(client, fixture)
    assert checks["ok"] is True
    boxscore = get_boxscore(client, fixture)
    assert boxscore["line_score"]["away_totals"]["r"] == 5
    assert boxscore["line_score"]["home_totals"]["r"] == 3
    highlights = get_report_highlights(client, fixture)
    assert highlights["winning_pitcher"] == "李耀明"
    png = _render_png(db_session, fixture["game"])
    assert len(png) > 1000

    write_golden_fixture(
        "01_standard_7inning_game",
        "Standard 7-inning completed game (RTBA sample scoresheet).",
        "BUILD_SPEC §9 item 1",
        {
            "innings_per_game": 7,
            "home_batters": [dict(zip(_RTBA_BATTER_KEYS, row)) for row in _HOME_BATTERS],
            "away_batters": [dict(zip(_RTBA_BATTER_KEYS, row)) for row in _AWAY_BATTERS],
            "home_pitcher": {"number": 1, **HOME_PITCHER},
            "away_pitcher": {"number": 1, **AWAY_PITCHER},
            "innings": INNINGS,
            "line_score_errors": {"home": LINE_SCORE["home_e"], "away": LINE_SCORE["away_e"]},
        },
        {
            "four_checks": checks,
            "boxscore": boxscore,
            "leaderboard_batting": get_leaderboard(client, fixture, "batting"),
            "leaderboard_pitching": get_leaderboard(client, fixture, "pitching"),
            "report_highlights": highlights,
            "image_layout_snapshot": "scoreboard.png (2048x1280, rendered via app.services.report_template)",
        },
        png_bytes=png,
    )


# --- 2. 5-inning time-limit game --------------------------------------------

def test_golden_02_five_inning_time_limit_game(client, db_session) -> None:
    away_batters = [
        {"number": 1, "name": "客1", "bat_order": 1, "ab": 3, "h": 2, "r": 2, "rbi": 2},
        {"number": 2, "name": "客2", "bat_order": 2, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 3, "name": "客3", "bat_order": 3, "ab": 2, "bb": 1, "r": 1},
    ]
    home_batters = [
        {"number": 1, "name": "主1", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 2, "name": "主2", "bat_order": 2, "ab": 3, "h": 1, "so": 1},
        {"number": 3, "name": "主3", "bat_order": 3, "ab": 2},
    ]
    away_pitchers = [{"number": 1, "name": "客投", "outs": 15, "h": 2, "r": 1, "er": 1, "so": 2, "ab": 8,
                       "is_win": True, "gs": True, "cg": True}]
    home_pitchers = [{"number": 1, "name": "主投", "outs": 15, "h": 3, "r": 4, "er": 4, "so": 1, "bb": 1, "ab": 8,
                       "is_loss": True, "gs": True, "cg": True}]
    innings = [
        {"inning_no": 1, "away_runs": 1, "home_runs": 0},
        {"inning_no": 2, "away_runs": 1, "home_runs": 1},
        {"inning_no": 3, "away_runs": 0, "home_runs": 0},
        {"inning_no": 4, "away_runs": 1, "home_runs": 0},
        {"inning_no": 5, "away_runs": 1, "home_runs": 0},
    ]

    fixture = build_game(
        client, db_session, suffix="Golden02", innings_per_game=5,
        home_batters=home_batters, away_batters=away_batters,
        home_pitchers=home_pitchers, away_pitchers=away_pitchers, innings=innings,
        game_extra={"ended_early": True, "end_reason": "time_limit"},
    )
    result = finalize(client, fixture)
    assert result["needs_confirmation"] is False
    checks = validate(client, fixture)
    assert checks["ok"] is True

    boxscore = get_boxscore(client, fixture)
    assert boxscore["line_score"]["away_totals"]["r"] == 4
    assert boxscore["line_score"]["home_totals"]["r"] == 1
    assert len(boxscore["line_score"]["away"]) == 5

    write_golden_fixture(
        "02_five_inning_time_limit_game",
        "5-inning time-limit game (ended_early=true, end_reason=time_limit); away wins 4-1.",
        "BUILD_SPEC §9 item 2",
        {"innings_per_game": 5, "ended_early": True, "end_reason": "time_limit",
         "away_batters": _batter_input(away_batters), "home_batters": _batter_input(home_batters),
         "away_pitchers": away_pitchers, "home_pitchers": home_pitchers, "innings": innings},
        {
            "four_checks": checks,
            "boxscore": boxscore,
            "leaderboard_batting": get_leaderboard(client, fixture, "batting"),
            "leaderboard_pitching": get_leaderboard(client, fixture, "pitching"),
            "report_highlights": get_report_highlights(client, fixture),
            "image_layout_snapshot": "not_applicable — same renderer/layout as scenario 01",
        },
    )


# --- 3. Home team does not bat bottom of final inning -----------------------

def test_golden_03_home_does_not_bat_bottom_of_final(client, db_session) -> None:
    away_batters = [
        {"number": 1, "name": "客1", "bat_order": 1, "ab": 2, "h": 1, "r": 1, "rbi": 1},
        {"number": 2, "name": "客2", "bat_order": 2, "ab": 2, "h": 1, "r": 1, "so": 1},
        {"number": 3, "name": "客3", "bat_order": 3, "ab": 2},
    ]
    home_batters = [
        {"number": 1, "name": "主1", "bat_order": 1, "ab": 2, "h": 1, "r": 1, "rbi": 1},
        {"number": 2, "name": "主2", "bat_order": 2, "ab": 2, "h": 1, "r": 1, "rbi": 1},
        {"number": 3, "name": "主3", "bat_order": 3, "ab": 2, "h": 1, "r": 1, "rbi": 1},
    ]
    away_pitchers = [{"number": 1, "name": "客投", "outs": 21, "h": 3, "r": 3, "er": 3, "ab": 6,
                       "is_loss": True, "gs": True, "cg": True}]
    home_pitchers = [{"number": 1, "name": "主投", "outs": 18, "h": 2, "r": 2, "er": 2, "so": 1, "ab": 6,
                       "is_win": True, "gs": True, "cg": True}]
    innings = [
        {"inning_no": 1, "away_runs": 1, "home_runs": 1},
        {"inning_no": 2, "away_runs": 0, "home_runs": 1},
        {"inning_no": 3, "away_runs": 1, "home_runs": 0},
        {"inning_no": 4, "away_runs": 0, "home_runs": 1},
        {"inning_no": 5, "away_runs": 0, "home_runs": 0},
        {"inning_no": 6, "away_runs": 0, "home_runs": 0},
        {"inning_no": 7, "away_runs": 0, "home_runs": None},
    ]

    fixture = build_game(
        client, db_session, suffix="Golden03", innings_per_game=7,
        home_batters=home_batters, away_batters=away_batters,
        home_pitchers=home_pitchers, away_pitchers=away_pitchers, innings=innings,
    )
    result = finalize(client, fixture)
    assert result["needs_confirmation"] is False
    checks = validate(client, fixture)
    assert checks["ok"] is True

    boxscore = get_boxscore(client, fixture)
    assert boxscore["line_score"]["home"][-1] is None
    assert boxscore["line_score"]["home_totals"]["r"] == 3
    assert boxscore["line_score"]["away_totals"]["r"] == 2

    write_golden_fixture(
        "03_home_does_not_bat_bottom_final",
        "Home leads after top of the final inning, so the bottom half isn't played "
        "(inning 7 home_runs=null, never conflated with a played-but-scoreless 0).",
        "BUILD_SPEC §9 item 3",
        {"innings_per_game": 7,
         "away_batters": _batter_input(away_batters), "home_batters": _batter_input(home_batters),
         "away_pitchers": away_pitchers, "home_pitchers": home_pitchers, "innings": innings},
        {
            "four_checks": checks,
            "boxscore": boxscore,
            "leaderboard_batting": get_leaderboard(client, fixture, "batting"),
            "leaderboard_pitching": get_leaderboard(client, fixture, "pitching"),
            "report_highlights": get_report_highlights(client, fixture),
            "image_layout_snapshot": "not_applicable — same renderer/layout as scenario 01",
        },
    )


# --- 4. Extra-inning game ----------------------------------------------------

def test_golden_04_extra_inning_game(client, db_session) -> None:
    away_batters = [
        {"number": 1, "name": "客1", "bat_order": 1, "ab": 3, "h": 2, "r": 2, "rbi": 2},
        {"number": 2, "name": "客2", "bat_order": 2, "ab": 2, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 3, "name": "客3", "bat_order": 3, "ab": 2},
    ]
    home_batters = [
        {"number": 1, "name": "主1", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 2, "name": "主2", "bat_order": 2, "ab": 2, "h": 1, "r": 1, "rbi": 1},
        {"number": 3, "name": "主3", "bat_order": 3, "ab": 2, "so": 1},
    ]
    away_pitchers = [{"number": 1, "name": "客投", "outs": 24, "h": 2, "r": 2, "er": 2, "so": 2, "ab": 7,
                       "is_win": True, "gs": True, "cg": True}]
    home_pitchers = [{"number": 1, "name": "主投", "outs": 24, "h": 3, "r": 3, "er": 3, "so": 1, "ab": 7,
                       "is_loss": True, "gs": True, "cg": True}]
    innings = [
        {"inning_no": 1, "away_runs": 0, "home_runs": 0},
        {"inning_no": 2, "away_runs": 1, "home_runs": 1},
        {"inning_no": 3, "away_runs": 0, "home_runs": 0},
        {"inning_no": 4, "away_runs": 0, "home_runs": 0},
        {"inning_no": 5, "away_runs": 1, "home_runs": 0},
        {"inning_no": 6, "away_runs": 0, "home_runs": 1},
        {"inning_no": 7, "away_runs": 0, "home_runs": 0},
        {"inning_no": 8, "away_runs": 1, "home_runs": 0},
    ]

    fixture = build_game(
        client, db_session, suffix="Golden04", innings_per_game=7,
        home_batters=home_batters, away_batters=away_batters,
        home_pitchers=home_pitchers, away_pitchers=away_pitchers, innings=innings,
    )
    result = finalize(client, fixture)
    assert result["needs_confirmation"] is False
    checks = validate(client, fixture)
    assert checks["ok"] is True

    boxscore = get_boxscore(client, fixture)
    assert len(boxscore["line_score"]["away"]) == 8  # innings_per_game=7, actually played 8
    assert boxscore["line_score"]["away_totals"]["r"] == 3
    assert boxscore["line_score"]["home_totals"]["r"] == 2

    write_golden_fixture(
        "04_extra_inning_game",
        "innings_per_game=7 but the game runs to 8 innings, decided by an away run in the top of the 8th.",
        "BUILD_SPEC §9 item 4",
        {"innings_per_game": 7,
         "away_batters": _batter_input(away_batters), "home_batters": _batter_input(home_batters),
         "away_pitchers": away_pitchers, "home_pitchers": home_pitchers, "innings": innings},
        {
            "four_checks": checks,
            "boxscore": boxscore,
            "leaderboard_batting": get_leaderboard(client, fixture, "batting"),
            "leaderboard_pitching": get_leaderboard(client, fixture, "pitching"),
            "report_highlights": get_report_highlights(client, fixture),
            "image_layout_snapshot": "not_applicable — same renderer/layout as scenario 01",
        },
    )


# --- 5. Time-limit tie with no W/L pitchers ---------------------------------

def test_golden_05_time_limit_tie_no_decision(client, db_session) -> None:
    away_batters = [
        {"number": 1, "name": "客1", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 2, "name": "客2", "bat_order": 2, "ab": 3, "h": 1, "r": 1, "rbi": 1},
    ]
    home_batters = [
        {"number": 1, "name": "主1", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1},
        {"number": 2, "name": "主2", "bat_order": 2, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
    ]
    away_pitchers = [{"number": 1, "name": "客投", "outs": 15, "h": 2, "r": 2, "er": 2, "so": 1, "ab": 6,
                       "gs": True, "cg": True}]
    home_pitchers = [{"number": 1, "name": "主投", "outs": 15, "h": 2, "r": 2, "er": 2, "so": 1, "ab": 6,
                       "gs": True, "cg": True}]
    innings = [
        {"inning_no": 1, "away_runs": 1, "home_runs": 1},
        {"inning_no": 2, "away_runs": 0, "home_runs": 0},
        {"inning_no": 3, "away_runs": 1, "home_runs": 1},
        {"inning_no": 4, "away_runs": 0, "home_runs": 0},
        {"inning_no": 5, "away_runs": 0, "home_runs": 0},
    ]

    fixture = build_game(
        client, db_session, suffix="Golden05", innings_per_game=5,
        home_batters=home_batters, away_batters=away_batters,
        home_pitchers=home_pitchers, away_pitchers=away_pitchers, innings=innings,
        game_extra={"ended_early": True, "end_reason": "time_limit"},
    )
    result = finalize(client, fixture)
    assert result["needs_confirmation"] is False
    checks = validate(client, fixture)
    assert checks["ok"] is True

    boxscore = get_boxscore(client, fixture)
    assert boxscore["line_score"]["home_totals"]["r"] == boxscore["line_score"]["away_totals"]["r"] == 2
    highlights = get_report_highlights(client, fixture)
    assert highlights["winning_pitcher"] is None
    assert highlights["losing_pitcher"] is None

    write_golden_fixture(
        "05_time_limit_tie_no_decision",
        "5-inning time-limit game ends 2-2; no pitcher is marked win/loss/save.",
        "BUILD_SPEC §9 item 5",
        {"innings_per_game": 5, "ended_early": True, "end_reason": "time_limit",
         "away_batters": _batter_input(away_batters), "home_batters": _batter_input(home_batters),
         "away_pitchers": away_pitchers, "home_pitchers": home_pitchers, "innings": innings},
        {
            "four_checks": checks,
            "boxscore": boxscore,
            "leaderboard_batting": get_leaderboard(client, fixture, "batting"),
            "leaderboard_pitching": get_leaderboard(client, fixture, "pitching"),
            "report_highlights": highlights,
            "image_layout_snapshot": "not_applicable — same renderer/layout as scenario 01",
        },
    )


# --- 6. Walk-off game ---------------------------------------------------------

def test_golden_06_walkoff_game(client, db_session) -> None:
    away_batters = [
        {"number": 1, "name": "客1", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1},
        {"number": 2, "name": "客2", "bat_order": 2, "ab": 2, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 3, "name": "客3", "bat_order": 3, "ab": 2},
    ]
    home_batters = [
        {"number": 1, "name": "主1", "bat_order": 1, "ab": 2, "h": 1, "r": 1, "rbi": 1},
        {"number": 2, "name": "主2", "bat_order": 2, "ab": 2, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 3, "name": "主3", "bat_order": 3, "ab": 3, "h": 1, "r": 2, "rbi": 2},
    ]
    away_pitchers = [{"number": 1, "name": "客投", "outs": 18, "h": 3, "r": 4, "er": 4, "so": 1, "ab": 7,
                       "is_loss": True, "gs": True, "cg": True}]
    home_pitchers = [{"number": 1, "name": "主投", "outs": 21, "h": 2, "r": 2, "er": 2, "so": 1, "ab": 7,
                       "is_win": True, "gs": True, "cg": True}]
    innings = [
        {"inning_no": 1, "away_runs": 1, "home_runs": 0},
        {"inning_no": 2, "away_runs": 0, "home_runs": 1},
        {"inning_no": 3, "away_runs": 1, "home_runs": 0},
        {"inning_no": 4, "away_runs": 0, "home_runs": 0},
        {"inning_no": 5, "away_runs": 0, "home_runs": 1},
        {"inning_no": 6, "away_runs": 0, "home_runs": 0},
        {"inning_no": 7, "away_runs": 0, "home_runs": 2},
    ]

    fixture = build_game(
        client, db_session, suffix="Golden06", innings_per_game=7,
        home_batters=home_batters, away_batters=away_batters,
        home_pitchers=home_pitchers, away_pitchers=away_pitchers, innings=innings,
    )
    result = finalize(client, fixture)
    assert result["needs_confirmation"] is False
    checks = validate(client, fixture)
    assert checks["ok"] is True

    boxscore = get_boxscore(client, fixture)
    assert boxscore["line_score"]["home"][-1] == 2  # bottom 7 walk-off runs, inning is played not skipped
    assert boxscore["line_score"]["home_totals"]["r"] == 4
    assert boxscore["line_score"]["away_totals"]["r"] == 2
    png = _render_png(db_session, fixture["game"])
    assert len(png) > 1000

    write_golden_fixture(
        "06_walkoff_game",
        "Home trails 2-2 entering the bottom of the 7th, scores 2 to win 4-2 (walk-off).",
        "BUILD_SPEC §9 item 6",
        {"innings_per_game": 7,
         "away_batters": _batter_input(away_batters), "home_batters": _batter_input(home_batters),
         "away_pitchers": away_pitchers, "home_pitchers": home_pitchers, "innings": innings},
        {
            "four_checks": checks,
            "boxscore": boxscore,
            "leaderboard_batting": get_leaderboard(client, fixture, "batting"),
            "leaderboard_pitching": get_leaderboard(client, fixture, "pitching"),
            "report_highlights": get_report_highlights(client, fixture),
            "image_layout_snapshot": "scoreboard.png (2048x1280, rendered via app.services.report_template)",
        },
        png_bytes=png,
    )


# --- 7. 15-slot lineup with multiple pinch hitters --------------------------

def test_golden_07_fifteen_slot_lineup_with_pinch_hitters(client, db_session) -> None:
    home_batters = [
        {"number": 1, "name": "主1", "bat_order": 1, "ab": 3, "h": 1, "r": 1},
        {"number": 2, "name": "主2先發", "bat_order": 2, "sub_index": 0, "ab": 1, "so": 1},
        {"number": 21, "name": "代打A", "bat_order": 2, "sub_index": 1, "is_pinch": True, "ab": 1, "h": 1, "r": 1, "rbi": 1},
        {"number": 22, "name": "代打B", "bat_order": 2, "sub_index": 2, "is_pinch": True, "ab": 1},
        {"number": 3, "name": "主3", "bat_order": 3, "ab": 3, "h": 1, "rbi": 1},
        {"number": 4, "name": "主4", "bat_order": 4, "ab": 3, "so": 1},
        {"number": 5, "name": "主5先發", "bat_order": 5, "sub_index": 0, "ab": 1},
        {"number": 51, "name": "代打C", "bat_order": 5, "sub_index": 1, "is_pinch": True, "ab": 1, "h": 1, "rbi": 1},
        {"number": 52, "name": "代打D", "bat_order": 5, "sub_index": 2, "is_pinch": True, "ab": 1, "r": 1},
        {"number": 6, "name": "主6", "bat_order": 6, "ab": 2, "h": 1},
        {"number": 7, "name": "主7", "bat_order": 7, "ab": 2, "so": 1},
        {"number": 8, "name": "主8", "bat_order": 8, "ab": 2, "h": 1, "r": 1, "rbi": 1},
        {"number": 9, "name": "主9先發", "bat_order": 9, "sub_index": 0, "ab": 1},
        {"number": 91, "name": "代打E", "bat_order": 9, "sub_index": 1, "is_pinch": True, "ab": 1, "h": 1},
        {"number": 92, "name": "代打F", "bat_order": 9, "sub_index": 2, "is_pinch": True, "ab": 1, "so": 1},
    ]
    away_batters = [
        {"number": 1, "name": "客1", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1},
        {"number": 2, "name": "客2", "bat_order": 2, "ab": 3, "h": 1, "r": 1, "so": 1},
        {"number": 3, "name": "客3", "bat_order": 3, "ab": 3, "h": 1},
        {"number": 4, "name": "客4", "bat_order": 4, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
        {"number": 5, "name": "客5", "bat_order": 5, "ab": 3, "h": 1},
    ]
    assert len(home_batters) == 15

    home_pitchers = [{"number": 1, "name": "主投", "outs": 21, "h": 5, "r": 3, "er": 3, "so": 2, "ab": 15,
                       "is_win": True, "gs": True, "cg": True}]
    away_pitchers = [{"number": 1, "name": "客投", "outs": 21, "h": 7, "r": 4, "er": 4, "so": 4, "ab": 24,
                       "is_loss": True, "gs": True, "cg": True}]
    innings = [
        {"inning_no": 1, "away_runs": 1, "home_runs": 1},
        {"inning_no": 2, "away_runs": 0, "home_runs": 0},
        {"inning_no": 3, "away_runs": 1, "home_runs": 1},
        {"inning_no": 4, "away_runs": 0, "home_runs": 0},
        {"inning_no": 5, "away_runs": 1, "home_runs": 0},
        {"inning_no": 6, "away_runs": 0, "home_runs": 2},
        {"inning_no": 7, "away_runs": 0, "home_runs": 0},
    ]

    fixture = build_game(
        client, db_session, suffix="Golden07", innings_per_game=7,
        home_batters=home_batters, away_batters=away_batters,
        home_pitchers=home_pitchers, away_pitchers=away_pitchers, innings=innings,
    )
    result = finalize(client, fixture)
    assert result["needs_confirmation"] is False
    checks = validate(client, fixture)
    assert checks["ok"] is True

    boxscore = get_boxscore(client, fixture)
    home_rows = boxscore["home"]["batting"]
    assert len(home_rows) == 15
    pinch_rows = [r for r in home_rows if r["sub"] > 0]
    assert len(pinch_rows) == 6  # 3 slots x 2 pinch subs each

    write_golden_fixture(
        "07_fifteen_slot_lineup_pinch_hitters",
        "Home fields a 15-row lineup card: 9 batting-order slots, 3 of which "
        "(#2, #5, #9) each get two pinch-hit substitutions.",
        "BUILD_SPEC §9 item 7",
        {"innings_per_game": 7,
         "home_batters": _batter_input(home_batters), "away_batters": _batter_input(away_batters),
         "home_pitchers": home_pitchers, "away_pitchers": away_pitchers, "innings": innings},
        {
            "four_checks": checks,
            "boxscore": boxscore,
            "leaderboard_batting": get_leaderboard(client, fixture, "batting"),
            "leaderboard_pitching": get_leaderboard(client, fixture, "pitching"),
            "report_highlights": get_report_highlights(client, fixture),
            "image_layout_snapshot": "not_applicable — same renderer/layout as scenario 01",
        },
    )


# --- 8. Player in two leagues under one user account ------------------------

def test_golden_08_player_in_two_leagues(client, db_session) -> None:
    shared_name = "陳大文"
    results = {}
    for tag in ("A", "B"):
        batters = [
            {"number": 7, "name": shared_name, "bat_order": 1, "ab": 3, "h": 2, "r": 1, "rbi": 1},
            {"number": 8, "name": f"{tag}隊友", "bat_order": 2, "ab": 3, "h": 1, "so": 1},
        ]
        opp_batters = [
            {"number": 1, "name": f"{tag}對手1", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"number": 2, "name": f"{tag}對手2", "bat_order": 2, "ab": 3, "so": 1},
        ]
        pitchers = [{"number": 9, "name": f"{tag}投手", "outs": 6, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 6,
                     "gs": True, "cg": True}]
        opp_pitchers = [{"number": 3, "name": f"{tag}對手投手", "outs": 6, "h": 3, "r": 1, "er": 1, "so": 1, "ab": 6,
                          "gs": True, "cg": True}]
        innings = [
            {"inning_no": 1, "away_runs": 1, "home_runs": 1},
            {"inning_no": 2, "away_runs": 0, "home_runs": 0},
        ]
        fixture = build_game(
            client, db_session, suffix=f"Golden08{tag}", innings_per_game=2,
            home_batters=batters, away_batters=opp_batters,
            home_pitchers=pitchers, away_pitchers=opp_pitchers, innings=innings,
        )
        finalize(client, fixture)
        results[tag] = fixture

    board_a = get_leaderboard(client, results["A"], "batting")
    board_b = get_leaderboard(client, results["B"], "batting")
    names_a = {row["player_name"] for row in board_a}
    names_b = {row["player_name"] for row in board_b}
    assert shared_name in names_a and shared_name in names_b
    ids_a = {row["player_id"] for row in board_a}
    ids_b = {row["player_id"] for row in board_b}
    assert ids_a.isdisjoint(ids_b)  # same display name, fully independent identities per league

    # League B's admin cannot read league A's copy of the same-named player.
    player_a_id = next(row["player_id"] for row in board_a if row["player_name"] == shared_name)
    cross_read = client.get(f"/api/v1/players/{player_a_id}", headers=results["B"]["headers"])
    assert cross_read.status_code == 404

    write_golden_fixture(
        "08_player_in_two_leagues",
        "A same-named player (陳大文) exists independently in two leagues. BUILD_SPEC's "
        "original wording assumed one user account spanning leagues; the shipped schema gives every "
        "league its own User/Player identity (see project memory: spec/code drift), so this fixture "
        "instead pins the isolation guarantee that matters under that schema — no stat or read bleeds "
        "across the two identities.",
        "BUILD_SPEC §9 item 8 (adapted — see description)",
        {"shared_player_name": shared_name, "innings_per_game": 2, "leagues": ["A", "B"]},
        {
            "leaderboard_batting_league_a": board_a,
            "leaderboard_batting_league_b": board_b,
            "cross_league_read_of_league_a_player_from_league_b_status": cross_read.status_code,
            "image_layout_snapshot": "not_applicable — no single game is the subject of this fixture",
        },
    )


# --- 9. Player transfers next season; past team totals remain unchanged -----

def test_golden_09_player_transfer_preserves_past_team_totals(client, db_session) -> None:
    from app.models import Player, Season, Team

    league = make_league(db_session, name="Golden09 League", slug="golden09-league")
    admin = make_user(db_session, email="admin@golden09.test", role="admin", league_id=league.id)
    team_a = Team(league_id=league.id, name="Golden09 A隊")
    team_b = Team(league_id=league.id, name="Golden09 B隊")
    team_c = Team(league_id=league.id, name="Golden09 C隊")
    db_session.add_all([team_a, team_b, team_c])
    db_session.flush()
    season_2025 = Season(league_id=league.id, year=2025, name="2025", innings_per_game=2)
    season_2026 = Season(league_id=league.id, year=2026, name="2026", innings_per_game=2)
    db_session.add_all([season_2025, season_2026])
    db_session.flush()

    player_x = Player(league_id=league.id, team_id=team_a.id, name="轉隊球員", number=15)
    db_session.add(player_x)
    db_session.flush()

    def _small_game(suffix, season, home_team, home_extra_batter_number):
        batters = [
            {"number": 15, "name": "轉隊球員", "bat_order": 1, "ab": 3, "h": 2, "r": 1, "rbi": 1},
            {"number": home_extra_batter_number, "name": f"{suffix}隊友", "bat_order": 2, "ab": 3, "h": 1, "so": 1},
        ]
        opp_batters = [
            {"number": 1, "name": f"{suffix}對手", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1},
        ]
        pitchers = [{"number": 9, "name": f"{suffix}投", "outs": 6, "h": 1, "r": 1, "er": 1, "ab": 3,
                     "is_win": True, "gs": True, "cg": True}]
        opp_pitchers = [{"number": 8, "name": f"{suffix}對手投", "outs": 6, "h": 3, "r": 1, "er": 1, "so": 1, "ab": 6,
                          "is_loss": True, "gs": True, "cg": True}]
        innings = [{"inning_no": 1, "away_runs": 1, "home_runs": 1}, {"inning_no": 2, "away_runs": 0, "home_runs": 0}]
        fixture = build_game(
            client, db_session, suffix=suffix, innings_per_game=2,
            league=league, admin=admin, season=season,
            home_team=home_team, away_team=team_c,
            home_batters=batters, away_batters=opp_batters,
            home_pitchers=pitchers, away_pitchers=opp_pitchers, innings=innings,
        )
        finalize(client, fixture)
        return fixture

    fixture_2025 = _small_game("Golden09-2025", season_2025, team_a, 16)

    # Simulate the season-end transfer. No PATCH /players/{id} endpoint
    # exists yet (tracked gap) — this is the closest available stand-in.
    player_x.team_id = team_b.id
    db_session.commit()

    fixture_2026 = _small_game("Golden09-2026", season_2026, team_b, 17)

    board_2025 = get_leaderboard(client, fixture_2025, "batting")
    board_2026 = get_leaderboard(client, fixture_2026, "batting")
    row_2025 = next(r for r in board_2025 if r["player_name"] == "轉隊球員")
    row_2026 = next(r for r in board_2026 if r["player_name"] == "轉隊球員")
    assert row_2025["team_id"] == team_a.id  # unchanged by the later transfer
    assert row_2026["team_id"] == team_b.id

    box_2025 = get_boxscore(client, fixture_2025)
    assert box_2025["home"]["team"]["id"] == team_a.id
    assert any(r["name"] == "轉隊球員" for r in box_2025["home"]["batting"])

    write_golden_fixture(
        "09_player_transfer_preserves_past_totals",
        "轉隊球員 plays for Team A in season 2025, transfers to Team B (Player.team_id, "
        "no transfer endpoint exists yet — tracked gap), then plays for Team B in season 2026. "
        "Season 2025's leaderboard/boxscore still attribute the player to Team A.",
        "BUILD_SPEC §9 item 9",
        {"season_2025_home_team": "Team A", "season_2026_home_team": "Team B", "transferred_player": "轉隊球員"},
        {
            "season_2025_leaderboard_row": row_2025,
            "season_2026_leaderboard_row": row_2026,
            "season_2025_boxscore_home_team_id": box_2025["home"]["team"]["id"],
            "image_layout_snapshot": "not_applicable — this fixture spans two seasons/games",
        },
    )


# --- 10. Final -> reopen -> correction -> re-finalize; report cache/version -

def test_golden_10_reopen_correction_refinalize_updates_report_cache(client, db_session) -> None:
    fixture = build_rtba_game(client, db_session, "Golden10")
    fixture["headers"] = auth_headers(fixture["admin"])
    finalize_rtba_game(client, fixture)
    game_id = fixture["game"].id
    headers = fixture["headers"]

    first_image = client.get(f"/api/v1/games/{game_id}/report/image", headers=headers)
    assert first_image.status_code == 200
    first_body = first_image.json()
    assert first_body["cached"] is False

    current = client.get(f"/api/v1/games/{game_id}", headers=headers).json()
    reopen = client.post(
        f"/api/v1/games/{game_id}/reopen",
        json={"reason": "score correction: away batter #3 hit total was undercounted", "data_version": current["data_version"]},
        headers=headers,
    )
    assert reopen.status_code == 200
    reopened_version = reopen.json()["data_version"]

    # The actual correction: away batter #3's H goes from 2 -> 3. PUT takes
    # one team's lines at a time, so pull the away team's current lines and
    # only bump the one row that's being corrected.
    away_team_id = fixture["away_team"].id
    away_lineup_ids = {
        row["id"] for row in
        client.get(f"/api/v1/games/{game_id}/lineups/{away_team_id}", headers=headers).json()
    }
    away_lines = [
        line for line in client.get(f"/api/v1/games/{game_id}/batting", headers=headers).json()
        if line["lineup_id"] in away_lineup_ids
    ]
    target = next(line for line in away_lines if line["number"] == 3)
    corrected_away = [
        {**{k: line[k] for k in _BAT_KEYS}, "lineup_id": line["lineup_id"],
         "h": line["h"] + 1 if line["lineup_id"] == target["lineup_id"] else line["h"]}
        for line in away_lines
    ]
    put_resp = client.put(
        f"/api/v1/games/{game_id}/batting/{away_team_id}",
        json={"lines": corrected_away, "data_version": reopened_version},
        headers=headers,
    )
    assert put_resp.status_code == 200, put_resp.text
    after_correction_version = client.get(f"/api/v1/games/{game_id}", headers=headers).json()["data_version"]

    refinalize = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": after_correction_version, "force": True},
        headers={**headers, "Idempotency-Key": f"golden10-refinalize-{game_id}"},
    )
    assert refinalize.status_code == 200
    assert refinalize.json()["needs_confirmation"] is False

    second_image = client.get(f"/api/v1/games/{game_id}/report/image", headers=headers)
    second_body = second_image.json()
    assert second_body["cached"] is False
    assert second_body["data_version"] != first_body["data_version"]

    fixture["data_version"] = refinalize.json()["game"]["data_version"]
    boxscore = get_boxscore(client, fixture)
    away_row = next(r for r in boxscore["away"]["batting"] if r["order"] == 3)
    assert away_row["h"] == 3  # the correction stuck through reopen -> refinalize

    write_golden_fixture(
        "10_reopen_correction_refinalize",
        "Final game is reopened with a reason, away batter #3's H is corrected 2->3, "
        "re-finalized, and the cached report image is confirmed to regenerate "
        "(cached=false, data_version bumped) rather than silently serving the stale PNG.",
        "BUILD_SPEC §9 item 10",
        {
            "base_game": {
                "innings_per_game": 7,
                "home_batters": [dict(zip(_RTBA_BATTER_KEYS, row)) for row in _HOME_BATTERS],
                "away_batters": [dict(zip(_RTBA_BATTER_KEYS, row)) for row in _AWAY_BATTERS],
                "home_pitcher": {"number": 1, **HOME_PITCHER},
                "away_pitcher": {"number": 1, **AWAY_PITCHER},
                "innings": INNINGS,
            },
            "correction": "away batter #3 (bat_order=3): h 2 -> 3, applied after reopen",
        },
        {
            "report_image_before_correction": first_body,
            "report_image_after_correction": second_body,
            "boxscore_after_refinalize_away_batter_3_h": away_row["h"],
            "image_layout_snapshot": "not_applicable — regression is about cache/version, not layout",
        },
    )


# --- 11. Excel append/replace, duplicate number, minimal name+number row ----

def test_golden_11_excel_import_edge_cases(client, db_session) -> None:
    import io

    import openpyxl

    from app.models import Team

    league = make_league(db_session, name="Golden11 League", slug="golden11-league")
    admin = make_user(db_session, email="admin@golden11.test", role="admin", league_id=league.id)
    team = Team(league_id=league.id, name="Golden11 Team")
    db_session.add(team)
    db_session.flush()
    headers = auth_headers(admin)

    def _workbook(rows: list[tuple]) -> bytes:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "roster"
        ws.append(["背號", "姓名", "守位", "打投", "電子郵件", "電話"])
        for row in rows:
            ws.append(row)
        buf = io.BytesIO()
        wb.save(buf)
        return buf.getvalue()

    def _upload(content: bytes, **params):
        return client.post(
            f"/api/v1/teams/{team.id}/roster/import",
            files={"file": ("roster.xlsx", content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            headers=headers, params=params,
        )

    # Minimal name+number row (blank position/bats/email/phone) — must commit.
    minimal_resp = _upload(_workbook([(1, "最簡球員", None, None, "", "")]))
    assert minimal_resp.status_code == 200
    minimal_body = minimal_resp.json()
    assert minimal_body["committed"] is True

    # Duplicate jersey number within one append batch — nothing committed.
    dup_resp = _upload(_workbook([(2, "玩家A", "OF", "R/R", "", ""), (2, "玩家B", "1B", "L/L", "", "")]))
    assert dup_resp.status_code == 200
    dup_body = dup_resp.json()
    assert dup_body["committed"] is False

    # Replace mode: preview, then confirm.
    replace_content = _workbook([(3, "取代球員", "SS", "R/R", "", "")])
    preview_resp = _upload(replace_content, mode="replace")
    preview_body = preview_resp.json()
    assert preview_body["committed"] is False
    confirm_resp = _upload(replace_content, mode="replace", confirm="true")
    confirm_body = confirm_resp.json()
    assert confirm_body["committed"] is True

    write_golden_fixture(
        "11_excel_import_edge_cases",
        "Three roster-import edge cases against one team: a minimal name+number-only row, "
        "a duplicate jersey number within one batch (nothing committed), and replace-mode's "
        "preview-then-confirm two-step flow.",
        "BUILD_SPEC §9 item 11",
        {"minimal_row": [1, "最簡球員", None, None, "", ""],
         "duplicate_number_rows": [[2, "玩家A", "OF", "R/R", "", ""], [2, "玩家B", "1B", "L/L", "", ""]],
         "replace_mode_row": [3, "取代球員", "SS", "R/R", "", ""]},
        {
            "minimal_row_result": minimal_body,
            "duplicate_number_result": dup_body,
            "replace_preview_result": preview_body,
            "replace_confirm_result": confirm_body,
            "image_layout_snapshot": "not_applicable — no game is involved",
        },
    )


# --- 12. Cross-league read/write attempts -----------------------------------

def test_golden_12_cross_league_read_write_attempts(client, db_session) -> None:
    batters = [{"number": 1, "name": "球員", "bat_order": 1, "ab": 1, "h": 1}]
    opp_batters = [{"number": 1, "name": "對手", "bat_order": 1, "ab": 1}]
    pitchers = [{"number": 9, "name": "投手", "outs": 3, "ab": 1}]
    opp_pitchers = [{"number": 9, "name": "對手投手", "outs": 3, "h": 1, "ab": 1}]
    innings = [{"inning_no": 1, "away_runs": 0, "home_runs": 0}]

    fixture_a = build_game(
        client, db_session, suffix="Golden12A", innings_per_game=1,
        home_batters=batters, away_batters=opp_batters,
        home_pitchers=pitchers, away_pitchers=opp_pitchers, innings=innings,
    )
    league_b = make_league(db_session, name="Golden12 League B", slug="golden12-league-b")
    admin_b = make_user(db_session, email="admin@golden12b.test", role="admin", league_id=league_b.id)
    headers_b = auth_headers(admin_b)
    game_id = fixture_a["game"].id

    read_boxscore_across = client.get(f"/api/v1/games/{game_id}/boxscore", headers=headers_b)
    read_lineup_across = client.get(
        f"/api/v1/games/{game_id}/lineups/{fixture_a['home_team'].id}", headers=headers_b,
    )
    write_batting_across = client.put(
        f"/api/v1/games/{game_id}/batting/{fixture_a['home_team'].id}",
        json={"lines": [], "data_version": fixture_a["data_version"]},
        headers=headers_b,
    )
    finalize_across = client.post(
        f"/api/v1/games/{game_id}/finalize",
        json={"data_version": fixture_a["data_version"]},
        headers={**headers_b, "Idempotency-Key": "golden12-cross-finalize"},
    )

    for resp in (read_boxscore_across, read_lineup_across, write_batting_across, finalize_across):
        assert resp.status_code == 404

    write_golden_fixture(
        "12_cross_league_read_write_attempts",
        "League B's admin attempts to read the boxscore/lineup and write batting/finalize "
        "on a game that belongs to League A — every attempt returns 404, never a permission "
        "leak that would confirm the game's existence.",
        "BUILD_SPEC §9 item 12",
        {"attempts": ["GET boxscore", "GET lineups", "PUT batting", "POST finalize"]},
        {
            "read_boxscore_status": read_boxscore_across.status_code,
            "read_lineup_status": read_lineup_across.status_code,
            "write_batting_status": write_batting_across.status_code,
            "finalize_status": finalize_across.status_code,
            "image_layout_snapshot": "not_applicable — every attempt is rejected before rendering applies",
        },
    )
