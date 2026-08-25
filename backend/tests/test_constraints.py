import pytest
from sqlalchemy.exc import IntegrityError

from app.models import BattingLine, Game, League, Player, Season, Team, User
from tests.conftest import make_lineup, make_season_roster


def _make_game_and_lineup(db_session):
    league = League(name="Test League", slug="test-league")
    db_session.add(league)
    db_session.flush()

    season = Season(league_id=league.id, year=2026, name="2026")
    home = Team(league_id=league.id, name="Home")
    away = Team(league_id=league.id, name="Away")
    db_session.add_all([season, home, away])
    db_session.flush()

    player = Player(league_id=league.id, team_id=home.id, name="Test Player", number=1)
    db_session.add(player)
    db_session.flush()

    game = Game(
        league_id=league.id, season_id=season.id, game_date="2026-04-01",
        home_team_id=home.id, away_team_id=away.id,
    )
    db_session.add(game)
    db_session.flush()

    roster = make_season_roster(db_session, league_id=league.id, season=season, team=home, player=player)
    lineup = make_lineup(db_session, game=game, team=home, roster=roster)
    return game, lineup


def test_batting_line_pa_is_generated_from_breakdown(db_session) -> None:
    _game, lineup = _make_game_and_lineup(db_session)

    line = BattingLine(league_id=lineup.league_id, lineup_id=lineup.id, ab=3, bb=1, h=1)
    db_session.add(line)
    db_session.flush()
    db_session.refresh(line)
    assert line.pa == 4  # ab + bb + hp + sh + sf, computed by the DB


def test_batting_line_hits_consistency_check_rejects_bad_data(db_session) -> None:
    _game, lineup = _make_game_and_lineup(db_session)

    bad_line = BattingLine(league_id=lineup.league_id, lineup_id=lineup.id, ab=3, h=1, hr=2)  # h < hr
    db_session.add(bad_line)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_non_super_admin_user_requires_league_id(db_session) -> None:
    user = User(
        league_id=None,
        email="orphan@example.com",
        password_hash="x",
        display_name="Orphan",
        role="admin",
    )
    db_session.add(user)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_super_admin_user_requires_null_league_id(db_session) -> None:
    league = League(name="Some League", slug="some-league")
    db_session.add(league)
    db_session.flush()

    user = User(
        league_id=league.id,
        email="bad-superadmin@example.com",
        password_hash="x",
        display_name="Bad Super Admin",
        role="super_admin",
    )
    db_session.add(user)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()
