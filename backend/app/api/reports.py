"""Admin report editor + publish (§7), plus the report scoreboard image
(§4.7, §6.6). Report CRUD paths (/reports) are not in BUILD_SPEC §6's exact
contract — designed here following the rest of the API's tenant-scoping/
role patterns; the image path (/games/{id}/report/image) does match §6.6.
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import (
    Principal,
    get_current_league_id,
    get_current_user,
    get_readable_league_id,
    require_role,
)
from app.core.errors import ApiError
from app.db.session import get_db
from app.models import Game, Report, ReportImage
from app.schemas.report import ReportCreate, ReportHighlights, ReportOut, ReportUpdate
from app.schemas.report_image import ReportImageOut
from app.services.report_render import render_html_to_png
from app.services.report_template import TEMPLATE_VERSION, build_report_data, render_report_html
from app.services.reports import build_report_highlights, default_report_title, render_auto_content
from app.services.storage import get_storage_backend

router = APIRouter(tags=["reports"])

_require_admin = require_role("admin")
_require_admin_or_super = require_role("admin", "super_admin")


def _get_game_or_404(db: Session, game_id: int, league_id: int) -> Game:
    game = db.query(Game).filter(Game.id == game_id, Game.league_id == league_id).one_or_none()
    if game is None:
        raise ApiError(404, "game not found", "not_found")
    return game


def _get_report_or_404(db: Session, report_id: int, league_id: int) -> Report:
    report = db.get(Report, report_id)
    if report is None:
        raise ApiError(404, "report not found", "not_found")
    game = db.get(Game, report.game_id)
    if game is None or game.league_id != league_id:
        raise ApiError(404, "report not found", "not_found")
    return report


@router.get("/games/{game_id}/report-highlights", response_model=ReportHighlights)
def get_report_highlights(
    game_id: int,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin_or_super),
    league_id: int = Depends(get_readable_league_id),
) -> dict:
    game = _get_game_or_404(db, game_id, league_id)
    return build_report_highlights(db, game)


@router.get("/games/{game_id}/report/image", response_model=ReportImageOut)
def get_report_image(
    game_id: int,
    variant: str = Query("template"),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
    league_id: int = Depends(get_readable_league_id),
) -> dict:
    # Read-only and open to every league role, like the boxscore — the image
    # is meant to be shareable, not admin-only. Template generation is
    # rate-limited in spirit by the cache below (§6.6); an actual request
    # throttle is a deployment-level concern, not implemented here.
    game = _get_game_or_404(db, game_id, league_id)
    if game.status != "final":
        raise ApiError(422, "report image is only available for a final game", "invalid_input")
    if variant != "template":
        raise ApiError(422, f"unsupported variant: {variant!r}", "invalid_input")

    cached = db.query(ReportImage).filter(
        ReportImage.game_id == game_id, ReportImage.variant == variant,
    ).one_or_none()
    if (
        cached is not None
        and cached.data_version == game.data_version
        and cached.template_version == TEMPLATE_VERSION
    ):
        return {**_report_image_dict(cached), "cached": True}

    data = build_report_data(db, game)
    html = render_report_html(data)
    png_bytes = render_html_to_png(html)

    storage = get_storage_backend()
    old_url = cached.url if cached is not None else None
    url = storage.save(filename=f"report-{game_id}.png", content=png_bytes, content_type="image/png")

    if cached is None:
        cached = ReportImage(
            league_id=league_id, game_id=game_id, variant=variant,
            template_version=TEMPLATE_VERSION, data_version=game.data_version, url=url,
        )
        db.add(cached)
    else:
        cached.template_version = TEMPLATE_VERSION
        cached.data_version = game.data_version
        cached.url = url
        cached.generated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(cached)

    if old_url is not None:
        storage.delete(old_url)  # best-effort; stale cache row already replaced above

    return {**_report_image_dict(cached), "cached": False}


def _report_image_dict(row: ReportImage) -> dict:
    return {
        "url": row.url, "variant": row.variant, "template_version": row.template_version,
        "data_version": row.data_version, "generated_at": row.generated_at,
    }


@router.post("/reports", response_model=ReportOut, status_code=201)
def create_report(
    payload: ReportCreate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Report:
    game = _get_game_or_404(db, payload.game_id, league_id)
    highlights = build_report_highlights(db, game)

    report = Report(
        game_id=game.id,
        title=payload.title or default_report_title(game, highlights),
        content=payload.content if payload.content is not None else render_auto_content(highlights),
        cover_media_id=payload.cover_media_id,
        author_id=admin.id,
    )
    db.add(report)
    db.commit()
    db.refresh(report)
    return report


@router.get("/reports", response_model=list[ReportOut])
def list_reports(
    game_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
    league_id: int = Depends(get_readable_league_id),
) -> list[Report]:
    query = (
        db.query(Report).join(Game, Game.id == Report.game_id).filter(Game.league_id == league_id)
    )
    if game_id is not None:
        query = query.filter(Report.game_id == game_id)
    if user.role not in ("admin", "super_admin"):
        query = query.filter(Report.published_at.isnot(None))
    return query.order_by(Report.id.desc()).all()


@router.get("/reports/{report_id}", response_model=ReportOut)
def get_report(
    report_id: int,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_current_user),
    league_id: int = Depends(get_readable_league_id),
) -> Report:
    report = _get_report_or_404(db, report_id, league_id)
    if report.published_at is None and user.role not in ("admin", "super_admin"):
        raise ApiError(404, "report not found", "not_found")
    return report


@router.patch("/reports/{report_id}", response_model=ReportOut)
def update_report(
    report_id: int,
    payload: ReportUpdate,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Report:
    report = _get_report_or_404(db, report_id, league_id)
    updates = payload.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(report, field, value)
    db.commit()
    db.refresh(report)
    return report


@router.post("/reports/{report_id}/publish", response_model=ReportOut)
def publish_report(
    report_id: int,
    db: Session = Depends(get_db),
    admin: Principal = Depends(_require_admin),
    league_id: int = Depends(get_current_league_id),
) -> Report:
    report = _get_report_or_404(db, report_id, league_id)
    report.published_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(report)
    return report
