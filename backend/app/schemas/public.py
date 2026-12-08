"""Dedicated allowlist schemas for unauthenticated public league pages (SPEC §6.2).

Never reuse authenticated response schemas here: every field exposed to
anonymous callers is spelled out explicitly, with `extra="forbid"` so internal
fields (`player_id`, `team_id`, `user_id`, `roster_id`, `game_id`, `photo_url`,
`email`, `phone`, `logo_url`, `author_id`, `cover_media_id`, jersey numbers,
etc.) cannot leak by accident.
"""
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field


class _PublicModel(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class PublicSeasonOut(_PublicModel):
    id: int
    name: str
    year: int
    is_current: bool


class PublicLeagueOut(_PublicModel):
    name: str
    sport: str
    seasons: list[PublicSeasonOut]


class PublicStandingsTeamOut(_PublicModel):
    rank: int
    team_name: str
    division: str | None
    wins: int
    losses: int
    ties: int
    win_pct: float | None
    games_back: float | None
    runs_for: int
    runs_against: int


class PublicStandingsGroupOut(_PublicModel):
    division: str | None
    teams: list[PublicStandingsTeamOut]


class PublicStandingsOut(_PublicModel):
    grouped: bool
    groups: list[PublicStandingsGroupOut]


class PublicBattingLeaderboardRow(_PublicModel):
    rank: int
    player_name: str
    team_name: str
    qualified: bool
    g: int
    pa: int
    ab: int
    r: int
    h: int
    b2: int
    b3: int
    hr: int
    rbi: int
    bb: int
    hp: int
    sf: int
    sh: int
    so: int
    sb: int
    cs: int
    avg: float | None
    obp: float | None
    slg: float | None
    ops: float | None


class PublicPitchingLeaderboardRow(_PublicModel):
    rank: int
    player_name: str
    team_name: str
    qualified: bool
    g: int
    gs: int
    w: int
    l: int  # noqa: E741 — standard baseball stat label
    sv: int
    cg: int
    sho: int
    outs: int
    np: int
    bf: int
    ab: int
    h: int
    hr: int
    bb: int
    hp: int
    so: int
    r: int
    er: int
    era: float | None
    whip: float | None
    oppavg: float | None


class PublicReportListItem(_PublicModel):
    id: int
    title: str
    published_at: datetime
    game_date: date
    home_team_name: str
    away_team_name: str
    home_score: int
    away_score: int


class PublicLineScoreTotals(_PublicModel):
    r: int
    h: int
    e: int


class PublicLineScore(_PublicModel):
    home: list[int | None]
    away: list[int]
    home_totals: PublicLineScoreTotals
    away_totals: PublicLineScoreTotals


class PublicBoxscoreBattingRow(_PublicModel):
    order: int | None
    sub: int
    name: str
    is_ghost: bool
    pos: str | None
    ab: int
    r: int
    h: int
    rbi: int
    bb: int
    so: int
    avg: str | None


class PublicBoxscoreBattingNotes(_PublicModel):
    doubles: list[str] = Field(alias="2B")
    triples: list[str] = Field(alias="3B")
    HR: list[str]
    SB: list[str]
    LOB: int | None


class PublicBoxscorePitchingRow(_PublicModel):
    name: str
    is_ghost: bool
    ip: str
    h: int
    r: int
    er: int
    bb: int
    so: int
    hr: int
    era: str
    decision: str | None


class PublicBoxscoreTeamSide(_PublicModel):
    team_name: str
    batting: list[PublicBoxscoreBattingRow]
    batting_notes: PublicBoxscoreBattingNotes
    pitching: list[PublicBoxscorePitchingRow]


class PublicReportDetail(_PublicModel):
    id: int
    title: str
    content: str | None
    published_at: datetime
    game_date: date
    venue: str | None
    line_score: PublicLineScore
    home: PublicBoxscoreTeamSide
    away: PublicBoxscoreTeamSide
    image_url: str | None
