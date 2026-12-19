"""開關與本人身分判定（BL05，設計文件 §1.4、§2.2）。

- 判定順序（設計 §1.4，2026-12-19 補充）：先驗證登入（401），再擋 super_admin
  （403，即使全域關閉），最後才看全域開關 LIFE_ENABLED（關閉時 404）。
- 試辦名單 LIFE_PILOT_LEAGUE_IDS：不在名單內的聯盟視同關閉，admin 也不能開啟。
- 聯盟開關存在 life_league_settings；沒有設定列等同關閉。三層都通過才算開啟。
- 「本人」只從登入者推導：Principal.id + Principal.league_id 對應 players
  中 league_id、user_id 都相符的那一列。任何 life 路由都不接受用戶端傳入的
  player_id 或 user_id。
"""
from collections.abc import Mapping

from fastapi import Depends
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.deps import Principal, get_current_user
from app.core.config import get_settings
from app.core.errors import ApiError
from app.life.capabilities import DEFAULT_PILOT_CAPABILITIES, LeagueCapabilities
from app.life.models import (
    LifeLeagueSettings,
    LifeSeasonClosure,
)
from app.models import Player, Season, Team

NO_STORE = "private, no-store"


def get_life_principal(user: Principal = Depends(get_current_user)) -> Principal:
    """401 if not logged in (get_current_user), then 403 for super_admin,
    which has no league scope — regardless of the global switch."""
    if user.is_super_admin or user.league_id is None:
        raise ApiError(403, "super_admin has no league scope", "forbidden")
    return user


def require_life_enabled(_user: Principal = Depends(get_life_principal)) -> None:
    """Router-level gate, applied to every /life route after the two checks
    above: with the global switch off, a logged-in non-super_admin gets 404."""
    if not get_settings().LIFE_ENABLED:
        raise ApiError(404, "not found", "not_found")


def pilot_allowed(league_id: int) -> bool:
    return league_id in get_settings().life_pilot_league_ids


def league_life_on(settings: LifeLeagueSettings | None, league_id: int) -> bool:
    """League layer and pilot list both pass (global switch is checked by the router)."""
    return settings is not None and settings.enabled and pilot_allowed(league_id)


def advisory_xact_lock(db: Session, key: str) -> None:
    """Transaction-scoped PostgreSQL advisory lock on `key`; released at
    commit/rollback. Serialises first-write races (rulesets, settings row)."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": key})


def advisory_xact_lock_shared(db: Session, key: str) -> None:
    """Shared transaction-scoped advisory lock; concurrent shared callers proceed
    together while an exclusive `advisory_xact_lock` (e.g. season close) serialises cleanly."""
    db.execute(text("SELECT pg_advisory_xact_lock_shared(hashtextextended(:key, 0))"), {"key": key})


def require_life_admin(user: Principal = Depends(get_life_principal)) -> Principal:
    if user.role != "admin":
        raise ApiError(403, "insufficient permissions", "forbidden")
    return user


def not_found() -> ApiError:
    """The one 404 every /life route uses, so callers can't tell "switched off",
    "doesn't exist", "someone else's" and "other league" apart."""
    return ApiError(404, "not found", "not_found")


def require_league_life_on(db: Session, league_id: int) -> LifeLeagueSettings:
    """League switch and pilot list (the global switch is the router's job)."""
    settings = league_settings(db, league_id)
    if not league_life_on(settings, league_id):
        raise not_found()
    assert settings is not None
    return settings


def current_season(db: Session, league_id: int) -> Season | None:
    return resolve_season(db, league_id, None)


def check_can_create(db: Session, player: Player | None, season: Season | None) -> None:
    """設計 §6.2、§5：只能為本人的 active 球員（且球隊 active）在目前賽季建立角色。"""
    if player is None:
        raise ApiError(403, "尚未連結球員，請聯絡聯盟管理員", "player_unbound")
    team = db.get(Team, player.team_id)
    if player.status != "active" or team is None or team.status != "active":
        raise ApiError(403, "球員或所屬球隊不是在隊狀態，不能建立或繼續創角", "player_inactive")
    if season is None:
        raise ApiError(422, "聯盟目前沒有進行中的賽季，無法建立角色", "no_current_season")
    closed = (
        db.query(LifeSeasonClosure.id)
        .filter(
            LifeSeasonClosure.league_id == season.league_id,
            LifeSeasonClosure.season_id == season.id,
        )
        .first()
    )
    if closed is not None:
        raise ApiError(409, "本賽季已封季，無法建立或繼續創角", "season_closed")


def can_create(db: Session, player: Player | None, season: Season | None) -> bool:
    """check_can_create 會不會通過：給 GET /life/me 先告訴前端能否建立或繼續創角。"""
    try:
        check_can_create(db, player, season)
    except ApiError:
        return False
    return True


def league_settings(db: Session, league_id: int) -> LifeLeagueSettings | None:
    return db.get(LifeLeagueSettings, league_id)


def league_capabilities(settings: LifeLeagueSettings | None) -> LeagueCapabilities:
    """Pilot defaults merged with the league's stored overrides."""
    if settings is None or not settings.capabilities:
        return DEFAULT_PILOT_CAPABILITIES
    return LeagueCapabilities.from_mapping(settings.capabilities)


def capability_overrides(raw: Mapping[str, object]) -> dict[str, str]:
    """Validates a capabilities mapping and keeps only the entries that differ
    from the pilot defaults (what life_league_settings stores).

    Raises ValueError for an unknown key or value. (capabilities.py raises
    ValueError/TypeError; this wrapper folds both into ValueError.)
    """
    try:
        merged = LeagueCapabilities.from_mapping(raw)  # type: ignore[arg-type]
    except (ValueError, TypeError) as exc:
        raise ValueError(str(exc)) from exc
    defaults = DEFAULT_PILOT_CAPABILITIES.to_dict()
    return {k: v for k, v in merged.to_dict().items() if defaults[k] != v}


def bound_player(db: Session, user: Principal) -> Player | None:
    """The caller's own player in the token's league, if any (unique index
    on players (league_id, user_id) guarantees at most one)."""
    return (
        db.query(Player)
        .filter(Player.league_id == user.league_id, Player.user_id == user.id)
        .one_or_none()
    )


def resolve_season(db: Session, league_id: int, season_id: int | None) -> Season | None:
    """An explicit season must belong to the league (else 404, same as not
    existing). Omitted: the league's current season, or None if it has none."""
    if season_id is not None:
        season = db.get(Season, season_id)
        if season is None or season.league_id != league_id:
            raise ApiError(404, "season not found", "not_found")
        return season
    return (
        db.query(Season)
        .filter(Season.league_id == league_id, Season.is_current.is_(True))
        .order_by(Season.id.desc())
        .first()
    )


def check_character_scope(db: Session, *, league_id: int, season_id: int, player_id: int) -> None:
    """Design §2.1: a character's season and player must be in its league.
    Enforced in code at write time (BL06 creates characters through this)."""
    season = db.get(Season, season_id)
    player = db.get(Player, player_id)
    if season is None or season.league_id != league_id:
        raise ValueError("season is not in this league")
    if player is None or player.league_id != league_id:
        raise ValueError("player is not in this league")
