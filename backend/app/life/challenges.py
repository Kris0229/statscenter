"""野球人生里程碑、挑戰與徽章本人端點（BL13a，設計文件 §11.5）。

三條端點（掛於 /api/v1/life 底下，繼承 401 → super_admin 403 → 全域開關 404 與 no-store）：
- GET /characters/{character_id}/challenge  目前挑戰狀態、可選目標清單與近期結果
- PUT /characters/{character_id}/challenge  選擇、改選或略過挑戰（Idempotency-Key、不遞增角色 version）
- GET /characters/{character_id}/badges     收藏室有效徽章與四種季里程碑進度

並提供 get_me_challenge_and_milestone_summary() 給 GET /life/me 填入 active_challenge 與 next_milestone。
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, Header
from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, aliased

from app.core.errors import ApiError
from app.db.session import get_db
from app.life.access import league_capabilities, not_found
from app.life.capabilities import CapabilityState, LeagueCapabilities
from app.life.cards import (
    _apply_local_lock_timeout,
    _busy_response,
    _is_lock_timeout_error,
    _owned_character_readonly,
    _pref_conflict,
)
from app.life.challenge_engine import (
    ChallengeStatus,
    evaluate_target_availability,
    has_reliable_challenge_time,
)
from app.life.milestones import (
    MILESTONE_TARGETS,
    MilestoneCode,
    MilestoneProgress,
    pick_next_milestone,
    season_scope_key,
)
from app.life.models import (
    LifeBadge,
    LifeChallengeChoice,
    LifeChallengeResult,
    LifeCharacter,
    LifeGameResult,
    LifeLeagueSettings,
    LifeRuleset,
)
from app.life.rulesets import list_ruleset_versions
from app.life.schemas_challenges import (
    BadgeItemOut,
    BadgesOut,
    ChallengeCurrentOut,
    ChallengeHistoryItemOut,
    ChallengeStateOut,
    MeChallengeSummaryOut,
    MilestoneProgressOut,
    PutChallengeIn,
    PutChallengeOut,
    TargetAvailabilityOut,
    WaitingGameOut,
)
from app.models.game import Game
from app.models.roster import Team

router = APIRouter()

_MAX_IDEMPOTENCY_KEY = 128
_RECENT_RESULTS_LIMIT = 20
_OPEN_CHALLENGE_STATUSES = frozenset(
    {
        ChallengeStatus.SELECTED.value,
        ChallengeStatus.WAITING_PREVIOUS.value,
        ChallengeStatus.PERSONAL_GOAL_ONLY.value,
    }
)
_SETTLED_CHALLENGE_STATUSES = frozenset(
    {
        ChallengeStatus.ACHIEVED.value,
        ChallengeStatus.NOT_ACHIEVED.value,
    }
)
_MILESTONE_CODE_SET = frozenset(m.value for m in MilestoneCode)


def _waiting_game_from_result(
    db: Session,
    *,
    league_id: int,
    res: LifeChallengeResult | None,
) -> WaitingGameOut | None:
    """依結算寫入的實際阻擋場次（waiting_game_id / waiting_opponent_team_id）組出 WaitingGameOut。"""
    if res is None or res.status != ChallengeStatus.WAITING_PREVIOUS.value or res.waiting_game_id is None:
        return None
    row = db.execute(
        select(Game.id, Game.game_date, Team.name)
        .outerjoin(
            Team,
            (Team.id == res.waiting_opponent_team_id) & (Team.league_id == league_id),
        )
        .where(Game.id == res.waiting_game_id, Game.league_id == league_id)
    ).first()
    if row is None:
        return None
    gid, gdate, opp_name = row
    return WaitingGameOut(
        game_id=int(gid),
        game_date=gdate.isoformat(),
        opponent=str(opp_name) if opp_name is not None else None,
    )


def _effective_current_capabilities(
    db: Session,
    *,
    league_id: int,
    settings: LifeLeagueSettings | None,
    versions: list[LifeRuleset] | None = None,
) -> LeagueCapabilities:
    """回傳目前最新已生效規則集的能力開關；若尚無規則集版本則退回聯盟目前設定。"""
    rs_list = list_ruleset_versions(db, league_id) if versions is None else versions
    now = datetime.now(timezone.utc)
    active_rs: LifeRuleset | None = None
    for rs in reversed(rs_list):
        if rs.effective_at <= now:
            active_rs = rs
            break
    if active_rs is not None:
        return LeagueCapabilities.from_mapping(active_rs.capabilities)
    return league_capabilities(settings)


def _derive_live_choice_states(
    choices_desc: list[LifeChallengeChoice],
    results_by_choice_id: dict[int, LifeChallengeResult],
    *,
    personal_goal_only: bool,
) -> list[tuple[LifeChallengeChoice, str, str | None, int | None]]:
    """依選擇歷程（新到舊）與已寫入的推導結果，回傳每筆選擇的即時 (choice, status, reason, game_id)。

    若玩家在 worker 尚未重播前改選或略過，舊的未結算選擇在讀取端即標示為 superseded，
    避免同時出現兩筆進行中挑戰。
    """
    derived: list[tuple[LifeChallengeChoice, str, str | None, int | None]] = []
    for idx, ch in enumerate(choices_desc):
        newer = choices_desc[idx - 1] if idx > 0 else None
        res = results_by_choice_id.get(ch.id)
        if res is not None:
            status = res.status
            reason = res.reason_code
            gid = res.game_id
            if newer is not None and status in _OPEN_CHALLENGE_STATUSES:
                status = ChallengeStatus.SUPERSEDED.value
                reason = "replaced_by_new_choice" if newer.target_code is not None else "skipped_by_player"
                gid = None
            derived.append((ch, status, reason, gid))
        else:
            if ch.target_code is None:
                derived.append((ch, ChallengeStatus.SUPERSEDED.value, "skipped", None))
            elif newer is not None:
                reason = "replaced_by_new_choice" if newer.target_code is not None else "skipped_by_player"
                derived.append((ch, ChallengeStatus.SUPERSEDED.value, reason, None))
            elif personal_goal_only:
                derived.append((ch, ChallengeStatus.PERSONAL_GOAL_ONLY.value, "unreliable_game_time", None))
            else:
                derived.append((ch, ChallengeStatus.SELECTED.value, None, None))
    return derived


def _compute_milestone_progress_items(
    db: Session,
    *,
    character: LifeCharacter,
    settings: LifeLeagueSettings | None,
    active_badges: list[tuple[LifeBadge, Any]],
    versions: list[LifeRuleset] | None = None,
) -> list[MilestoneProgress]:
    """依本季已結算 ready 卡片、各自規則版本與有效徽章計算四種季里程碑進度（§11.3）。"""
    rs_list = list_ruleset_versions(db, character.league_id) if versions is None else versions
    caps_by_rs_id = {rs.id: LeagueCapabilities.from_mapping(rs.capabilities) for rs in rs_list}
    current_caps = _effective_current_capabilities(
        db, league_id=character.league_id, settings=settings, versions=rs_list
    )

    ready_rows = db.execute(
        select(
            LifeGameResult.game_id,
            LifeGameResult.ruleset_id,
            LifeGameResult.stat_snapshot,
            Game.game_date,
        )
        .join(Game, Game.id == LifeGameResult.game_id)
        .where(
            LifeGameResult.league_id == character.league_id,
            LifeGameResult.character_id == character.id,
            LifeGameResult.state == "ready",
            Game.league_id == character.league_id,
            Game.season_id == character.season_id,
            Game.status == "final",
            LifeGameResult.data_version >= Game.data_version,
        )
    ).all()

    total_hits = 0
    total_so = 0
    total_games = 0
    any_hit_obs = False
    any_so_obs = False

    for _gid, rs_id, snap, _gdate in ready_rows:
        if not isinstance(snap, dict):
            continue
        caps = caps_by_rs_id.get(rs_id, current_caps) if rs_id is not None else current_caps
        bat = snap.get("batting") if isinstance(snap.get("batting"), dict) else {}
        pit = snap.get("pitching") if isinstance(snap.get("pitching"), dict) else {}

        if caps.batting_core is CapabilityState.COMPLETE:
            any_hit_obs = True
            total_hits += int(bat.get("h", 0))
        if caps.pitching_core is CapabilityState.COMPLETE:
            any_so_obs = True
            total_so += int(pit.get("so", 0))
        if str(snap.get("appearance_status", "unknown")) == "appeared":
            total_games += 1

    hit_observable = any_hit_obs or (current_caps.batting_core is CapabilityState.COMPLETE)
    so_observable = any_so_obs or (current_caps.pitching_core is CapabilityState.COMPLETE)

    s_scope = season_scope_key(character.season_id)
    awarded_by_code: dict[str, tuple[int, Any]] = {}
    for badge, gdate in active_badges:
        if badge.scope_key == s_scope and badge.badge_code in _MILESTONE_CODE_SET:
            awarded_by_code[badge.badge_code] = (badge.game_id, gdate)

    totals_and_obs: dict[MilestoneCode, tuple[int, bool]] = {
        MilestoneCode.SEASON_FIRST_HIT: (total_hits, hit_observable),
        MilestoneCode.SEASON_HITS_20: (total_hits, hit_observable),
        MilestoneCode.SEASON_FIRST_SO: (total_so, so_observable),
        MilestoneCode.SEASON_GAMES_10: (total_games, True),
    }

    milestone_targets = dict(MILESTONE_TARGETS)
    progress_list: list[MilestoneProgress] = []
    for m_code in (
        MilestoneCode.SEASON_FIRST_HIT,
        MilestoneCode.SEASON_HITS_20,
        MilestoneCode.SEASON_FIRST_SO,
        MilestoneCode.SEASON_GAMES_10,
    ):
        target = milestone_targets[m_code]
        current_val, is_obs = totals_and_obs[m_code]
        awarded = awarded_by_code.get(m_code.value)
        if not is_obs and awarded is None:
            progress_list.append(
                MilestoneProgress(
                    code=m_code,
                    current=None,
                    target=target,
                    remaining=None,
                    achieved=False,
                    game_id=None,
                    game_date=None,
                    observable=False,
                    reason_code="league_not_recorded",
                )
            )
        else:
            achieved = awarded is not None
            gid = awarded[0] if awarded is not None else None
            gdate = awarded[1] if awarded is not None else None
            remaining = 0 if achieved else max(0, target - current_val)
            progress_list.append(
                MilestoneProgress(
                    code=m_code,
                    current=current_val,
                    target=target,
                    remaining=remaining,
                    achieved=achieved,
                    game_id=gid,
                    game_date=gdate,
                    observable=True,
                    reason_code=None,
                )
            )
    return progress_list


def _milestone_to_out(item: MilestoneProgress) -> MilestoneProgressOut:
    return MilestoneProgressOut(
        code=item.code.value,
        current=item.current,
        target=item.target,
        remaining=item.remaining,
        achieved=item.achieved,
        game_id=item.game_id,
        game_date=item.game_date.isoformat() if item.game_date is not None else None,
        observable=item.observable,
        reason_code=item.reason_code,
    )


def _load_active_badges(
    db: Session,
    *,
    character: LifeCharacter,
) -> list[tuple[LifeBadge, Any]]:
    rows = db.execute(
        select(LifeBadge, Game.game_date)
        .outerjoin(
            Game,
            (Game.id == LifeBadge.game_id) & (Game.league_id == LifeBadge.league_id),
        )
        .where(
            LifeBadge.league_id == character.league_id,
            LifeBadge.character_id == character.id,
            LifeBadge.superseded_at.is_(None),
        )
        .order_by(Game.game_date.asc().nulls_last(), LifeBadge.game_id.asc(), LifeBadge.id.asc())
    ).all()
    return [(b, gd) for b, gd in rows]


# ---------------------------------------------------------------------------
# 供 GET /life/me 使用的摘要（設計文件 §11.5）
# ---------------------------------------------------------------------------

def get_me_challenge_and_milestone_summary(
    db: Session,
    *,
    character: LifeCharacter | None,
    settings: LifeLeagueSettings | None,
) -> tuple[MeChallengeSummaryOut | None, MilestoneProgressOut | None]:
    """回傳 (active_challenge, next_milestone)；無角色或草稿時皆為 None。"""
    if character is None or character.status == "draft":
        return None, None

    versions = list_ruleset_versions(db, character.league_id)
    current_caps = _effective_current_capabilities(
        db, league_id=character.league_id, settings=settings, versions=versions
    )
    personal_goal_only = not has_reliable_challenge_time(current_caps)

    active_challenge: MeChallengeSummaryOut | None = None
    if character.status == "active":
        latest_choice = db.execute(
            select(LifeChallengeChoice)
            .where(
                LifeChallengeChoice.league_id == character.league_id,
                LifeChallengeChoice.character_id == character.id,
            )
            .order_by(LifeChallengeChoice.selected_at.desc(), LifeChallengeChoice.id.desc())
            .limit(1)
        ).scalar_one_or_none()

        if latest_choice is not None and latest_choice.target_code is not None:
            latest_res = db.execute(
                select(LifeChallengeResult).where(
                    LifeChallengeResult.league_id == character.league_id,
                    LifeChallengeResult.choice_id == latest_choice.id,
                )
            ).scalar_one_or_none()
            if latest_res is not None:
                status = latest_res.status
                reason = latest_res.reason_code
            elif personal_goal_only:
                status = ChallengeStatus.PERSONAL_GOAL_ONLY.value
                reason = "unreliable_game_time"
            else:
                status = ChallengeStatus.SELECTED.value
                reason = None
            if status in _OPEN_CHALLENGE_STATUSES:
                waiting_game = (
                    _waiting_game_from_result(db, league_id=character.league_id, res=latest_res)
                    if status == ChallengeStatus.WAITING_PREVIOUS.value
                    else None
                )
                active_challenge = MeChallengeSummaryOut(
                    choice_id=latest_choice.id,
                    target_code=latest_choice.target_code,  # type: ignore[arg-type]
                    status=status,  # type: ignore[arg-type]
                    reason_code=reason,
                    selected_at=latest_choice.selected_at,
                    waiting_game=waiting_game,
                )

    active_badges = _load_active_badges(db, character=character)
    milestones = _compute_milestone_progress_items(
        db,
        character=character,
        settings=settings,
        active_badges=active_badges,
        versions=versions,
    )
    next_ms = pick_next_milestone(milestones)
    return active_challenge, (_milestone_to_out(next_ms) if next_ms is not None else None)


# ---------------------------------------------------------------------------
# 端點 1：GET /life/characters/{character_id}/challenge
# ---------------------------------------------------------------------------

@router.get("/characters/{character_id}/challenge", response_model=ChallengeStateOut)
def get_character_challenge(
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> ChallengeStateOut:
    """回傳目前挑戰狀態、本聯盟可選目標清單與近期挑戰結果。"""
    character, settings = ctx
    league_id = character.league_id
    versions = list_ruleset_versions(db, league_id)
    current_caps = _effective_current_capabilities(
        db, league_id=league_id, settings=settings, versions=versions
    )
    personal_goal_only = not has_reliable_challenge_time(current_caps)
    personal_goal_reason = "unreliable_game_time" if personal_goal_only else None
    avail_targets = [
        TargetAvailabilityOut(
            target_code=t.target_code.value,  # type: ignore[arg-type]
            can_auto_judge=t.can_auto_judge,
            reason_code=t.reason_code,
        )
        for t in evaluate_target_availability(current_caps)
    ]

    if character.status == "draft":
        return ChallengeStateOut(
            character_id=character.id,
            character_status=character.status,
            personal_goal_only=personal_goal_only,
            personal_goal_reason=personal_goal_reason,
            current=None,
            last_result=None,
            available_targets=avail_targets,
            recent_results=[],
        )

    choices_desc = list(
        db.execute(
            select(LifeChallengeChoice)
            .where(
                LifeChallengeChoice.league_id == league_id,
                LifeChallengeChoice.character_id == character.id,
            )
            .order_by(LifeChallengeChoice.selected_at.desc(), LifeChallengeChoice.id.desc())
            .limit(_RECENT_RESULTS_LIMIT + 1)
        )
        .scalars()
        .all()
    )
    choice_ids = [c.id for c in choices_desc]
    results_by_choice_id: dict[int, LifeChallengeResult] = {}
    game_dates_by_id: dict[int, str] = {}
    waiting_by_choice_id: dict[int, WaitingGameOut] = {}
    if choice_ids:
        wait_game = aliased(Game, name="bl14_wait_game")
        wait_opp = aliased(Team, name="bl14_wait_opp")
        res_rows = db.execute(
            select(
                LifeChallengeResult,
                Game.game_date,
                wait_game.id,
                wait_game.game_date,
                wait_opp.name,
            )
            .outerjoin(
                Game,
                (Game.id == LifeChallengeResult.game_id) & (Game.league_id == league_id),
            )
            .outerjoin(
                wait_game,
                (wait_game.id == LifeChallengeResult.waiting_game_id) & (wait_game.league_id == league_id),
            )
            .outerjoin(
                wait_opp,
                (wait_opp.id == LifeChallengeResult.waiting_opponent_team_id) & (wait_opp.league_id == league_id),
            )
            .where(
                LifeChallengeResult.league_id == league_id,
                LifeChallengeResult.choice_id.in_(choice_ids),
            )
        ).all()
        for res_obj, gdate, w_gid, w_gdate, w_opp_name in res_rows:
            results_by_choice_id[res_obj.choice_id] = res_obj
            if res_obj.game_id is not None and gdate is not None:
                game_dates_by_id[res_obj.game_id] = gdate.isoformat()
            if (
                res_obj.status == ChallengeStatus.WAITING_PREVIOUS.value
                and w_gid is not None
                and w_gdate is not None
            ):
                waiting_by_choice_id[res_obj.choice_id] = WaitingGameOut(
                    game_id=int(w_gid),
                    game_date=w_gdate.isoformat(),
                    opponent=str(w_opp_name) if w_opp_name is not None else None,
                )

    live_rows = _derive_live_choice_states(
        choices_desc,
        results_by_choice_id,
        personal_goal_only=personal_goal_only,
    )

    current_out: ChallengeCurrentOut | None = None
    recent_out: list[ChallengeHistoryItemOut] = []
    for idx, (ch, status, reason, gid) in enumerate(live_rows):
        if (
            idx == 0
            and character.status == "active"
            and ch.target_code is not None
            and status in _OPEN_CHALLENGE_STATUSES
        ):
            waiting_game = (
                waiting_by_choice_id.get(ch.id)
                if status == ChallengeStatus.WAITING_PREVIOUS.value
                else None
            )
            current_out = ChallengeCurrentOut(
                choice_id=ch.id,
                target_code=ch.target_code,  # type: ignore[arg-type]
                status=status,  # type: ignore[arg-type]
                reason_code=reason,
                selected_at=ch.selected_at,
                effective_after=ch.selected_at,
                game_id=gid,
                waiting_game=waiting_game,
            )
            continue
        if len(recent_out) < _RECENT_RESULTS_LIMIT:
            recent_out.append(
                ChallengeHistoryItemOut(
                    choice_id=ch.id,
                    target_code=ch.target_code,  # type: ignore[arg-type]
                    status=status,  # type: ignore[arg-type]
                    reason_code=reason,
                    selected_at=ch.selected_at,
                    game_id=gid,
                    game_date=game_dates_by_id.get(gid) if gid is not None else None,
                )
            )

    last_result = next(
        (item for item in recent_out if item.status in _SETTLED_CHALLENGE_STATUSES),
        None,
    )
    if last_result is None and len(choices_desc) > _RECENT_RESULTS_LIMIT:
        # BL13a 補充細節 2：若最近 20 筆皆為改選或略過，補查該角色更早最近一筆已結算結果
        older_row = db.execute(
            select(LifeChallengeChoice, LifeChallengeResult, Game.game_date)
            .join(
                LifeChallengeResult,
                (LifeChallengeResult.choice_id == LifeChallengeChoice.id)
                & (LifeChallengeResult.league_id == league_id),
            )
            .outerjoin(
                Game,
                (Game.id == LifeChallengeResult.game_id) & (Game.league_id == league_id),
            )
            .where(
                LifeChallengeChoice.league_id == league_id,
                LifeChallengeChoice.character_id == character.id,
                LifeChallengeResult.status.in_(tuple(_SETTLED_CHALLENGE_STATUSES)),
            )
            .order_by(LifeChallengeChoice.selected_at.desc(), LifeChallengeChoice.id.desc())
            .limit(1)
        ).first()
        if older_row is not None:
            o_ch, o_res, o_gdate = older_row
            last_result = ChallengeHistoryItemOut(
                choice_id=o_ch.id,
                target_code=o_ch.target_code,  # type: ignore[arg-type]
                status=o_res.status,  # type: ignore[arg-type]
                reason_code=o_res.reason_code,
                selected_at=o_ch.selected_at,
                game_id=o_res.game_id,
                game_date=o_gdate.isoformat() if o_gdate is not None else None,
            )

    return ChallengeStateOut(
        character_id=character.id,
        character_status=character.status,
        personal_goal_only=personal_goal_only,
        personal_goal_reason=personal_goal_reason,
        current=current_out,
        last_result=last_result,
        available_targets=avail_targets,
        recent_results=recent_out,
    )


# ---------------------------------------------------------------------------
# 端點 2：PUT /life/characters/{character_id}/challenge
# ---------------------------------------------------------------------------

@router.put("/characters/{character_id}/challenge", response_model=None)
def put_character_challenge(
    body: PutChallengeIn,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> Any:
    """選擇、改選或略過下一場挑戰。

    - 必須帶 Idempotency-Key（重送同 key 同內容回 200 同一筆；同 key 不同內容回 409）。
    - 以角色列鎖（FOR UPDATE）與結算重播串行；等鎖逾時（55P03）回 503 busy + Retry-After。
    - 只增不改，不遞增 life_characters.version、不觸發結算重播。
    """
    if idempotency_key is None or not idempotency_key.strip():
        raise ApiError(422, "設定挑戰必須帶 Idempotency-Key 標頭", "idempotency_key_required")
    idem_key = idempotency_key.strip()
    if len(idem_key) > _MAX_IDEMPOTENCY_KEY:
        raise ApiError(422, f"Idempotency-Key 最長 {_MAX_IDEMPOTENCY_KEY} 字元", "invalid_idempotency_key")

    readonly_char, settings = ctx
    league_id = readonly_char.league_id

    try:
        _apply_local_lock_timeout(db)
        character = db.execute(
            select(LifeCharacter)
            .where(
                LifeCharacter.id == readonly_char.id,
                LifeCharacter.league_id == league_id,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
    except OperationalError as exc:
        if _is_lock_timeout_error(exc):
            db.rollback()
            return _busy_response()
        raise

    if character is None:
        raise not_found()

    if character.status == "draft":
        return _pref_conflict("character_not_active", "角色尚未確認建立，無法設定挑戰", character)
    if character.status == "archived":
        return _pref_conflict("character_archived", "角色已封存，無法變更挑戰", character)

    current_caps = _effective_current_capabilities(db, league_id=league_id, settings=settings)
    personal_goal_only = not has_reliable_challenge_time(current_caps)

    existing = db.execute(
        select(LifeChallengeChoice).where(
            LifeChallengeChoice.league_id == league_id,
            LifeChallengeChoice.character_id == character.id,
            LifeChallengeChoice.idempotency_key == idem_key,
        )
    ).scalar_one_or_none()

    if existing is not None:
        if existing.target_code != body.target_code:
            raise ApiError(409, "同一個 Idempotency-Key 不可重複用於不同挑戰目標", "idempotency_conflict")
        res = db.execute(
            select(LifeChallengeResult).where(
                LifeChallengeResult.league_id == league_id,
                LifeChallengeResult.choice_id == existing.id,
            )
        ).scalar_one_or_none()
        if res is not None:
            status = res.status
            reason = res.reason_code
        elif existing.target_code is None:
            status = ChallengeStatus.SUPERSEDED.value
            reason = "skipped"
        elif personal_goal_only:
            status = ChallengeStatus.PERSONAL_GOAL_ONLY.value
            reason = "unreliable_game_time"
        else:
            status = ChallengeStatus.SELECTED.value
            reason = None
        return PutChallengeOut(
            choice_id=existing.id,
            target_code=existing.target_code,  # type: ignore[arg-type]
            status=status,  # type: ignore[arg-type]
            reason_code=reason,
            selected_at=existing.selected_at,
            effective_after=existing.selected_at,
        ).model_dump(mode="json")

    now = datetime.now(timezone.utc)
    choice = LifeChallengeChoice(
        league_id=league_id,
        character_id=character.id,
        target_code=body.target_code,
        selected_at=now,
        idempotency_key=idem_key,
    )
    db.add(choice)
    db.commit()
    db.refresh(choice)

    if choice.target_code is None:
        out_status = ChallengeStatus.SUPERSEDED.value
        out_reason: str | None = "skipped"
    elif personal_goal_only:
        out_status = ChallengeStatus.PERSONAL_GOAL_ONLY.value
        out_reason = "unreliable_game_time"
    else:
        out_status = ChallengeStatus.SELECTED.value
        out_reason = None

    return PutChallengeOut(
        choice_id=choice.id,
        target_code=choice.target_code,  # type: ignore[arg-type]
        status=out_status,  # type: ignore[arg-type]
        reason_code=out_reason,
        selected_at=choice.selected_at,
        effective_after=choice.selected_at,
    ).model_dump(mode="json")


# ---------------------------------------------------------------------------
# 端點 3：GET /life/characters/{character_id}/badges
# ---------------------------------------------------------------------------

@router.get("/characters/{character_id}/badges", response_model=BadgesOut)
def get_character_badges(
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> BadgesOut:
    """回傳角色收藏室的有效徽章與四種季里程碑進度。"""
    character, settings = ctx
    if character.status == "draft":
        return BadgesOut(
            character_id=character.id,
            character_status=character.status,
            badges=[],
            milestones=[],
        )

    active_badges = _load_active_badges(db, character=character)
    milestones = _compute_milestone_progress_items(
        db,
        character=character,
        settings=settings,
        active_badges=active_badges,
    )
    badge_items = [
        BadgeItemOut(
            badge_code=b.badge_code,
            scope_key=b.scope_key,
            kind=("milestone" if b.badge_code in _MILESTONE_CODE_SET else "challenge"),
            game_id=b.game_id,
            game_date=gdate.isoformat() if gdate is not None else None,
            awarded_at=b.awarded_at,
        )
        for b, gdate in active_badges
    ]
    return BadgesOut(
        character_id=character.id,
        character_status=character.status,
        badges=badge_items,
        milestones=[_milestone_to_out(m) for m in milestones],
    )
