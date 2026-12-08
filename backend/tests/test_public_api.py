"""Unauthenticated public API tests: allowlists, isolation, cache, Ghost, GET-only (SPEC §6.2-6.3, TASKS T21)."""
from datetime import date, datetime, timezone
import json

import pytest

from app.main import app as fastapi_app
from app.models import (
    BattingLine,
    Game,
    GameInning,
    GameLineup,
    PitchingLine,
    Player,
    Report,
    ReportImage,
    Season,
    Team,
)
from app.services import report_render
from app.services.materialized_views import refresh_leaderboard_views
from app.services.report_template import TEMPLATE_VERSION
from tests.conftest import (
    make_batting_stat_line,
    make_league,
    make_pitching_line,
    make_season_roster,
    make_user,
)

FORBIDDEN_KEYS = {
    "player_id",
    "team_id",
    "user_id",
    "roster_id",
    "game_id",
    "author_id",
    "cover_media_id",
    "photo_url",
    "email",
    "phone",
    "logo_url",
}

SECRET_EMAIL = "secret-player@example.test"
SECRET_PHONE = "0912-345-678"
SECRET_PHOTO = "https://cdn.example.test/secret-photo.jpg"
SECRET_LOGO = "https://cdn.example.test/secret-logo.png"


def _collect_all_keys(obj) -> set[str]:
    keys: set[str] = set()
    if isinstance(obj, dict):
        for k, v in obj.items():
            keys.add(k)
            keys |= _collect_all_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            keys |= _collect_all_keys(item)
    return keys


@pytest.fixture
def public_world(db_session):
    """League A (public_enabled=True, active) with Ghost, PII on players,
    published + draft reports, finalized + scheduled games, and an inactive
    player/team. League B (public_enabled=False, active) and League C
    (public_enabled=True, inactive) for 404 & isolation checks."""
    league_a = make_league(db_session, name="Public Alpha", slug="public-alpha")
    league_a.public_enabled = True
    league_a.logo_url = SECRET_LOGO

    league_b = make_league(db_session, name="Private Beta", slug="private-beta")
    league_b.public_enabled = False

    league_c = make_league(db_session, name="Inactive Gamma", slug="inactive-gamma")
    league_c.public_enabled = True
    league_c.status = "inactive"
    db_session.flush()

    admin_a = make_user(db_session, email="admin@alpha.test", role="admin", league_id=league_a.id)
    admin_b = make_user(db_session, email="admin@beta.test", role="admin", league_id=league_b.id)

    season_a = Season(
        league_id=league_a.id, year=2026, name="2026 Alpha", innings_per_game=7, is_current=True,
    )
    team_a1 = Team(league_id=league_a.id, name="Alpha Tigers", logo_url=SECRET_LOGO)
    team_a2 = Team(league_id=league_a.id, name="Alpha Lions", logo_url=SECRET_LOGO)
    team_a_inactive = Team(league_id=league_a.id, name="Alpha Defunct", status="inactive")

    season_b = Season(
        league_id=league_b.id, year=2026, name="2026 Beta", innings_per_game=7, is_current=True,
    )
    team_b1 = Team(league_id=league_b.id, name="Beta Secret Bears")
    team_b2 = Team(league_id=league_b.id, name="Beta Secret Wolves")
    db_session.add_all([season_a, team_a1, team_a2, team_a_inactive, season_b, team_b1, team_b2])
    db_session.flush()

    # League A players with PII populated to prove none of it leaks.
    p_a1 = Player(
        league_id=league_a.id, team_id=team_a1.id, name="陳大明", number=7,
        email=SECRET_EMAIL, phone=SECRET_PHONE, photo_url=SECRET_PHOTO, bats="R", throws="R",
    )
    p_a2 = Player(
        league_id=league_a.id, team_id=team_a2.id, name="林小華", number=18,
        email="lin@example.test", phone="0988-000-111", photo_url="https://cdn.example.test/lin.jpg",
    )
    p_a_left = Player(
        league_id=league_a.id, team_id=team_a1.id, name="已離隊員", number=99, status="left",
    )
    p_b1 = Player(league_id=league_b.id, team_id=team_b1.id, name="Beta Secret Player", number=1)
    db_session.add_all([p_a1, p_a2, p_a_left, p_b1])
    db_session.flush()

    # Finalized game in League A (with 1 Ghost batter + 1 Ghost relief pitcher).
    game_a_final = Game(
        league_id=league_a.id, season_id=season_a.id, game_date=date(2026, 5, 1),
        venue="河濱球場", home_team_id=team_a1.id, away_team_id=team_a2.id,
        status="final", data_version=3, code="PA1",
    )
    # Non-final game in League A — must NOT affect standings/leaderboards or appear in public reports.
    game_a_sched = Game(
        league_id=league_a.id, season_id=season_a.id, game_date=date(2026, 5, 2),
        home_team_id=team_a2.id, away_team_id=team_a1.id, status="in_progress", code="PA2",
    )
    # Finalized game in League B.
    game_b_final = Game(
        league_id=league_b.id, season_id=season_b.id, game_date=date(2026, 5, 1),
        home_team_id=team_b1.id, away_team_id=team_b2.id, status="final", code="PB1",
    )
    db_session.add_all([game_a_final, game_a_sched, game_b_final])
    db_session.flush()

    # League A final game lines: Home Tigers 3 - 1 Away Lions (Ghost #1 scores 2).
    make_batting_stat_line(
        db_session, game=game_a_final, season=season_a, team=team_a1, player=p_a1,
        bat_order=1, ab=4, h=2, hr=1, r=1, rbi=1,
    )
    make_batting_stat_line(
        db_session, game=game_a_final, season=season_a, team=team_a1, player=p_a_left,
        bat_order=3, ab=3, h=3, hr=2, r=0, rbi=0,
    )
    ghost_lu = GameLineup(
        league_id=league_a.id, game_id=game_a_final.id, team_id=team_a1.id,
        roster_id=None, bat_order=2, sub_index=0, is_pinch=False,
        number_snapshot=None, ghost_no=1,
    )
    db_session.add(ghost_lu)
    db_session.flush()
    db_session.add(BattingLine(
        league_id=league_a.id, lineup_id=ghost_lu.id, ab=3, h=2, hr=1, r=2, rbi=2,
    ))
    make_batting_stat_line(
        db_session, game=game_a_final, season=season_a, team=team_a2, player=p_a2,
        bat_order=1, ab=4, h=1, r=1, rbi=1, so=2,
    )
    r_a1 = make_season_roster(
        db_session, league_id=league_a.id, season=season_a, team=team_a1, player=p_a1,
    )
    r_a2 = make_season_roster(
        db_session, league_id=league_a.id, season=season_a, team=team_a2, player=p_a2,
    )
    make_pitching_line(
        db_session, game=game_a_final, team=team_a1, roster=r_a1,
        outs=18, h=1, r=1, er=1, so=1, ab=3, gs=True, is_win=True,
    )
    db_session.add(PitchingLine(
        league_id=league_a.id, game_id=game_a_final.id, team_id=team_a1.id,
        roster_id=None, ghost_no=1, seq=2, outs=3, h=0, r=0, er=0, so=1, ab=1,
    ))
    make_pitching_line(
        db_session, game=game_a_final, team=team_a2, roster=r_a2,
        outs=18, h=4, r=3, er=3, hr=2, ab=7, gs=True, cg=True, is_loss=True,
    )
    db_session.add_all([
        GameInning(league_id=league_a.id, game_id=game_a_final.id, inning_no=1, away_runs=1, home_runs=1),
        GameInning(league_id=league_a.id, game_id=game_a_final.id, inning_no=2, away_runs=0, home_runs=2),
        # Non-final game runs (huge score so any leakage into standings would be obvious).
        GameInning(league_id=league_a.id, game_id=game_a_sched.id, inning_no=1, away_runs=0, home_runs=99),
    ])

    # Non-final game batting line (huge hits so any leakage into leaderboards would be obvious).
    make_batting_stat_line(
        db_session, game=game_a_sched, season=season_a, team=team_a2, player=p_a2,
        bat_order=1, ab=10, h=10, hr=10, r=10,
    )

    # League B batting line & innings.
    make_batting_stat_line(
        db_session, game=game_b_final, season=season_b, team=team_b1, player=p_b1,
        bat_order=1, ab=4, h=3, hr=2, r=2, rbi=2,
    )
    db_session.add(GameInning(league_id=league_b.id, game_id=game_b_final.id, inning_no=1, away_runs=0, home_runs=2))

    rep_a_pub = Report(
        game_id=game_a_final.id, title="Alpha 開幕戰報", content="猛虎 3-1 勝出",
        author_id=admin_a.id, published_at=datetime(2026, 5, 2, 10, 0, tzinfo=timezone.utc),
    )
    rep_a_draft = Report(
        game_id=game_a_final.id, title="Alpha 未發布草稿", content="機密草稿",
        author_id=admin_a.id, published_at=None,
    )
    rep_a_nonfinal = Report(
        game_id=game_a_sched.id, title="Alpha 未完賽戰報", content="尚未完賽",
        author_id=admin_a.id, published_at=datetime(2026, 5, 2, 11, 0, tzinfo=timezone.utc),
    )
    rep_b_pub = Report(
        game_id=game_b_final.id, title="Beta Secret Report", content="Beta body",
        author_id=admin_b.id, published_at=datetime(2026, 5, 2, 12, 0, tzinfo=timezone.utc),
    )
    db_session.add_all([rep_a_pub, rep_a_draft, rep_a_nonfinal, rep_b_pub])
    db_session.flush()
    refresh_leaderboard_views(db_session)
    db_session.commit()

    return {
        "league_a": league_a,
        "league_b": league_b,
        "league_c": league_c,
        "season_a": season_a,
        "game_a_final": game_a_final,
        "rep_a_pub": rep_a_pub,
        "rep_a_draft": rep_a_draft,
        "rep_a_nonfinal": rep_a_nonfinal,
        "rep_b_pub": rep_b_pub,
    }


def _all_six_urls(slug: str, report_id: int) -> list[tuple[str, str]]:
    return [
        ("league", f"/api/v1/public/leagues/{slug}"),
        ("standings", f"/api/v1/public/leagues/{slug}/standings"),
        ("batting", f"/api/v1/public/leagues/{slug}/leaderboards/batting?qualified=false"),
        ("pitching", f"/api/v1/public/leagues/{slug}/leaderboards/pitching?qualified=false"),
        ("reports", f"/api/v1/public/leagues/{slug}/reports"),
        ("report_detail", f"/api/v1/public/leagues/{slug}/reports/{report_id}"),
    ]


def test_six_public_endpoints_200_without_token_and_cache_control(client, public_world) -> None:
    slug = public_world["league_a"].slug
    rep_id = public_world["rep_a_pub"].id
    for name, url in _all_six_urls(slug, rep_id):
        resp = client.get(url)  # No Authorization header!
        assert resp.status_code == 200, f"{name}: {resp.status_code} {resp.text}"
        assert resp.headers.get("Cache-Control") == "public, max-age=60", f"{name}: {resp.headers}"


def test_disabled_nonexistent_and_inactive_leagues_return_identical_404(client, public_world) -> None:
    rep_id = public_world["rep_a_pub"].id
    slugs = (
        public_world["league_b"].slug,  # public_enabled=False
        "no-such-league-slug",          # does not exist
        public_world["league_c"].slug,  # inactive even though public_enabled=True
    )
    for name, _ in _all_six_urls("x", rep_id):
        results = []
        for s in slugs:
            url = dict(_all_six_urls(s, rep_id))[name]
            resp = client.get(url)
            assert resp.status_code == 404, f"{name} ({s}): expected 404, got {resp.status_code}"
            results.append((resp.status_code, resp.json()))
        assert results[0] == results[1] == results[2], f"{name}: 404 responses differed: {results}"


def test_strict_key_allowlist_and_zero_pii_or_internal_ids(client, public_world) -> None:
    slug = public_world["league_a"].slug
    rep_id = public_world["rep_a_pub"].id

    # 1. League info
    r_league = client.get(f"/api/v1/public/leagues/{slug}").json()
    assert set(r_league.keys()) == {"name", "sport", "seasons"}
    assert len(r_league["seasons"]) == 1
    assert set(r_league["seasons"][0].keys()) == {"id", "name", "year", "is_current"}

    # 2. Standings
    r_standings = client.get(f"/api/v1/public/leagues/{slug}/standings").json()
    assert set(r_standings.keys()) == {"grouped", "groups"}
    assert len(r_standings["groups"]) == 1
    grp = r_standings["groups"][0]
    assert set(grp.keys()) == {"division", "teams"}
    assert len(grp["teams"]) == 2  # inactive team excluded
    for t in grp["teams"]:
        assert set(t.keys()) == {
            "rank", "team_name", "division", "wins", "losses", "ties",
            "win_pct", "games_back", "runs_for", "runs_against",
        }
    assert all(t["team_name"] != "Alpha Defunct" for t in grp["teams"])

    # 3. Batting leaderboard
    r_bat = client.get(f"/api/v1/public/leagues/{slug}/leaderboards/batting?qualified=false").json()
    assert len(r_bat) == 2  # Ghost + left player excluded
    expected_bat_keys = {
        "rank", "player_name", "team_name", "qualified",
        "g", "pa", "ab", "r", "h", "b2", "b3", "hr", "rbi", "bb", "hp", "sf", "sh", "so", "sb", "cs",
        "avg", "obp", "slg", "ops",
    }
    for row in r_bat:
        assert set(row.keys()) == expected_bat_keys

    # 4. Pitching leaderboard
    r_pit = client.get(f"/api/v1/public/leagues/{slug}/leaderboards/pitching?qualified=false").json()
    assert len(r_pit) == 2  # Ghost pitcher excluded
    expected_pit_keys = {
        "rank", "player_name", "team_name", "qualified",
        "g", "gs", "w", "l", "sv", "cg", "sho", "outs", "np", "bf", "ab", "h", "hr",
        "bb", "hp", "so", "r", "er", "era", "whip", "oppavg",
    }
    for row in r_pit:
        assert set(row.keys()) == expected_pit_keys

    # 5. Reports list
    r_reps = client.get(f"/api/v1/public/leagues/{slug}/reports").json()
    assert len(r_reps) == 1
    assert set(r_reps[0].keys()) == {
        "id", "title", "published_at", "game_date",
        "home_team_name", "away_team_name", "home_score", "away_score",
    }
    assert r_reps[0]["home_score"] == 3 and r_reps[0]["away_score"] == 1

    # 6. Report detail
    r_detail = client.get(f"/api/v1/public/leagues/{slug}/reports/{rep_id}").json()
    assert set(r_detail.keys()) == {
        "id", "title", "content", "published_at", "game_date", "venue",
        "line_score", "home", "away", "image_url",
    }
    assert set(r_detail["line_score"].keys()) == {"home", "away", "home_totals", "away_totals"}
    assert set(r_detail["line_score"]["home_totals"].keys()) == {"r", "h", "e"}
    assert set(r_detail["line_score"]["away_totals"].keys()) == {"r", "h", "e"}
    for side in (r_detail["home"], r_detail["away"]):
        assert set(side.keys()) == {"team_name", "batting", "batting_notes", "pitching"}
        assert set(side["batting_notes"].keys()) == {"2B", "3B", "HR", "SB", "LOB"}
        for b in side["batting"]:
            assert set(b.keys()) == {
                "order", "sub", "name", "is_ghost", "pos", "ab", "r", "h", "rbi", "bb", "so", "avg",
            }
        for p in side["pitching"]:
            assert set(p.keys()) == {
                "name", "is_ghost", "ip", "h", "r", "er", "bb", "so", "hr", "era", "decision",
            }

    # Global sweep across all 6 serialized payloads: zero forbidden keys, zero PII values, zero League B leaks.
    for payload in (r_league, r_standings, r_bat, r_pit, r_reps, r_detail):
        found_keys = _collect_all_keys(payload)
        assert not (found_keys & FORBIDDEN_KEYS), f"forbidden keys leaked: {found_keys & FORBIDDEN_KEYS}"
        blob = json.dumps(payload, ensure_ascii=False)
        for secret in (
            SECRET_EMAIL, SECRET_PHONE, SECRET_PHOTO, SECRET_LOGO,
            "Beta Secret Bears", "Beta Secret Wolves", "Beta Secret Player", "Beta Secret Report",
        ):
            assert secret not in blob, f"secret/foreign value leaked: {secret}"


def test_draft_nonfinal_cross_league_reports_and_ghost_rules(client, public_world) -> None:
    slug_a = public_world["league_a"].slug

    # Draft report, non-final game's report, and League B's report are excluded from list and 404 by id.
    rep_list = client.get(f"/api/v1/public/leagues/{slug_a}/reports").json()
    assert [r["id"] for r in rep_list] == [public_world["rep_a_pub"].id]
    for hidden_id in (
        public_world["rep_a_draft"].id,
        public_world["rep_a_nonfinal"].id,
        public_world["rep_b_pub"].id,
    ):
        assert client.get(f"/api/v1/public/leagues/{slug_a}/reports/{hidden_id}").status_code == 404

    # Non-final game's 99 runs & 10 hits did NOT leak into standings or leaderboards.
    standings = client.get(f"/api/v1/public/leagues/{slug_a}/standings").json()
    by_name = {t["team_name"]: t for t in standings["groups"][0]["teams"]}
    assert by_name["Alpha Tigers"]["runs_for"] == 3 and by_name["Alpha Lions"]["runs_for"] == 1

    bat_lb = client.get(f"/api/v1/public/leagues/{slug_a}/leaderboards/batting?qualified=false").json()
    pit_lb = client.get(f"/api/v1/public/leagues/{slug_a}/leaderboards/pitching?qualified=false").json()
    assert all("Ghost" not in r["player_name"] for r in bat_lb + pit_lb)
    assert all(r["player_name"] != "已離隊員" for r in bat_lb)
    assert next(r for r in bat_lb if r["player_name"] == "林小華")["h"] == 1  # non-final +10 excluded

    # Public report Boxscore displays Ghost #1 for both batter and pitcher.
    detail = client.get(
        f"/api/v1/public/leagues/{slug_a}/reports/{public_world['rep_a_pub'].id}",
    ).json()
    ghost_bat = next(b for b in detail["home"]["batting"] if b["name"] == "Ghost #1")
    assert ghost_bat["is_ghost"] is True and ghost_bat["avg"] is None
    ghost_pit = next(p for p in detail["home"]["pitching"] if p["name"] == "Ghost #1")
    assert ghost_pit["is_ghost"] is True and ghost_pit["decision"] is None


def test_report_image_cache_only_and_never_invokes_playwright(
    client, db_session, public_world, monkeypatch,
) -> None:
    calls: list[str] = []

    def _forbid_render(_html: str) -> bytes:
        calls.append("called")
        raise AssertionError("render_html_to_png must never be called by public endpoints")

    monkeypatch.setattr(report_render, "render_html_to_png", _forbid_render)

    slug = public_world["league_a"].slug
    rep_id = public_world["rep_a_pub"].id
    game = public_world["game_a_final"]

    # No cache row -> image_url is None and renderer was never called.
    resp_empty = client.get(f"/api/v1/public/leagues/{slug}/reports/{rep_id}")
    assert resp_empty.status_code == 200
    assert resp_empty.json()["image_url"] is None
    assert calls == []

    # Stale cache row (wrong data_version) -> still None.
    stale = ReportImage(
        league_id=public_world["league_a"].id,
        game_id=game.id,
        variant="template",
        template_version=TEMPLATE_VERSION,
        data_version=game.data_version - 1,
        url="/media/stale-report.png",
    )
    db_session.add(stale)
    db_session.commit()
    assert client.get(f"/api/v1/public/leagues/{slug}/reports/{rep_id}").json()["image_url"] is None
    assert calls == []

    # Valid cache row matching data_version & TEMPLATE_VERSION -> returns its URL without rendering.
    stale.data_version = game.data_version
    stale.url = "/media/valid-report.png"
    db_session.commit()
    resp_cached = client.get(f"/api/v1/public/leagues/{slug}/reports/{rep_id}")
    assert resp_cached.status_code == 200
    assert resp_cached.json()["image_url"] == "/media/valid-report.png"
    assert calls == []


def test_limit_over_50_is_rejected_with_422(client, public_world) -> None:
    slug = public_world["league_a"].slug
    for path in (
        f"/api/v1/public/leagues/{slug}/leaderboards/batting?limit=51",
        f"/api/v1/public/leagues/{slug}/leaderboards/pitching?limit=51",
        f"/api/v1/public/leagues/{slug}/reports?limit=51",
    ):
        assert client.get(path).status_code == 422, path


def test_public_prefix_has_only_get_routes() -> None:
    public_routes = []
    for route in fastapi_app.routes:
        ctxs = route.effective_route_contexts() if hasattr(route, "effective_route_contexts") else [route]
        for ctx in ctxs:
            path = getattr(ctx, "path", None)
            if path and path.startswith("/api/v1/public"):
                methods = getattr(ctx, "methods", set()) or set()
                public_routes.append((path, methods))

    assert len(public_routes) == 6
    for path, methods in public_routes:
        assert methods == {"GET"}, f"non-GET method found on public route {path}: {methods}"
