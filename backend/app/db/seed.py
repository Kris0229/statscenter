"""Demo seed data for local/dev environments.

Creates 2 isolated leagues, each with 1 league admin, 1 season, 2 teams,
and ~9 players (per BUILD_SPEC Phase 1). Run via `python -m app.db.seed`.
Idempotent: safe to run multiple times, matched by natural keys
(league slug, user email, team name within league, player number within team).

Seed passwords are fixed demo values — never used outside local/dev.
"""
from datetime import date

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import create_access_token, hash_password
from app.db.session import SessionLocal
from app.models import Game, League, Player, Position, Season, Team, User
from app.services.memberships import add_membership
from app.services.position_seed import seed_default_positions

SEED_ADMIN_PASSWORD = "ChangeMe123!"

_FIELD_ORDER = ["P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF"]

# 3 finalized games per league, played through the real scoring API so
# season_rosters/game_lineups/data_version/leaderboard MVs all get built the
# same way a real scorer's input would — not hand-inserted rows. Numbers are
# hand-balanced so the four finalize checks pass cleanly (see docstring of
# app/services/game_validation.py for what those check).
_GAMES = [
    {
        "code": "G1", "home": "tiger", "away": "lion",
        "home_batters": [
            {"number": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"number": 3, "ab": 4, "h": 2, "r": 1, "rbi": 2, "so": 1},
            {"number": 5, "ab": 4, "h": 2, "r": 1, "rbi": 1, "so": 1},
            {"number": 7, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
            {"number": 9, "ab": 3, "h": 1, "r": 1},
        ],
        "away_batters": [
            {"number": 2, "ab": 4, "h": 2, "r": 1, "rbi": 1, "so": 1},
            {"number": 4, "ab": 4, "h": 1, "r": 1, "rbi": 1, "so": 1},
            {"number": 6, "ab": 4, "h": 1, "r": 1, "rbi": 1, "so": 1},
            {"number": 8, "ab": 3, "h": 1, "so": 1},
        ],
        "home_pitcher": {"number": 1, "outs": 21, "h": 5, "r": 3, "er": 3, "so": 4, "ab": 15, "is_win": True},
        "away_pitcher": {"number": 2, "outs": 21, "h": 7, "r": 5, "er": 5, "so": 3, "ab": 17, "is_loss": True},
        "innings": [
            {"inning_no": 1, "away_runs": 1, "home_runs": 1},
            {"inning_no": 2, "away_runs": 1, "home_runs": 1},
            {"inning_no": 3, "away_runs": 0, "home_runs": 1},
            {"inning_no": 4, "away_runs": 1, "home_runs": 0},
            {"inning_no": 5, "away_runs": 0, "home_runs": 1},
            {"inning_no": 6, "away_runs": 0, "home_runs": 1},
            {"inning_no": 7, "away_runs": 0, "home_runs": 0},
        ],
    },
    {
        "code": "G2", "home": "lion", "away": "tiger",
        "home_batters": [
            {"number": 2, "ab": 4, "h": 2, "r": 2, "rbi": 2},
            {"number": 4, "ab": 4, "h": 2, "r": 1, "rbi": 1, "so": 1},
            {"number": 6, "ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"number": 8, "ab": 3, "h": 1, "so": 1},
        ],
        "away_batters": [
            {"number": 1, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
            {"number": 3, "ab": 3, "h": 1, "r": 1, "rbi": 1, "so": 1},
            {"number": 5, "ab": 3, "h": 1, "so": 1},
            {"number": 7, "ab": 3, "h": 1, "so": 1},
            {"number": 9, "ab": 3, "so": 1},
        ],
        "home_pitcher": {"number": 2, "outs": 21, "h": 4, "r": 2, "er": 2, "so": 5, "ab": 15, "is_win": True},
        "away_pitcher": {"number": 1, "outs": 21, "h": 6, "r": 4, "er": 4, "so": 2, "ab": 14, "is_loss": True},
        "innings": [
            {"inning_no": 1, "away_runs": 1, "home_runs": 1},
            {"inning_no": 2, "away_runs": 0, "home_runs": 1},
            {"inning_no": 3, "away_runs": 1, "home_runs": 0},
            {"inning_no": 4, "away_runs": 0, "home_runs": 1},
            {"inning_no": 5, "away_runs": 0, "home_runs": 1},
            {"inning_no": 6, "away_runs": 0, "home_runs": 0},
            {"inning_no": 7, "away_runs": 0, "home_runs": 0},
        ],
    },
    {
        "code": "G3", "home": "tiger", "away": "lion",
        "home_batters": [
            {"number": 1, "ab": 4, "h": 2, "r": 2, "rbi": 2},
            {"number": 3, "ab": 4, "h": 2, "r": 1, "rbi": 2},
            {"number": 5, "ab": 4, "h": 2, "r": 1, "rbi": 1, "so": 1},
            {"number": 7, "ab": 3, "h": 1, "r": 1, "rbi": 1},
            {"number": 9, "ab": 3, "h": 1, "r": 1, "so": 1},
        ],
        "away_batters": [
            {"number": 2, "ab": 4, "h": 1, "r": 1, "rbi": 1, "so": 1},
            {"number": 4, "ab": 4, "h": 1, "so": 2},
            {"number": 6, "ab": 3, "h": 1, "so": 2},
            {"number": 8, "ab": 3, "so": 1},
        ],
        "home_pitcher": {"number": 1, "outs": 21, "h": 3, "r": 1, "er": 1, "so": 6, "ab": 14, "is_win": True},
        "away_pitcher": {"number": 2, "outs": 21, "h": 8, "r": 6, "er": 6, "so": 2, "ab": 18, "is_loss": True},
        "innings": [
            {"inning_no": 1, "away_runs": 0, "home_runs": 2},
            {"inning_no": 2, "away_runs": 1, "home_runs": 1},
            {"inning_no": 3, "away_runs": 0, "home_runs": 1},
            {"inning_no": 4, "away_runs": 0, "home_runs": 0},
            {"inning_no": 5, "away_runs": 0, "home_runs": 2},
            {"inning_no": 6, "away_runs": 0, "home_runs": 0},
            {"inning_no": 7, "away_runs": 0, "home_runs": 0},
        ],
    },
]

_BAT_KEYS = ("ab", "bb", "hp", "sh", "sf", "r", "h", "b2", "b3", "hr", "rbi", "so", "sb", "cs", "gidp", "e")
_PITCH_DEFAULTS = dict(
    outs=0, np=0, bf=0, ab=0, h=0, hr=0, bb=0, hp=0, so=0, r=0, er=0, wp=0,
    gs=True, cg=True, sho=False, is_win=False, is_loss=False, is_save=False,
    is_hold=False, is_blown_save=False, is_save_opportunity=False,
)

_PLAYER_TEMPLATES = [
    # (name, number, positions, bats, throws)
    ("王建民", 1, "P", "R", "R"),
    ("陳金鋒", 2, "OF", "L", "L"),
    ("彭政閔", 3, "1B", "R", "R"),
    ("張泰山", 4, "3B", "R", "R"),
    ("林智勝", 5, "SS", "R", "R"),
    ("陳鏞基", 6, "OF", "L", "L"),
    ("高國輝", 7, "OF", "R", "R"),
    ("郭嚴文", 8, "C", "R", "R"),
    ("潘武雄", 9, "2B", "S", "R"),
]

_LEAGUES = [
    # One of each sport, so both default position lists get exercised.
    {"name": "示範聯盟 A", "slug": "demo-league-a", "sport": "baseball"},
    {"name": "示範聯盟 B", "slug": "demo-league-b", "sport": "softball"},
]


def _get_or_create_league(db: Session, name: str, slug: str, sport: str) -> League:
    league = db.query(League).filter(League.slug == slug).one_or_none()
    if league is not None:
        return league
    league = League(name=name, slug=slug, sport=sport)
    db.add(league)
    db.flush()
    seed_default_positions(db, league.id, sport)
    db.flush()
    return league


def _get_or_create_admin(db: Session, league: League, email: str, display_name: str) -> User:
    user = db.query(User).filter(User.email == email).one_or_none()
    if user is not None:
        return user
    user = User(
        league_id=league.id,
        email=email,
        password_hash=hash_password(SEED_ADMIN_PASSWORD),
        display_name=display_name,
        role="admin",
    )
    db.add(user)
    db.flush()
    add_membership(db, user.id, league.id, "admin")
    return user


def _get_or_create_season(db: Session, league: League, year: int, name: str) -> Season:
    season = (
        db.query(Season)
        .filter(Season.league_id == league.id, Season.year == year)
        .one_or_none()
    )
    if season is not None:
        return season
    season = Season(league_id=league.id, year=year, name=name, is_current=True)
    db.add(season)
    db.flush()
    return season


def _get_or_create_team(db: Session, league: League, name: str) -> Team:
    team = (
        db.query(Team)
        .filter(Team.league_id == league.id, Team.name == name)
        .one_or_none()
    )
    if team is not None:
        return team
    team = Team(league_id=league.id, name=name)
    db.add(team)
    db.flush()
    return team


def _get_or_create_player(
    db: Session, league: League, team: Team, name: str, number: int,
    positions: str, bats: str, throws: str,
) -> Player:
    player = (
        db.query(Player)
        .filter(Player.team_id == team.id, Player.number == number)
        .one_or_none()
    )
    if player is not None:
        return player
    player = Player(
        league_id=league.id, team_id=team.id, name=name, number=number,
        positions=positions, bats=bats, throws=throws,
    )
    db.add(player)
    db.flush()
    return player


def _seed_games(db: Session, league: League, admin: User, season: Season, team_a: Team, team_b: Team) -> None:
    """Idempotent: skips any game whose `code` already exists for this league."""
    existing_codes = {
        g.code for g in db.query(Game).filter(Game.league_id == league.id, Game.code.isnot(None))
    }
    if all(spec["code"] in existing_codes for spec in _GAMES):
        return

    client = TestClient(_app())
    token = create_access_token(
        user_id=admin.id, role=admin.role, league_id=admin.league_id, token_version=admin.token_version,
    )
    headers = {"Authorization": f"Bearer {token}"}
    position_id_by_code = {
        p.code: p.id for p in db.query(Position).filter(Position.league_id == league.id)
    }
    teams_by_key = {"tiger": team_a, "lion": team_b}

    for i, spec in enumerate(_GAMES):
        if spec["code"] in existing_codes:
            continue
        home_team = teams_by_key[spec["home"]]
        away_team = teams_by_key[spec["away"]]

        game = Game(
            league_id=league.id, season_id=season.id, game_date=date(2026, 5, 1 + i),
            home_team_id=home_team.id, away_team_id=away_team.id, code=spec["code"],
        )
        db.add(game)
        db.commit()

        dv = 0

        def _put(path: str, body: dict) -> list | dict:
            nonlocal dv
            resp = client.put(f"/api/v1/games/{game.id}/{path}", json={**body, "data_version": dv}, headers=headers)
            assert resp.status_code == 200, resp.text
            dv += 1
            return resp.json()

        def _put_lineup(team: Team, batters: list[dict]) -> dict[int, int]:
            rows = [
                {
                    "number": b["number"], "bat_order": order,
                    "position_id": position_id_by_code[_FIELD_ORDER[(order - 1) % len(_FIELD_ORDER)]],
                }
                for order, b in enumerate(batters, start=1)
            ]
            result = _put(f"lineups/{team.id}", {"rows": rows})
            return {row["number"]: row["id"] for row in result}

        home_lineup_ids = _put_lineup(home_team, spec["home_batters"])
        away_lineup_ids = _put_lineup(away_team, spec["away_batters"])

        def _put_batting(team: Team, batters: list[dict], lineup_ids: dict[int, int]) -> None:
            lines = [
                {"lineup_id": lineup_ids[b["number"]], **{k: b.get(k, 0) for k in _BAT_KEYS}}
                for b in batters
            ]
            _put(f"batting/{team.id}", {"lines": lines})

        _put_batting(home_team, spec["home_batters"], home_lineup_ids)
        _put_batting(away_team, spec["away_batters"], away_lineup_ids)

        _put(f"pitching/{home_team.id}", {"lines": [{"seq": 1, **{**_PITCH_DEFAULTS, **spec["home_pitcher"]}}]})
        _put(f"pitching/{away_team.id}", {"lines": [{"seq": 1, **{**_PITCH_DEFAULTS, **spec["away_pitcher"]}}]})

        _put("innings", {"innings": spec["innings"]})
        _put("team-totals", {"home": {"errors": 0, "lob": None}, "away": {"errors": 0, "lob": None}})

        finalize_resp = client.post(
            f"/api/v1/games/{game.id}/finalize",
            json={"data_version": dv},
            headers={**headers, "Idempotency-Key": f"seed-{game.id}"},
        )
        assert finalize_resp.status_code == 200, finalize_resp.text
        assert finalize_resp.json()["needs_confirmation"] is False, finalize_resp.json()["checks"]
        print(f"  seeded game: {spec['code']} ({home_team.name} vs {away_team.name})")


def _app():
    from app.main import app  # local import: avoid circular import at module load

    return app


def seed() -> None:
    db = SessionLocal()
    try:
        for league_spec in _LEAGUES:
            league = _get_or_create_league(
                db, league_spec["name"], league_spec["slug"], league_spec["sport"],
            )
            admin = _get_or_create_admin(
                db, league,
                email=f"admin@{league.slug}.demo",
                display_name=f"{league.name} 管理員",
            )
            season = _get_or_create_season(db, league, year=2026, name="2026 球季")

            team_a = _get_or_create_team(db, league, name=f"{league.name} 老虎隊")
            team_b = _get_or_create_team(db, league, name=f"{league.name} 獅子隊")
            teams = [team_a, team_b]

            for i, (name, number, positions, bats, throws) in enumerate(_PLAYER_TEMPLATES):
                team = teams[i % 2]
                _get_or_create_player(db, league, team, name, number, positions, bats, throws)

            db.commit()
            print(f"seeded league: {league.name} ({league.slug})")

            _seed_games(db, league, admin, season, team_a, team_b)
    finally:
        db.close()


if __name__ == "__main__":
    seed()
