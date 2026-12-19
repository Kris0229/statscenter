"""/api/v1/life 路由（BL05，設計文件 §2.3、§2.4）。

所有路由依序：未登入 401 → super_admin 403 → 全域開關關閉 404（設計 §1.4）。
/api/v1/life 底下所有回應（含 401/403/404/405/422 錯誤）都由 LifeNoStoreMiddleware
加上 Cache-Control: private, no-store；共用的錯誤處理不變。路由都不接受 player_id／user_id：本人
只從 token 推導（access.bound_player）。
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from typing import Any

from fastapi import APIRouter, Depends, Header, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.deps import Principal
from app.core.errors import ApiError
from app.db.session import get_db
from app.life import creation
from app.life.admin import (
    M1_UNSUPPORTED_CAPABILITIES,
    latest_effective_ruleset,
    pending_changes,
    timezone_locked_for_update,
)
from app.life.admin import router as admin_router
from app.life.access import (
    NO_STORE,
    advisory_xact_lock,
    advisory_xact_lock_shared,
    bound_player,
    can_create,
    capability_overrides,
    check_can_create,
    check_character_scope,
    current_season,
    get_life_principal,
    league_capabilities,
    league_life_on,
    league_settings,
    not_found,
    pilot_allowed,
    require_league_life_on,
    require_life_admin,
    require_life_enabled,
    resolve_season,
)
from app.life.cards import get_me_card_summary
from app.life.cards import router as cards_router
from app.life.challenges import get_me_challenge_and_milestone_summary
from app.life.challenges import router as challenges_router
from app.life.summaries import router as summaries_router
from app.life.models import LifeAudit, LifeCharacter, LifeLeagueSettings
from app.life.schemas import (
    AllocationIn,
    ConfirmIn,
    ConfirmOut,
    CreateCharacterIn,
    DraftOut,
    DraftPlacementOut,
    LeagueSettingsIn,
    LeagueSettingsOut,
    LeagueSettingsPutOut,
    MeBoundOut,
    MeCharacterOut,
    MeDisabledOut,
    MePlayerOut,
    MeSeasonOut,
    MeUnboundOut,
    RollIn,
)
from app.models import Player, Team

LIFE_PATH = "/api/v1/life"

router = APIRouter(prefix="/life", tags=["life"], dependencies=[Depends(require_life_enabled)])


class LifeNoStoreMiddleware:
    """Pure ASGI middleware: every response under /api/v1/life — success or
    error, including ones produced by the shared exception handlers or by
    routing (404/405) — gets Cache-Control: private, no-store. Other paths
    pass through untouched."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "") if scope["type"] == "http" else ""
        if path != LIFE_PATH and not path.startswith(LIFE_PATH + "/"):
            await self.app(scope, receive, send)
            return

        async def send_no_store(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = NO_STORE
            await send(message)

        await self.app(scope, receive, send_no_store)


@router.get("/me", response_model=None)
def get_me(
    season_id: int | None = Query(None),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_life_principal),
) -> dict:
    league_id = user.league_id
    assert league_id is not None  # get_life_principal guarantees it
    settings = league_settings(db, league_id)
    if not league_life_on(settings, league_id):  # no row, disabled, or not in the pilot list
        return MeDisabledOut().model_dump()

    player = bound_player(db, user)
    if player is None:
        return MeUnboundOut().model_dump()

    season = resolve_season(db, league_id, season_id)
    character = None
    if season is not None:
        character = (
            db.query(LifeCharacter)
            .filter(
                LifeCharacter.league_id == league_id,
                LifeCharacter.season_id == season.id,
                LifeCharacter.player_id == player.id,
            )
            .one_or_none()
        )
    team = db.get(Team, player.team_id) if player.team_id is not None else None
    latest_card, unread_count = get_me_card_summary(db, character=character, settings=settings)
    active_challenge, next_milestone = get_me_challenge_and_milestone_summary(
        db, character=character, settings=settings
    )
    out = MeBoundOut(
        player=MePlayerOut(
            id=player.id, name=player.name, team_name=team.name if team else None,
            can_create=can_create(db, player, current_season(db, league_id)),
        ),
        season=MeSeasonOut(id=season.id, name=season.name, year=season.year) if season else None,
        character=_character_out(character) if character else None,
        capabilities=league_capabilities(settings).to_dict(),
        latest_card=latest_card,
        unread_count=unread_count,
        active_challenge=active_challenge,
        next_milestone=next_milestone,
    )
    return out.model_dump(mode="json")


def _settings_out(league_id: int, settings: LifeLeagueSettings | None) -> LeagueSettingsOut:
    return LeagueSettingsOut(
        league_id=league_id,
        enabled=bool(settings and settings.enabled),
        timezone=settings.timezone if settings else "Asia/Taipei",
        capabilities=league_capabilities(settings).to_dict(),
        capability_overrides=dict(settings.capabilities) if settings else {},
        pilot_allowed=pilot_allowed(league_id),
        updated_at=settings.updated_at if settings else None,
        updated_by=settings.updated_by if settings else None,
    )


def _snapshot(settings: LifeLeagueSettings | None) -> dict:
    if settings is None:
        return {"enabled": False, "timezone": "Asia/Taipei", "capabilities": {}}
    return {"enabled": settings.enabled, "timezone": settings.timezone, "capabilities": dict(settings.capabilities)}


@router.get("/admin/settings", response_model=LeagueSettingsOut)
def get_admin_settings(
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_life_admin),
) -> LeagueSettingsOut:
    assert admin.league_id is not None
    return _settings_out(admin.league_id, league_settings(db, admin.league_id))


@router.put("/admin/settings", response_model=LeagueSettingsPutOut)
def put_admin_settings(
    body: LeagueSettingsIn,
    db: Session = Depends(get_db),
    admin: Principal = Depends(require_life_admin),
) -> LeagueSettingsPutOut:
    league_id = admin.league_id
    assert league_id is not None

    if body.timezone is not None:
        try:
            ZoneInfo(body.timezone)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ApiError(422, f"unknown timezone {body.timezone!r}", "invalid_input") from exc
    overrides = None
    if body.capabilities is not None:
        try:
            overrides = capability_overrides(body.capabilities)
        except ValueError as exc:
            raise ApiError(422, str(exc), "invalid_input") from exc
        # BL15：M1 尚未支援的開關不接受設為 complete（審查 1 獨立判斷 d）
        unsupported = sorted(k for k in M1_UNSUPPORTED_CAPABILITIES if body.capabilities.get(k) == "complete")
        if unsupported:
            raise ApiError(
                422, f"M1 尚未支援這些開關，不能設為 complete：{', '.join(unsupported)}", "capability_unsupported",
            )

    if body.enabled is True and not pilot_allowed(league_id):
        raise ApiError(403, "this league is not approved for the Baseball Life pilot", "forbidden")

    # Serialise concurrent PUTs for this league (the first one inserts the
    # row), then read the row fresh so `before` reflects any committed write.
    advisory_xact_lock(db, f"life_league_settings:{league_id}")
    settings = (
        db.query(LifeLeagueSettings)
        .filter(LifeLeagueSettings.league_id == league_id)
        .populate_existing()
        .one_or_none()
    )
    before = _snapshot(settings)
    # BL15（設計 §11.7）：聯盟一旦有規則集版本，時區就不可再改；送相同的時區不算修改。
    if body.timezone is not None and body.timezone != before["timezone"] and timezone_locked_for_update(db, league_id):
        raise ApiError(
            409, "這個聯盟已有規則版本，時區會影響版本歸屬與創角當天的判定，不能再修改", "timezone_locked",
        )
    after = dict(before)
    if body.enabled is not None:
        after["enabled"] = body.enabled
    if body.timezone is not None:
        after["timezone"] = body.timezone
    if overrides is not None:
        after["capabilities"] = overrides

    if after != before:
        if settings is None:
            settings = LifeLeagueSettings(league_id=league_id)
            db.add(settings)
        settings.enabled = after["enabled"]
        settings.timezone = after["timezone"]
        settings.capabilities = after["capabilities"]
        settings.updated_at = datetime.now(timezone.utc)
        settings.updated_by = admin.id
        db.add(LifeAudit(
            league_id=league_id, actor_id=admin.id, entity="life_league_settings", entity_id=league_id,
            action="update_settings", before=before, after=after,
        ))
        db.commit()
        db.refresh(settings)
    # BL15（設計 §10.5）：儲存不會建立版本，回應直接說明是否「已儲存但尚未生效」。
    changes = pending_changes(settings, latest_effective_ruleset(db, league_id))
    return LeagueSettingsPutOut(
        **_settings_out(league_id, settings).model_dump(), settings_pending=bool(changes), pending_changes=changes,
    )


# --- 創角（BL06，設計 §6） ---------------------------------------------------------
#
# 寫入都先鎖角色列（SELECT … FOR UPDATE）；建立草稿用交易級鎖加唯一鍵。
# 每次成功變更 version + 1；version 不符回 409 並帶目前草稿。重送靠操作本身
# 的性質判斷（設計 §6.3），不另建冪等表。

_MAX_ID = 2**63 - 1
_MAX_IDEMPOTENCY_KEY = 200


def _draft_out(character: LifeCharacter) -> DraftOut:
    state = creation.read_log(character.roll_log)
    origin = character.origin_code if character.origin_code in set(creation.OriginCode) else None
    dice = state.dice
    totals = creation.dice_totals(dice, state.allocation) if dice else {}
    preview = creation.preview(creation.OriginCode(origin) if origin else None, dice, state.allocation)
    return DraftOut(
        origin_code=character.origin_code,
        lineage_code=character.lineage_code,
        locked=state.rolled,
        dice=dice,
        rerolls_remaining=state.rerolls_remaining,
        allocation=[DraftPlacementOut(die=p.die, attribute=p.attribute.value) for p in state.allocation],
        dice_totals={code.value: totals.get(code, 0) for code in creation.ALL_ATTRIBUTES},
        preview=preview,
        total=sum(preview.values()),
        can_confirm=creation.is_complete(dice, state.allocation),
    )


def _character_out(character: LifeCharacter) -> MeCharacterOut:
    out = MeCharacterOut.model_validate(character)
    if character.status == "draft":
        out.draft = _draft_out(character)
    elif character.status == "active" and all(
        code.value in (character.initial_attributes or {}) for code in creation.ALL_ATTRIBUTES
    ):
        attrs = _initial_attrs(character)
        out.total = sum(attrs.values())
        out.top_attributes = creation.top_two(attrs)
    return out


def _initial_attrs(character: LifeCharacter) -> dict[str, int]:
    return {code.value: int(character.initial_attributes[code.value]) for code in creation.ALL_ATTRIBUTES}


def _character_json(character: LifeCharacter) -> dict[str, Any]:
    return _character_out(character).model_dump(mode="json")


def _conflict(code: str, message: str, character: LifeCharacter) -> JSONResponse:
    """409 with the caller's current character, so the client can re-sync."""
    return JSONResponse(
        status_code=409,
        content={"detail": message, "code": code, "character": _character_json(character)},
    )


def _locked(character: LifeCharacter) -> JSONResponse:
    return _conflict("character_locked", "角色已確認，本季不可再更改", character)


def _stale(character: LifeCharacter) -> JSONResponse:
    return _conflict("version_conflict", "草稿已在其他地方更新，請重新讀取後再操作", character)


def _bump(character: LifeCharacter, now: datetime) -> None:
    character.version += 1
    character.updated_at = now


def owned_character(
    character_id: str,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_life_principal),
) -> LifeCharacter:
    """The caller's own character, row-locked for this transaction. Missing,
    someone else's, another league's, malformed id or league switched off:
    all the same 404."""
    league_id = user.league_id
    assert league_id is not None
    require_league_life_on(db, league_id)
    if not (character_id.isascii() and character_id.isdigit()) or not 1 <= int(character_id) <= _MAX_ID:
        raise not_found()
    player = bound_player(db, user)
    if player is None:
        raise not_found()
    character = (
        db.query(LifeCharacter)
        .filter(
            LifeCharacter.id == int(character_id),
            LifeCharacter.league_id == league_id,
            LifeCharacter.player_id == player.id,
        )
        .with_for_update()
        .populate_existing()
        .one_or_none()
    )
    if character is None:
        raise not_found()
    return character


def life_league_id(
    db: Session = Depends(get_db),
    user: Principal = Depends(get_life_principal),
) -> int:
    """The caller's league, with its league switch and pilot list checked as a
    dependency: switched off is 404 before the request body is even looked at."""
    league_id = user.league_id
    assert league_id is not None
    require_league_life_on(db, league_id)
    return league_id


def _check_still_creatable(db: Session, character: LifeCharacter) -> None:
    """Before changing a draft: the same conditions as creating it (player and
    team active, the draft's season is the current season)."""
    season = current_season(db, character.league_id)
    check_can_create(db, db.get(Player, character.player_id), season)
    assert season is not None
    if season.id != character.season_id:
        raise ApiError(422, "這份草稿不屬於目前賽季，無法繼續", "season_not_current")


@router.post("/characters", response_model=None)
def create_character(
    body: CreateCharacterIn,
    response: Response,
    league_id: int = Depends(life_league_id),
    db: Session = Depends(get_db),
    user: Principal = Depends(get_life_principal),
) -> Any:
    player = bound_player(db, user)
    season = current_season(db, league_id)
    check_can_create(db, player, season)
    assert player is not None and season is not None

    # 與並發封季（exclusive advisory_xact_lock）串行：多玩家同時創角共享鎖互不阻塞
    advisory_xact_lock_shared(db, f"life_season_close:{league_id}:{season.id}")
    check_can_create(db, player, season)

    # Same player, same season: serialise the "is there a draft yet?" check.
    advisory_xact_lock(db, f"life_characters:{league_id}:{season.id}:{player.id}")
    character = (
        db.query(LifeCharacter)
        .filter(
            LifeCharacter.league_id == league_id,
            LifeCharacter.season_id == season.id,
            LifeCharacter.player_id == player.id,
        )
        .with_for_update()
        .populate_existing()
        .one_or_none()
    )
    origin, lineage = body.origin_code.value, body.lineage_code.value
    if character is None:
        check_character_scope(db, league_id=league_id, season_id=season.id, player_id=player.id)
        character = LifeCharacter(
            league_id=league_id, season_id=season.id, player_id=player.id, status="draft", version=1,
            origin_code=origin, lineage_code=lineage, roll_log=creation.empty_log(),
        )
        db.add(character)
        db.commit()
        db.refresh(character)
        response.status_code = 201
        return _character_json(character)

    if character.status != "draft":
        return _locked(character)
    if (character.origin_code, character.lineage_code) == (origin, lineage):
        return _character_json(character)  # resend: the same draft
    if creation.read_log(character.roll_log).rolled:
        return _conflict("origin_locked", "已經擲骰，出身與流派已鎖定", character)
    character.origin_code, character.lineage_code = origin, lineage
    _bump(character, datetime.now(timezone.utc))
    db.commit()
    db.refresh(character)
    return _character_json(character)


@router.post("/characters/{character_id}/rolls", response_model=None)
def roll_dice(
    body: RollIn,
    character: LifeCharacter = Depends(owned_character),
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> Any:
    if body.reroll and (idempotency_key is None or not idempotency_key.strip()):
        raise ApiError(422, "重擲必須帶 Idempotency-Key 標頭", "idempotency_key_required")
    if idempotency_key is not None and len(idempotency_key) > _MAX_IDEMPOTENCY_KEY:
        raise ApiError(422, f"Idempotency-Key 最長 {_MAX_IDEMPOTENCY_KEY} 字元", "invalid_idempotency_key")
    if character.status != "draft":
        return _locked(character)
    state = creation.read_log(character.roll_log)

    if not body.reroll:
        if state.rolled:
            return _character_json(character)  # first roll already made: never draw again
    else:
        if not state.rolled:
            raise ApiError(422, "還沒有第一組骰子，不能重擲", "not_rolled")
        if len(state.rolls) >= creation.MAX_ROLL_SETS:
            if state.reroll_key == idempotency_key:
                return _character_json(character)  # resend of the reroll that happened
            return _conflict("reroll_used", "重擲機會已經用完", character)

    if body.version != character.version:
        return _stale(character)
    _check_still_creatable(db, character)
    now = datetime.now(timezone.utc)
    character.roll_log = creation.with_roll(
        character.roll_log, creation.roll_set(), now, reroll_key=idempotency_key if body.reroll else None,
    )
    _bump(character, now)
    db.commit()
    db.refresh(character)
    return _character_json(character)


@router.put("/characters/{character_id}/allocation", response_model=None)
def put_allocation(
    body: AllocationIn,
    character: LifeCharacter = Depends(owned_character),
    db: Session = Depends(get_db),
) -> Any:
    if character.status != "draft":
        return _locked(character)
    state = creation.read_log(character.roll_log)
    if not state.rolled:
        raise ApiError(422, "還沒有擲骰，不能配點", "not_rolled")
    requested = sorted((item.die, item.attribute) for item in body.allocation)
    if requested == [(p.die, p.attribute.value) for p in state.allocation]:
        return _character_json(character)  # same content as now (even with an old version)
    if body.version != character.version:
        return _stale(character)
    try:
        placements = creation.parse_allocation(state.dice or [], requested)
    except creation.AllocationError as exc:
        raise ApiError(422, exc.message, exc.code) from exc
    _check_still_creatable(db, character)
    character.roll_log = creation.with_allocation(character.roll_log, placements)
    _bump(character, datetime.now(timezone.utc))
    db.commit()
    db.refresh(character)
    return _character_json(character)


def _confirm_out(character: LifeCharacter) -> dict[str, Any]:
    attrs = _initial_attrs(character)
    assert character.activated_at is not None
    return ConfirmOut(
        character=_character_out(character),
        initial_attributes=attrs,
        total=sum(attrs.values()),
        top_attributes=creation.top_two(attrs),
        activated_at=character.activated_at,
    ).model_dump(mode="json")


@router.post("/characters/{character_id}/confirm", response_model=None)
def confirm_character(
    body: ConfirmIn,
    character: LifeCharacter = Depends(owned_character),
    db: Session = Depends(get_db),
) -> Any:
    if character.status == "active":
        return _confirm_out(character)  # repeated confirm: the same character
    if character.status != "draft":
        return _locked(character)
    if body.version != character.version:
        return _stale(character)
    state = creation.read_log(character.roll_log)
    if not creation.is_complete(state.dice, state.allocation):
        raise ApiError(422, "五顆骰子都配完才能確認", "allocation_incomplete")
    _check_still_creatable(db, character)
    now = datetime.now(timezone.utc)
    character.initial_attributes = creation.preview(
        creation.OriginCode(character.origin_code), state.dice, state.allocation,
    )
    character.status = "active"
    character.activated_at = now
    character.roll_log = creation.with_confirmation(character.roll_log, now)
    _bump(character, now)
    db.commit()
    db.refresh(character)
    return _confirm_out(character)


# BL11a 賽後卡片與個人偏好子路由（設計 §8）
router.include_router(cards_router)
router.include_router(challenges_router)  # BL13a 挑戰與徽章（設計 §11.5）
router.include_router(summaries_router)  # BL14a 歷代角色與年度球探報告（設計 §12.5）
router.include_router(admin_router)  # BL15 管理端點（設計 §10）
