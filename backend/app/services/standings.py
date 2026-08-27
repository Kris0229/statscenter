"""Team win-loss standings — league admin follow-up request, not in the
original BUILD_SPEC §3 schema. Ties are recorded but excluded from the
win_pct denominator (win_pct = W/(W+L)), per the league's own rule.

Grouping: a team with no `SeasonTeamDivision` row for the season is
ungrouped. If no team in the season has one, standings render as a single
flat group (division=None). If any team does, every ungrouped team falls
into its own division=None "unassigned" bucket alongside the named ones.
"""
from dataclasses import dataclass, field

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models import Game, GameInning, SeasonTeamDivision, Team


@dataclass
class TeamStanding:
    team_id: int
    team_name: str
    division: str | None
    wins: int = 0
    losses: int = 0
    ties: int = 0
    runs_for: int = 0
    runs_against: int = 0

    @property
    def win_pct(self) -> float | None:
        decided = self.wins + self.losses
        return None if decided == 0 else self.wins / decided


@dataclass
class StandingsGroup:
    division: str | None
    teams: list[TeamStanding] = field(default_factory=list)


def _game_scores(db: Session, game_ids: list[int]) -> dict[int, tuple[int, int]]:
    """game_id -> (home_runs, away_runs), summed from game_innings — the
    same source of truth line_score/boxscore use."""
    if not game_ids:
        return {}
    rows = (
        db.query(
            GameInning.game_id,
            func.sum(GameInning.home_runs).label("home_runs"),
            func.sum(GameInning.away_runs).label("away_runs"),
        )
        .filter(GameInning.game_id.in_(game_ids))
        .group_by(GameInning.game_id)
        .all()
    )
    return {r.game_id: (r.home_runs or 0, r.away_runs or 0) for r in rows}


def build_standings(db: Session, league_id: int, season_id: int) -> list[StandingsGroup]:
    games = (
        db.query(Game)
        .filter(Game.league_id == league_id, Game.season_id == season_id, Game.status == "final")
        .all()
    )
    scores = _game_scores(db, [g.id for g in games])

    divisions = {
        d.team_id: d.division
        for d in db.query(SeasonTeamDivision).filter(SeasonTeamDivision.season_id == season_id)
    }

    standings: dict[int, TeamStanding] = {}
    team_cache: dict[int, Team] = {}

    def _get(team_id: int) -> TeamStanding:
        if team_id not in standings:
            team = team_cache.get(team_id) or db.get(Team, team_id)
            team_cache[team_id] = team
            standings[team_id] = TeamStanding(
                team_id=team_id, team_name=team.name if team else "", division=divisions.get(team_id),
            )
        return standings[team_id]

    for game in games:
        home_runs, away_runs = scores.get(game.id, (0, 0))
        home = _get(game.home_team_id)
        away = _get(game.away_team_id)
        home.runs_for += home_runs
        home.runs_against += away_runs
        away.runs_for += away_runs
        away.runs_against += home_runs
        if home_runs > away_runs:
            home.wins += 1
            away.losses += 1
        elif away_runs > home_runs:
            away.wins += 1
            home.losses += 1
        else:
            home.ties += 1
            away.ties += 1

    # Teams an admin has already grouped but who haven't played yet still
    # show up (0-0-0) so the standings page can be set up ahead of the season.
    for team_id in divisions:
        _get(team_id)

    is_grouped = any(t.division is not None for t in standings.values())

    groups: dict[str | None, StandingsGroup] = {}
    for team in standings.values():
        key = team.division if is_grouped else None
        if key not in groups:
            groups[key] = StandingsGroup(division=key)
        groups[key].teams.append(team)

    for group in groups.values():
        group.teams.sort(key=lambda t: (-(t.win_pct or 0), -t.wins, t.losses, t.team_name))

    # Named divisions first (alphabetical), unassigned/ungrouped bucket last.
    ordered = sorted(groups.values(), key=lambda g: (g.division is None, g.division or ""))
    return ordered


def games_back(group: StandingsGroup) -> list[float | None]:
    """勝差 vs the group's leader (first row after sorting), standard
    GB = ((leaderW - teamW) + (teamL - leaderL)) / 2. None for a team tied
    for the lead (GB=0 renders more clearly as None/blank in the UI) or
    when there's no decided game yet to rank by."""
    if not group.teams:
        return []
    leader = group.teams[0]
    result: list[float | None] = []
    for team in group.teams:
        if team is leader:
            result.append(None)
            continue
        gb = ((leader.wins - team.wins) + (team.losses - leader.losses)) / 2
        result.append(gb)
    return result
