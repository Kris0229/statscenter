from pydantic import BaseModel


class StandingsTeamRow(BaseModel):
    rank: int
    team_id: int
    team_name: str
    division: str | None
    wins: int
    losses: int
    ties: int
    win_pct: float | None
    games_back: float | None
    runs_for: int
    runs_against: int


class StandingsGroupOut(BaseModel):
    division: str | None
    teams: list[StandingsTeamRow]


class StandingsOut(BaseModel):
    grouped: bool
    groups: list[StandingsGroupOut]


class TeamDivisionUpdate(BaseModel):
    season_id: int
    division: str | None  # null clears the team's grouping for that season
