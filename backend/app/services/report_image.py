"""Report scoreboard image: make sure a current PNG exists (SPEC §9.2) and
pre-generate it in the background after finalize (§9.4).

`GET /games/{id}/report/image` stays the fallback — if the background job
failed or the process restarted before it ran, the first viewer renders it.
"""
import logging
from collections.abc import Callable
from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.models import Game, ReportImage
from app.services import report_render
from app.services.report_template import TEMPLATE_VERSION, build_report_data, render_report_html
from app.services.storage import get_storage_backend

logger = logging.getLogger(__name__)

# Where generate_report_image_job gets its own session. Module-level so tests
# can point it at their rolled-back connection.
session_factory: Callable[[], Session] = SessionLocal


class ReportImageUnavailable(Exception):
    """The game is gone or no longer final by the time the render lock was acquired."""


def _find_cached(db: Session, game_id: int, variant: str) -> ReportImage | None:
    return (
        db.query(ReportImage)
        .filter(ReportImage.game_id == game_id, ReportImage.variant == variant)
        .populate_existing()
        .one_or_none()
    )


def _is_current(row: ReportImage | None, game: Game) -> bool:
    return (
        row is not None
        and row.data_version == game.data_version
        and row.template_version == TEMPLATE_VERSION
    )


def ensure_report_image(
    db: Session, game: Game, variant: str = "template",
) -> tuple[ReportImage, bool]:
    """Return (row, generated). A cache hit never waits for the render lock."""
    game_id = game.id
    cached = _find_cached(db, game_id, variant)
    if _is_current(cached, game):
        return cached, False

    with report_render.render_lock:
        # Someone may have rendered (or reopened the game) while we waited:
        # re-read both rows from the DB, not the session's stale objects.
        game = db.query(Game).filter(Game.id == game_id).populate_existing().one_or_none()
        if game is None or game.status != "final":
            raise ReportImageUnavailable(f"game {game_id} is not final")
        cached = _find_cached(db, game_id, variant)
        if _is_current(cached, game):
            return cached, False

        data_version = game.data_version  # the version the data below is built from
        html = render_report_html(build_report_data(db, game))
        png_bytes = report_render.render_html_to_png(html)

        storage = get_storage_backend()
        old_url = cached.url if cached is not None else None
        url = storage.save(filename=f"report-{game_id}.png", content=png_bytes, content_type="image/png")

        if cached is None:
            cached = ReportImage(
                league_id=game.league_id, game_id=game_id, variant=variant,
                template_version=TEMPLATE_VERSION, data_version=data_version, url=url,
            )
            db.add(cached)
        else:
            cached.template_version = TEMPLATE_VERSION
            cached.data_version = data_version
            cached.url = url
            cached.generated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(cached)

        if old_url is not None:
            storage.delete(old_url)  # best-effort; stale cache row already replaced above

        return cached, True


def generate_report_image_job(game_id: int) -> None:
    """Background task queued by finalize. Never raises: finalize's response
    is already decided, so a failure here is only logged."""
    db = session_factory()
    try:
        game = db.get(Game, game_id)
        if game is None or game.status != "final":
            return
        ensure_report_image(db, game)
    except Exception:
        logger.exception("report image pre-generation failed for game_id=%s", game_id)
    finally:
        db.close()
