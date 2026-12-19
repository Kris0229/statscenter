"""野球人生本人賽後卡片、角色現值與個人偏好路由（BL11a，設計文件 §8）。

五條端點（皆掛於 /api/v1/life 底下，繼承 401 → super_admin 403 → 全域開關 404 與 no-store）：
- GET   /characters/{character_id}/state           角色目前八項屬性、本季高點、初始值、已結算場數與最後結算時間
- GET   /characters/{character_id}/games           卡片列表（與 aggregation.py 一致的倒序排序與穩定鍵集 cursor 分頁）
- GET   /characters/{character_id}/games/{game_id} 單張賽後回顧卡（結算中／重算中回 202 + retry_after_seconds）
- PATCH /characters/{character_id}/games/{game_id} 置頂／已讀（只改個人偏好，不動結算表與屬性，等鎖逾時回 503 busy）
- PATCH /characters/{character_id}/preferences     隱藏／停玩（直接設定、不遞增 character.version，等鎖逾時回 503 busy）

並提供 get_me_card_summary() 給 GET /life/me 填入 latest_card 與 unread_count。
"""
from __future__ import annotations

import base64
import json
from datetime import date, datetime, time, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Query, Response
from fastapi.responses import JSONResponse
from sqlalchemy import BigInteger, Text, and_, case, cast, distinct, exists, func, literal, or_, select, text, tuple_, union_all
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, aliased

from app.api.deps import Principal
from app.core.config import get_settings
from app.core.errors import ApiError
from app.db.session import get_db
from app.life.access import (
    NO_STORE,
    bound_player,
    get_life_principal,
    league_capabilities,
    not_found,
    require_league_life_on,
)
from app.life.aggregation import (
    GameSortKey,
    PlayerGameAggregate,
    aggregate_season_games,
)
from app.life.capabilities import CapabilityState, LeagueCapabilities
from app.life.models import (
    LifeBadge,
    LifeChallengeChoice,
    LifeChallengeResult,
    LifeCharacter,
    LifeCharacterState,
    LifeEvent,
    LifeGameResult,
    LifeLeagueSettings,
    LifeRuleset,
)
from app.life.r1_params import ALL_ATTRIBUTES
from app.life.rulesets import list_ruleset_versions, resolve_game_ruleset
from app.life.schemas import MeCharacterOut
from app.life.schemas_challenges import CardChallengeOut
from app.life.schemas_cards import (
    PAUSED_SETTLEMENT_NOTE,
    CardAttributeChangeOut,
    CardAttributeHighlightOut,
    CardBattingStatsOut,
    CardDetailOut,
    CardEventSourceOut,
    CardListOut,
    CardPitchingStatsOut,
    CardRevisionOut,
    CardScoreOut,
    CardSkippedEventOut,
    CardState,
    CardStatsOut,
    CardSummaryOut,
    CardTeamOut,
    CharacterStateOut,
    PatchGameCardIn,
    PatchGameCardOut,
    PatchPreferencesIn,
    PreferencesOut,
)
from app.models.game import Game, GameInning, GameLineup, PitchingLine
from app.models.roster import SeasonRoster, Team

router = APIRouter()

_MAX_ID = 2**63 - 1
_API_LOCK_TIMEOUT_MS = 5000
_BUSY_RETRY_AFTER_SECONDS = 3
_MIN_RETRY_AFTER_SECONDS = 3
_MAX_RETRY_AFTER_SECONDS = 30
_ATTR_ORDER: tuple[str, ...] = tuple(a.value for a in ALL_ATTRIBUTES)

# 能力開關 → 個人成績欄位對照表（嚴格對齊 handoff/BL04_DATA_CAPABILITY.md §4.1 與 capabilities.py）
# 每列格式：(需同時為 complete 的能力開關 tuple, 對應 stats 欄位路徑 tuple)
STAT_CAPABILITY_RULES: tuple[tuple[tuple[str, ...], tuple[str, ...]], ...] = (
    # batting_core (BL04 §4.1): pa / ab / h / bb+hp / so（不含 r，不含獨立拆分的 bb/hp）
    (("batting_core",), ("batting.pa", "batting.ab", "batting.h", "batting.bb_hp", "batting.so")),
    # batting_bb_separate (BL04 §4.1 & capabilities.py walk_only): 須與 batting_core 同開才可區分 bb 與 hp
    (("batting_core", "batting_bb_separate"), ("batting.bb", "batting.hp")),
    # batting_extra_base (BL04 §4.1): b2 / b3 / hr
    (("batting_extra_base",), ("batting.b2", "batting.b3", "batting.hr")),
    # batting_rbi (BL04 §4.1): rbi
    (("batting_rbi",), ("batting.rbi",)),
    # batting_steals (BL04 §4.1): sb / cs
    (("batting_steals",), ("batting.sb", "batting.cs")),
    # batting_sacrifices (BL04 §4.1): sh / sf
    (("batting_sacrifices",), ("batting.sh", "batting.sf")),
    # player_fielding_errors (BL04 §4.1): batting.e
    (("player_fielding_errors",), ("batting.e",)),
    # outfield_appearance (BL04 §4.1): position_id 守位
    (("outfield_appearance",), ("batting.position_codes",)),
    # pitching_core (BL04 §4.1): 僅涵蓋 outs / so
    (("pitching_core",), ("pitching.outs", "pitching.so")),
    # pitching_bf_control (BL04 §4.1): bf + 零四死／低安打（pitching.bf / h / bb / hp）
    (("pitching_bf_control",), ("pitching.bf", "pitching.h", "pitching.bb", "pitching.hp")),
    # game_mvp (BL04 §4.1): mvp_roster_id
    (("game_mvp",), ("is_mvp",)),
)

# BL04 §4.1 無任何開關涵蓋的欄位：M1 一律列為 not_recorded（不可把 0 當成明確零值）
ALWAYS_NOT_RECORDED_STAT_FIELDS: tuple[str, ...] = (
    "batting.r",
    "pitching.hr",
    "pitching.r",
    "pitching.er",
)


# ---------------------------------------------------------------------------
# 授權、鎖逾時保護與能力快照查詢
# ---------------------------------------------------------------------------

def _parse_positive_id(raw: str) -> int:
    if not (raw.isascii() and raw.isdigit()):
        raise not_found()
    val = int(raw)
    if not 1 <= val <= _MAX_ID:
        raise not_found()
    return val


def _apply_local_lock_timeout(db: Session, timeout_ms: int | None = None) -> None:
    ms = max(1, int(_API_LOCK_TIMEOUT_MS if timeout_ms is None else timeout_ms))
    db.execute(text("SELECT set_config('lock_timeout', :val, true)"), {"val": f"{ms}ms"})


def _is_lock_timeout_error(exc: BaseException) -> bool:
    orig = getattr(exc, "orig", exc)
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code == "55P03":
        return True
    return type(orig).__name__ == "LockNotAvailable"


def _busy_response() -> JSONResponse:
    return JSONResponse(
        status_code=503,
        content={"detail": "系統忙碌中，請稍後再試", "code": "busy"},
        headers={
            "Retry-After": str(_BUSY_RETRY_AFTER_SECONDS),
            "Cache-Control": NO_STORE,
        },
    )


def _retry_after_seconds(*, revising: bool = False) -> int:
    base = max(_MIN_RETRY_AFTER_SECONDS, int(get_settings().LIFE_WORKER_POLL_SECONDS))
    if revising:
        base = max(base, 10)
    return min(_MAX_RETRY_AFTER_SECONDS, base)


def _use_verified_start_time(caps: LeagueCapabilities) -> bool:
    return (
        caps.reliable_start_time is CapabilityState.COMPLETE
        and caps.reliable_doubleheader_order is CapabilityState.COMPLETE
    )


def _not_recorded_stat_fields(caps: LeagueCapabilities) -> list[str]:
    missing: list[str] = []
    for required_caps, field_paths in STAT_CAPABILITY_RULES:
        if not all(getattr(caps, key) is CapabilityState.COMPLETE for key in required_caps):
            missing.extend(field_paths)
    missing.extend(ALWAYS_NOT_RECORDED_STAT_FIELDS)
    return missing


def _owned_character_readonly(
    character_id: str,
    db: Session = Depends(get_db),
    user: Principal = Depends(get_life_principal),
) -> tuple[LifeCharacter, LifeLeagueSettings]:
    """本人且同聯盟的角色（唯讀，不加列鎖）。開關關閉、格式錯誤、他人、跨聯盟或不存在皆回同一 404。"""
    league_id = user.league_id
    assert league_id is not None
    settings = require_league_life_on(db, league_id)
    cid = _parse_positive_id(character_id)
    player = bound_player(db, user)
    if player is None:
        raise not_found()
    character = (
        db.query(LifeCharacter)
        .filter(
            LifeCharacter.id == cid,
            LifeCharacter.league_id == league_id,
            LifeCharacter.player_id == player.id,
        )
        .one_or_none()
    )
    if character is None:
        raise not_found()
    return character, settings


def _has_active_character_state(db: Session, *, character: LifeCharacter) -> bool:
    return (
        db.execute(
            select(LifeCharacterState.character_id).where(
                LifeCharacterState.league_id == character.league_id,
                LifeCharacterState.character_id == character.id,
            )
        ).first()
        is not None
    )


def _league_timezone(settings: LifeLeagueSettings | None) -> str:
    return settings.timezone if settings is not None else "Asia/Taipei"


def _sql_version_flag(
    ts_expr: Any,
    eff_times: list[datetime],
    flags: list[bool],
) -> Any:
    """依 version 升冪之 (effective_at, flag) 建立 PostgreSQL CASE 表達式（早於 v1 歸 v1）。"""
    if all(f == flags[0] for f in flags):
        return literal(flags[0])
    whens = [
        (ts_expr >= literal(eff_times[idx]), literal(flags[idx]))
        for idx in range(len(eff_times) - 1, 0, -1)
    ]
    return case(*whens, else_=literal(flags[0]))


def _sql_game_time_enabled_expr(
    game_date_col: Any,
    start_time_col: Any,
    *,
    ruleset_versions: list[LifeRuleset],
    fallback_caps: LeagueCapabilities,
    league_timezone: str,
) -> Any:
    """建立與 rulesets.resolve_game_ruleset (§9.1 二段歸屬) 完全一致的單場時間排序開關 SQL 表達式。"""
    if not ruleset_versions:
        return literal(_use_verified_start_time(fallback_caps))

    effs: list[datetime] = []
    start_ok_flags: list[bool] = []
    both_ok_flags: list[bool] = []
    for rs in ruleset_versions:
        caps = LeagueCapabilities.from_mapping(rs.capabilities)
        s_ok = caps.reliable_start_time is CapabilityState.COMPLETE
        b_ok = s_ok and (caps.reliable_doubleheader_order is CapabilityState.COMPLETE)
        effs.append(rs.effective_at)
        start_ok_flags.append(s_ok)
        both_ok_flags.append(b_ok)

    if not any(both_ok_flags):
        return literal(False)
    if all(both_ok_flags):
        return literal(True)

    day_start_ts = func.timezone(league_timezone, game_date_col + literal(time.min))
    exact_ts = func.timezone(league_timezone, game_date_col + start_time_col)
    v_day_start_ok = _sql_version_flag(day_start_ts, effs, start_ok_flags)
    v_day_both_ok = _sql_version_flag(day_start_ts, effs, both_ok_flags)
    v_exact_both_ok = _sql_version_flag(exact_ts, effs, both_ok_flags)
    return case(
        (and_(start_time_col.is_not(None), v_day_start_ok), v_exact_both_ok),
        else_=v_day_both_ok,
    )


def _any_version_enables_time_sort(
    ruleset_versions: list[LifeRuleset],
    fallback_caps: LeagueCapabilities,
) -> bool:
    if not ruleset_versions:
        return _use_verified_start_time(fallback_caps)
    return any(
        _use_verified_start_time(LeagueCapabilities.from_mapping(rs.capabilities))
        for rs in ruleset_versions
    )


# ---------------------------------------------------------------------------
# 統一出賽參與判定、與 aggregation.py 一致的同日排序 CTE 與穩定鍵集 Cursor
# ---------------------------------------------------------------------------

def _player_participation_clause(league_id: int, season_id: int, player_id: int) -> Any:
    """列表占位與單張卡共用的「本人有無參與該場比賽」依據（與 BL08 聚合層在 M1 的依據完全一致）。"""
    lineup_exists = exists(
        select(GameLineup.id)
        .join(SeasonRoster, GameLineup.roster_id == SeasonRoster.id)
        .where(
            GameLineup.league_id == league_id,
            GameLineup.game_id == Game.id,
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.player_id == player_id,
        )
    )
    pitch_exists = exists(
        select(PitchingLine.id)
        .join(SeasonRoster, PitchingLine.roster_id == SeasonRoster.id)
        .where(
            PitchingLine.league_id == league_id,
            PitchingLine.game_id == Game.id,
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.player_id == player_id,
        )
    )
    return or_(lineup_exists, pitch_exists)


def _player_participated_in_game(
    db: Session,
    *,
    league_id: int,
    season_id: int,
    player_id: int,
    game_id: int,
) -> bool:
    return (
        db.execute(
            select(Game.id).where(
                Game.id == game_id,
                Game.league_id == league_id,
                Game.season_id == season_id,
                Game.status == "final",
                _player_participation_clause(league_id, season_id, player_id),
            )
        ).first()
        is not None
    )


def _build_ordered_game_cte(
    *,
    league_id: int,
    season_id: int,
    character_id: int,
    player_id: int,
    ruleset_versions: list[LifeRuleset],
    fallback_caps: LeagueCapabilities,
    league_timezone: str,
) -> Any:
    """建立與 aggregation.py:454-476、947-958 及設計 §9.1 完全一致的逐場規則版本排序 CTE。

    規則對照 aggregation.py 與設計文件 §9.1：
    - 若聯盟所有規則集版本皆未同時開啟 reliable_start_time 與 reliable_doubleheader_order，
      一律走輕量路徑 (game_date, guard=1, 00:00:00, game_id)。
    - 否則對同日分組（本人所屬球隊當日全部 final 場次 ∪ 本人當日全部 final 場次；非 final 不進分組）
      逐場判定其歸屬版本是否同時開啟兩個時間開關（二段歸屬）：
      唯有分組內每一場皆開啟兩個時間開關且皆有非空互異的 start_time 時，
      才以 (game_date, guard=0, start_time, game_id) 排序；
      否則整組退回 (game_date, guard=1, 00:00:00, game_id)。
    - 本人未出賽的同隊場次只用於決定分組統計，絕不出現在 cand 與最終回應中。
    """
    participation = _player_participation_clause(league_id, season_id, player_id)

    if not _any_version_enables_time_sort(ruleset_versions, fallback_caps):
        return (
            select(
                Game.id.label("game_id"),
                Game.game_date.label("game_date"),
                LifeGameResult.id.label("card_id"),
                literal(1).label("sort_guard"),
                literal(time.min).label("sort_time"),
            )
            .outerjoin(
                LifeGameResult,
                and_(
                    LifeGameResult.game_id == Game.id,
                    LifeGameResult.league_id == league_id,
                    LifeGameResult.character_id == character_id,
                ),
            )
            .where(
                Game.league_id == league_id,
                Game.season_id == season_id,
                or_(
                    LifeGameResult.id.is_not(None),
                    and_(Game.status == "final", participation),
                ),
            )
            .cte("bl11a_ordered_games")
        )

    lineup_team_sq = (
        select(GameLineup.team_id)
        .join(SeasonRoster, GameLineup.roster_id == SeasonRoster.id)
        .where(
            GameLineup.league_id == league_id,
            GameLineup.game_id == Game.id,
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.player_id == player_id,
        )
        .limit(1)
        .correlate(Game)
        .scalar_subquery()
    )
    pitch_team_sq = (
        select(PitchingLine.team_id)
        .join(SeasonRoster, PitchingLine.roster_id == SeasonRoster.id)
        .where(
            PitchingLine.league_id == league_id,
            PitchingLine.game_id == Game.id,
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.player_id == player_id,
        )
        .limit(1)
        .correlate(Game)
        .scalar_subquery()
    )

    cand = (
        select(
            Game.id.label("game_id"),
            Game.game_date.label("game_date"),
            Game.start_time.label("start_time"),
            Game.status.label("game_status"),
            LifeGameResult.id.label("card_id"),
            func.coalesce(lineup_team_sq, pitch_team_sq).label("player_team_id"),
        )
        .outerjoin(
            LifeGameResult,
            and_(
                LifeGameResult.game_id == Game.id,
                LifeGameResult.league_id == league_id,
                LifeGameResult.character_id == character_id,
            ),
        )
        .where(
            Game.league_id == league_id,
            Game.season_id == season_id,
            or_(
                LifeGameResult.id.is_not(None),
                and_(Game.status == "final", participation),
            ),
        )
        .cte("bl11a_cand_games")
    )

    sg = aliased(Game, name="bl11a_sg")
    cand2 = cand.alias("bl11a_cand_self")
    self_final_on_day = exists(
        select(literal(1)).where(
            cand2.c.game_id == sg.id,
            cand2.c.game_status == "final",
            cand2.c.player_team_id.is_not(None),
        )
    )
    team_final_on_day = and_(
        cand.c.player_team_id.is_not(None),
        or_(sg.home_team_id == cand.c.player_team_id, sg.away_team_id == cand.c.player_team_id),
    )
    sg_time_enabled = _sql_game_time_enabled_expr(
        sg.game_date,
        sg.start_time,
        ruleset_versions=ruleset_versions,
        fallback_caps=fallback_caps,
        league_timezone=league_timezone,
    )

    group_stats = (
        select(
            cand.c.game_id.label("target_game_id"),
            func.count(distinct(sg.id)).label("grp_cnt"),
            func.count(distinct(case((sg_time_enabled, sg.id)))).label("grp_time_enabled_cnt"),
            func.count(distinct(case((sg.start_time.is_not(None), sg.id)))).label("grp_non_null_cnt"),
            func.count(distinct(sg.start_time)).label("grp_distinct_time_cnt"),
        )
        .select_from(
            cand.join(
                sg,
                and_(
                    sg.league_id == league_id,
                    sg.season_id == season_id,
                    sg.game_date == cand.c.game_date,
                    sg.status == "final",
                    or_(team_final_on_day, self_final_on_day, sg.id == cand.c.game_id),
                ),
            )
        )
        .where(cand.c.game_status == "final")
        .group_by(cand.c.game_id)
        .cte("bl11a_group_stats")
    )

    use_game_time = and_(
        cand.c.game_status == "final",
        cand.c.start_time.is_not(None),
        group_stats.c.target_game_id.is_not(None),
        group_stats.c.grp_time_enabled_cnt == group_stats.c.grp_cnt,
        or_(
            group_stats.c.grp_cnt <= 1,
            and_(
                group_stats.c.grp_non_null_cnt == group_stats.c.grp_cnt,
                group_stats.c.grp_distinct_time_cnt == group_stats.c.grp_cnt,
            ),
        ),
    )
    guard_expr = case((use_game_time, literal(0)), else_=literal(1))
    eff_time_expr = case((use_game_time, cand.c.start_time), else_=literal(time.min))

    return (
        select(
            cand.c.game_id.label("game_id"),
            cand.c.game_date.label("game_date"),
            cand.c.card_id.label("card_id"),
            guard_expr.label("sort_guard"),
            eff_time_expr.label("sort_time"),
        )
        .outerjoin(group_stats, group_stats.c.target_game_id == cand.c.game_id)
        .cte("bl11a_ordered_games")
    )


def _encode_cursor(game_date: date, sort_guard: int, sort_time: time, game_id: int) -> str:
    # 驗證與 aggregation.GameSortKey 結構一致（guard 0 => 有有效時間，guard 1 => 退回 game_id）
    sort_key = GameSortKey(
        game_date=game_date,
        game_id=int(game_id),
        effective_start_time=(sort_time if int(sort_guard) == 0 else None),
    )
    payload = {
        "d": sort_key.game_date.isoformat(),
        "f": 0 if sort_key.uses_start_time else 1,
        "t": (sort_key.effective_start_time or time.min).isoformat(),
        "g": int(sort_key.game_id),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _decode_cursor(token: str) -> tuple[date, int, time, int]:
    if not token or len(token) > 256:
        raise ApiError(422, "分頁游標格式無效", "invalid_cursor")
    try:
        padded = token + "=" * (-len(token) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("cursor must be object")
        d = date.fromisoformat(str(data["d"]))
        f = int(data["f"])
        if f not in (0, 1):
            raise ValueError("cursor guard invalid")
        t = time.fromisoformat(str(data["t"]))
        g = int(data["g"])
        if g < 1 or g > _MAX_ID:
            raise ValueError("game id out of range")
        return d, f, t, g
    except (ValueError, KeyError, TypeError) as exc:
        raise ApiError(422, "分頁游標格式無效", "invalid_cursor") from exc


# ---------------------------------------------------------------------------
# 卡片有效狀態推導與輸出組裝（嚴格字串數值、無內部 ID 或他人資料外洩）
# ---------------------------------------------------------------------------

def _effective_card_state(
    *,
    game: Game,
    card: LifeGameResult | None,
    has_active_state: bool,
) -> CardState:
    if game.status == "void":
        return "cancelled"
    if game.status == "reopened":
        return "revising"
    if card is None or not has_active_state:
        return "pending"
    # 比賽是 final 且比賽的 data_version 領先卡片的 data_version：
    # 不論卡片目前存的是 ready、revising 或其他狀態，一律視為待結算（pending）！
    if game.status == "final" and game.data_version > card.data_version:
        return "pending"
    return card.state  # type: ignore[return-value]


def _effective_skip_reason(
    *,
    game: Game,
    card: LifeGameResult | None,
    effective_state: CardState,
) -> str | None:
    if effective_state == "pending":
        return None
    if effective_state == "revising":
        return "game_reopened"
    if effective_state == "cancelled":
        if card is not None and card.skip_growth_reason is not None:
            return card.skip_growth_reason
        return "game_void" if game.status == "void" else "removed_from_game"
    return card.skip_growth_reason if card is not None else None


def _score_from_snapshot(
    snap: dict[str, Any],
    *,
    game: Game,
    team_id: int | None,
) -> CardScoreOut | None:
    off = snap.get("official_score")
    if not isinstance(off, dict):
        return None
    home_runs = int(off.get("home_runs", 0))
    away_runs = int(off.get("away_runs", 0))
    is_home = team_id == game.home_team_id
    team_runs = home_runs if is_home else away_runs
    opp_runs = away_runs if is_home else home_runs
    return CardScoreOut(
        home_runs=home_runs,
        away_runs=away_runs,
        team_runs=team_runs,
        opponent_runs=opp_runs,
        has_innings=bool(off.get("has_innings", False)),
        is_tie=bool(off.get("is_tie", False)),
        team_result=str(snap.get("team_result", "unknown")),
    )


def _score_from_aggregate(rec: PlayerGameAggregate, *, game: Game) -> CardScoreOut:
    off = rec.official_score
    is_home = rec.team_id == game.home_team_id
    return CardScoreOut(
        home_runs=off.home_runs,
        away_runs=off.away_runs,
        team_runs=off.home_runs if is_home else off.away_runs,
        opponent_runs=off.away_runs if is_home else off.home_runs,
        has_innings=off.has_innings,
        is_tie=off.is_tie,
        team_result=rec.team_result.value,
    )


def _stats_from_snapshot(
    snap: dict[str, Any],
    *,
    caps: LeagueCapabilities,
    not_recorded: list[str],
) -> CardStatsOut | None:
    bat = snap.get("batting")
    pit = snap.get("pitching")
    if not isinstance(bat, dict) or not isinstance(pit, dict):
        return None
    bb_val = int(bat.get("bb", 0))
    hp_val = int(bat.get("hp", 0))
    bb_hp_val = (bb_val + hp_val) if caps.batting_core is CapabilityState.COMPLETE else None
    return CardStatsOut(
        appearance_status=str(snap.get("appearance_status", "unknown")),
        is_two_way=bool(snap.get("is_two_way", False)),
        is_mvp=bool(snap.get("is_mvp", False)),
        batting=CardBattingStatsOut(
            pa=int(bat.get("pa", 0)),
            ab=int(bat.get("ab", 0)),
            h=int(bat.get("h", 0)),
            b2=int(bat.get("b2", 0)),
            b3=int(bat.get("b3", 0)),
            hr=int(bat.get("hr", 0)),
            r=int(bat.get("r", 0)),
            rbi=int(bat.get("rbi", 0)),
            bb=bb_val,
            hp=hp_val,
            bb_hp=bb_hp_val,
            so=int(bat.get("so", 0)),
            sb=int(bat.get("sb", 0)),
            cs=int(bat.get("cs", 0)),
            sh=int(bat.get("sh", 0)),
            sf=int(bat.get("sf", 0)),
            e=int(bat.get("e", 0)),
            position_codes=[str(c) for c in bat.get("position_codes", ())],
        ),
        pitching=CardPitchingStatsOut(
            outs=int(pit.get("outs", 0)),
            bf=int(pit.get("bf", 0)),
            h=int(pit.get("h", 0)),
            hr=int(pit.get("hr", 0)),
            bb=int(pit.get("bb", 0)),
            hp=int(pit.get("hp", 0)),
            so=int(pit.get("so", 0)),
            r=int(pit.get("r", 0)),
            er=int(pit.get("er", 0)),
        ),
        not_recorded=list(not_recorded),
    )


def _stats_from_aggregate(
    rec: PlayerGameAggregate,
    *,
    caps: LeagueCapabilities,
    not_recorded: list[str],
) -> CardStatsOut:
    bb_hp_val = (
        (rec.batting.bb + rec.batting.hp) if caps.batting_core is CapabilityState.COMPLETE else None
    )
    return CardStatsOut(
        appearance_status=rec.appearance_status.value,
        is_two_way=rec.is_two_way,
        is_mvp=rec.is_mvp,
        batting=CardBattingStatsOut(
            pa=rec.batting.pa,
            ab=rec.batting.ab,
            h=rec.batting.h,
            b2=rec.batting.b2,
            b3=rec.batting.b3,
            hr=rec.batting.hr,
            r=rec.batting.r,
            rbi=rec.batting.rbi,
            bb=rec.batting.bb,
            hp=rec.batting.hp,
            bb_hp=bb_hp_val,
            so=rec.batting.so,
            sb=rec.batting.sb,
            cs=rec.batting.cs,
            sh=rec.batting.sh,
            sf=rec.batting.sf,
            e=rec.batting.e,
            position_codes=list(rec.batting.position_codes),
        ),
        pitching=CardPitchingStatsOut(
            outs=rec.pitching.outs,
            bf=rec.pitching.bf,
            h=rec.pitching.h,
            hr=rec.pitching.hr,
            bb=rec.pitching.bb,
            hp=rec.pitching.hp,
            so=rec.pitching.so,
            r=rec.pitching.r,
            er=rec.pitching.er,
        ),
        not_recorded=list(not_recorded),
    )


def _format_decimal_str(raw: Any) -> str:
    return f"{Decimal(str(raw)):.2f}"


def _format_attr_map_str(raw_map: dict[str, Any] | None) -> dict[str, str] | None:
    if not isinstance(raw_map, dict):
        return None
    out: dict[str, str] = {}
    for code in _ATTR_ORDER:
        if code in raw_map:
            out[code] = _format_decimal_str(raw_map[code])
    return out or None


def _extract_attribute_details(
    card: LifeGameResult,
    *,
    contrib_by_attr_source: dict[tuple[str, str], Decimal],
) -> list[CardAttributeChangeOut]:
    detail = card.detail if isinstance(card.detail, dict) else {}
    raw_attrs = detail.get("attributes")
    by_code: dict[str, dict[str, Any]] = {}
    if isinstance(raw_attrs, list):
        for item in raw_attrs:
            if isinstance(item, dict) and isinstance(item.get("attribute"), str):
                by_code[item["attribute"]] = item

    out: list[CardAttributeChangeOut] = []
    before_map = card.before_attrs if isinstance(card.before_attrs, dict) else {}
    after_map = card.after_attrs if isinstance(card.after_attrs, dict) else {}
    for code in _ATTR_ORDER:
        item = by_code.get(code)
        if item is not None:
            pre_s = _format_decimal_str(item["pre_value"])
            post_s = _format_decimal_str(item["post_value"])
            delta_s = _format_decimal_str(item["actual_delta"])
            peak_s = _format_decimal_str(item["season_peak"])
            events = []
            for ev in item.get("events", ()):
                if not isinstance(ev, dict):
                    continue
                ev_code = str(ev["code"])
                contrib = contrib_by_attr_source.get((code, ev_code), Decimal("0.00"))
                events.append(
                    CardEventSourceOut(
                        code=ev_code,
                        count=int(ev["count"]),
                        base_value=str(ev["base_value"]),
                        contribution=f"{contrib:.2f}",
                    )
                )
            skipped = [
                CardSkippedEventOut(code=str(sk["code"]), reason=str(sk["reason"]))
                for sk in item.get("skipped_events", ())
                if isinstance(sk, dict)
            ]
            out.append(
                CardAttributeChangeOut(
                    code=code,
                    before=pre_s,
                    delta=delta_s,
                    after=post_s,
                    season_peak=peak_s,
                    observable=bool(item.get("observable", False)),
                    events=events,
                    skipped_events=skipped,
                    consistency_mult=str(item.get("consistency_mult", "1")),
                    lineage_weight=str(item.get("lineage_weight", "1")),
                    diminishing_mult=str(item.get("diminishing_mult", "1")),
                    was_capped=bool(item.get("was_capped", False)),
                    was_floored=bool(item.get("was_floored", False)),
                    absence_adjustment_applied=bool(item.get("absence_adjustment_applied", False)),
                )
            )
        elif code in before_map and code in after_map:
            pre_d = Decimal(str(before_map[code]))
            post_d = Decimal(str(after_map[code]))
            out.append(
                CardAttributeChangeOut(
                    code=code,
                    before=f"{pre_d:.2f}",
                    delta=f"{(post_d - pre_d):.2f}",
                    after=f"{post_d:.2f}",
                    season_peak=f"{max(pre_d, post_d):.2f}",
                    observable=False,
                    events=[],
                    skipped_events=[],
                    consistency_mult="1",
                    lineage_weight="1",
                    diminishing_mult="1",
                    was_capped=False,
                    was_floored=False,
                    absence_adjustment_applied=False,
                )
            )
    return out


def _extract_attribute_highlights(card: LifeGameResult) -> list[CardAttributeHighlightOut]:
    before_map = card.before_attrs if isinstance(card.before_attrs, dict) else {}
    after_map = card.after_attrs if isinstance(card.after_attrs, dict) else {}
    highlights: list[CardAttributeHighlightOut] = []
    for code in _ATTR_ORDER:
        if code not in before_map or code not in after_map:
            continue
        pre_d = Decimal(str(before_map[code]))
        post_d = Decimal(str(after_map[code]))
        delta_d = post_d - pre_d
        if delta_d != Decimal("0"):
            highlights.append(
                CardAttributeHighlightOut(
                    code=code,
                    before=f"{pre_d:.2f}",
                    delta=f"{delta_d:.2f}",
                    after=f"{post_d:.2f}",
                )
            )
    return highlights


def _resolve_team_pair(
    *,
    game: Game,
    team_id: int | None,
    teams_by_id: dict[int, Team],
) -> tuple[CardTeamOut | None, CardTeamOut | None]:
    if team_id is None:
        return None, None
    opp_id = game.away_team_id if team_id == game.home_team_id else game.home_team_id
    t_obj = teams_by_id.get(team_id)
    o_obj = teams_by_id.get(opp_id)
    return (
        CardTeamOut(id=t_obj.id, name=t_obj.name) if t_obj is not None else None,
        CardTeamOut(id=o_obj.id, name=o_obj.name) if o_obj is not None else None,
    )


def _pending_scores_for_games(
    db: Session,
    *,
    league_id: int,
    game_ids: list[int],
) -> dict[int, tuple[int, int, bool]]:
    """批次彙總待結算場次的逐局正式比分（固定 1 支查詢）。"""
    if not game_ids:
        return {}
    rows = db.execute(
        select(
            GameInning.game_id,
            func.coalesce(func.sum(GameInning.home_runs), 0),
            func.coalesce(func.sum(GameInning.away_runs), 0),
            func.count(GameInning.id),
        )
        .where(GameInning.league_id == league_id, GameInning.game_id.in_(game_ids))
        .group_by(GameInning.game_id)
    ).all()
    return {int(gid): (int(hr), int(ar), int(cnt) > 0) for gid, hr, ar, cnt in rows}


def _pending_player_teams_for_games(
    db: Session,
    *,
    league_id: int,
    season_id: int,
    player_id: int,
    game_ids: list[int],
) -> dict[int, int]:
    """批次取得待結算場次中該球員的當場隊伍 id（打序優先，其次投球列）。"""
    if not game_ids:
        return {}
    out: dict[int, int] = {}
    pitch_rows = db.execute(
        select(PitchingLine.game_id, PitchingLine.team_id)
        .join(SeasonRoster, PitchingLine.roster_id == SeasonRoster.id)
        .where(
            PitchingLine.league_id == league_id,
            PitchingLine.game_id.in_(game_ids),
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.player_id == player_id,
        )
    ).all()
    for gid, tid in pitch_rows:
        out[int(gid)] = int(tid)
    lineup_rows = db.execute(
        select(GameLineup.game_id, GameLineup.team_id)
        .join(SeasonRoster, GameLineup.roster_id == SeasonRoster.id)
        .where(
            GameLineup.league_id == league_id,
            GameLineup.game_id.in_(game_ids),
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.player_id == player_id,
        )
    ).all()
    for gid, tid in lineup_rows:
        out[int(gid)] = int(tid)
    return out


def _load_card_badges_and_challenges(
    db: Session,
    *,
    league_id: int,
    character_id: int,
    game_ids: list[int],
) -> tuple[dict[int, list[str]], dict[int, CardChallengeOut]]:
    """單支 UNION ALL 查詢批次載入多張卡片的有效徽章代碼與當場結算挑戰摘要。"""
    if not game_ids:
        return {}, {}
    badges_q = select(
        literal("badge").label("kind"),
        LifeBadge.game_id.label("game_id"),
        LifeBadge.badge_code.label("code"),
        cast(literal(None), BigInteger).label("choice_id"),
        cast(literal(None), Text).label("status"),
        cast(literal(None), Text).label("reason_code"),
        LifeBadge.id.label("sort_id"),
    ).where(
        LifeBadge.league_id == league_id,
        LifeBadge.character_id == character_id,
        LifeBadge.superseded_at.is_(None),
        LifeBadge.game_id.in_(game_ids),
    )
    challenges_q = (
        select(
            literal("challenge").label("kind"),
            LifeChallengeResult.game_id.label("game_id"),
            LifeChallengeChoice.target_code.label("code"),
            LifeChallengeResult.choice_id.label("choice_id"),
            LifeChallengeResult.status.label("status"),
            LifeChallengeResult.reason_code.label("reason_code"),
            LifeChallengeResult.id.label("sort_id"),
        )
        .join(
            LifeChallengeChoice,
            and_(
                LifeChallengeChoice.id == LifeChallengeResult.choice_id,
                LifeChallengeChoice.league_id == LifeChallengeResult.league_id,
            ),
        )
        .where(
            LifeChallengeResult.league_id == league_id,
            LifeChallengeResult.character_id == character_id,
            LifeChallengeResult.game_id.in_(game_ids),
        )
    )
    combined = union_all(badges_q, challenges_q).subquery("bl13_card_meta")
    rows = db.execute(
        select(
            combined.c.kind,
            combined.c.game_id,
            combined.c.code,
            combined.c.choice_id,
            combined.c.status,
            combined.c.reason_code,
        ).order_by(combined.c.kind.asc(), combined.c.game_id.asc(), combined.c.sort_id.asc())
    ).all()

    badges_by_game: dict[int, list[str]] = {}
    challenge_by_game: dict[int, CardChallengeOut] = {}
    for kind, gid, code, choice_id, status, reason_code in rows:
        if gid is None:
            continue
        igid = int(gid)
        if kind == "badge":
            badges_by_game.setdefault(igid, []).append(str(code))
        elif kind == "challenge" and code is not None and choice_id is not None and status is not None:
            challenge_by_game[igid] = CardChallengeOut(
                choice_id=int(choice_id),
                target_code=str(code),  # type: ignore[arg-type]
                status=str(status),  # type: ignore[arg-type]
                reason_code=str(reason_code) if reason_code is not None else None,
            )
    return badges_by_game, challenge_by_game


def _extract_card_revision(
    card: LifeGameResult | None,
    *,
    effective_state: CardState,
    prev_stats: CardStatsOut | None = None,
) -> CardRevisionOut | None:
    if card is None or effective_state == "pending":
        return None
    raw = card.revision if isinstance(card.revision, dict) else None
    if raw is None:
        detail = card.detail if isinstance(card.detail, dict) else {}
        legacy = detail.get("_revision")
        raw = legacy if isinstance(legacy, dict) else None
    if not isinstance(raw, dict):
        return None
    try:
        return CardRevisionOut(
            revised_at=datetime.fromisoformat(str(raw["revised_at"])),
            reason=raw["reason"],
            previous_data_version=int(raw["previous_data_version"]),
            previous_after_attrs={
                k: _format_decimal_str(raw["previous_after_attrs"][k])
                for k in _ATTR_ORDER
                if isinstance(raw.get("previous_after_attrs"), dict) and k in raw["previous_after_attrs"]
            },
            after_diffs={
                k: _format_decimal_str(raw["after_diffs"][k])
                for k in _ATTR_ORDER
                if isinstance(raw.get("after_diffs"), dict) and k in raw["after_diffs"]
            },
            previous_stats=prev_stats,
        )
    except (KeyError, ValueError, TypeError):
        return None


def _build_card_summary(
    *,
    game: Game,
    card: LifeGameResult | None,
    has_active_state: bool,
    teams_by_id: dict[int, Team],
    pending_scores: dict[int, tuple[int, int, bool]],
    pending_teams: dict[int, int],
    ruleset_version_by_id: dict[int, int] | None = None,
    badges_by_game: dict[int, list[str]] | None = None,
    challenge_by_game: dict[int, CardChallengeOut] | None = None,
) -> CardSummaryOut:
    eff_state = _effective_card_state(game=game, card=card, has_active_state=has_active_state)
    skip_reason = _effective_skip_reason(game=game, card=card, effective_state=eff_state)

    snap = card.stat_snapshot if (card is not None and isinstance(card.stat_snapshot, dict)) else {}
    team_id: int | None = None
    if eff_state == "pending" and game.id in pending_teams:
        team_id = pending_teams[game.id]
    elif isinstance(snap.get("team_id"), int):
        team_id = int(snap["team_id"])
    elif game.id in pending_teams:
        team_id = pending_teams[game.id]

    team_out, opp_out = _resolve_team_pair(game=game, team_id=team_id, teams_by_id=teams_by_id)

    score_out: CardScoreOut | None = None
    if eff_state == "pending" and game.id in pending_scores and team_id is not None:
        hr, ar, has_inn = pending_scores[game.id]
        is_home = team_id == game.home_team_id
        tr = hr if is_home else ar
        orr = ar if is_home else hr
        if not has_inn:
            res_str = "unknown"
            is_tie = False
        elif tr > orr:
            res_str = "win"
            is_tie = False
        elif tr < orr:
            res_str = "loss"
            is_tie = False
        else:
            res_str = "tie"
            is_tie = True
        score_out = CardScoreOut(
            home_runs=hr,
            away_runs=ar,
            team_runs=tr,
            opponent_runs=orr,
            has_innings=has_inn,
            is_tie=is_tie,
            team_result=res_str,
        )
    elif snap:
        score_out = _score_from_snapshot(snap, game=game, team_id=team_id)

    retry_sec: int | None = None
    if eff_state == "pending":
        retry_sec = _retry_after_seconds(revising=False)
    elif eff_state == "revising":
        retry_sec = _retry_after_seconds(revising=True)

    detail = card.detail if (card is not None and isinstance(card.detail, dict)) else {}
    ruleset = str(detail["ruleset_code"]) if (eff_state == "ready" and "ruleset_code" in detail) else None
    ruleset_ver = (
        ruleset_version_by_id.get(card.ruleset_id)
        if (
            eff_state == "ready"
            and card is not None
            and card.ruleset_id is not None
            and ruleset_version_by_id is not None
        )
        else None
    )
    rev_out = _extract_card_revision(card, effective_state=eff_state)
    highlights = _extract_attribute_highlights(card) if (card is not None and eff_state == "ready") else []
    counts_for_growth = bool(card.counts_for_growth) if (card is not None and eff_state == "ready") else False
    data_version = (
        int(card.data_version)
        if (card is not None and eff_state == "ready")
        else int(game.data_version)
    )

    return CardSummaryOut(
        game_id=game.id,
        game_code=game.code,
        game_date=game.game_date.isoformat(),
        team=team_out,
        opponent=opp_out,
        score=score_out,
        state=eff_state,
        data_version=data_version,
        counts_for_growth=counts_for_growth,
        skip_growth_reason=skip_reason,
        pinned=bool(card.pinned) if card is not None else False,
        seen=(card.seen_at is not None) if card is not None else False,
        seen_at=card.seen_at if card is not None else None,
        ruleset=ruleset,
        ruleset_version=ruleset_ver,
        revised=(rev_out is not None),
        revised_at=(rev_out.revised_at if rev_out is not None else None),
        retry_after_seconds=retry_sec,
        attribute_changes=highlights,
        badges=(badges_by_game.get(game.id, []) if (eff_state == "ready" and badges_by_game) else []),
        challenge=(challenge_by_game.get(game.id) if (eff_state == "ready" and challenge_by_game) else None),
    )


# ---------------------------------------------------------------------------
# 供 GET /life/me 使用的 latest_card 與 unread_count（驗收 #6、細節 1、必修 4）
# ---------------------------------------------------------------------------

def get_me_card_summary(
    db: Session,
    *,
    character: LifeCharacter | None,
    settings: LifeLeagueSettings | None,
) -> tuple[CardSummaryOut | None, int]:
    """回傳 (latest_card, unread_count)；草稿或無有效卡片時回傳 (None, 0)。

    有效卡片條件：state='ready'、比賽仍為 final、且卡片 data_version >= 比賽 data_version
    （排除作廢、重開與已改判但尚未重算的 pending 卡片）；排序與引擎完全一致且讀規則集快照開關。
    """
    if character is None or character.status == "draft":
        return None, 0

    if not _has_active_character_state(db, character=character):
        return None, 0

    ruleset_versions = list_ruleset_versions(db, character.league_id)
    ruleset_version_by_id = {rs.id: rs.version for rs in ruleset_versions}

    valid_filter = (
        LifeGameResult.league_id == character.league_id,
        LifeGameResult.character_id == character.id,
        LifeGameResult.state == "ready",
        Game.league_id == character.league_id,
        Game.season_id == character.season_id,
        Game.status == "final",
        LifeGameResult.data_version >= Game.data_version,
    )

    unread_count = int(
        db.execute(
            select(func.count(LifeGameResult.id))
            .join(Game, Game.id == LifeGameResult.game_id)
            .where(*valid_filter, LifeGameResult.seen_at.is_(None))
        ).scalar_one()
    )

    ordered = _build_ordered_game_cte(
        league_id=character.league_id,
        season_id=character.season_id,
        character_id=character.id,
        player_id=character.player_id,
        ruleset_versions=ruleset_versions,
        fallback_caps=league_capabilities(settings),
        league_timezone=_league_timezone(settings),
    )
    latest_row = db.execute(
        select(Game, LifeGameResult)
        .join(ordered, ordered.c.game_id == Game.id)
        .join(
            LifeGameResult,
            and_(
                LifeGameResult.game_id == Game.id,
                LifeGameResult.league_id == character.league_id,
                LifeGameResult.character_id == character.id,
            ),
        )
        .where(*valid_filter)
        .order_by(
            ordered.c.game_date.desc(),
            ordered.c.sort_guard.desc(),
            ordered.c.sort_time.desc(),
            ordered.c.game_id.desc(),
        )
        .limit(1)
    ).first()
    if latest_row is None:
        return None, unread_count

    latest_game, latest_card = latest_row
    team_ids = {latest_game.home_team_id, latest_game.away_team_id}
    teams_by_id = {
        t.id: t
        for t in db.execute(
            select(Team).where(Team.league_id == character.league_id, Team.id.in_(team_ids))
        ).scalars().all()
    }
    badges_by_game, challenge_by_game = _load_card_badges_and_challenges(
        db,
        league_id=character.league_id,
        character_id=character.id,
        game_ids=[latest_game.id],
    )
    summary = _build_card_summary(
        game=latest_game,
        card=latest_card,
        has_active_state=True,
        teams_by_id=teams_by_id,
        pending_scores={},
        pending_teams={},
        ruleset_version_by_id=ruleset_version_by_id,
        badges_by_game=badges_by_game,
        challenge_by_game=challenge_by_game,
    )
    return summary, unread_count


# ---------------------------------------------------------------------------
# 端點 0（新增）：GET /life/characters/{character_id}/state
# ---------------------------------------------------------------------------

@router.get("/characters/{character_id}/state", response_model=CharacterStateOut)
def get_character_state(
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> CharacterStateOut:
    """回傳角色目前八項屬性、本季高點、初始值、已結算場數與最後結算時間（數值皆字串）。"""
    character, _settings = ctx
    initial_str = _format_attr_map_str(character.initial_attributes)

    if character.status == "draft":
        return CharacterStateOut(
            character_id=character.id,
            status=character.status,
            initial_attributes=None,
            current_attributes=None,
            season_peaks=None,
            settled_games_count=0,
            last_settled_at=None,
        )

    cstate = db.execute(
        select(LifeCharacterState).where(
            LifeCharacterState.league_id == character.league_id,
            LifeCharacterState.character_id == character.id,
        )
    ).scalar_one_or_none()

    if cstate is None:
        return CharacterStateOut(
            character_id=character.id,
            status=character.status,
            initial_attributes=initial_str,
            current_attributes=initial_str,
            season_peaks=initial_str,
            settled_games_count=0,
            last_settled_at=None,
        )

    settled_count = int(
        db.execute(
            select(func.count(LifeGameResult.id))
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
        ).scalar_one()
    )

    return CharacterStateOut(
        character_id=character.id,
        status=character.status,
        initial_attributes=initial_str,
        current_attributes=_format_attr_map_str(cstate.current_attributes) or initial_str,
        season_peaks=_format_attr_map_str(cstate.season_peaks) or initial_str,
        settled_games_count=settled_count,
        last_settled_at=(cstate.updated_at if settled_count > 0 else None),
    )


# ---------------------------------------------------------------------------
# 端點 1：GET /life/characters/{character_id}/games
# ---------------------------------------------------------------------------

@router.get("/characters/{character_id}/games", response_model=CardListOut)
def list_character_games(
    cursor: str | None = Query(None),
    limit: int = Query(20, ge=1, le=50),
    pinned: bool | None = Query(None),
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> CardListOut:
    character, settings = ctx
    league_id = character.league_id
    decoded_cursor = _decode_cursor(cursor) if cursor is not None else None

    if character.status == "draft":
        return CardListOut(items=[], next_cursor=None, has_more=False)

    ruleset_versions = list_ruleset_versions(db, league_id)
    ruleset_version_by_id = {rs.id: rs.version for rs in ruleset_versions}

    ordered = _build_ordered_game_cte(
        league_id=league_id,
        season_id=character.season_id,
        character_id=character.id,
        player_id=character.player_id,
        ruleset_versions=ruleset_versions,
        fallback_caps=league_capabilities(settings),
        league_timezone=_league_timezone(settings),
    )

    filters: list[Any] = []
    if pinned is True:
        filters.append(LifeGameResult.id.is_not(None))
        filters.append(LifeGameResult.pinned.is_(True))
    elif pinned is False:
        filters.append(or_(LifeGameResult.id.is_(None), LifeGameResult.pinned.is_(False)))

    if decoded_cursor is not None:
        c_date, c_guard, c_time, c_gid = decoded_cursor
        filters.append(
            tuple_(
                ordered.c.game_date,
                ordered.c.sort_guard,
                ordered.c.sort_time,
                ordered.c.game_id,
            )
            < (c_date, c_guard, c_time, c_gid)
        )

    home_team = aliased(Team, name="bl13_home_team")
    away_team = aliased(Team, name="bl13_away_team")
    has_state_expr = exists(
        select(literal(1)).where(
            LifeCharacterState.league_id == league_id,
            LifeCharacterState.character_id == character.id,
        )
    )

    rows = db.execute(
        select(
            Game,
            LifeGameResult,
            ordered.c.sort_guard,
            ordered.c.sort_time,
            home_team,
            away_team,
            has_state_expr.label("has_active_state"),
        )
        .join(ordered, ordered.c.game_id == Game.id)
        .outerjoin(LifeGameResult, LifeGameResult.id == ordered.c.card_id)
        .outerjoin(
            home_team,
            and_(home_team.id == Game.home_team_id, home_team.league_id == league_id),
        )
        .outerjoin(
            away_team,
            and_(away_team.id == Game.away_team_id, away_team.league_id == league_id),
        )
        .where(*filters)
        .order_by(
            ordered.c.game_date.desc(),
            ordered.c.sort_guard.desc(),
            ordered.c.sort_time.desc(),
            ordered.c.game_id.desc(),
        )
        .limit(limit + 1)
    ).all()

    has_more = len(rows) > limit
    page_rows = rows[:limit]
    has_active_state = bool(page_rows[0][6]) if page_rows else False

    teams_by_id: dict[int, Team] = {}
    pending_gids: list[int] = []
    page_gids: list[int] = []
    for g, c, _sg, _st, ht, at, _has_st in page_rows:
        if ht is not None:
            teams_by_id[ht.id] = ht
        if at is not None:
            teams_by_id[at.id] = at
        page_gids.append(g.id)
        if _effective_card_state(game=g, card=c, has_active_state=has_active_state) == "pending":
            pending_gids.append(g.id)

    badges_by_game, challenge_by_game = _load_card_badges_and_challenges(
        db,
        league_id=league_id,
        character_id=character.id,
        game_ids=page_gids,
    )

    pending_scores = _pending_scores_for_games(db, league_id=league_id, game_ids=pending_gids)
    pending_teams = _pending_player_teams_for_games(
        db,
        league_id=league_id,
        season_id=character.season_id,
        player_id=character.player_id,
        game_ids=pending_gids,
    )

    items = [
        _build_card_summary(
            game=g,
            card=c,
            has_active_state=has_active_state,
            teams_by_id=teams_by_id,
            pending_scores=pending_scores,
            pending_teams=pending_teams,
            ruleset_version_by_id=ruleset_version_by_id,
            badges_by_game=badges_by_game,
            challenge_by_game=challenge_by_game,
        )
        for g, c, _sg, _st, _ht, _at, _has_st in page_rows
    ]
    next_cursor: str | None = None
    if has_more and page_rows:
        last_g, _last_c, last_guard, last_time, _ht, _at, _hs = page_rows[-1]
        next_cursor = _encode_cursor(last_g.game_date, int(last_guard), last_time, last_g.id)
    return CardListOut(items=items, next_cursor=next_cursor, has_more=has_more)


# ---------------------------------------------------------------------------
# 端點 2：GET /life/characters/{character_id}/games/{game_id}
# ---------------------------------------------------------------------------

@router.get("/characters/{character_id}/games/{game_id}", response_model=CardDetailOut)
def get_character_game_detail(
    game_id: str,
    response: Response,
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> CardDetailOut:
    character, settings = ctx
    league_id = character.league_id
    gid = _parse_positive_id(game_id)

    if character.status == "draft":
        raise not_found()

    game = db.execute(
        select(Game).where(
            Game.id == gid,
            Game.league_id == league_id,
            Game.season_id == character.season_id,
        )
    ).scalar_one_or_none()
    if game is None:
        raise not_found()

    card = db.execute(
        select(LifeGameResult).where(
            LifeGameResult.league_id == league_id,
            LifeGameResult.character_id == character.id,
            LifeGameResult.game_id == gid,
        )
    ).scalar_one_or_none()

    has_active_state = _has_active_character_state(db, character=character)
    league_tz = _league_timezone(settings)

    live_rec: PlayerGameAggregate | None = None
    if card is None:
        # 使用與列表完全相同的出賽參與依據；未定稿或本人未參與一律回 404（P01）
        if not _player_participated_in_game(
            db,
            league_id=league_id,
            season_id=character.season_id,
            player_id=character.player_id,
            game_id=gid,
        ):
            raise not_found()

    eff_state = _effective_card_state(game=game, card=card, has_active_state=has_active_state)
    skip_reason = _effective_skip_reason(game=game, card=card, effective_state=eff_state)

    # BL12 §9.1：單張卡改讀卡片自身的 ruleset_id；尚未結算（pending）或舊卡無 ruleset_id 時按比賽開賽時間解析
    card_rs: LifeRuleset | None = None
    if card is not None and eff_state != "pending" and card.ruleset_id is not None:
        card_rs = db.execute(
            select(LifeRuleset).where(
                LifeRuleset.id == card.ruleset_id,
                LifeRuleset.league_id == league_id,
            )
        ).scalar_one_or_none()
    if card_rs is None:
        versions = list_ruleset_versions(db, league_id)
        if versions:
            card_rs = resolve_game_ruleset(
                game_date=game.game_date,
                start_time=game.start_time,
                versions=versions,
                league_timezone=league_tz,
            )
    caps = (
        LeagueCapabilities.from_mapping(card_rs.capabilities)
        if card_rs is not None
        else league_capabilities(settings)
    )
    not_recorded = _not_recorded_stat_fields(caps)

    # 待結算（包含尚未建卡、改判重定稿、重開後再定稿）：一律以唯讀 BL08 取得即時正式成績
    if eff_state == "pending" and game.status == "final":
        agg = aggregate_season_games(
            db,
            league_id=league_id,
            season_id=character.season_id,
            capabilities=caps,
            game_ids=[gid],
        )
        matched = [r for r in agg.records if r.player_id == character.player_id]
        if matched:
            live_rec = matched[0]
        elif card is None:
            raise not_found()

    teams_by_id = {
        t.id: t
        for t in db.execute(
            select(Team).where(
                Team.league_id == league_id,
                Team.id.in_([game.home_team_id, game.away_team_id]),
            )
        ).scalars().all()
    }

    snap = card.stat_snapshot if (card is not None and isinstance(card.stat_snapshot, dict)) else {}
    team_id: int | None = None
    if live_rec is not None:
        team_id = live_rec.team_id
    elif isinstance(snap.get("team_id"), int):
        team_id = int(snap["team_id"])

    team_out, opp_out = _resolve_team_pair(game=game, team_id=team_id, teams_by_id=teams_by_id)
    score_out = (
        _score_from_aggregate(live_rec, game=game)
        if live_rec is not None
        else (_score_from_snapshot(snap, game=game, team_id=team_id) if snap else None)
    )
    stats_out = (
        _stats_from_aggregate(live_rec, caps=caps, not_recorded=not_recorded)
        if live_rec is not None
        else (_stats_from_snapshot(snap, caps=caps, not_recorded=not_recorded) if snap else None)
    )

    retry_sec: int | None = None
    if eff_state in ("pending", "revising"):
        retry_sec = _retry_after_seconds(revising=(eff_state == "revising"))
        response.status_code = 202
        response.headers["Retry-After"] = str(retry_sec)

    detail = card.detail if (card is not None and isinstance(card.detail, dict)) else {}
    is_ready = card is not None and eff_state == "ready"

    contrib_by_attr_source: dict[tuple[str, str], Decimal] = {}
    if is_ready:
        ev_rows = db.execute(
            select(LifeEvent.attr_code, LifeEvent.source_code, LifeEvent.delta)
            .where(
                LifeEvent.league_id == league_id,
                LifeEvent.character_id == character.id,
                LifeEvent.game_id == gid,
                LifeEvent.superseded_at.is_(None),
            )
            .order_by(LifeEvent.event_seq.asc())
        ).all()
        for attr_code, src_code, delta_val in ev_rows:
            k = (str(attr_code), str(src_code))
            contrib_by_attr_source[k] = contrib_by_attr_source.get(k, Decimal("0.00")) + Decimal(str(delta_val))

    attributes = (
        _extract_attribute_details(card, contrib_by_attr_source=contrib_by_attr_source)
        if is_ready
        else []
    )
    ruleset = str(detail["ruleset_code"]) if (is_ready and "ruleset_code" in detail) else None
    ruleset_version = card_rs.version if (is_ready and card_rs is not None) else None
    params_version = str(detail["params_version"]) if (is_ready and "params_version" in detail) else None

    prev_stats_out: CardStatsOut | None = None
    if card is not None and eff_state != "pending":
        raw_rev = card.revision if isinstance(card.revision, dict) else None
        prev_snap = raw_rev.get("previous_stat_snapshot") if isinstance(raw_rev, dict) else None
        if isinstance(prev_snap, dict):
            prev_caps = caps
            prev_rs_id = raw_rev.get("previous_ruleset_id") if isinstance(raw_rev, dict) else None
            if isinstance(prev_rs_id, int) and (card_rs is None or prev_rs_id != card_rs.id):
                prev_rs = db.execute(
                    select(LifeRuleset).where(
                        LifeRuleset.id == prev_rs_id,
                        LifeRuleset.league_id == league_id,
                    )
                ).scalar_one_or_none()
                if prev_rs is not None:
                    prev_caps = LeagueCapabilities.from_mapping(prev_rs.capabilities)
            prev_stats_out = _stats_from_snapshot(
                prev_snap,
                caps=prev_caps,
                not_recorded=_not_recorded_stat_fields(prev_caps),
            )

    revision_out = _extract_card_revision(card, effective_state=eff_state, prev_stats=prev_stats_out)
    counts_for_growth = bool(card.counts_for_growth) if is_ready else False
    data_version = int(card.data_version) if is_ready else int(game.data_version)

    badges_list: list[str] = []
    challenge_out: CardChallengeOut | None = None
    if is_ready:
        b_map, c_map = _load_card_badges_and_challenges(
            db,
            league_id=league_id,
            character_id=character.id,
            game_ids=[gid],
        )
        badges_list = b_map.get(gid, [])
        challenge_out = c_map.get(gid)

    return CardDetailOut(
        game_id=game.id,
        game_code=game.code,
        game_date=game.game_date.isoformat(),
        team=team_out,
        opponent=opp_out,
        score=score_out,
        state=eff_state,
        data_version=data_version,
        counts_for_growth=counts_for_growth,
        skip_growth_reason=skip_reason,
        stats=stats_out,
        attributes=attributes,
        pinned=bool(card.pinned) if card is not None else False,
        seen=(card.seen_at is not None) if card is not None else False,
        seen_at=card.seen_at if card is not None else None,
        ruleset=ruleset,
        ruleset_version=ruleset_version,
        params_version=params_version,
        revision=revision_out,
        retry_after_seconds=retry_sec,
        badges=badges_list,
        challenge=challenge_out,
    )


# ---------------------------------------------------------------------------
# 端點 3：PATCH /life/characters/{character_id}/games/{game_id}
# ---------------------------------------------------------------------------

@router.patch("/characters/{character_id}/games/{game_id}", response_model=None)
def patch_character_game_card(
    game_id: str,
    body: PatchGameCardIn,
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> Any:
    """只更新單張卡片的 pinned 與 seen_at；不改比賽版本、不改屬性、不觸發結算。

    只鎖單一 life_game_results 列（不鎖 life_characters），等鎖逾時（55P03）回 503 busy + Retry-After。
    """
    character, _settings = ctx
    league_id = character.league_id
    gid = _parse_positive_id(game_id)

    if character.status == "draft":
        raise not_found()

    try:
        _apply_local_lock_timeout(db)
        card = db.execute(
            select(LifeGameResult)
            .where(
                LifeGameResult.league_id == league_id,
                LifeGameResult.character_id == character.id,
                LifeGameResult.game_id == gid,
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
    except OperationalError as exc:
        if _is_lock_timeout_error(exc):
            db.rollback()
            return _busy_response()
        raise

    if card is None:
        # 與列表及單張卡共用參與判定：本人出賽且已 final 但尚未建卡回 409 card_not_ready，否則統一 404
        if _player_participated_in_game(
            db,
            league_id=league_id,
            season_id=character.season_id,
            player_id=character.player_id,
            game_id=gid,
        ):
            raise ApiError(409, "卡片尚未結算完成，請稍後再試", "card_not_ready")
        raise not_found()

    changed = False
    if body.pinned is not None and card.pinned != body.pinned:
        card.pinned = body.pinned
        changed = True
    if body.seen is True and card.seen_at is None:
        card.seen_at = datetime.now(timezone.utc)
        changed = True
    elif body.seen is False and card.seen_at is not None:
        card.seen_at = None
        changed = True

    if changed:
        db.commit()
        db.refresh(card)

    game = db.get(Game, gid)
    eff_state = (
        _effective_card_state(game=game, card=card, has_active_state=True)
        if game is not None
        else card.state
    )

    return PatchGameCardOut(
        game_id=card.game_id,
        pinned=card.pinned,
        seen=card.seen_at is not None,
        seen_at=card.seen_at,
        state=eff_state,  # type: ignore[arg-type]
        data_version=card.data_version,
    ).model_dump(mode="json")


# ---------------------------------------------------------------------------
# 端點 4：PATCH /life/characters/{character_id}/preferences
# ---------------------------------------------------------------------------

def _pref_conflict(code: str, message: str, character: LifeCharacter) -> JSONResponse:
    """與 BL06 一致的 409 回應格式，附目前角色供前端同步。"""
    char_payload = MeCharacterOut.model_validate(character).model_dump(mode="json")
    return JSONResponse(
        status_code=409,
        content={"detail": message, "code": code, "character": char_payload},
    )


@router.patch("/characters/{character_id}/preferences", response_model=None)
def patch_character_preferences(
    body: PatchPreferencesIn,
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> Any:
    """直接設定角色個人偏好（hidden、paused），後送覆蓋、重送冪等。

    - 不遞增 life_characters.version、不檢查 version（避免觸發結算重播或使進行中批次作廢）。
    - 草稿角色（draft）回 409 character_not_active；封存角色（archived）僅允許變更 hidden，改 paused 回 409。
    - 鎖定角色列時設 lock_timeout，等鎖逾時（55P03）回 503 busy + Retry-After + no-store。
    """
    readonly_char, _settings = ctx

    try:
        _apply_local_lock_timeout(db)
        character = db.execute(
            select(LifeCharacter)
            .where(
                LifeCharacter.id == readonly_char.id,
                LifeCharacter.league_id == readonly_char.league_id,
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
        return _pref_conflict("character_not_active", "角色尚未確認建立，無法變更個人偏好", character)

    target_hidden = character.hidden if body.hidden is None else body.hidden
    target_paused = character.paused if body.paused is None else body.paused

    if character.status == "archived" and body.paused is not None and target_paused != character.paused:
        return _pref_conflict("character_archived", "角色已封存，無法變更停玩狀態", character)

    if (target_hidden, target_paused) != (character.hidden, character.paused):
        character.hidden = target_hidden
        character.paused = target_paused
        character.updated_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(character)

    return PreferencesOut(
        character_id=character.id,
        status=character.status,
        version=character.version,
        hidden=character.hidden,
        paused=character.paused,
        paused_settlement_note=PAUSED_SETTLEMENT_NOTE,
        updated_at=character.updated_at,
    ).model_dump(mode="json")
