"""Excel exports (BUILD_SPEC §6.5)."""
import io

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_current_league_id
from app.db.session import get_db
from app.services.exports import build_leaderboard_workbook
from app.services.leaderboard import build_batting_leaderboard, build_pitching_leaderboard, resolve_season

router = APIRouter(tags=["exports"])

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


@router.get("/exports/leaderboards.xlsx")
def export_leaderboards(
    season_id: int | None = Query(None),
    team_id: int | None = Query(None),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_current_league_id),
) -> StreamingResponse:
    # Read-only, open to every league role — same as the leaderboard API itself.
    season = resolve_season(db, league_id, season_id)
    batting_rows = build_batting_leaderboard(
        db, league_id, season, team_id, sort="hr", order="desc", qualified=False, limit=10000, offset=0,
    )
    pitching_rows = build_pitching_leaderboard(
        db, league_id, season, team_id, sort="era", order="asc", qualified=False, limit=10000, offset=0,
    )
    wb = build_leaderboard_workbook(batting_rows, pitching_rows, season_name=season.name)

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf, media_type=_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": f"attachment; filename=leaderboards-{season.name}.xlsx"},
    )
