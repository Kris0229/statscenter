import pytest
from alembic import command
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    BattingLine, Game, GameLineup, League, PitchingLine, Player, Season, SeasonRoster, Team, User,
)
from tests.conftest import alembic_config, make_lineup, make_season_roster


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


# --- Ghost players (migration 20261208_0013, SPEC §2.2) ---

def _ghost_lineup(game, team, *, ghost_no, bat_order=1, roster_id=None, number_snapshot=None):
    return GameLineup(
        league_id=game.league_id, game_id=game.id, team_id=team, roster_id=roster_id,
        bat_order=bat_order, number_snapshot=number_snapshot, ghost_no=ghost_no,
    )


def _ghost_pitcher(game, team, *, ghost_no, roster_id=None, seq=1, **flags):
    return PitchingLine(
        league_id=game.league_id, game_id=game.id, team_id=team, roster_id=roster_id,
        ghost_no=ghost_no, seq=seq, **flags,
    )


def _assert_rejected(db_session, *rows) -> None:
    db_session.add_all(rows)
    with pytest.raises(IntegrityError):
        db_session.flush()
    db_session.rollback()


def test_valid_ghost_rows_can_be_written(db_session) -> None:
    game, lineup = _make_game_and_lineup(db_session)
    home = game.home_team_id
    ghost_bat = _ghost_lineup(game, home, ghost_no=1, bat_order=2)
    ghost_bat2 = _ghost_lineup(game, home, ghost_no=2, bat_order=3)
    ghost_pitch = _ghost_pitcher(game, home, ghost_no=1, outs=3, so=1)
    # A second Ghost pitcher with the same seq: uq_pitching_lines_game_roster_seq
    # must not collide on roster_id IS NULL.
    ghost_pitch2 = _ghost_pitcher(game, home, ghost_no=2, seq=1, outs=1)
    db_session.add_all([ghost_bat, ghost_bat2, ghost_pitch, ghost_pitch2])
    db_session.flush()
    db_session.add(BattingLine(league_id=game.league_id, lineup_id=ghost_bat.id, ab=2, r=1, h=1))
    # Same ghost_no on the other team is a different person — allowed.
    db_session.add(_ghost_lineup(game, game.away_team_id, ghost_no=1))
    db_session.flush()
    assert ghost_bat.roster_id is None and ghost_bat.number_snapshot is None
    assert ghost_pitch.roster_id is None


def test_ghost_lineup_rejects_both_roster_and_ghost_no(db_session) -> None:
    game, lineup = _make_game_and_lineup(db_session)
    _assert_rejected(db_session, _ghost_lineup(
        game, game.home_team_id, ghost_no=1, bat_order=2,
        roster_id=lineup.roster_id, number_snapshot=lineup.number_snapshot,
    ))


def test_ghost_lineup_rejects_neither_roster_nor_ghost_no(db_session) -> None:
    game, _lineup = _make_game_and_lineup(db_session)
    _assert_rejected(db_session, _ghost_lineup(game, game.home_team_id, ghost_no=None, bat_order=2))


def test_ghost_lineup_rejects_ghost_no_zero(db_session) -> None:
    game, _lineup = _make_game_and_lineup(db_session)
    _assert_rejected(db_session, _ghost_lineup(game, game.home_team_id, ghost_no=0, bat_order=2))


def test_ghost_lineup_rejects_duplicate_ghost_no_same_game_team(db_session) -> None:
    game, _lineup = _make_game_and_lineup(db_session)
    home = game.home_team_id
    _assert_rejected(
        db_session,
        _ghost_lineup(game, home, ghost_no=1, bat_order=2),
        _ghost_lineup(game, home, ghost_no=1, bat_order=3),
    )


def test_ghost_pitcher_rejects_both_roster_and_ghost_no(db_session) -> None:
    game, lineup = _make_game_and_lineup(db_session)
    _assert_rejected(db_session, _ghost_pitcher(
        game, game.home_team_id, ghost_no=1, roster_id=lineup.roster_id,
    ))


def test_ghost_pitcher_rejects_neither_roster_nor_ghost_no(db_session) -> None:
    game, _lineup = _make_game_and_lineup(db_session)
    _assert_rejected(db_session, _ghost_pitcher(game, game.home_team_id, ghost_no=None))


def test_ghost_pitcher_rejects_ghost_no_zero(db_session) -> None:
    game, _lineup = _make_game_and_lineup(db_session)
    _assert_rejected(db_session, _ghost_pitcher(game, game.home_team_id, ghost_no=0))


def test_ghost_pitcher_rejects_duplicate_ghost_no_and_seq(db_session) -> None:
    game, _lineup = _make_game_and_lineup(db_session)
    home = game.home_team_id
    _assert_rejected(
        db_session,
        _ghost_pitcher(game, home, ghost_no=1, seq=1),
        _ghost_pitcher(game, home, ghost_no=1, seq=1),
    )


@pytest.mark.parametrize(
    "flag",
    ["is_win", "is_loss", "is_save", "is_hold", "is_blown_save", "is_save_opportunity"],
)
def test_ghost_pitcher_rejects_decision_flags(db_session, flag) -> None:
    game, _lineup = _make_game_and_lineup(db_session)
    _assert_rejected(db_session, _ghost_pitcher(game, game.home_team_id, ghost_no=1, **{flag: True}))


def test_downgrade_0013_refuses_while_ghost_rows_exist(db_engine) -> None:
    """Downgrade must abort (data untouched) while Ghost rows exist, and
    succeed once they're gone. Runs on its own committed data, so it resets
    the schema before and after, like test_migrations.py.

    Pinned to revision 20261208_0013 (not head) and seeded with raw SQL, so
    later migrations / ORM columns can't change what this test exercises."""
    cfg = alembic_config()

    def reset_schema(revision: str) -> None:
        with db_engine.begin() as conn:
            conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
            conn.execute(text("CREATE SCHEMA public"))
        command.upgrade(cfg, revision)

    reset_schema("20261208_0013")
    try:
        with db_engine.begin() as conn:
            def insert(sql: str, **params) -> int:
                return conn.execute(text(sql + " RETURNING id"), params).scalar_one()

            league = insert("INSERT INTO leagues (name, slug) VALUES ('Test League', 'test-league')")
            season = insert(
                "INSERT INTO seasons (league_id, year, name) VALUES (:l, 2026, '2026')", l=league,
            )
            home = insert("INSERT INTO teams (league_id, name) VALUES (:l, 'Home')", l=league)
            away = insert("INSERT INTO teams (league_id, name) VALUES (:l, 'Away')", l=league)
            player = insert(
                "INSERT INTO players (league_id, team_id, name, number) VALUES (:l, :t, 'P', 1)",
                l=league, t=home,
            )
            game_id = insert(
                "INSERT INTO games (league_id, season_id, game_date, home_team_id, away_team_id) "
                "VALUES (:l, :s, '2026-04-01', :h, :a)", l=league, s=season, h=home, a=away,
            )
            roster = insert(
                "INSERT INTO season_rosters (league_id, season_id, team_id, player_id, number) "
                "VALUES (:l, :s, :t, :p, 1)", l=league, s=season, t=home, p=player,
            )
            insert(
                "INSERT INTO game_lineups (league_id, game_id, team_id, roster_id, bat_order, "
                "number_snapshot) VALUES (:l, :g, :t, :r, 1, 1)", l=league, g=game_id, t=home, r=roster,
            )
            insert(
                "INSERT INTO game_lineups (league_id, game_id, team_id, bat_order, ghost_no) "
                "VALUES (:l, :g, :t, 2, 1)", l=league, g=game_id, t=home,
            )
            insert(
                "INSERT INTO pitching_lines (league_id, game_id, team_id, ghost_no) "
                "VALUES (:l, :g, :t, 1)", l=league, g=game_id, t=home,
            )

        with pytest.raises(RuntimeError, match=rf"2 Ghost row\(s\).*game_id\(s\): {game_id}"):
            command.downgrade(cfg, "20260905_0012")

        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "20261208_0013"
            assert conn.execute(text("SELECT count(*) FROM game_lineups WHERE ghost_no IS NOT NULL")).scalar() == 1
            assert conn.execute(text("SELECT count(*) FROM pitching_lines WHERE ghost_no IS NOT NULL")).scalar() == 1

        with db_engine.begin() as conn:
            conn.execute(text("DELETE FROM game_lineups WHERE ghost_no IS NOT NULL"))
            conn.execute(text("DELETE FROM pitching_lines WHERE ghost_no IS NOT NULL"))

        command.downgrade(cfg, "20260905_0012")
        with db_engine.connect() as conn:
            assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar() == "20260905_0012"
            cols = {c["name"]: c for c in inspect(conn).get_columns("game_lineups")}
            assert "ghost_no" not in cols
            assert cols["roster_id"]["nullable"] is False
            assert cols["number_snapshot"]["nullable"] is False
            pcols = {c["name"]: c for c in inspect(conn).get_columns("pitching_lines")}
            assert "ghost_no" not in pcols
            assert pcols["roster_id"]["nullable"] is False
            # the non-ghost lineup row survived
            assert conn.execute(text("SELECT count(*) FROM game_lineups")).scalar() == 1
    finally:
        reset_schema("head")  # leave a clean head schema for the rest of the session


# --- Transfer partial unique indexes (migration 20261208_0016, SPEC §5.2) ---


def test_players_league_user_partial_unique_rejects_duplicate_in_same_league(db_session) -> None:
    league_a = League(name="Transfer Constraint A", slug="tc-a")
    league_b = League(name="Transfer Constraint B", slug="tc-b")
    db_session.add_all([league_a, league_b])
    db_session.flush()

    team_a = Team(league_id=league_a.id, name="Team A")
    team_b = Team(league_id=league_b.id, name="Team B")
    user = User(
        league_id=league_a.id, email="player-link@tc.test",
        password_hash="x", display_name="Linked", role="user",
    )
    db_session.add_all([team_a, team_b, user])
    db_session.flush()

    # Allowed: multiple unlinked (user_id=None) players in same league, and same user linked in another league.
    p1 = Player(league_id=league_a.id, team_id=team_a.id, name="A1", number=1, user_id=user.id)
    p_unlinked_1 = Player(league_id=league_a.id, team_id=team_a.id, name="U1", number=2, user_id=None)
    p_unlinked_2 = Player(league_id=league_a.id, team_id=team_a.id, name="U2", number=3, user_id=None)
    p_other_league = Player(league_id=league_b.id, team_id=team_b.id, name="B1", number=1, user_id=user.id)
    db_session.add_all([p1, p_unlinked_1, p_unlinked_2, p_other_league])
    db_session.flush()

    # Rejected: second player in league_a linked to the same user.
    dup = Player(league_id=league_a.id, team_id=team_a.id, name="A2", number=4, user_id=user.id)
    _assert_rejected(db_session, dup)


def test_season_rosters_active_player_partial_unique_rejects_two_active_rows(db_session) -> None:
    league = League(name="Roster Constraint", slug="rc-league")
    db_session.add(league)
    db_session.flush()

    season = Season(league_id=league.id, year=2026, name="2026")
    team_a = Team(league_id=league.id, name="RC A")
    team_b = Team(league_id=league.id, name="RC B")
    db_session.add_all([season, team_a, team_b])
    db_session.flush()

    player = Player(league_id=league.id, team_id=team_a.id, name="Mover", number=7)
    db_session.add(player)
    db_session.flush()

    # Allowed: one inactive row on Team A + one active row on Team B in the same season.
    inactive_a = SeasonRoster(
        league_id=league.id, season_id=season.id, team_id=team_a.id,
        player_id=player.id, number=7, status="inactive",
    )
    active_b = SeasonRoster(
        league_id=league.id, season_id=season.id, team_id=team_b.id,
        player_id=player.id, number=7, status="active",
    )
    db_session.add_all([inactive_a, active_b])
    db_session.flush()

    # Rejected: second active row for the same (season_id, player_id) on a third team.
    team_c = Team(league_id=league.id, name="RC C")
    db_session.add(team_c)
    db_session.flush()
    second_active = SeasonRoster(
        league_id=league.id, season_id=season.id, team_id=team_c.id,
        player_id=player.id, number=7, status="active",
    )
    _assert_rejected(db_session, second_active)
