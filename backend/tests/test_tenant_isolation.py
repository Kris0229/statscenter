from app.models import Game, Player, Season, Team
from app.services.materialized_views import refresh_leaderboard_views
from tests.conftest import auth_headers, make_batting_stat_line, make_league, make_user


def _make_full_league(db_session, suffix: str) -> dict:
    league = make_league(db_session, name=f"League {suffix}", slug=f"league-{suffix.lower()}")
    admin = make_user(
        db_session, email=f"admin@league-{suffix.lower()}.test", role="admin",
        league_id=league.id,
    )
    season = Season(league_id=league.id, year=2026, name="2026", is_current=True)
    home = Team(league_id=league.id, name=f"{suffix} Home")
    away = Team(league_id=league.id, name=f"{suffix} Away")
    db_session.add_all([season, home, away])
    db_session.flush()

    player = Player(league_id=league.id, team_id=home.id, name=f"{suffix} Player", number=1)
    db_session.add(player)
    db_session.flush()

    game = Game(
        league_id=league.id, season_id=season.id, game_date="2026-04-01",
        home_team_id=home.id, away_team_id=away.id, status="final",
    )
    db_session.add(game)
    db_session.flush()

    make_batting_stat_line(db_session, game=game, season=season, team=home, player=player, ab=4, h=2, hr=1)

    # This test suite creates 'final' games directly via the ORM, bypassing
    # the /finalize endpoint that normally triggers this — so the MVs backing
    # leaderboard reads need an explicit refresh to see the new rows.
    refresh_leaderboard_views(db_session)
    db_session.flush()

    return {
        "league": league, "admin": admin, "season": season,
        "home": home, "away": away, "player": player, "game": game,
    }


def test_cross_tenant_team_read_is_404_not_403(client, db_session) -> None:
    league_a = _make_full_league(db_session, "A")
    league_b = _make_full_league(db_session, "B")

    resp = client.get(
        f"/api/v1/teams/{league_b['home'].id}", headers=auth_headers(league_a["admin"]),
    )
    assert resp.status_code == 404


def test_cross_tenant_game_read_is_404_not_403(client, db_session) -> None:
    league_a = _make_full_league(db_session, "A")
    league_b = _make_full_league(db_session, "B")

    resp = client.get(
        f"/api/v1/games/{league_b['game'].id}", headers=auth_headers(league_a["admin"]),
    )
    assert resp.status_code == 404


def test_teams_list_ignores_forged_league_id_query_param(client, db_session) -> None:
    league_a = _make_full_league(db_session, "A")
    league_b = _make_full_league(db_session, "B")

    resp = client.get(
        f"/api/v1/teams?league_id={league_b['league'].id}",
        headers=auth_headers(league_a["admin"]),
    )
    assert resp.status_code == 200
    names = {row["name"] for row in resp.json()}
    assert names == {"A Home", "A Away"}


def test_team_players_list_ignores_forged_league_id_query_param(client, db_session) -> None:
    league_a = _make_full_league(db_session, "A")
    league_b = _make_full_league(db_session, "B")

    resp = client.get(
        f"/api/v1/teams/{league_a['home'].id}/players?league_id={league_b['league'].id}",
        headers=auth_headers(league_a["admin"]),
    )
    assert resp.status_code == 200
    names = {row["name"] for row in resp.json()}
    assert names == {"A Player"}

    cross_resp = client.get(
        f"/api/v1/teams/{league_b['home'].id}/players", headers=auth_headers(league_a["admin"]),
    )
    assert cross_resp.status_code == 404


def test_games_list_ignores_forged_league_id_query_param(client, db_session) -> None:
    league_a = _make_full_league(db_session, "A")
    league_b = _make_full_league(db_session, "B")

    resp = client.get(
        f"/api/v1/games?league_id={league_b['league'].id}",
        headers=auth_headers(league_a["admin"]),
    )
    assert resp.status_code == 200
    game_ids = {row["id"] for row in resp.json()}
    assert game_ids == {league_a["game"].id}


def test_leaderboard_ignores_forged_league_id_query_param(client, db_session) -> None:
    league_a = _make_full_league(db_session, "A")
    league_b = _make_full_league(db_session, "B")

    resp = client.get(
        f"/api/v1/leaderboards/batting?league_id={league_b['league'].id}",
        headers=auth_headers(league_a["admin"]),
    )
    assert resp.status_code == 200
    player_ids = {row["player_id"] for row in resp.json()}
    assert player_ids == {league_a["player"].id}


def test_super_admin_must_specify_league_id_to_read(client, db_session) -> None:
    super_admin = make_user(
        db_session, email="super@statscenter.test", role="super_admin", league_id=None,
    )

    for path in ("/api/v1/teams", "/api/v1/games", "/api/v1/leaderboards/batting"):
        resp = client.get(path, headers=auth_headers(super_admin))
        assert resp.status_code == 422, path


def test_super_admin_can_read_any_league_with_explicit_league_id(client, db_session) -> None:
    league = make_league(db_session, name="Debug League", slug="debug-league")
    db_session.add(Team(league_id=league.id, name="Debug Team"))
    db_session.flush()
    super_admin = make_user(
        db_session, email="super2@statscenter.test", role="super_admin", league_id=None,
    )

    resp = client.get(
        "/api/v1/teams", params={"league_id": league.id}, headers=auth_headers(super_admin),
    )
    assert resp.status_code == 200


def test_super_admin_cannot_write_even_with_explicit_league_id(client, db_session) -> None:
    league = make_league(db_session, name="No Write League", slug="no-write-league")
    super_admin = make_user(
        db_session, email="super3@statscenter.test", role="super_admin", league_id=None,
    )

    resp = client.post(
        "/api/v1/teams",
        params={"league_id": league.id},
        json={"name": "Sneaky Team"},
        headers=auth_headers(super_admin),
    )
    assert resp.status_code == 403


def test_super_admin_reading_a_nonexistent_league_is_404(client, db_session) -> None:
    super_admin = make_user(
        db_session, email="super4@statscenter.test", role="super_admin", league_id=None,
    )

    resp = client.get(
        "/api/v1/teams", params={"league_id": 999999}, headers=auth_headers(super_admin),
    )
    assert resp.status_code == 404
