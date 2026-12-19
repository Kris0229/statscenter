"""Re-export all ORM models so `Base.metadata` sees every table.

Alembic env.py imports this package; adding a new model file → also add it here.
"""
from app.models.auth import RefreshToken
from app.models.game import BattingLine, Game, GameInning, GameLineup, GameTeamTotals, PitchingLine
from app.models.invitation import Invitation
from app.models.misc import AuditLog, Media, Report, ReportImage
from app.models.roster import Player, Position, Season, SeasonRoster, SeasonTeamDivision, Team
from app.models.tenancy import League, LeagueMembership, User

# 野球人生的表（BL05／BL10）。放最後，避免 app.life 的子模組與核心 model 循環 import。
from app.life.models import (  # noqa: E402
    LifeAudit,
    LifeBatch,
    LifeCharacter,
    LifeCharacterState,
    LifeEvent,
    LifeGameResult,
    LifeGameSource,
    LifeJob,
    LifeLeagueSettings,
    LifeRuleset,
)

__all__ = [
    "AuditLog",
    "BattingLine",
    "Game",
    "GameInning",
    "GameLineup",
    "GameTeamTotals",
    "Invitation",
    "League",
    "LeagueMembership",
    "LifeAudit",
    "LifeBatch",
    "LifeCharacter",
    "LifeCharacterState",
    "LifeEvent",
    "LifeGameResult",
    "LifeGameSource",
    "LifeJob",
    "LifeLeagueSettings",
    "LifeRuleset",
    "Media",
    "PitchingLine",
    "Player",
    "Position",
    "RefreshToken",
    "Report",
    "ReportImage",
    "Season",
    "SeasonRoster",
    "SeasonTeamDivision",
    "Team",
    "User",
]
