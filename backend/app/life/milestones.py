"""野球人生季里程碑純函式推導模組（BL13a，設計文件 §11.3、SPEC §3.1.2、§10.1）。

純函式、不碰資料庫：
- 四種季里程碑：本季首安（season_first_hit）、單季 20 安（season_hits_20）、
  本季首次奪三振（season_first_so）、本季第 10 場出賽（season_games_10）。
- 創角前的已定稿場次也計入（SPEC §2.1、§10.1：季中創角回補統計里程碑）。
- 只累計該場歸屬規則版本下資料可用的場次，不可用的場次略過且不當成零。
- 每次整季重播重新推導，改判後達標場次會正確移動或撤銷，不影響任何屬性數值。
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from app.life.aggregation import AppearanceStatus, PlayerGameAggregate
from app.life.capabilities import CapabilityState, LeagueCapabilities


class MilestoneCode(StrEnum):
    """M1 四種季里程碑代碼（SPEC §3.1.2、§16.1）。"""

    SEASON_FIRST_HIT = "season_first_hit"
    SEASON_HITS_20 = "season_hits_20"
    SEASON_FIRST_SO = "season_first_so"
    SEASON_GAMES_10 = "season_games_10"


MILESTONE_TARGETS: tuple[tuple[MilestoneCode, int], ...] = (
    (MilestoneCode.SEASON_FIRST_HIT, 1),
    (MilestoneCode.SEASON_HITS_20, 20),
    (MilestoneCode.SEASON_FIRST_SO, 1),
    (MilestoneCode.SEASON_GAMES_10, 10),
)


@dataclass(frozen=True)
class BadgeAwardSpec:
    """推導產出的有效徽章規格（季里程碑與挑戰章共用結構）。"""

    badge_code: str
    scope_key: str
    game_id: int
    data_version: int


@dataclass(frozen=True)
class MilestoneProgress:
    """單項季里程碑的累計進度；資料不可用時 observable=False 且 current/remaining 為 None。"""

    code: MilestoneCode
    current: int | None
    target: int
    remaining: int | None
    achieved: bool
    game_id: int | None
    game_date: date | None
    observable: bool
    reason_code: str | None = None


@dataclass(frozen=True)
class MilestoneEvaluation:
    badges: tuple[BadgeAwardSpec, ...]
    progress: tuple[MilestoneProgress, ...]


def season_scope_key(season_id: int) -> str:
    return f"season:{season_id}"


def evaluate_milestones(
    *,
    season_id: int,
    records: Sequence[PlayerGameAggregate],
    caps_by_game: Mapping[int, LeagueCapabilities],
    current_caps: LeagueCapabilities,
) -> MilestoneEvaluation:
    """依引擎順序累計整季已定稿場次（含創角前），推導四種季里程碑徽章與進度。"""
    ordered = sorted(records, key=lambda r: (r.sort_key, r.game_id))
    scope = season_scope_key(season_id)

    hits_total = 0
    hits_obs_games = 0
    first_hit_hit: tuple[int, date, int] | None = None
    hits_20_hit: tuple[int, date, int] | None = None

    so_total = 0
    so_obs_games = 0
    first_so_hit: tuple[int, date, int] | None = None

    appeared_total = 0
    games_10_hit: tuple[int, date, int] | None = None

    for rec in ordered:
        g_caps = caps_by_game.get(rec.game_id, current_caps)

        if g_caps.batting_core is CapabilityState.COMPLETE:
            hits_obs_games += 1
            hits_total += rec.batting.h
            if first_hit_hit is None and hits_total >= 1:
                first_hit_hit = (rec.game_id, rec.game_date, rec.data_version)
            if hits_20_hit is None and hits_total >= 20:
                hits_20_hit = (rec.game_id, rec.game_date, rec.data_version)

        if g_caps.pitching_core is CapabilityState.COMPLETE:
            so_obs_games += 1
            so_total += rec.pitching.so
            if first_so_hit is None and so_total >= 1:
                first_so_hit = (rec.game_id, rec.game_date, rec.data_version)

        if rec.appearance_status is AppearanceStatus.APPEARED:
            appeared_total += 1
            if games_10_hit is None and appeared_total >= 10:
                games_10_hit = (rec.game_id, rec.game_date, rec.data_version)

    hits_observable = (hits_obs_games > 0) or (current_caps.batting_core is CapabilityState.COMPLETE)
    so_observable = (so_obs_games > 0) or (current_caps.pitching_core is CapabilityState.COMPLETE)
    games_observable = True

    badges: list[BadgeAwardSpec] = []
    progress: list[MilestoneProgress] = []

    def _add(
        code: MilestoneCode,
        target: int,
        total: int,
        obs: bool,
        hit_info: tuple[int, date, int] | None,
    ) -> None:
        if hit_info is not None:
            gid, gdate, dv = hit_info
            badges.append(
                BadgeAwardSpec(
                    badge_code=code.value,
                    scope_key=scope,
                    game_id=gid,
                    data_version=dv,
                )
            )
            progress.append(
                MilestoneProgress(
                    code=code,
                    current=total,
                    target=target,
                    remaining=0,
                    achieved=True,
                    game_id=gid,
                    game_date=gdate,
                    observable=True,
                    reason_code=None,
                )
            )
            return

        if not obs:
            progress.append(
                MilestoneProgress(
                    code=code,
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
            return

        progress.append(
            MilestoneProgress(
                code=code,
                current=total,
                target=target,
                remaining=max(0, target - total),
                achieved=False,
                game_id=None,
                game_date=None,
                observable=True,
                reason_code=None,
            )
        )

    _add(MilestoneCode.SEASON_FIRST_HIT, 1, hits_total, hits_observable, first_hit_hit)
    _add(MilestoneCode.SEASON_HITS_20, 20, hits_total, hits_observable, hits_20_hit)
    _add(MilestoneCode.SEASON_FIRST_SO, 1, so_total, so_observable, first_so_hit)
    _add(MilestoneCode.SEASON_GAMES_10, 10, appeared_total, games_observable, games_10_hit)

    return MilestoneEvaluation(badges=tuple(badges), progress=tuple(progress))


def pick_next_milestone(progress: Sequence[MilestoneProgress]) -> MilestoneProgress | None:
    """選出 GET /life/me 顯示的下一個里程碑（優先挑最接近達標且可觀測的未達成項目）。"""
    candidates = [p for p in progress if (not p.achieved) and p.observable and p.current is not None]
    if not candidates:
        return None
    # 依完成比例降冪；同分時以尚差較少者優先，再依標準定義順序
    order_idx = {code: idx for idx, (code, _) in enumerate(MILESTONE_TARGETS)}
    return max(
        candidates,
        key=lambda p: (
            (p.current or 0) / p.target,
            -(p.remaining if p.remaining is not None else p.target),
            -order_idx[p.code],
        ),
    )
