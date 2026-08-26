"""Shared game-construction helper for the BUILD_SPEC §9 Golden Dataset
fixtures (backend/tests/test_golden_dataset.py).

Generalizes `tests/rtba_sample.py`'s pattern (drive lineups -> batting ->
pitching -> innings -> team-totals through the real API, not raw ORM rows,
so season_rosters/game_lineups get created the same way the app itself
creates them) to arbitrary roster sizes and stat lines, since each of the
12 scenarios needs a differently-shaped game.
"""
import json
from datetime import date
from pathlib import Path

from app.models import Game, Player, Position, Season, Team
from tests.conftest import auth_headers, make_league, make_user

FIXTURES_DIR = Path(__file__).resolve().parent.parent.parent.parent / "fixtures" / "golden"

_FIELD_ORDER = ["P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF"]

_BAT_KEYS = ("ab", "bb", "hp", "sh", "sf", "r", "h", "b2", "b3", "hr", "rbi", "so", "sb", "cs", "gidp", "e")
_PITCH_KEYS = (
    "outs", "np", "bf", "ab", "h", "hr", "bb", "hp", "so", "r", "er", "wp",
    "gs", "cg", "sho", "is_win", "is_loss", "is_save", "is_hold", "is_blown_save", "is_save_opportunity",
)


def build_game(
    client, db_session, *,
    suffix: str,
    innings_per_game: int,
    home_batters: list[dict],
    away_batters: list[dict],
    home_pitchers: list[dict],
    away_pitchers: list[dict],
    innings: list[dict],
    home_errors: int = 0,
    away_errors: int = 0,
    home_lob: int | None = None,
    away_lob: int | None = None,
    league=None,
    admin=None,
    season=None,
    home_team=None,
    away_team=None,
    code: str = "G1",
    game_extra: dict | None = None,
) -> dict:
    """Builds one game end-to-end via the real scoring API and returns
    everything a golden-fixture test needs to drive further actions
    (finalize/reopen/etc.) and to query expected outputs afterward."""
    if league is None:
        league = make_league(db_session, name=f"Golden {suffix}", slug=f"golden-{suffix.lower()}")
    if admin is None:
        admin = make_user(
            db_session, email=f"admin@golden-{suffix.lower()}.test", role="admin", league_id=league.id,
        )
    headers = auth_headers(admin)
    if season is None:
        season = Season(league_id=league.id, year=2026, name="2026 Golden", innings_per_game=innings_per_game)
        db_session.add(season)
    if home_team is None:
        home_team = Team(league_id=league.id, name=f"{suffix}主隊")
        db_session.add(home_team)
    if away_team is None:
        away_team = Team(league_id=league.id, name=f"{suffix}客隊")
        db_session.add(away_team)
    db_session.flush()

    def _ensure_players(team: Team, *rowsets: list[dict]) -> dict[int, Player]:
        by_number = {}
        for rows in rowsets:
            for row in rows:
                by_number.setdefault(row["number"], row["name"])
        existing = {p.number: p for p in db_session.query(Player).filter(Player.team_id == team.id)}
        players = {}
        for number, name in by_number.items():
            if number in existing:
                players[number] = existing[number]
                continue
            player = Player(league_id=league.id, team_id=team.id, name=name, number=number)
            db_session.add(player)
            players[number] = player
        db_session.flush()
        return players

    home_players = _ensure_players(home_team, home_batters, home_pitchers)
    away_players = _ensure_players(away_team, away_batters, away_pitchers)

    position_id_by_code = {
        p.code: p.id for p in db_session.query(Position).filter(Position.league_id == league.id)
    }

    game = Game(
        league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1),
        home_team_id=home_team.id, away_team_id=away_team.id, code=code,
        **(game_extra or {}),
    )
    db_session.add(game)
    db_session.commit()

    dv = 0

    def _put(path: str, body: dict) -> list | dict:
        nonlocal dv
        resp = client.put(f"/api/v1/games/{game.id}/{path}", json={**body, "data_version": dv}, headers=headers)
        assert resp.status_code == 200, resp.text
        dv += 1
        return resp.json()

    def _put_lineup(team: Team, batters: list[dict]) -> dict[tuple[int, int, int], int]:
        rows = []
        for b in batters:
            pos_code = b.get("position_code") or _FIELD_ORDER[(b["bat_order"] - 1) % len(_FIELD_ORDER)]
            rows.append({
                "number": b["number"], "bat_order": b["bat_order"],
                "sub_index": b.get("sub_index", 0), "is_pinch": b.get("is_pinch", False),
                "position_id": position_id_by_code.get(pos_code),
            })
        result = _put(f"lineups/{team.id}", {"rows": rows})
        return {(row["number"], row["bat_order"], row["sub_index"]): row["id"] for row in result}

    home_lineup_ids = _put_lineup(home_team, home_batters)
    away_lineup_ids = _put_lineup(away_team, away_batters)

    def _put_batting(team: Team, batters: list[dict], lineup_ids: dict) -> None:
        lines = []
        for b in batters:
            key = (b["number"], b["bat_order"], b.get("sub_index", 0))
            stats = {k: b.get(k, 0) for k in _BAT_KEYS}
            lines.append({"lineup_id": lineup_ids[key], **stats})
        _put(f"batting/{team.id}", {"lines": lines})

    _put_batting(home_team, home_batters, home_lineup_ids)
    _put_batting(away_team, away_batters, away_lineup_ids)

    def _put_pitching(team: Team, pitchers: list[dict]) -> None:
        lines = []
        for i, p in enumerate(pitchers):
            stats = {k: p.get(k, False if k.startswith("is_") or k in ("gs", "cg", "sho") else 0) for k in _PITCH_KEYS}
            lines.append({"number": p["number"], "seq": p.get("seq", i + 1), **stats})
        _put(f"pitching/{team.id}", {"lines": lines})

    _put_pitching(home_team, home_pitchers)
    _put_pitching(away_team, away_pitchers)

    _put("innings", {"innings": innings})
    _put("team-totals", {
        "home": {"errors": home_errors, "lob": home_lob},
        "away": {"errors": away_errors, "lob": away_lob},
    })

    db_session.refresh(game)

    return {
        "league": league, "admin": admin, "headers": headers, "season": season,
        "home_team": home_team, "away_team": away_team,
        "home_players": home_players, "away_players": away_players,
        "game": game, "data_version": dv,
    }


def finalize(client, fixture: dict, *, force: bool = False, idem_suffix: str = "") -> dict:
    """Finalizes and asserts it actually finalized (no lingering
    needs_confirmation) unless the caller passed force — callers that
    expect warnings should inspect the four-check results separately via
    `validate()` before calling this, or pass force=True themselves."""
    resp = client.post(
        f"/api/v1/games/{fixture['game'].id}/finalize",
        json={"data_version": fixture["data_version"], "force": force},
        headers={**fixture["headers"], "Idempotency-Key": f"golden-{fixture['game'].id}{idem_suffix}"},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    if not force:
        assert body["needs_confirmation"] is False, body["checks"]
    if body["game"] is not None:
        fixture["data_version"] = body["game"]["data_version"]
    return body


def validate(client, fixture: dict) -> dict:
    resp = client.post(f"/api/v1/games/{fixture['game'].id}/validate", headers=fixture["headers"])
    assert resp.status_code == 200, resp.text
    return resp.json()


def get_boxscore(client, fixture: dict) -> dict:
    resp = client.get(f"/api/v1/games/{fixture['game'].id}/boxscore", headers=fixture["headers"])
    assert resp.status_code == 200, resp.text
    return resp.json()


def get_report_highlights(client, fixture: dict) -> dict:
    resp = client.get(f"/api/v1/games/{fixture['game'].id}/report-highlights", headers=fixture["headers"])
    assert resp.status_code == 200, resp.text
    return resp.json()


def get_leaderboard(client, fixture: dict, mode: str) -> list:
    resp = client.get(
        f"/api/v1/leaderboards/{mode}?season_id={fixture['season'].id}&qualified=false&limit=100",
        headers=fixture["headers"],
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


_VOLATILE_KEYS = {"generated_at"}
_VOLATILE_URL_KEYS = {"url"}  # LocalStorageBackend keys on uuid4 — never stable across runs


def _canonicalize(value, id_counters: dict, parent_key: str | None = None):
    """Replaces DB-assigned primary/foreign key values and other
    run-specific fields (storage URLs, generated_at timestamps) with stable
    placeholders, so `expected.json` reproduces byte-for-byte on a full
    from-scratch regeneration instead of drifting with whatever sequence
    values and wall-clock time happened to be current when it was written.
    "*_id" keys are remapped per field-name (all "player_id" occurrences
    share one counter, "team_id" another, ...) so cross-references within
    one fixture — e.g. the same player's id in both the boxscore and the
    leaderboard — stay internally consistent after remapping. A bare "id"
    is ambiguous on its own (a game's id and a team's id are unrelated
    sequences that can coincidentally land on the same raw number), so
    it's bucketed by its parent key instead (game.id vs team.id) —
    otherwise two such coincidentally-equal ids collide into one bucket
    and the whole file's numbering shifts depending on incidental DB state.
    """
    if isinstance(value, dict):
        result = {}
        for k, v in value.items():
            if k in _VOLATILE_KEYS:
                result[k] = "<generated_at>"
            elif k in _VOLATILE_URL_KEYS and isinstance(v, str):
                result[k] = "<generated_url>"
            elif k == "id" and isinstance(v, int):
                bucket = id_counters.setdefault(f"{parent_key}.id", {})
                result[k] = bucket.setdefault(v, len(bucket) + 1)
            elif k.endswith("_id") and isinstance(v, int):
                bucket = id_counters.setdefault(k, {})
                result[k] = bucket.setdefault(v, len(bucket) + 1)
            else:
                result[k] = _canonicalize(v, id_counters, parent_key=k)
        return result
    if isinstance(value, list):
        return [_canonicalize(item, id_counters, parent_key=parent_key) for item in value]
    return value


def write_golden_fixture(
    fixture_id: str, description: str, spec_ref: str,
    input_payload: dict, expected_payload: dict, *, png_bytes: bytes | None = None,
) -> None:
    """Writes BUILD_SPEC §9's "machine-readable input and expected output"
    for one scenario under /fixtures/golden/<fixture_id>/. `expected.json`
    is a golden-master snapshot of the real API's own responses (boxscore,
    four-check results, leaderboard rows, report payload) rather than
    hand-computed numbers — the system under test is the source of truth,
    this just pins today's correct behavior against future regressions.
    DB-assigned ids and run-specific timestamps/URLs are canonicalized
    first (see `_canonicalize`) so the file is actually reproducible.
    """
    expected_payload = _canonicalize(expected_payload, {})
    out_dir = FIXTURES_DIR / fixture_id
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "input.json").write_text(
        json.dumps({"id": fixture_id, "description": description, "spec_ref": spec_ref, **input_payload},
                    indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (out_dir / "expected.json").write_text(
        json.dumps(expected_payload, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    if png_bytes is not None:
        (out_dir / "scoreboard.png").write_bytes(png_bytes)
