"""A-11: super_admin cross-league read-only access + dynamic anti-write guard (SPEC §3.6, TASKS T10)."""
from datetime import date, datetime, timezone
from io import BytesIO
import re

from fastapi.routing import APIRoute
import openpyxl
import pytest

from app.api import reports as reports_api
from app.main import app as fastapi_app
from app.models import Game, GameInning, Media, Player, Report, ReportImage, Season, Team
from app.services.materialized_views import refresh_leaderboard_views
from tests.conftest import (
    auth_headers,
    make_batting_stat_line,
    make_league,
    make_pitching_line,
    make_season_roster,
    make_user,
)

_WRITE_METHODS = ("POST", "PUT", "PATCH", "DELETE")
_EXCLUDED_WRITE_PREFIXES = ("/api/v1/admin/leagues", "/api/v1/auth/")
_EXCLUDED_WRITE_PATHS = {"/api/v1/invitations/{token}/accept"}


def _seed_league_data(db_session, *, suffix: str) -> dict:
    league = make_league(db_session, name=f"SA Read {suffix}", slug=f"sa-read-{suffix.lower()}")
    admin = make_user(
        db_session, email=f"admin@sa-{suffix.lower()}.test", role="admin", league_id=league.id,
    )
    power = make_user(
        db_session, email=f"power@sa-{suffix.lower()}.test", role="power", league_id=league.id,
    )
    member = make_user(
        db_session, email=f"user@sa-{suffix.lower()}.test", role="user", league_id=league.id,
    )
    season = Season(
        league_id=league.id, year=2026, name=f"2026-{suffix}", innings_per_game=7, is_current=True,
    )
    home = Team(league_id=league.id, name=f"{suffix} Home")
    away = Team(league_id=league.id, name=f"{suffix} Away")
    db_session.add_all([season, home, away])
    db_session.flush()

    home_player = Player(league_id=league.id, team_id=home.id, name=f"{suffix} Batter", number=1)
    away_player = Player(league_id=league.id, team_id=away.id, name=f"{suffix} Pitcher", number=2)
    db_session.add_all([home_player, away_player])
    db_session.flush()

    game = Game(
        league_id=league.id,
        season_id=season.id,
        game_date=date(2026, 5, 1),
        home_team_id=home.id,
        away_team_id=away.id,
        status="final",
        data_version=1,
        code=f"G-{suffix}",
    )
    db_session.add(game)
    db_session.flush()

    make_batting_stat_line(
        db_session, game=game, season=season, team=home, player=home_player,
        bat_order=1, ab=3, h=2, hr=1, r=2, rbi=2,
    )
    away_roster = make_season_roster(
        db_session, league_id=league.id, season=season, team=away, player=away_player,
    )
    make_pitching_line(
        db_session, game=game, team=away, roster=away_roster,
        outs=18, h=2, r=2, er=2, hr=1, ab=3, gs=True, cg=True, is_loss=True,
    )
    db_session.add(
        GameInning(league_id=league.id, game_id=game.id, inning_no=1, away_runs=0, home_runs=2),
    )

    active_media = Media(
        game_id=game.id, uploader_id=admin.id, type="link",
        url=f"https://example.test/{suffix}/active", status="active",
    )
    hidden_media = Media(
        game_id=game.id, uploader_id=admin.id, type="link",
        url=f"https://example.test/{suffix}/hidden", status="inactive",
    )
    published_report = Report(
        game_id=game.id, title=f"{suffix} Published Report", content="published body",
        author_id=admin.id, published_at=datetime(2026, 5, 2, tzinfo=timezone.utc),
    )
    draft_report = Report(
        game_id=game.id, title=f"{suffix} Draft Report", content="draft body",
        author_id=admin.id, published_at=None,
    )
    db_session.add_all([active_media, hidden_media, published_report, draft_report])
    db_session.flush()

    return {
        "league": league,
        "admin": admin,
        "power": power,
        "user": member,
        "season": season,
        "home": home,
        "away": away,
        "home_player": home_player,
        "game": game,
        "active_media": active_media,
        "hidden_media": hidden_media,
        "published_report": published_report,
        "draft_report": draft_report,
    }


@pytest.fixture
def two_leagues(db_session, monkeypatch):
    # Avoid spawning headless Chromium for the report/image endpoint tests.
    monkeypatch.setattr(reports_api, "render_html_to_png", lambda _html: b"\x89PNG\r\n\x1a\nfake-png")
    a = _seed_league_data(db_session, suffix="Alpha")
    b = _seed_league_data(db_session, suffix="Beta")
    super_admin = make_user(
        db_session, email="sa@readonly.test", role="super_admin", league_id=None,
    )
    refresh_leaderboard_views(db_session)
    db_session.commit()
    return {"a": a, "b": b, "super_admin": super_admin}


def _six_get_paths(env: dict) -> list[tuple[str, str]]:
    a = env["a"]
    return [
        ("exports", "/api/v1/exports/leaderboards.xlsx"),
        ("media", f"/api/v1/media?game_id={a['game'].id}"),
        ("report_highlights", f"/api/v1/games/{a['game'].id}/report-highlights"),
        ("report_image", f"/api/v1/games/{a['game'].id}/report/image"),
        ("reports_list", "/api/v1/reports"),
        ("report_detail", f"/api/v1/reports/{a['published_report'].id}"),
    ]


def _with_league_id(path: str, league_id: int) -> str:
    sep = "&" if "?" in path else "?"
    return f"{path}{sep}league_id={league_id}"


def test_super_admin_six_gets_require_valid_league_id_and_return_scoped_data(
    client, db_session, two_leagues,
) -> None:
    sa_headers = auth_headers(two_leagues["super_admin"])
    league_a = two_leagues["a"]["league"]
    league_b = two_leagues["b"]["league"]

    for name, path in _six_get_paths(two_leagues):
        # Missing ?league_id= -> 422
        missing = client.get(path, headers=sa_headers)
        assert missing.status_code == 422, f"{name}: expected 422, got {missing.status_code}: {missing.text}"

        # Non-existent ?league_id= -> 404
        nonexistent = client.get(_with_league_id(path, 999_999), headers=sa_headers)
        assert nonexistent.status_code == 404, (
            f"{name}: expected 404, got {nonexistent.status_code}: {nonexistent.text}"
        )

        # Valid ?league_id=A -> 200 and data belongs to League A
        ok = client.get(_with_league_id(path, league_a.id), headers=sa_headers)
        assert ok.status_code == 200, f"{name}: expected 200, got {ok.status_code}: {ok.text}"

        if name == "exports":
            wb = openpyxl.load_workbook(BytesIO(ok.content))
            bat_names = [row[1] for row in wb["打擊排行"].iter_rows(min_row=2, values_only=True)]
            assert "Alpha Batter" in bat_names
            assert "Beta Batter" not in bat_names
        elif name == "media":
            urls = {m["url"] for m in ok.json()}
            assert urls == {"https://example.test/Alpha/active", "https://example.test/Alpha/hidden"}
        elif name == "report_highlights":
            body = ok.json()
            assert body["home_team_name"] == "Alpha Home"
            assert body["away_team_name"] == "Alpha Away"
        elif name == "report_image":
            body = ok.json()
            assert body["variant"] == "template"
            # Cache row written under target league A (not NULL / not Beta).
            cache_row = (
                db_session.query(ReportImage)
                .filter(ReportImage.game_id == two_leagues["a"]["game"].id)
                .one()
            )
            assert cache_row.league_id == league_a.id
        elif name == "reports_list":
            titles = {r["title"] for r in ok.json()}
            assert titles == {"Alpha Published Report", "Alpha Draft Report"}
        elif name == "report_detail":
            assert ok.json()["title"] == "Alpha Published Report"

    # Cross-check: querying League A's game/report with ?league_id=B returns 404
    for path in (
        f"/api/v1/media?game_id={two_leagues['a']['game'].id}",
        f"/api/v1/games/{two_leagues['a']['game'].id}/report-highlights",
        f"/api/v1/games/{two_leagues['a']['game'].id}/report/image",
        f"/api/v1/reports/{two_leagues['a']['published_report'].id}",
    ):
        cross = client.get(_with_league_id(path, league_b.id), headers=sa_headers)
        assert cross.status_code == 404, f"{path}: expected 404 with league B, got {cross.status_code}"


def test_regular_roles_ignore_foreign_league_id_query_param(client, two_leagues) -> None:
    a = two_leagues["a"]
    b = two_leagues["b"]
    admin_a_headers = auth_headers(a["admin"])

    # Admin A passing ?league_id=B on all 6 endpoints still gets League A's own data only.
    exp = client.get(
        f"/api/v1/exports/leaderboards.xlsx?league_id={b['league'].id}", headers=admin_a_headers,
    )
    assert exp.status_code == 200
    wb = openpyxl.load_workbook(BytesIO(exp.content))
    bat_names = [row[1] for row in wb["打擊排行"].iter_rows(min_row=2, values_only=True)]
    assert "Alpha Batter" in bat_names
    assert "Beta Batter" not in bat_names

    rep_list = client.get(f"/api/v1/reports?league_id={b['league'].id}", headers=admin_a_headers)
    assert rep_list.status_code == 200
    assert {r["title"] for r in rep_list.json()} == {"Alpha Published Report", "Alpha Draft Report"}

    # Accessing League A resources while passing ?league_id=B succeeds (param ignored).
    for path in (
        f"/api/v1/media?game_id={a['game'].id}&league_id={b['league'].id}",
        f"/api/v1/games/{a['game'].id}/report-highlights?league_id={b['league'].id}",
        f"/api/v1/games/{a['game'].id}/report/image?league_id={b['league'].id}",
        f"/api/v1/reports/{a['published_report'].id}?league_id={b['league'].id}",
    ):
        resp = client.get(path, headers=admin_a_headers)
        assert resp.status_code == 200, f"{path}: {resp.status_code} {resp.text}"

    # Accessing League B resources while passing ?league_id=B still returns 404.
    for path in (
        f"/api/v1/media?game_id={b['game'].id}&league_id={b['league'].id}",
        f"/api/v1/games/{b['game'].id}/report-highlights?league_id={b['league'].id}",
        f"/api/v1/games/{b['game'].id}/report/image?league_id={b['league'].id}",
        f"/api/v1/reports/{b['published_report'].id}?league_id={b['league'].id}",
    ):
        resp = client.get(path, headers=admin_a_headers)
        assert resp.status_code == 404, f"{path}: expected 404, got {resp.status_code}"


def test_super_admin_sees_drafts_and_hidden_media_while_highlights_stays_403_for_non_admins(
    client, two_leagues,
) -> None:
    a = two_leagues["a"]
    sa_headers = auth_headers(two_leagues["super_admin"])
    power_headers = auth_headers(a["power"])
    user_headers = auth_headers(a["user"])

    # super_admin sees unpublished draft report via both list and detail.
    draft_detail = client.get(
        f"/api/v1/reports/{a['draft_report'].id}?league_id={a['league'].id}", headers=sa_headers,
    )
    assert draft_detail.status_code == 200
    assert draft_detail.json()["published_at"] is None
    assert client.get(f"/api/v1/reports/{a['draft_report'].id}", headers=user_headers).status_code == 404

    # super_admin sees inactive/hidden media; regular user sees active only.
    sa_media = client.get(
        f"/api/v1/media?game_id={a['game'].id}&league_id={a['league'].id}", headers=sa_headers,
    )
    assert sa_media.status_code == 200
    assert {m["status"] for m in sa_media.json()} == {"active", "inactive"}

    user_media = client.get(f"/api/v1/media?game_id={a['game'].id}", headers=user_headers)
    assert user_media.status_code == 200
    assert {m["status"] for m in user_media.json()} == {"active"}

    # report-highlights remains 403 for power and user.
    assert client.get(
        f"/api/v1/games/{a['game'].id}/report-highlights", headers=power_headers,
    ).status_code == 403
    assert client.get(
        f"/api/v1/games/{a['game'].id}/report-highlights", headers=user_headers,
    ).status_code == 403

    # Write-workflow GETs explicitly excluded by SPEC §3.6 stay 403 for super_admin.
    for path in (
        f"/api/v1/teams/{a['home'].id}/invitations?league_id={a['league'].id}",
        f"/api/v1/teams/{a['home'].id}/roster/template.xlsx?league_id={a['league'].id}",
        f"/api/v1/seasons/{a['season'].id}/games/template.xlsx?league_id={a['league'].id}",
    ):
        assert client.get(path, headers=sa_headers).status_code == 403, path


def _iter_app_routes():
    for route in fastapi_app.routes:
        if hasattr(route, "effective_route_contexts"):
            yield from route.effective_route_contexts()
        elif isinstance(route, APIRoute):
            yield route


def _enumerate_league_write_routes() -> list[tuple[str, str]]:
    """Dynamically collect every non-super-admin POST/PUT/PATCH/DELETE route on the app."""
    routes: list[tuple[str, str]] = []
    for route in _iter_app_routes():
        path = getattr(route, "path", None)
        methods = getattr(route, "methods", None) or set()
        if not path:
            continue
        if any(path.startswith(prefix) for prefix in _EXCLUDED_WRITE_PREFIXES):
            continue
        if path in _EXCLUDED_WRITE_PATHS:
            continue
        for method in sorted(methods & set(_WRITE_METHODS)):
            routes.append((method, path))
    return routes


_LEAGUE_WRITE_ROUTES = _enumerate_league_write_routes()


def test_enumerated_write_routes_non_empty() -> None:
    assert len(_LEAGUE_WRITE_ROUTES) > 0


@pytest.fixture
def sa_and_league(db_session):
    league = make_league(db_session, name="SA Write Guard", slug="sa-write-guard")
    super_admin = make_user(
        db_session, email="sa-guard@readonly.test", role="super_admin", league_id=None,
    )
    db_session.commit()
    return auth_headers(super_admin), league.id


@pytest.mark.parametrize("method,raw_path", _LEAGUE_WRITE_ROUTES)
def test_super_admin_cannot_write_league_endpoint(client, sa_and_league, method, raw_path) -> None:
    """Anti-regression guard (SPEC §3.6): every league-scoped write endpoint
    must return 403 for super_admin, both with and without ?league_id=."""
    sa_headers, league_id = sa_and_league
    concrete_path = re.sub(r"\{[^}]+\}", "1", raw_path)
    for url in (concrete_path, f"{concrete_path}?league_id={league_id}"):
        resp = client.request(method, url, headers=sa_headers)
        assert resp.status_code == 403, (
            f"super_admin write guard failed on {method} {url} (route {raw_path}): "
            f"expected 403, got {resp.status_code} ({resp.text})"
        )
