from pydantic import BaseModel


class InningRow(BaseModel):
    inning_no: int
    away_runs: int
    home_runs: int | None = None  # None = bottom half not played


class InningsUpsert(BaseModel):
    innings: list[InningRow]
    data_version: int


class TeamTotalsSide(BaseModel):
    errors: int = 0
    lob: int | None = None


class TeamTotalsUpsert(BaseModel):
    home: TeamTotalsSide
    away: TeamTotalsSide
    data_version: int
