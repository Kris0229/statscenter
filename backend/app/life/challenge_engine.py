"""野球人生「下一場挑戰」純函式推導模組（BL13a，設計文件 §11.4、SPEC §3.1.3）。

純函式、不碰資料庫：
- 輸入：角色快照、玩家選擇歷程、整季已定稿比賽聚合結果、每場規則版本能力開關、
  同季尚未定稿的球隊比賽清單、聯盟目前生效能力開關。
- 輸出：每筆選擇的推導結果（status / game_id / reason_code / result_hash）與挑戰章清單。
- 嚴格落地 §11.4 全部 9 條規則，絕不影響任何屬性數值。
"""
from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, time
from enum import StrEnum
from zoneinfo import ZoneInfo

from app.life.aggregation import AppearanceStatus, PlayerGameAggregate
from app.life.capabilities import CapabilityState, LeagueCapabilities
from app.life.engine import CharacterSnapshot, _has_pitched_in_game, _is_after_activation
from app.life.milestones import BadgeAwardSpec

# 設計文件 §11.4 #7（sc-planner 核定）：會阻擋後續場次先結算（waiting_previous）的未定稿狀態；
# final、void、cancelled、postponed 不阻擋。
BLOCKING_UNFINALIZED_GAME_STATUSES: frozenset[str] = frozenset(
    {"scheduled", "in_progress", "reopened"}
)


class ChallengeTarget(StrEnum):
    """SPEC §3.1.3 五種下一場挑戰目標代碼。"""

    PLATE_APPEARANCE = "plate_appearance"  # 踏上打擊區（PA >= 1，含犧牲打）
    HIT = "hit"  # 敲出安打（H >= 1）
    WALK = "walk"  # 選到保送（BB >= 1，觸身球不計）
    STRIKEOUT = "strikeout"  # 拿下三振（投手 SO >= 1）
    APPEARANCE = "appearance"  # 一起上場（正式出賽事實）


ALL_CHALLENGE_TARGETS: tuple[ChallengeTarget, ...] = (
    ChallengeTarget.PLATE_APPEARANCE,
    ChallengeTarget.HIT,
    ChallengeTarget.WALK,
    ChallengeTarget.STRIKEOUT,
    ChallengeTarget.APPEARANCE,
)


class ChallengeStatus(StrEnum):
    """設計文件 §11.4 七種挑戰狀態值。"""

    SELECTED = "selected"
    ACHIEVED = "achieved"
    NOT_ACHIEVED = "not_achieved"
    SUPERSEDED = "superseded"
    WAITING_PREVIOUS = "waiting_previous"
    PERSONAL_GOAL_ONLY = "personal_goal_only"
    ARCHIVED = "archived"


def challenge_badge_code(target: ChallengeTarget | str) -> str:
    code = target if isinstance(target, ChallengeTarget) else ChallengeTarget(str(target))
    return f"challenge_{code.value}"


def game_scope_key(game_id: int) -> str:
    return f"game:{game_id}"


@dataclass(frozen=True)
class ChallengeChoiceInput:
    """單筆玩家挑戰選擇輸入（target_code=None 表示略過）。"""

    choice_id: int
    target_code: ChallengeTarget | None
    selected_at: datetime


@dataclass(frozen=True)
class UnfinalizedTeamGame:
    """同季尚未定稿的球隊比賽（供 §11.4 #7 等待前場結果檢查）。"""

    game_id: int
    game_date: date
    start_time: time | None
    home_team_id: int
    away_team_id: int
    status: str


@dataclass(frozen=True)
class TargetAvailability:
    """單一目標於目前聯盟規則集版本下能否自動判定與原因代碼。"""

    target_code: ChallengeTarget
    can_auto_judge: bool
    reason_code: str | None = None


@dataclass(frozen=True)
class ChallengeDerivedResult:
    """單筆選擇的決定性推導結果。"""

    choice_id: int
    target_code: ChallengeTarget | None
    status: ChallengeStatus
    game_id: int | None
    reason_code: str | None
    result_hash: str
    waiting_game_id: int | None = None
    waiting_opponent_team_id: int | None = None


@dataclass(frozen=True)
class ChallengeEvaluation:
    results: tuple[ChallengeDerivedResult, ...]
    badges: tuple[BadgeAwardSpec, ...]

    def result_for_choice(self, choice_id: int) -> ChallengeDerivedResult | None:
        for r in self.results:
            if r.choice_id == choice_id:
                return r
        return None


def compute_challenge_result_hash(
    *,
    choice_id: int,
    target_code: ChallengeTarget | None,
    status: ChallengeStatus,
    game_id: int | None,
    reason_code: str | None,
    waiting_game_id: int | None = None,
    waiting_opponent_team_id: int | None = None,
) -> str:
    payload: dict[str, object] = {
        "choice_id": choice_id,
        "target_code": target_code.value if target_code is not None else None,
        "status": status.value,
        "game_id": game_id,
        "reason_code": reason_code,
    }
    if waiting_game_id is not None or waiting_opponent_team_id is not None:
        payload["waiting_game_id"] = waiting_game_id
        payload["waiting_opponent_team_id"] = waiting_opponent_team_id
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def has_reliable_challenge_time(caps: LeagueCapabilities) -> bool:
    """§11.4 #3：只有同時開啟可信開賽時間與可信雙重賽順序才可自動判定挑戰。"""
    return (
        caps.reliable_start_time is CapabilityState.COMPLETE
        and caps.reliable_doubleheader_order is CapabilityState.COMPLETE
    )


def target_data_available(target: ChallengeTarget, caps: LeagueCapabilities) -> bool:
    """判斷某項挑戰目標在指定規則集能力開關下是否具備必要資料。"""
    if target in (ChallengeTarget.PLATE_APPEARANCE, ChallengeTarget.HIT):
        return caps.batting_core is CapabilityState.COMPLETE
    if target is ChallengeTarget.WALK:
        # SPEC §3.1.3：四壞球 >= 1，觸身球不計 → 必須同時開啟 batting_core 與 batting_bb_separate
        return (
            caps.batting_core is CapabilityState.COMPLETE
            and caps.batting_bb_separate is CapabilityState.COMPLETE
        )
    if target is ChallengeTarget.STRIKEOUT:
        return caps.pitching_core is CapabilityState.COMPLETE
    # ChallengeTarget.APPEARANCE：依正式出賽事實
    return True


def evaluate_target_availability(current_caps: LeagueCapabilities) -> tuple[TargetAvailability, ...]:
    """依聯盟目前生效規則集能力，列出五種目標是否可自動判定及原因。"""
    time_ok = has_reliable_challenge_time(current_caps)
    out: list[TargetAvailability] = []
    for target in ALL_CHALLENGE_TARGETS:
        if not time_ok:
            out.append(
                TargetAvailability(
                    target_code=target,
                    can_auto_judge=False,
                    reason_code="unreliable_game_time",
                )
            )
        elif not target_data_available(target, current_caps):
            out.append(
                TargetAvailability(
                    target_code=target,
                    can_auto_judge=False,
                    reason_code="league_not_recorded",
                )
            )
        else:
            out.append(
                TargetAvailability(
                    target_code=target,
                    can_auto_judge=True,
                    reason_code=None,
                )
            )
    return tuple(out)


def _evaluate_target_on_game(
    target: ChallengeTarget,
    rec: PlayerGameAggregate,
    caps: LeagueCapabilities,
) -> tuple[bool, bool]:
    """回傳 (is_applicable, is_achieved)。不適用時呼叫端順延至下一場（§11.4 #4、#5）。"""
    # 無正式出賽（未知或確定缺賽）→ 不適用，順延
    if rec.appearance_status is not AppearanceStatus.APPEARED:
        return False, False
    if not target_data_available(target, caps):
        return False, False

    if target is ChallengeTarget.PLATE_APPEARANCE:
        return True, (rec.batting.pa >= 1)
    if target is ChallengeTarget.HIT:
        return True, (rec.batting.h >= 1)
    if target is ChallengeTarget.WALK:
        # 嚴格只計四壞球 bb，觸身球 hp 不計
        return True, (rec.batting.bb >= 1)
    if target is ChallengeTarget.STRIKEOUT:
        # §11.4 #4、#5：投手目標必須當場有投球才適用，未投球則順延
        if not _has_pitched_in_game(rec):
            return False, False
        return True, (rec.pitching.so >= 1)
    # ChallengeTarget.APPEARANCE：已有 APPEARED 事實即達成
    return True, True


def _find_earliest_unfinalized_team_game(
    *,
    choice_selected_at: datetime,
    game_date: date,
    game_start_ts: datetime,
    team_id: int,
    unfinalized_team_games: Sequence[UnfinalizedTeamGame],
    tz: ZoneInfo,
) -> UnfinalizedTeamGame | None:
    """§11.4 #7：找出在 choice.selected_at 與本場開賽時間之間，同隊最早開賽且未定稿的比賽。"""
    selected_local_date = choice_selected_at.astimezone(tz).date()
    matched: list[UnfinalizedTeamGame] = []
    for u in unfinalized_team_games:
        if u.status not in BLOCKING_UNFINALIZED_GAME_STATUSES:
            continue
        if team_id not in (u.home_team_id, u.away_team_id):
            continue
        if u.start_time is not None:
            u_start_ts = datetime.combine(u.game_date, u.start_time, tzinfo=tz)
            if choice_selected_at < u_start_ts < game_start_ts:
                matched.append(u)
        else:
            # 缺少開賽時間的未定稿比賽：若日期落於選定日至本場比賽日（含）間，保守視為可能較早
            if selected_local_date <= u.game_date <= game_date:
                matched.append(u)
    if not matched:
        return None
    matched.sort(key=lambda u: (u.game_date, u.start_time is None, u.start_time or time.max, u.game_id))
    return matched[0]


def _make_result(
    choice: ChallengeChoiceInput,
    *,
    status: ChallengeStatus,
    game_id: int | None = None,
    reason_code: str | None = None,
    waiting_game_id: int | None = None,
    waiting_opponent_team_id: int | None = None,
) -> ChallengeDerivedResult:
    return ChallengeDerivedResult(
        choice_id=choice.choice_id,
        target_code=choice.target_code,
        status=status,
        game_id=game_id,
        reason_code=reason_code,
        waiting_game_id=waiting_game_id,
        waiting_opponent_team_id=waiting_opponent_team_id,
        result_hash=compute_challenge_result_hash(
            choice_id=choice.choice_id,
            target_code=choice.target_code,
            status=status,
            game_id=game_id,
            reason_code=reason_code,
            waiting_game_id=waiting_game_id,
            waiting_opponent_team_id=waiting_opponent_team_id,
        ),
    )


def evaluate_challenges(
    *,
    character: CharacterSnapshot,
    choices: Sequence[ChallengeChoiceInput],
    final_records: Sequence[PlayerGameAggregate],
    caps_by_game: Mapping[int, LeagueCapabilities],
    current_caps: LeagueCapabilities,
    unfinalized_team_games: Sequence[UnfinalizedTeamGame] = (),
    season_closed_at: datetime | None = None,
) -> ChallengeEvaluation:
    """純函式推導單一角色整季所有挑戰選擇的結果與挑戰章（設計文件 §11.4 #1–#9）。"""
    if not choices:
        return ChallengeEvaluation(results=(), badges=())

    tz = ZoneInfo(character.league_timezone)
    ordered_choices = sorted(choices, key=lambda c: (c.selected_at, c.choice_id))
    ordered_games = sorted(final_records, key=lambda r: (r.sort_key, r.game_id))

    # §11.4 #1：只看確認創角之後開賽的比賽（創角前不補挑戰）
    eligible_games = [rec for rec in ordered_games if _is_after_activation(rec, character)]

    results_by_choice: dict[int, ChallengeDerivedResult] = {}
    badges: list[BadgeAwardSpec] = []

    choice_idx = 0
    num_choices = len(ordered_choices)
    active_choice: ChallengeChoiceInput | None = None
    active_waiting_previous = False

    # 記錄每場「不可自動判定（時間不可信或排序不可靠）」的比賽時間／日期，供結尾決定原因碼
    unreliable_games: list[tuple[date, time | None, str]] = []

    def _advance_choices_before(cutoff_ts: datetime | None) -> None:
        nonlocal choice_idx, active_choice, active_waiting_previous
        while choice_idx < num_choices:
            c = ordered_choices[choice_idx]
            if cutoff_ts is not None and c.selected_at >= cutoff_ts:
                break
            choice_idx += 1

            # §11.4 #6、#8：新選擇（或略過）到來時，取代先前尚未結算的舊選擇
            if active_choice is not None:
                reason = "replaced_by_new_choice" if c.target_code is not None else "skipped_by_player"
                results_by_choice[active_choice.choice_id] = _make_result(
                    active_choice,
                    status=ChallengeStatus.SUPERSEDED,
                    game_id=None,
                    reason_code=reason,
                )
                active_choice = None
                active_waiting_previous = False

            if c.target_code is None:
                results_by_choice[c.choice_id] = _make_result(
                    c,
                    status=ChallengeStatus.SUPERSEDED,
                    game_id=None,
                    reason_code="skipped",
                )
            else:
                active_choice = c
                active_waiting_previous = False

    for rec in eligible_games:
        g_caps = caps_by_game.get(rec.game_id, current_caps)
        time_switches_on = has_reliable_challenge_time(g_caps)
        if not time_switches_on:
            unreliable_games.append((rec.game_date, rec.start_time, "unreliable_game_time"))
            continue
        if rec.start_time is None or not rec.ordering_reliable:
            unreliable_games.append((rec.game_date, rec.start_time, "unreliable_game_order"))
            continue

        # 本場具備可信開賽時間與可靠順序
        g_start_ts = datetime.combine(rec.game_date, rec.start_time, tzinfo=tz)
        # §11.4 #2：僅推進開賽前（嚴格早於開賽時間）的選擇；開賽後才選的不可套用
        _advance_choices_before(g_start_ts)

        if active_choice is None or active_waiting_previous:
            continue

        # §11.4 #7：若選定後至本場前有同隊未定稿比賽，標示 waiting_previous 並記下實際阻擋場次與對手
        blocking_game = _find_earliest_unfinalized_team_game(
            choice_selected_at=active_choice.selected_at,
            game_date=rec.game_date,
            game_start_ts=g_start_ts,
            team_id=rec.team_id,
            unfinalized_team_games=unfinalized_team_games,
            tz=tz,
        )
        if blocking_game is not None:
            blocking_opp_id = (
                blocking_game.away_team_id
                if rec.team_id == blocking_game.home_team_id
                else blocking_game.home_team_id
            )
            results_by_choice[active_choice.choice_id] = _make_result(
                active_choice,
                status=ChallengeStatus.WAITING_PREVIOUS,
                game_id=None,
                reason_code="previous_game_not_final",
                waiting_game_id=blocking_game.game_id,
                waiting_opponent_team_id=blocking_opp_id,
            )
            active_waiting_previous = True
            continue

        assert active_choice.target_code is not None
        is_applicable, is_achieved = _evaluate_target_on_game(
            active_choice.target_code, rec, g_caps
        )
        if not is_applicable:
            # §11.4 #5：不適用（缺欄／沒出賽／投手沒投球）→ 順延至下一場
            continue

        # §11.4 #4、#9：一筆選擇只結算一次、雙重賽不重發
        if is_achieved:
            results_by_choice[active_choice.choice_id] = _make_result(
                active_choice,
                status=ChallengeStatus.ACHIEVED,
                game_id=rec.game_id,
                reason_code=None,
            )
            badges.append(
                BadgeAwardSpec(
                    badge_code=challenge_badge_code(active_choice.target_code),
                    scope_key=game_scope_key(rec.game_id),
                    game_id=rec.game_id,
                    data_version=rec.data_version,
                )
            )
        else:
            results_by_choice[active_choice.choice_id] = _make_result(
                active_choice,
                status=ChallengeStatus.NOT_ACHIEVED,
                game_id=rec.game_id,
                reason_code="target_not_met",
            )
        active_choice = None
        active_waiting_previous = False

    # 推進晚於最後一場已定稿比賽的其餘選擇
    _advance_choices_before(None)

    # 處理仍未結算的最後一筆有效選擇
    if active_choice is not None:
        if season_closed_at is not None:
            # 設計 §12.2：賽季已封季時，未結算（含等待前場）的選擇一律由推導函式產生 archived / season_archived
            results_by_choice[active_choice.choice_id] = _make_result(
                active_choice,
                status=ChallengeStatus.ARCHIVED,
                game_id=None,
                reason_code="season_archived",
            )
        elif not active_waiting_previous:
            if not has_reliable_challenge_time(current_caps):
                results_by_choice[active_choice.choice_id] = _make_result(
                    active_choice,
                    status=ChallengeStatus.PERSONAL_GOAL_ONLY,
                    game_id=None,
                    reason_code="unreliable_game_time",
                )
            else:
                sel_local_date = active_choice.selected_at.astimezone(tz).date()
                unrel_reason: str | None = None
                for u_date, u_time, u_reason in unreliable_games:
                    if u_time is not None:
                        u_ts = datetime.combine(u_date, u_time, tzinfo=tz)
                        if active_choice.selected_at < u_ts:
                            unrel_reason = u_reason
                            break
                    elif u_date >= sel_local_date:
                        unrel_reason = u_reason
                        break
                if unrel_reason is not None:
                    results_by_choice[active_choice.choice_id] = _make_result(
                        active_choice,
                        status=ChallengeStatus.PERSONAL_GOAL_ONLY,
                        game_id=None,
                        reason_code=unrel_reason,
                    )
                else:
                    results_by_choice[active_choice.choice_id] = _make_result(
                        active_choice,
                        status=ChallengeStatus.SELECTED,
                        game_id=None,
                        reason_code=None,
                    )

    ordered_results = tuple(results_by_choice[c.choice_id] for c in ordered_choices)
    return ChallengeEvaluation(results=ordered_results, badges=tuple(badges))
