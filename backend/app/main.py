from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.admin_leagues import router as admin_leagues_router
from app.api.auth import router as auth_router
from app.api.exports import router as exports_router
from app.api.games import router as games_router
from app.api.health import router as health_router
from app.api.invitations import router as invitations_router
from app.api.leaderboards import router as leaderboards_router
from app.api.media import router as media_router
from app.api.players import router as players_router
from app.api.positions import router as positions_router
from app.api.public import router as public_router
from app.api.reports import router as reports_router
from app.api.roster_import import router as roster_import_router
from app.api.schedule_import import router as schedule_import_router
from app.api.seasons import router as seasons_router
from app.api.standings import router as standings_router
from app.api.teams import router as teams_router
from app.core.config import get_settings
from app.life.api import LifeNoStoreMiddleware
from app.life.api import router as life_router
from app.core.errors import ApiError, api_error_handler

settings = get_settings()

app = FastAPI(title="StatsCenter API", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.add_exception_handler(ApiError, api_error_handler)

app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(admin_leagues_router, prefix="/api/v1")
app.include_router(teams_router, prefix="/api/v1")
app.include_router(roster_import_router, prefix="/api/v1")
app.include_router(games_router, prefix="/api/v1")
app.include_router(leaderboards_router, prefix="/api/v1")
app.include_router(players_router, prefix="/api/v1")
app.include_router(positions_router, prefix="/api/v1")
app.include_router(seasons_router, prefix="/api/v1")
app.include_router(schedule_import_router, prefix="/api/v1")
app.include_router(media_router, prefix="/api/v1")
app.include_router(reports_router, prefix="/api/v1")
app.include_router(exports_router, prefix="/api/v1")
app.include_router(standings_router, prefix="/api/v1")
app.include_router(invitations_router, prefix="/api/v1")
app.include_router(public_router, prefix="/api/v1")
app.include_router(life_router, prefix="/api/v1")  # 野球人生；LIFE_ENABLED 未開時全部 404
app.add_middleware(LifeNoStoreMiddleware)  # 只作用於 /api/v1/life：所有回應（含錯誤）加 private, no-store

# Local-disk media (STORAGE_BACKEND=local only; harmless no-op otherwise —
# nothing ever gets written there so the mount just serves an empty dir).
Path(settings.MEDIA_LOCAL_DIR).mkdir(parents=True, exist_ok=True)
app.mount("/media", StaticFiles(directory=settings.MEDIA_LOCAL_DIR), name="media")
