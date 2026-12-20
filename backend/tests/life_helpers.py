"""BL05 野球人生測試輔助（conftest.py 在 T31 暫存區不修改，輔助放這裡）。

全部用合成資料。
"""
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass

from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token
from app.life.access import check_character_scope
from app.life.models import LifeCharacter, LifeLeagueSettings
from app.models import League, Player, Season, Team, User
from app.services.memberships import add_membership
from tests.conftest import make_league, make_user


def set_life_enabled(monkeypatch, on: bool = True) -> None:
    """Flip the global LIFE_ENABLED switch for one test (restored afterwards)."""
    monkeypatch.setattr(get_settings(), "LIFE_ENABLED", on)


def add_pilot_leagues(monkeypatch, *league_ids: int) -> None:
    """Adds leagues to LIFE_PILOT_LEAGUE_IDS for one test (restored afterwards)."""
    settings = get_settings()
    ids = set(settings.life_pilot_league_ids) | set(league_ids)
    monkeypatch.setattr(settings, "LIFE_PILOT_LEAGUE_IDS", ",".join(str(i) for i in sorted(ids)))


def set_pilot_leagues(monkeypatch, *league_ids: int) -> None:
    """Replaces LIFE_PILOT_LEAGUE_IDS for one test (no ids = nobody approved)."""
    monkeypatch.setattr(get_settings(), "LIFE_PILOT_LEAGUE_IDS", ",".join(str(i) for i in league_ids))


def token_headers(user: User, league_id: int | None) -> dict[str, str]:
    """Bearer header for `user` scoped to `league_id` (one account, many leagues)."""
    role = "super_admin" if league_id is None else "user"
    token = create_access_token(
        user_id=user.id, role=role, league_id=league_id, token_version=user.token_version,
    )
    return {"Authorization": f"Bearer {token}"}


@dataclass
class LifeLeague:
    league: League
    season: Season
    team: Team
    admin: User


def make_life_league(db_session, suffix: str, *, enabled: bool | None = None) -> LifeLeague:
    """A league with a current season, one team and an admin. `enabled`:
    None = no life_league_settings row; True/False = a row with that value."""
    slug = f"life-{suffix.lower()}"
    league = make_league(db_session, name=f"合成聯盟{suffix}", slug=slug)
    season = Season(league_id=league.id, year=2026, name=f"2026 合成季{suffix}", innings_per_game=7, is_current=True)
    team = Team(league_id=league.id, name=f"合成{suffix}隊")
    db_session.add_all([season, team])
    db_session.flush()
    admin = make_user(db_session, email=f"admin@{slug}.test", role="admin", league_id=league.id)
    if enabled is not None:
        set_league_enabled(db_session, league.id, enabled)
    return LifeLeague(league=league, season=season, team=team, admin=admin)


def set_league_enabled(db_session, league_id: int, enabled: bool = True) -> LifeLeagueSettings:
    settings = db_session.get(LifeLeagueSettings, league_id)
    if settings is None:
        settings = LifeLeagueSettings(league_id=league_id, enabled=enabled)
        db_session.add(settings)
    settings.enabled = enabled
    db_session.flush()
    return settings


def make_member(db_session, world: LifeLeague, email: str, role: str = "user") -> User:
    return make_user(db_session, email=email, role=role, league_id=world.league.id)


def join_league(db_session, user: User, world: LifeLeague, role: str = "user") -> None:
    """Gives an existing account a membership in another league."""
    add_membership(db_session, user.id, world.league.id, role)


def make_player(db_session, world: LifeLeague, number: int, *, user: User | None = None) -> Player:
    player = Player(
        league_id=world.league.id, team_id=world.team.id, name=f"合成球員{world.league.id}-{number:02d}",
        number=number, user_id=user.id if user else None,
    )
    db_session.add(player)
    db_session.flush()
    return player


def make_character(db_session, *, league_id: int, season_id: int, player_id: int, **fields) -> LifeCharacter:
    check_character_scope(db_session, league_id=league_id, season_id=season_id, player_id=player_id)
    character = LifeCharacter(league_id=league_id, season_id=season_id, player_id=player_id, **fields)
    db_session.add(character)
    db_session.flush()
    return character


# --- 並發測試：真正的獨立連線（不用 conftest 的 rolled-back session） ---------


@contextmanager
def committed_league(db_engine, suffix: str, admins: int = 0) -> Iterator[tuple[int, list[int]]]:
    """Commits a league (and `admins` admin accounts) so separate connections
    can see it, and deletes everything it and the life tables hold for that
    league afterwards — nothing is left for other tests."""
    with Session(bind=db_engine) as s:
        league = League(name=f"並發合成聯盟{suffix}", slug=f"life-race-{suffix.lower()}")
        s.add(league)
        s.flush()
        users = [
            User(email=f"race{i}@{suffix.lower()}.test", role="admin", league_id=league.id,
                 password_hash="x", display_name=f"並發管理員{i}")
            for i in range(admins)
        ]
        s.add_all(users)
        s.commit()
        league_id, user_ids = league.id, [u.id for u in users]
    try:
        yield league_id, user_ids
    finally:
        with db_engine.begin() as conn:
            for table in ("life_audit", "life_characters", "life_rulesets", "life_league_settings"):
                conn.execute(text(f"DELETE FROM {table} WHERE league_id = :l"), {"l": league_id})
            conn.execute(text("DELETE FROM users WHERE id = ANY(:ids)"), {"ids": user_ids})
            conn.execute(text("DELETE FROM leagues WHERE id = :l"), {"l": league_id})


def run_concurrently(db_engine, work: Callable[[Session, int], object], n: int = 2, hold: float = 0.3) -> list:
    """Runs `work(session, i)` in n threads, each on its own connection and
    transaction, released together by a barrier. Every commit (including one
    `work` makes itself) first waits `hold` seconds while still holding its
    locks and uncommitted rows, so the two calls really overlap.
    Returns each thread's result, or the exception it raised."""
    barrier = threading.Barrier(n)
    results: list = [None] * n

    def run(i: int) -> None:
        with Session(bind=db_engine) as s:
            event.listen(s, "before_commit", lambda _s: time.sleep(hold))
            try:
                barrier.wait()
                results[i] = work(s, i)
                s.commit()
            except Exception as exc:  # reported to the test, not swallowed
                s.rollback()
                results[i] = exc

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return results


# --- BL06 創角 ---------------------------------------------------------------------


class ScriptedDice:
    """Injectable dice source for app.life.creation.dice_source: returns the
    given sets in order, counts every die drawn, and can sleep while drawing
    the first die of a set (so a concurrent request really overlaps)."""

    def __init__(self, *sets: list[int], delay: float = 0.0) -> None:
        self._dice = [d for s in sets for d in s]
        self._lock = threading.Lock()
        self.drawn = 0
        self.delay = delay

    def __call__(self) -> int:
        with self._lock:
            index = self.drawn
            self.drawn += 1
        if self.delay and index % 5 == 0:
            time.sleep(self.delay)
        return self._dice[index]

    @property
    def sets_drawn(self) -> int:
        return self.drawn // 5


def fix_dice(monkeypatch, *sets: list[int], delay: float = 0.0) -> ScriptedDice:
    from app.life import creation

    source = ScriptedDice(*sets, delay=delay)
    monkeypatch.setattr(creation, "dice_source", source)
    return source


@dataclass
class CommittedPlayer:
    league_id: int
    season_id: int
    player_id: int
    user: User


@contextmanager
def committed_creation_world(db_engine, suffix: str) -> Iterator[CommittedPlayer]:
    """A committed league (life switch on) with a current season, a team and
    one bound active player, for tests that use real separate connections.
    Everything is deleted afterwards."""
    slug = f"life-cw-{suffix.lower()}"
    with Session(bind=db_engine) as s:
        league = League(name=f"並發創角聯盟{suffix}", slug=slug)
        s.add(league)
        s.flush()
        season = Season(league_id=league.id, year=2026, name="2026", innings_per_game=7, is_current=True)
        team = Team(league_id=league.id, name=f"並發{suffix}隊")
        user = User(email=f"player@{slug}.test", role="user", league_id=league.id, password_hash="x",
                    display_name="並發球員")
        s.add_all([season, team, user])
        s.flush()
        add_membership(s, user.id, league.id, "user")
        player = Player(league_id=league.id, team_id=team.id, name="並發合成球員", number=1, user_id=user.id)
        s.add_all([player, LifeLeagueSettings(league_id=league.id, enabled=True)])
        s.commit()
        s.refresh(user)
        world = CommittedPlayer(league.id, season.id, player.id, user)
        s.expunge(user)
    try:
        yield world
    finally:
        with db_engine.begin() as conn:
            p = {"l": world.league_id}
            for table in ("life_audit", "life_characters", "life_rulesets", "life_league_settings",
                          "players", "seasons", "teams", "league_memberships"):
                conn.execute(text(f"DELETE FROM {table} WHERE league_id = :l"), p)
            conn.execute(text("DELETE FROM users WHERE id = :u"), {"u": world.user.id})
            conn.execute(text("DELETE FROM leagues WHERE id = :l"), p)
