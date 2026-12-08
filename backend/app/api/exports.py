"""Excel exports (BUILD_SPEC §6.5)."""
import io
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api.deps import get_readable_league_id
from app.db.session import get_db
from app.services.exports import build_leaderboard_workbook
from app.services.leaderboard import build_batting_leaderboard, build_pitching_leaderboard, resolve_season

router = APIRouter(tags=["exports"])

_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _ascii_fallback(text: str) -> str:
    """Drop what can't go inside a quoted latin-1 header parameter: non-ASCII,
    `"`, `\\` and control characters."""
    return "".join(c for c in text if c.isascii() and c.isprintable() and c not in '"\\').strip()


def xlsx_content_disposition(prefix: str, label: str, fallback_label: str) -> str:
    """`<prefix>-<label>.xlsx` as an attachment header that stays latin-1 safe
    (RFC 6266 / RFC 5987): an ASCII `filename` for old clients plus the real
    (possibly Chinese) name in `filename*`. `fallback_label` is used when
    nothing ASCII is left of `label`."""
    ascii_label = _ascii_fallback(label) or fallback_label
    utf8_name = quote(f"{prefix}-{label}.xlsx", safe="")
    return f"attachment; filename=\"{prefix}-{ascii_label}.xlsx\"; filename*=UTF-8''{utf8_name}"


@router.get("/exports/leaderboards.xlsx")
def export_leaderboards(
    season_id: int | None = Query(None),
    team_id: int | None = Query(None),
    db: Session = Depends(get_db),
    league_id: int = Depends(get_readable_league_id),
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
        headers={"Content-Disposition": xlsx_content_disposition("leaderboards", season.name, str(season.id))},
    )
