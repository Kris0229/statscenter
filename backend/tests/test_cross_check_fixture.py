"""BL03: structured cross-team check results, pinned by the shared fixture
`fixtures/cross_checks/cases.json` (the frontend's live totals read the same
file in `src/pages/scoreEntry/crossChecks.test.ts`).

Each case runs twice here: through the pure `cross_team_checks` and through
the real API (lineups -> batting -> pitching -> innings -> POST /validate), so
the server's check and the browser's live totals answer from one source.
"""
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.models import Game, Player, Season, Team
from app.services.game_validation import TeamRef, cross_team_checks
from tests.conftest import auth_headers, make_league, make_user

FIXTURE = json.loads(
    (Path(__file__).resolve().parents[2] / "fixtures" / "cross_checks" / "cases.json").read_text(encoding="utf-8")
)
CASES = FIXTURE["cases"]
CHECK_NAMES = {
    "h": "batting_h_vs_opponent_pitching_h",
    "r": "batting_r_vs_opponent_pitching_r_and_innings",
    "so": "batting_so_vs_opponent_pitching_so",
    "bb_hp": "batting_bbhp_vs_opponent_pitching_bbhp",
}
FIELDS = {"h": ["h"], "r": ["r"], "so": ["so"], "bb_hp": ["bb", "hp"]}
OTHER = {"home": "away", "away": "home"}
STAT_KEYS = ("h", "r", "so", "bb", "hp")


def _line(raw: dict) -> dict:
    return {k: raw.get(k, 0) for k in STAT_KEYS}


def _assert_matches_case(checks: list[dict], case: dict, teams: dict[str, dict]) -> None:
    """`checks` is the JSON shape of the validate response's `checks`."""
    by_name = {c["name"]: c for c in checks}
    expected = case["expected"]
    failing = [name for name in CHECK_NAMES.values() if not by_name[name]["ok"]]
    assert sorted(failing) == sorted(expected["failing"])

    for stat, name in CHECK_NAMES.items():
        check = by_name[name]
        assert isinstance(check["detail"], str)  # legacy field still there
        comparisons = {c["batting"]["side"]: c for c in check["comparisons"]}
        assert set(comparisons) == {"home", "away"}
        for side in ("home", "away"):
            values = expected[stat][side]
            cmp = comparisons[side]
            assert cmp["stat"] == stat
            assert cmp["batting"] == {
                "side": side, "team_id": teams[side]["id"], "team_name": teams[side]["name"],
                "role": "batting", "fields": FIELDS[stat], "value": values[0],
            }
            other = OTHER[side]
            assert cmp["pitching"] == {
                "side": other, "team_id": teams[other]["id"], "team_name": teams[other]["name"],
                "role": "pitching", "fields": FIELDS[stat], "value": values[1],
            }
            assert cmp["difference"] == values[0] - values[1]
            if stat == "r":
                assert cmp["innings"] == {
                    "side": side, "team_id": teams[side]["id"], "team_name": teams[side]["name"],
                    "role": "innings", "fields": ["runs"], "value": values[2],
                }
                assert cmp["innings_difference"] == values[0] - values[2]
            else:
                assert cmp["innings"] is None
                assert cmp["innings_difference"] is None
            assert cmp["ok"] == (len(set(values)) == 1)
        assert check["ok"] == all(c["ok"] for c in comparisons.values())


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_pure_cross_team_checks_match_shared_fixture(case: dict) -> None:
    teams = FIXTURE["teams"]
    refs = {side: TeamRef(t["id"], t["name"]) for side, t in teams.items()}
    data = case["input"]

    def lines(side: str, table: str) -> list[SimpleNamespace]:
        return [SimpleNamespace(**_line(raw)) for raw in data[side][table]]

    def innings_total(side: str) -> int:
        return sum(v or 0 for v in data[side]["innings_runs"])

    results = cross_team_checks(
        refs, lines("home", "batting"), lines("away", "batting"),
        lines("home", "pitching"), lines("away", "pitching"),
        innings_total("home"), innings_total("away"),
    )
    _assert_matches_case([asdict(r) for r in results], case, teams)


def _enter_case(client, db_session, case: dict) -> tuple[Game, dict, dict[str, dict]]:
    """Creates a league with the fixture's two teams and enters `case` via the API."""
    slug = f"bl03-{case['id'].replace('_', '-')}"
    league = make_league(db_session, name=f"BL03 {case['id']}", slug=slug)
    admin = make_user(db_session, email=f"admin@{slug}.test", role="admin", league_id=league.id)
    headers = auth_headers(admin)
    season = Season(league_id=league.id, year=2026, name="2026", innings_per_game=7, is_current=True)
    home = Team(league_id=league.id, name=FIXTURE["teams"]["home"]["name"])
    away = Team(league_id=league.id, name=FIXTURE["teams"]["away"]["name"])
    db_session.add_all([season, home, away])
    db_session.flush()
    team_by_side = {"home": home, "away": away}
    for team in (home, away):
        for n in range(1, 21):
            db_session.add(Player(league_id=league.id, team_id=team.id, name=f"{team.name}{n:02d}", number=n))
    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 12, 1),
        home_team_id=home.id, away_team_id=away.id, code=f"BL03-{case['id']}",
    )
    db_session.add(game)
    db_session.commit()

    dv = 0

    def put(path: str, body: dict) -> list | dict:
        nonlocal dv
        resp = client.put(f"/api/v1/games/{game.id}/{path}", json={**body, "data_version": dv}, headers=headers)
        assert resp.status_code == 200, resp.text
        dv += 1
        return resp.json()

    data = case["input"]
    for side, team in team_by_side.items():
        batting = data[side]["batting"]
        rows = []
        ghost_no = 0
        for i, raw in enumerate(batting):
            if raw.get("ghost"):
                ghost_no += 1
                rows.append({"ghost_no": ghost_no, "bat_order": i + 1})
            else:
                rows.append({"number": i + 1, "bat_order": i + 1})
        lineup = put(f"lineups/{team.id}", {"rows": rows})
        by_order = {row["bat_order"]: row["id"] for row in lineup}
        put(f"batting/{team.id}", {"lines": [
            {"lineup_id": by_order[i + 1], "ab": 4, **_line(raw)} for i, raw in enumerate(batting)
        ]})
    for side, team in team_by_side.items():
        pitching = []
        ghost_no = 0
        for i, raw in enumerate(data[side]["pitching"]):
            ident: dict
            if raw.get("ghost"):
                ghost_no += 1
                ident = {"ghost_no": ghost_no}
            else:
                ident = {"number": 11 + i}
            pitching.append({**ident, "seq": i + 1, "outs": 3, **_line(raw)})
        put(f"pitching/{team.id}", {"lines": pitching})
    put("innings", {"innings": [
        {"inning_no": i + 1, "away_runs": data["away"]["innings_runs"][i], "home_runs": data["home"]["innings_runs"][i]}
        for i in range(7)
    ]})
    teams = {side: {"id": t.id, "name": t.name} for side, t in team_by_side.items()}
    return game, {"headers": headers, "data_version": dv}, teams


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_validate_api_matches_shared_fixture(client, db_session, case: dict) -> None:
    game, ctx, teams = _enter_case(client, db_session, case)
    resp = client.post(f"/api/v1/games/{game.id}/validate", headers=ctx["headers"])
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] == (case["expected"]["failing"] == [])
    _assert_matches_case(body["checks"], case, teams)


def test_finalize_needs_confirmation_carries_structured_comparisons(client, db_session) -> None:
    case = next(c for c in CASES if c["id"] == "hits_9_vs_8")
    game, ctx, teams = _enter_case(client, db_session, case)
    resp = client.post(
        f"/api/v1/games/{game.id}/finalize",
        json={"data_version": ctx["data_version"]},
        headers={**ctx["headers"], "Idempotency-Key": f"bl03-{game.id}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["needs_confirmation"] is True
    _assert_matches_case(body["checks"], case, teams)
    hits = next(c for c in body["checks"] if c["name"] == "batting_h_vs_opponent_pitching_h")
    # Legacy text unchanged for older callers.
    assert hits["detail"] == "home batting H=5 vs away pitching H=5; away batting H=9 vs home pitching H=8"
    away = next(c for c in hits["comparisons"] if c["batting"]["side"] == "away")
    assert (away["batting"]["value"], away["pitching"]["value"], away["difference"]) == (9, 8, 1)


def test_errors_advisory_unchanged_and_has_no_comparisons(client, db_session) -> None:
    case = next(c for c in CASES if c["id"] == "all_match")
    game, ctx, _teams = _enter_case(client, db_session, case)
    headers = ctx["headers"]

    # Skipped while every per-player E is 0 (§4.4), even with a team total.
    body = client.post(f"/api/v1/games/{game.id}/validate", headers=headers).json()
    assert body["ok"] is True
    assert "per_player_errors_vs_team_errors" not in {c["name"] for c in body["checks"]}

    # Enter one per-player E on home with team E still 0 -> advisory fails, as before.
    home_id = game.home_team_id
    batting = client.get(f"/api/v1/games/{game.id}/batting?team_id={home_id}", headers=headers).json()
    keys = {"lineup_id", "ab", "bb", "hp", "sh", "sf", "r", "h", "b2", "b3", "hr", "rbi", "so", "sb", "cs", "gidp", "e"}
    lines = [{k: v for k, v in line.items() if k in keys} for line in batting]
    lines[0]["e"] = 1
    dv = client.get(f"/api/v1/games/{game.id}", headers=headers).json()["data_version"]
    resp = client.put(
        f"/api/v1/games/{game.id}/batting/{home_id}", json={"lines": lines, "data_version": dv}, headers=headers,
    )
    assert resp.status_code == 200, resp.text

    body = client.post(f"/api/v1/games/{game.id}/validate", headers=headers).json()
    errors = next(c for c in body["checks"] if c["name"] == "per_player_errors_vs_team_errors")
    assert errors["ok"] is False
    assert errors["detail"] == "home: per-player E sum=1 vs team E=0; away: per-player E sum=0 vs team E=0"
    assert errors["comparisons"] == []
    assert body["ok"] is False
