"""Team win-loss standings — see app/services/standings.py for the rules."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_league_id, get_readable_league_id, require_role
from app.core.errors import ApiError
from app.db.session import get_db
from app.models import SeasonTeamDivision, Team
from app.schemas.standings import StandingsGroupOut, StandingsOut, StandingsTeamRow, TeamDivisionUpdate
from app.services.leaderboard import resolve_season
from app.services.standings import build_standings, games_back

router = APIRouter(tags=["standings"])

_require_admin = require_role("admin")


@router.get("/standings", response_model=StandingsOut)
def get_standings(
    season_id: int | None = Query(None),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
) -> dict:
    season = resolve_season(db, league_id, season_id)
    groups = build_standings(db, league_id, season.id)
    is_grouped = any(g.division is not None for g in groups)

    out_groups = []
    for group in groups:
        gbs = games_back(group)
        rows = [
            StandingsTeamRow(
                rank=i + 1, team_id=t.team_id, team_name=t.team_name, division=t.division,
                wins=t.wins, losses=t.losses, ties=t.ties, win_pct=t.win_pct, games_back=gb,
                runs_for=t.runs_for, runs_against=t.runs_against,
            )
            for i, (t, gb) in enumerate(zip(group.teams, gbs))
        ]
        out_groups.append(StandingsGroupOut(division=group.division, teams=rows))

    return StandingsOut(grouped=is_grouped, groups=out_groups).model_dump()


@router.put("/teams/{team_id}/season-division", response_model=dict)
def set_team_division(
    team_id: int,
    payload: TeamDivisionUpdate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> dict:
    team = db.query(Team).filter(Team.id == team_id, Team.league_id == league_id).one_or_none()
    if team is None:
        raise ApiError(404, "team not found", "not_found")

    existing = (
        db.query(SeasonTeamDivision)
        .filter(SeasonTeamDivision.season_id == payload.season_id, SeasonTeamDivision.team_id == team_id)
        .one_or_none()
    )
    if payload.division is None or payload.division.strip() == "":
        if existing is not None:
            db.delete(existing)
            db.commit()
        return {"team_id": team_id, "season_id": payload.season_id, "division": None}

    if existing is None:
        existing = SeasonTeamDivision(
            league_id=league_id, season_id=payload.season_id, team_id=team_id, division=payload.division,
        )
        db.add(existing)
    else:
        existing.division = payload.division
    db.commit()
    return {"team_id": team_id, "season_id": payload.season_id, "division": payload.division}
