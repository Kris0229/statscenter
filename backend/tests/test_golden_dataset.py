"""BUILD_SPEC §9 Golden Dataset — 12 acceptance fixtures.

Each `test_golden_*` function builds one named scenario through the real
scoring API (via `tests/golden/builder.py`), drives whatever finalize/
reopen/import/cross-league action the scenario calls for, asserts the
scenario's defining property, and then writes the actual API responses
(four-check results, Boxscore JSON, leaderboard rows, report payload) to
`/fixtures/golden/<NN>_<slug>/` as the golden-master "expected output" —
so this file both verifies today's behavior and pins it for regression.

One scenario (cross-league identity) reflects a deliberate schema boundary:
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


# --- 9. Player transfers (between seasons & midseason) preserve past totals -

def test_golden_09_player_transfer_preserves_past_team_totals(client, db_session) -> None:
    from app.models import Player, Season, Team

    league = make_league(db_session, name="Golden09 League", slug="golden09-league")
    admin = make_user(db_session, email="admin@golden09.test", role="admin", league_id=league.id)
    headers = auth_headers(admin)
    team_a = Team(league_id=league.id, name="Golden09 A隊")
    team_b = Team(league_id=league.id, name="Golden09 B隊")
    team_c = Team(league_id=league.id, name="Golden09 C隊")
    db_session.add_all([team_a, team_b, team_c])
    db_session.flush()
    season_2025 = Season(league_id=league.id, year=2025, name="2025", innings_per_game=2, is_current=False)
    season_2026 = Season(league_id=league.id, year=2026, name="2026", innings_per_game=2, is_current=True)
    db_session.add_all([season_2025, season_2026])
    db_session.flush()

    player_x = Player(league_id=league.id, team_id=team_a.id, name="轉隊球員", number=15)
    db_session.add(player_x)
    db_session.flush()

    def _small_game(suffix, season, home_team, home_extra_batter_number, *, code="G1", x_hits=2):
        batters = [
            {"number": 15, "name": "轉隊球員", "bat_order": 1, "ab": 3, "h": x_hits, "r": 1, "rbi": 1},
            {"number": home_extra_batter_number, "name": f"{suffix}隊友", "bat_order": 2, "ab": 3, "h": 1, "so": 1},
        ]
        opp_batters = [
            {"number": 1, "name": f"{suffix}對手", "bat_order": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1},
        ]
        pitchers = [{"number": 9, "name": f"{suffix}投", "outs": 6, "h": 1, "r": 1, "er": 1, "ab": 3,
                     "is_win": True, "gs": True, "cg": True}]
        opp_pitchers = [{"number": 8, "name": f"{suffix}對手投", "outs": 6, "h": x_hits + 1, "r": 1, "er": 1,
                         "so": 1, "ab": 6, "is_loss": True, "gs": True, "cg": True}]
        innings = [{"inning_no": 1, "away_runs": 1, "home_runs": 1}, {"inning_no": 2, "away_runs": 0, "home_runs": 0}]
        fixture = build_game(
            client, db_session, suffix=suffix, innings_per_game=2,
            league=league, admin=admin, season=season,
            home_team=home_team, away_team=team_c,
            home_batters=batters, away_batters=opp_batters,
            home_pitchers=pitchers, away_pitchers=opp_pitchers, innings=innings,
            code=code,
        )
        finalize(client, fixture)
        return fixture

    fixture_2025 = _small_game("Golden09-2025", season_2025, team_a, 16, code="G25")

    # Offseason transfer A -> B via the real transfer API (SPEC §5.3).
    tr_offseason = client.post(
        f"/api/v1/players/{player_x.id}/transfer",
        json={"to_team_id": team_b.id, "number": 15},
        headers=headers,
    )
    assert tr_offseason.status_code == 200, tr_offseason.text

    fixture_2026_b = _small_game("Golden09-2026-B", season_2026, team_b, 17, code="G26-1", x_hits=2)

    # Midseason transfer B -> A in the current season (2026) via the transfer API.
    tr_midseason = client.post(
        f"/api/v1/players/{player_x.id}/transfer",
        json={"to_team_id": team_a.id, "number": 15},
        headers=headers,
    )
    assert tr_midseason.status_code == 200, tr_midseason.text

    _small_game("Golden09-2026-A", season_2026, team_a, 18, code="G26-2", x_hits=1)

    board_2025 = get_leaderboard(client, fixture_2025, "batting")
    board_2026 = get_leaderboard(client, fixture_2026_b, "batting")
    row_2025 = next(r for r in board_2025 if r["player_name"] == "轉隊球員")
    rows_2026 = [r for r in board_2026 if r["player_name"] == "轉隊球員"]
    assert row_2025["team_id"] == team_a.id  # unchanged by later transfers
    assert len(rows_2026) == 2               # midseason transfer yields one leaderboard row per team
    by_team_2026 = {r["team_id"]: r for r in rows_2026}
    assert by_team_2026[team_b.id]["h"] == 2
    assert by_team_2026[team_a.id]["h"] == 1

    # Player page per_season combines both 2026 stints into a single row (ab=6, h=3, avg=.500).
    player_stats = client.get(f"/api/v1/players/{player_x.id}/stats", headers=headers).json()
    per_2026 = next(s for s in player_stats["per_season"] if s["season_id"] == season_2026.id)
    assert per_2026["batting"]["ab"] == 6 and per_2026["batting"]["h"] == 3 and per_2026["batting"]["avg"] == 0.5

    box_2025 = get_boxscore(client, fixture_2025)
    assert box_2025["home"]["team"]["id"] == team_a.id
    assert any(r["name"] == "轉隊球員" for r in box_2025["home"]["batting"])

    write_golden_fixture(
        "09_player_transfer_preserves_past_totals",
        "轉隊球員 plays for Team A in season 2025, transfers to Team B via POST /players/{id}/transfer, "
        "plays for Team B in season 2026, then transfers midseason back to Team A via the same API. "
        "Season 2025's leaderboard/boxscore still attribute the player to Team A, while season 2026's "
        "leaderboard shows one row per team and the player's per_season combines both stints.",
        "BUILD_SPEC §9 item 9 / SPEC §5.3-§5.4",
        {
            "season_2025_home_team": "Team A",
            "season_2026_teams": ["Team B", "Team A (midseason transfer)"],
            "transferred_player": "轉隊球員",
        },
        {
            "season_2025_leaderboard_row": row_2025,
            "season_2026_leaderboard_rows": rows_2026,
            "season_2026_player_per_season": per_2026,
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


# --- 13. Ghost players (SPEC §2.5 / SPEC_UPDATE §9.3) ----------------------

def test_golden_13_ghost_player(client, db_session) -> None:
    from datetime import date

    from app.models import Game, Player, Position, Season, Team

    league = make_league(db_session, name="Golden Golden13", slug="golden-golden13")
    admin = make_user(db_session, email="admin@golden-golden13.test", role="admin", league_id=league.id)
    headers = auth_headers(admin)
    season = Season(league_id=league.id, year=2026, name="2026 Golden", innings_per_game=7, is_current=True)
    home_team = Team(league_id=league.id, name="Golden13主隊")
    away_team = Team(league_id=league.id, name="Golden13客隊")
    db_session.add_all([season, home_team, away_team])
    db_session.flush()

    home_batter = Player(league_id=league.id, team_id=home_team.id, name="主1", number=1)
    home_pitcher = Player(league_id=league.id, team_id=home_team.id, name="主投", number=2)
    away_batter_1 = Player(league_id=league.id, team_id=away_team.id, name="客1", number=1)
    away_batter_2 = Player(league_id=league.id, team_id=away_team.id, name="客2", number=2)
    db_session.add_all([home_batter, home_pitcher, away_batter_1, away_batter_2])
    db_session.flush()

    pos_by_code = {p.code: p.id for p in db_session.query(Position).filter(Position.league_id == league.id)}
    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1),
        home_team_id=home_team.id, away_team_id=away_team.id, code="G13",
    )
    db_session.add(game)
    db_session.commit()

    dv = 0

    def _put(path: str, body: dict):
        nonlocal dv
        resp = client.put(f"/api/v1/games/{game.id}/{path}", json={**body, "data_version": dv}, headers=headers)
        assert resp.status_code == 200, resp.text
        dv += 1
        return resp.json()

    home_batters_input = [
        {"number": 1, "name": "主1", "bat_order": 1, "position_code": "C", "ab": 3, "h": 1, "r": 1, "rbi": 1},
        {"ghost_no": 1, "bat_order": 2, "position_code": "1B", "ab": 3, "h": 2, "hr": 1, "r": 2, "rbi": 2, "so": 1},
        {"ghost_no": 2, "bat_order": 3, "position_code": "2B", "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
    ]
    away_batters_input = [
        {"number": 1, "name": "客1", "bat_order": 1, "position_code": "SS", "ab": 4, "h": 2, "r": 1, "rbi": 1, "so": 1},
        {"number": 2, "name": "客2", "bat_order": 2, "position_code": "P", "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
    ]
    home_pitchers_input = [
        {"number": 2, "name": "主投", "seq": 1, "outs": 15, "h": 1, "r": 1, "er": 1, "so": 1, "ab": 4,
         "gs": True, "is_win": True},
        {"ghost_no": 1, "seq": 2, "outs": 6, "h": 2, "r": 1, "er": 1, "so": 1, "ab": 3},
    ]
    away_pitchers_input = [
        {"number": 2, "name": "客2", "seq": 1, "outs": 18, "h": 4, "r": 4, "er": 4, "hr": 1, "so": 2, "ab": 9,
         "gs": True, "cg": True, "is_loss": True},
    ]
    innings = [
        {"inning_no": 1, "away_runs": 1, "home_runs": 1},
        {"inning_no": 2, "away_runs": 0, "home_runs": 2},
        {"inning_no": 3, "away_runs": 0, "home_runs": 0},
        {"inning_no": 4, "away_runs": 0, "home_runs": 1},
        {"inning_no": 5, "away_runs": 0, "home_runs": 0},
        {"inning_no": 6, "away_runs": 1, "home_runs": 0},
        {"inning_no": 7, "away_runs": 0, "home_runs": None},
    ]

    def _lineup_payload(rows: list[dict]) -> list[dict]:
        out = []
        for r in rows:
            entry = {
                "bat_order": r["bat_order"], "sub_index": 0, "is_pinch": False,
                "position_id": pos_by_code.get(r["position_code"]),
            }
            if "ghost_no" in r:
                entry["ghost_no"] = r["ghost_no"]
            else:
                entry["number"] = r["number"]
            out.append(entry)
        return out

    home_lu = _put(f"lineups/{home_team.id}", {"rows": _lineup_payload(home_batters_input)})
    away_lu = _put(f"lineups/{away_team.id}", {"rows": _lineup_payload(away_batters_input)})

    _put(
        f"batting/{home_team.id}",
        {"lines": [
            {"lineup_id": lu["id"], **{k: row.get(k, 0) for k in _BAT_KEYS}}
            for lu, row in zip(home_lu, home_batters_input)
        ]},
    )
    _put(
        f"batting/{away_team.id}",
        {"lines": [
            {"lineup_id": lu["id"], **{k: row.get(k, 0) for k in _BAT_KEYS}}
            for lu, row in zip(away_lu, away_batters_input)
        ]},
    )

    def _pitching_payload(rows: list[dict]) -> list[dict]:
        out = []
        for r in rows:
            item = {k: v for k, v in r.items() if k != "name"}
            out.append(item)
        return out

    _put(f"pitching/{home_team.id}", {"lines": _pitching_payload(home_pitchers_input)})
    _put(f"pitching/{away_team.id}", {"lines": _pitching_payload(away_pitchers_input)})
    _put("innings", {"innings": innings})
    _put("team-totals", {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}})
    db_session.refresh(game)

    fixture = {"game": game, "headers": headers, "season": season, "data_version": dv}
    result = finalize(client, fixture)
    assert result["needs_confirmation"] is False
    checks = validate(client, fixture)
    assert checks["ok"] is True

    boxscore = get_boxscore(client, fixture)
    assert boxscore["line_score"]["home_totals"]["r"] == 4
    assert boxscore["line_score"]["away_totals"]["r"] == 2
    assert [r["name"] for r in boxscore["home"]["batting"]] == ["主1", "Ghost #1", "Ghost #2"]
    for ghost_bat in boxscore["home"]["batting"][1:]:
        assert ghost_bat["is_ghost"] is True and ghost_bat["player_id"] is None and ghost_bat["avg"] is None
    assert [p["name"] for p in boxscore["home"]["pitching"]] == ["主投", "Ghost #1"]
    assert boxscore["home"]["pitching"][1]["is_ghost"] is True
    assert boxscore["home"]["pitching"][1]["player_id"] is None
    assert boxscore["home"]["pitching"][1]["decision"] is None

    standings_resp = client.get(f"/api/v1/standings?season_id={season.id}", headers=headers)
    assert standings_resp.status_code == 200
    standings = standings_resp.json()
    by_team = {t["team_id"]: t for t in standings["groups"][0]["teams"]}
    assert by_team[home_team.id]["wins"] == 1 and by_team[home_team.id]["runs_for"] == 4
    assert by_team[away_team.id]["losses"] == 1 and by_team[away_team.id]["runs_for"] == 2

    batting_lb = get_leaderboard(client, fixture, "batting")
    pitching_lb = get_leaderboard(client, fixture, "pitching")
    assert all("Ghost" not in r["player_name"] for r in batting_lb + pitching_lb)
    # Opponent credits intact: away batter #1 has 2 hits (off Ghost #1 pitcher),
    # away pitcher #2 has 2 SO (both against Ghost #1 and Ghost #2).
    assert next(r for r in batting_lb if r["player_name"] == "客1")["h"] == 2
    assert next(r for r in pitching_lb if r["player_name"] == "客2")["so"] == 2

    highlights = get_report_highlights(client, fixture)
    assert highlights["home_score"] == 4 and highlights["away_score"] == 2
    assert {"player": "Ghost #1", "count": 1} in highlights["home_runs"]

    write_golden_fixture(
        "13_ghost_player",
        "7-inning game where Home fields 2 Ghost batters (Ghost #1 scores 2 with a HR, "
        "Ghost #2 scores 1) and 1 Ghost relief pitcher (Ghost #1, no decision). Home wins 4-2; "
        "standings/boxscore/highlights include Ghost runs, boxscore labels Ghost #n with "
        "player_id=null and avg=null, leaderboards exclude all Ghosts, and opponent stats "
        "against Ghosts (away batter 2 hits vs Ghost pitcher, away pitcher 2 SO vs Ghost batters) "
        "remain counted.",
        "SPEC §2.5 / SPEC_UPDATE §9.3 item 10",
        {
            "innings_per_game": 7,
            "home_batters": home_batters_input,
            "away_batters": away_batters_input,
            "home_pitchers": home_pitchers_input,
            "away_pitchers": away_pitchers_input,
            "innings": innings,
        },
        {
            "four_checks": checks,
            "standings": standings,
            "boxscore": boxscore,
            "leaderboard_batting": batting_lb,
            "leaderboard_pitching": pitching_lb,
            "report_highlights": highlights,
            "image_layout_snapshot": "not_applicable — same renderer/layout as scenario 01",
        },
    )
