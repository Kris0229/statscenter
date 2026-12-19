"""野球人生正式賽事聚合層（BL08 · SPEC §14、§3.1.1、§17.1 D01）。

純唯讀查詢與聚合函式層，不寫入任何資料表，供 BL09 計算引擎使用：
1. 僅讀取 status == 'final' 的比賽；草稿、reopened、void 皆排除。
2. 所有查詢皆以 league_id 與 season_id 嚴格過濾，避免跨聯盟／跨賽季洩漏。
3. 先分別以 (game_id, player_id) 加總打擊列與投球列，再外連合併；二刀流只計一次出賽。
4. 歸人走 roster_id -> SeasonRoster.player_id，不過濾 SeasonRoster.status（支援季中轉隊），
   並保留該場各自 team_id。
5. Ghost（ghost_no / roster_id IS NULL）完全排除於個人歸人，不依背號猜身分。
6. 正式比分與勝負一律從 game_innings 彙總，不讀 boxscore、不用個人得分加總；可辨別和局。
7. 攻守差額（如 9 安對 8 安）原樣保留，絕不平帳或修改個人數字。
8. 查詢次數為固定常數 O(1)（最多 4–5 支 SQL），不隨比賽數或球員數線性增加。
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from datetime import date, datetime, time
from enum import StrEnum

from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.life.capabilities import (
    DEFAULT_PILOT_CAPABILITIES,
    CapabilityState,
    EventObservability,
    LeagueCapabilities,
)
from app.models.game import BattingLine, Game, GameInning, GameLineup, PitchingLine
from app.models.roster import Player, Position, SeasonRoster


class AppearanceStatus(StrEnum):
    """出賽認定三態（SPEC §14）。"""

    APPEARED = "appeared"
    UNKNOWN = "unknown"
    ABSENT_VERIFIED = "absent_verified"


class AppearanceBasis(StrEnum):
    """出賽認定依據，供稽核與下游 BL09／賽後回顧判斷來源。"""

    BATTING_PA = "batting_pa"
    PITCHING = "pitching"
    TWO_WAY = "two_way"
    INDIRECT_PINCH_RUN = "indirect_pinch_run"
    LINEUP_OR_ZERO_ONLY = "lineup_or_zero_only"
    NOT_IN_GAME_RECORD = "not_in_game_record"
    VERIFIED_ABSENCE = "verified_absence"


class TeamResult(StrEnum):
    """當場球隊勝負結果（和局不算勝；無 game_innings 時為未知）。"""

    WIN = "win"
    LOSS = "loss"
    TIE = "tie"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class OfficialScore:
    """依 game_innings 彙總之正式比分（不取 boxscore 或 BattingLine.r）。"""

    home_runs: int
    away_runs: int
    winner_team_id: int | None
    is_tie: bool
    has_innings: bool

    def result_for_team(
        self,
        team_id: int,
        *,
        home_team_id: int,
        away_team_id: int,
    ) -> TeamResult:
        if team_id not in (home_team_id, away_team_id):
            raise ValueError(
                f"team_id={team_id} 不屬於該場比賽主客隊 ({home_team_id}, {away_team_id})"
            )
        if not self.has_innings:
            return TeamResult.UNKNOWN
        if self.is_tie or self.winner_team_id is None:
            return TeamResult.TIE
        return TeamResult.WIN if team_id == self.winner_team_id else TeamResult.LOSS


@dataclass(frozen=True, order=True)
class GameSortKey:
    """決定性場次排序鍵（SPEC §14「時間基準」）。

    - 未啟用可靠開賽時間與雙重賽場序開關、或同日時間無法區分時，
      `effective_start_time` 為 `None`，比較順序嚴格等同 `(game_date, game_id)`。
    - 唯有兩項開關皆為 COMPLETE 且同日時間皆非空且互異時，才納入 `start_time`。
    """

    game_date: date
    _time_guard: tuple[int, time] = field(init=False, repr=False)
    game_id: int
    effective_start_time: time | None = field(default=None, compare=False)

    def __post_init__(self) -> None:
        guard = (
            (0, self.effective_start_time)
            if self.effective_start_time is not None
            else (1, time.min)
        )
        object.__setattr__(self, "_time_guard", guard)

    @property
    def uses_start_time(self) -> bool:
        return self.effective_start_time is not None

    @property
    def key_fields(self) -> tuple[str, ...]:
        if self.uses_start_time:
            return ("game_date", "start_time", "game_id")
        return ("game_date", "game_id")


@dataclass(frozen=True)
class BattingAggregate:
    """單場單一球員之打擊聚合結果（所有 GameLineup／BattingLine 列加總）。"""

    lineup_row_count: int = 0
    batting_line_count: int = 0
    pa: int = 0
    ab: int = 0
    bb: int = 0
    hp: int = 0
    sh: int = 0
    sf: int = 0
    r: int = 0
    h: int = 0
    b2: int = 0
    b3: int = 0
    hr: int = 0
    rbi: int = 0
    so: int = 0
    sb: int = 0
    cs: int = 0
    gidp: int = 0
    e: int = 0
    position_codes: tuple[str, ...] = ()
    is_pinch_any: bool = False


@dataclass(frozen=True)
class PitchingAggregate:
    """單場單一球員之投球聚合結果（所有 PitchingLine seq 列加總）。"""

    pitching_line_count: int = 0
    outs: int = 0
    np: int = 0
    bf: int = 0
    ab: int = 0
    h: int = 0
    hr: int = 0
    bb: int = 0
    hp: int = 0
    so: int = 0
    r: int = 0
    er: int = 0
    wp: int = 0
    gs: bool = False
    cg: bool = False
    sho: bool = False
    is_win: bool = False
    is_loss: bool = False
    is_save: bool = False
    is_hold: bool = False
    is_blown_save: bool = False
    is_save_opportunity: bool = False


EMPTY_BATTING = BattingAggregate()
EMPTY_PITCHING = PitchingAggregate()


@dataclass(frozen=True)
class GameAggregationSummary:
    """單場已定稿比賽的場次級摘要。"""

    league_id: int
    season_id: int
    game_id: int
    code: str | None
    game_date: date
    start_time: time | None
    finalized_at: datetime | None
    data_version: int
    home_team_id: int
    away_team_id: int
    official_score: OfficialScore
    sort_key: GameSortKey
    ordering_reliable: bool
    start_time_reliable: bool
    capabilities: LeagueCapabilities
    observability: EventObservability
    ghost_batting_rows: int
    ghost_pitching_rows: int
    mvp_player_id: int | None
    unattributed_batting_rows: int = 0
    unattributed_pitching_rows: int = 0
    unattributed_available_roster_players: int = 0

    @property
    def unattributed_rows(self) -> int:
        return (
            self.unattributed_batting_rows
            + self.unattributed_pitching_rows
            + self.unattributed_available_roster_players
        )


@dataclass(frozen=True)
class PlayerGameAggregate:
    """單場單一球員的完整聚合結果（每位球員每場最多一筆）。"""

    league_id: int
    season_id: int
    game_id: int
    game_code: str | None
    game_date: date
    start_time: time | None
    data_version: int
    player_id: int
    team_id: int
    opponent_team_id: int
    official_score: OfficialScore
    team_result: TeamResult
    appearance_status: AppearanceStatus
    appearance_basis: AppearanceBasis
    is_two_way: bool
    has_indirect_pinch_run_evidence: bool
    batting: BattingAggregate
    pitching: PitchingAggregate
    is_mvp: bool
    sort_key: GameSortKey
    ordering_reliable: bool
    start_time_reliable: bool
    observability: EventObservability


@dataclass(frozen=True)
class SeasonAggregationResult:
    """整個賽季（或指定場次集合）的唯讀聚合輸出。"""

    league_id: int
    season_id: int
    capabilities: LeagueCapabilities
    games: tuple[GameAggregationSummary, ...]
    records: tuple[PlayerGameAggregate, ...]

    def records_for_player(self, player_id: int) -> tuple[PlayerGameAggregate, ...]:
        return tuple(r for r in self.records if r.player_id == player_id)

    def records_for_game(self, game_id: int) -> tuple[PlayerGameAggregate, ...]:
        return tuple(r for r in self.records if r.game_id == game_id)

    def game_summary(self, game_id: int) -> GameAggregationSummary | None:
        for g in self.games:
            if g.game_id == game_id:
                return g
        return None


@dataclass
class _BattingAcc:
    team_id: int
    lineup_row_count: int = 0
    batting_line_count: int = 0
    pa: int = 0
    ab: int = 0
    bb: int = 0
    hp: int = 0
    sh: int = 0
    sf: int = 0
    r: int = 0
    h: int = 0
    b2: int = 0
    b3: int = 0
    hr: int = 0
    rbi: int = 0
    so: int = 0
    sb: int = 0
    cs: int = 0
    gidp: int = 0
    e: int = 0
    position_codes: set[str] = field(default_factory=set)
    is_pinch_any: bool = False

    def freeze(self) -> BattingAggregate:
        return BattingAggregate(
            lineup_row_count=self.lineup_row_count,
            batting_line_count=self.batting_line_count,
            pa=self.pa,
            ab=self.ab,
            bb=self.bb,
            hp=self.hp,
            sh=self.sh,
            sf=self.sf,
            r=self.r,
            h=self.h,
            b2=self.b2,
            b3=self.b3,
            hr=self.hr,
            rbi=self.rbi,
            so=self.so,
            sb=self.sb,
            cs=self.cs,
            gidp=self.gidp,
            e=self.e,
            position_codes=tuple(sorted(self.position_codes)),
            is_pinch_any=self.is_pinch_any,
        )


@dataclass
class _PitchingAcc:
    team_id: int
    pitching_line_count: int = 0
    outs: int = 0
    np: int = 0
    bf: int = 0
    ab: int = 0
    h: int = 0
    hr: int = 0
    bb: int = 0
    hp: int = 0
    so: int = 0
    r: int = 0
    er: int = 0
    wp: int = 0
    gs: bool = False
    cg: bool = False
    sho: bool = False
    is_win: bool = False
    is_loss: bool = False
    is_save: bool = False
    is_hold: bool = False
    is_blown_save: bool = False
    is_save_opportunity: bool = False

    def freeze(self) -> PitchingAggregate:
        return PitchingAggregate(
            pitching_line_count=self.pitching_line_count,
            outs=self.outs,
            np=self.np,
            bf=self.bf,
            ab=self.ab,
            h=self.h,
            hr=self.hr,
            bb=self.bb,
            hp=self.hp,
            so=self.so,
            r=self.r,
            er=self.er,
            wp=self.wp,
            gs=self.gs,
            cg=self.cg,
            sho=self.sho,
            is_win=self.is_win,
            is_loss=self.is_loss,
            is_save=self.is_save,
            is_hold=self.is_hold,
            is_blown_save=self.is_blown_save,
            is_save_opportunity=self.is_save_opportunity,
        )


def _has_pitching_appearance(pitching: PitchingAggregate) -> bool:
    """依 SPEC §14／BL04 §3.2 R2：投球未取出局但有面對打者或非零投球紀錄仍為投手出賽。"""
    if pitching.pitching_line_count == 0:
        return False
    return (
        pitching.outs > 0
        or pitching.bf > 0
        or (
            pitching.h
            + pitching.bb
            + pitching.hp
            + pitching.so
            + pitching.r
            + pitching.er
            + pitching.wp
            + pitching.np
            > 0
        )
    )


def _classify_appearance(
    *,
    batting: BattingAggregate,
    pitching: PitchingAggregate,
    capabilities: LeagueCapabilities,
) -> tuple[AppearanceStatus, AppearanceBasis, bool, bool]:
    """對出現在該場打序或投球列的球員執行 §14 出賽認定。

    回傳：(status, basis, is_two_way, has_indirect_pinch_run_evidence)。
    """
    batting_pa_appeared = batting.pa > 0
    pitching_appeared = _has_pitching_appearance(pitching)
    indirect_pr = (
        batting.batting_line_count > 0
        and batting.pa == 0
        and (batting.r + batting.sb + batting.cs > 0)
    )

    if batting_pa_appeared and pitching_appeared:
        return AppearanceStatus.APPEARED, AppearanceBasis.TWO_WAY, True, False
    if batting_pa_appeared:
        return AppearanceStatus.APPEARED, AppearanceBasis.BATTING_PA, False, False
    if pitching_appeared:
        return AppearanceStatus.APPEARED, AppearanceBasis.PITCHING, False, False
    if indirect_pr:
        if capabilities.accept_indirect_pinch_run is CapabilityState.COMPLETE:
            return (
                AppearanceStatus.APPEARED,
                AppearanceBasis.INDIRECT_PINCH_RUN,
                False,
                True,
            )
        return (
            AppearanceStatus.UNKNOWN,
            AppearanceBasis.LINEUP_OR_ZERO_ONLY,
            False,
            True,
        )
    return AppearanceStatus.UNKNOWN, AppearanceBasis.LINEUP_OR_ZERO_ONLY, False, False


def _same_day_order_info(
    *,
    game: Game,
    same_day_games: list[Game],
    caps_by_game: Mapping[int, LeagueCapabilities],
) -> tuple[GameSortKey, bool]:
    """計算該場於指定同日群組中的排序鍵與 ordering_reliable。

    規則：
    - 同日群組僅 1 場：先後無歧義（ordering_reliable=True）；
      僅當該場開關開啟且 start_time 非空時才將 start_time 放入排序鍵。
    - 同日群組 >= 2 場：唯有群組內所有場次皆啟用 reliable_start_time 與
      reliable_doubleheader_order、且皆有非空且互異的 start_time 時，
      才認定 ordering_reliable=True 並以 (game_date, start_time, game_id) 排序；
      否則 ordering_reliable=False，群組內所有場次退回 (game_date, game_id)。
    """
    game_caps = caps_by_game[game.id]
    start_time_enabled = (
        game_caps.reliable_start_time is CapabilityState.COMPLETE
        and game_caps.reliable_doubleheader_order is CapabilityState.COMPLETE
    )
    if len(same_day_games) <= 1:
        eff_time = game.start_time if (start_time_enabled and game.start_time is not None) else None
        return GameSortKey(game.game_date, game.id, eff_time), True

    all_switches_on = all(
        caps_by_game[g.id].reliable_start_time is CapabilityState.COMPLETE
        and caps_by_game[g.id].reliable_doubleheader_order is CapabilityState.COMPLETE
        for g in same_day_games
    )
    times = [g.start_time for g in same_day_games]
    all_distinct_non_null = all(t is not None for t in times) and len(set(times)) == len(times)

    if all_switches_on and all_distinct_non_null:
        return GameSortKey(game.game_date, game.id, game.start_time), True

    # 無法確定同日先後：嚴格退回 (game_date, game_id)，表定 start_time 不參與排序
    return GameSortKey(game.game_date, game.id, None), False


def aggregate_season_games(
    db: Session,
    *,
    league_id: int,
    season_id: int,
    capabilities: LeagueCapabilities = DEFAULT_PILOT_CAPABILITIES,
    game_ids: Collection[int] | None = None,
    game_capability_overrides: Mapping[int, Mapping[str, str | CapabilityState]] | None = None,
    available_rosters_by_game: Mapping[int, Mapping[int, Collection[int]]] | None = None,
) -> SeasonAggregationResult:
    """讀取單一聯盟、單一賽季內所有已定稿比賽，按人聚合投打與出勤資料。

    Args:
        db: SQLAlchemy Session（本函式純唯讀，不執行任何寫入）。
        league_id: 必傳，所有查詢嚴格過濾此聯盟。
        season_id: 必傳，所有查詢嚴格過濾此賽季。
        capabilities: 聯盟能力開關設定，預設為 BL04 §4.1 試辦保守設定。
        game_ids: 選填，只聚合指定之場次 ID（仍須屬同聯盟、同賽季且 status=='final'）。
        game_capability_overrides: 選填，按場次覆寫能力開關（game_id -> {key: state}）。
        available_rosters_by_game: 選填，當場可出賽名單（game_id -> {team_id: [player_id, ...]}）。
            唯有該場 `game_available_roster == COMPLETE` 時，名列其中卻未出賽者才輸出
            `ABSENT_VERIFIED`；能力未開啟時絕不輸出 `ABSENT_VERIFIED`（降級為 `UNKNOWN`）。
    """
    # Query 1：讀取所有符合 league_id + season_id + status=='final' 的比賽
    games_stmt = (
        select(Game)
        .where(
            Game.league_id == league_id,
            Game.season_id == season_id,
            Game.status == "final",
        )
        .order_by(Game.game_date.asc(), Game.id.asc())
    )
    if game_ids is not None:
        target_ids = sorted(set(game_ids))
        if not target_ids:
            return SeasonAggregationResult(
                league_id=league_id,
                season_id=season_id,
                capabilities=capabilities,
                games=(),
                records=(),
            )
        games_stmt = games_stmt.where(Game.id.in_(target_ids))

    games: list[Game] = list(db.execute(games_stmt).scalars().all())
    if not games:
        return SeasonAggregationResult(
            league_id=league_id,
            season_id=season_id,
            capabilities=capabilities,
            games=(),
            records=(),
        )

    final_game_ids = [g.id for g in games]
    game_by_id = {g.id: g for g in games}

    # 解析每場有效能力開關（聯盟預設 + 選填場次覆寫）
    overrides_map = game_capability_overrides or {}
    caps_by_game: dict[int, LeagueCapabilities] = {}
    obs_by_game: dict[int, EventObservability] = {}
    for g in games:
        g_caps = capabilities.with_overrides(overrides_map.get(g.id))
        caps_by_game[g.id] = g_caps
        obs_by_game[g.id] = g_caps.observability()

    # Query 2：從 game_innings 彙總正式比分（絕不用 BattingLine.r 或 boxscore）
    innings_stmt = (
        select(
            GameInning.game_id,
            func.coalesce(func.sum(GameInning.away_runs), 0).label("away_runs"),
            func.coalesce(func.sum(func.coalesce(GameInning.home_runs, 0)), 0).label("home_runs"),
            func.count(GameInning.id).label("inning_count"),
        )
        .where(
            GameInning.league_id == league_id,
            GameInning.game_id.in_(final_game_ids),
        )
        .group_by(GameInning.game_id)
    )
    inning_rows = {row.game_id: row for row in db.execute(innings_stmt).all()}

    official_score_by_game: dict[int, OfficialScore] = {}
    for g in games:
        irow = inning_rows.get(g.id)
        if irow is None:
            home_runs, away_runs, has_innings = 0, 0, False
        else:
            home_runs = int(irow.home_runs)
            away_runs = int(irow.away_runs)
            has_innings = int(irow.inning_count) > 0

        if not has_innings:
            # 無任何 game_innings 列時不可算成 0:0 和局（標為無勝隊且非和局，team_result 為 UNKNOWN）
            winner_team_id: int | None = None
            is_tie = False
        elif home_runs > away_runs:
            winner_team_id = g.home_team_id
            is_tie = False
        elif away_runs > home_runs:
            winner_team_id = g.away_team_id
            is_tie = False
        else:
            winner_team_id = None
            is_tie = True

        official_score_by_game[g.id] = OfficialScore(
            home_runs=home_runs,
            away_runs=away_runs,
            winner_team_id=winner_team_id,
            is_tie=is_tie,
            has_innings=has_innings,
        )

    # Query 3：批次讀取打序與打擊列（不過濾 SeasonRoster.status，跨 active/inactive 歸人）
    batting_stmt = (
        select(
            GameLineup.game_id,
            GameLineup.team_id,
            GameLineup.roster_id,
            GameLineup.ghost_no,
            GameLineup.is_pinch,
            SeasonRoster.player_id,
            Position.code.label("position_code"),
            BattingLine.id.label("batting_line_id"),
            BattingLine.pa,
            BattingLine.ab,
            BattingLine.bb,
            BattingLine.hp,
            BattingLine.sh,
            BattingLine.sf,
            BattingLine.r,
            BattingLine.h,
            BattingLine.b2,
            BattingLine.b3,
            BattingLine.hr,
            BattingLine.rbi,
            BattingLine.so,
            BattingLine.sb,
            BattingLine.cs,
            BattingLine.gidp,
            BattingLine.e,
        )
        .outerjoin(
            SeasonRoster,
            and_(
                SeasonRoster.id == GameLineup.roster_id,
                SeasonRoster.league_id == league_id,
                SeasonRoster.season_id == season_id,
            ),
        )
        .outerjoin(
            BattingLine,
            and_(
                BattingLine.lineup_id == GameLineup.id,
                BattingLine.league_id == league_id,
            ),
        )
        .outerjoin(
            Position,
            and_(
                Position.id == GameLineup.position_id,
                Position.league_id == league_id,
            ),
        )
        .where(
            GameLineup.league_id == league_id,
            GameLineup.game_id.in_(final_game_ids),
        )
    )

    batting_acc_by_key: dict[tuple[int, int], _BattingAcc] = {}
    ghost_batting_rows: dict[int, int] = defaultdict(int)
    unattributed_batting_rows: dict[int, int] = defaultdict(int)
    roster_to_player: dict[int, int] = {}

    for row in db.execute(batting_stmt).all():
        if row.roster_id is None or row.ghost_no is not None:
            ghost_batting_rows[row.game_id] += 1
            continue
        if row.player_id is None:
            # roster 不屬於目標聯盟或賽季：不歸人且記入稽核計數
            unattributed_batting_rows[row.game_id] += 1
            continue
        roster_to_player[row.roster_id] = row.player_id
        key = (row.game_id, row.player_id)
        acc = batting_acc_by_key.get(key)
        if acc is None:
            acc = _BattingAcc(team_id=row.team_id)
            batting_acc_by_key[key] = acc
        acc.lineup_row_count += 1
        acc.is_pinch_any = acc.is_pinch_any or bool(row.is_pinch)
        if row.position_code is not None:
            acc.position_codes.add(row.position_code)
        if row.batting_line_id is not None:
            acc.batting_line_count += 1
            acc.pa += int(row.pa)
            acc.ab += int(row.ab)
            acc.bb += int(row.bb)
            acc.hp += int(row.hp)
            acc.sh += int(row.sh)
            acc.sf += int(row.sf)
            acc.r += int(row.r)
            acc.h += int(row.h)
            acc.b2 += int(row.b2)
            acc.b3 += int(row.b3)
            acc.hr += int(row.hr)
            acc.rbi += int(row.rbi)
            acc.so += int(row.so)
            acc.sb += int(row.sb)
            acc.cs += int(row.cs)
            acc.gidp += int(row.gidp)
            acc.e += int(row.e)

    # Query 4：批次讀取投球列（獨立於打序，支援同場多筆 seq 與跨 active/inactive 歸人）
    pitching_stmt = (
        select(
            PitchingLine.game_id,
            PitchingLine.team_id,
            PitchingLine.roster_id,
            PitchingLine.ghost_no,
            SeasonRoster.player_id,
            PitchingLine.outs,
            PitchingLine.np,
            PitchingLine.bf,
            PitchingLine.ab,
            PitchingLine.h,
            PitchingLine.hr,
            PitchingLine.bb,
            PitchingLine.hp,
            PitchingLine.so,
            PitchingLine.r,
            PitchingLine.er,
            PitchingLine.wp,
            PitchingLine.gs,
            PitchingLine.cg,
            PitchingLine.sho,
            PitchingLine.is_win,
            PitchingLine.is_loss,
            PitchingLine.is_save,
            PitchingLine.is_hold,
            PitchingLine.is_blown_save,
            PitchingLine.is_save_opportunity,
        )
        .outerjoin(
            SeasonRoster,
            and_(
                SeasonRoster.id == PitchingLine.roster_id,
                SeasonRoster.league_id == league_id,
                SeasonRoster.season_id == season_id,
            ),
        )
        .where(
            PitchingLine.league_id == league_id,
            PitchingLine.game_id.in_(final_game_ids),
        )
    )

    pitching_acc_by_key: dict[tuple[int, int], _PitchingAcc] = {}
    ghost_pitching_rows: dict[int, int] = defaultdict(int)
    unattributed_pitching_rows: dict[int, int] = defaultdict(int)

    for row in db.execute(pitching_stmt).all():
        if row.roster_id is None or row.ghost_no is not None:
            ghost_pitching_rows[row.game_id] += 1
            continue
        if row.player_id is None:
            # roster 不屬於目標聯盟或賽季：不歸人且記入稽核計數
            unattributed_pitching_rows[row.game_id] += 1
            continue
        roster_to_player[row.roster_id] = row.player_id
        key = (row.game_id, row.player_id)
        acc = pitching_acc_by_key.get(key)
        if acc is None:
            acc = _PitchingAcc(team_id=row.team_id)
            pitching_acc_by_key[key] = acc
        acc.pitching_line_count += 1
        acc.outs += int(row.outs)
        acc.np += int(row.np)
        acc.bf += int(row.bf)
        acc.ab += int(row.ab)
        acc.h += int(row.h)
        acc.hr += int(row.hr)
        acc.bb += int(row.bb)
        acc.hp += int(row.hp)
        acc.so += int(row.so)
        acc.r += int(row.r)
        acc.er += int(row.er)
        acc.wp += int(row.wp)
        acc.gs = acc.gs or bool(row.gs)
        acc.cg = acc.cg or bool(row.cg)
        acc.sho = acc.sho or bool(row.sho)
        acc.is_win = acc.is_win or bool(row.is_win)
        acc.is_loss = acc.is_loss or bool(row.is_loss)
        acc.is_save = acc.is_save or bool(row.is_save)
        acc.is_hold = acc.is_hold or bool(row.is_hold)
        acc.is_blown_save = acc.is_blown_save or bool(row.is_blown_save)
        acc.is_save_opportunity = acc.is_save_opportunity or bool(row.is_save_opportunity)

    # Query 5（選填，僅當有未在投打列出現的 mvp_roster_id 時執行 1 支查詢）
    missing_mvp_rosters = sorted(
        {
            g.mvp_roster_id
            for g in games
            if g.mvp_roster_id is not None and g.mvp_roster_id not in roster_to_player
        }
    )
    if missing_mvp_rosters:
        mvp_stmt = select(SeasonRoster.id, SeasonRoster.player_id).where(
            SeasonRoster.league_id == league_id,
            SeasonRoster.season_id == season_id,
            SeasonRoster.id.in_(missing_mvp_rosters),
        )
        for rid, pid in db.execute(mvp_stmt).all():
            roster_to_player[rid] = pid

    mvp_player_by_game: dict[int, int | None] = {
        g.id: (roster_to_player.get(g.mvp_roster_id) if g.mvp_roster_id is not None else None)
        for g in games
    }

    # 同日場次索引（按球隊與按球員分別收集，精準判斷雙重賽同日先後可靠度）
    games_by_date_team: dict[tuple[date, int], list[Game]] = defaultdict(list)
    for g in games:
        games_by_date_team[(g.game_date, g.home_team_id)].append(g)
        games_by_date_team[(g.game_date, g.away_team_id)].append(g)

    # 先建立每場每人的參與鍵（外連合併打擊與投球 + 選填可出賽名單）
    keys_by_game: dict[int, set[int]] = defaultdict(set)
    for gid, pid in batting_acc_by_key:
        keys_by_game[gid].add(pid)
    for gid, pid in pitching_acc_by_key:
        keys_by_game[gid].add(pid)

    # 預先整理每個 (game_id, player_id) 的當場可出賽名單隊籍（不覆蓋已有投打紀錄者），
    # 並以單支批次查詢驗證 player_id 確實屬於本聯盟；不屬於本聯盟者一律忽略並計數。
    available_team_by_key: dict[tuple[int, int], int] = {}
    unattributed_available_roster_players: dict[int, int] = defaultdict(int)
    if available_rosters_by_game:
        candidate_available_pids: set[int] = set()
        scoped_available_entries: list[tuple[int, int, int]] = []
        for gid, teams_map in available_rosters_by_game.items():
            g = game_by_id.get(gid)
            if g is None:
                continue
            for tid, pids in teams_map.items():
                if tid not in (g.home_team_id, g.away_team_id):
                    continue
                for pid in dict.fromkeys(pids):
                    candidate_available_pids.add(pid)
                    scoped_available_entries.append((gid, tid, pid))

        valid_league_player_ids: set[int] = set()
        if candidate_available_pids:
            valid_players_stmt = select(Player.id).where(
                Player.league_id == league_id,
                Player.id.in_(sorted(candidate_available_pids)),
            )
            valid_league_player_ids = set(db.execute(valid_players_stmt).scalars().all())

        for gid, tid, pid in scoped_available_entries:
            if pid not in valid_league_player_ids:
                unattributed_available_roster_players[gid] += 1
                continue
            if (gid, pid) not in batting_acc_by_key and (gid, pid) not in pitching_acc_by_key:
                available_team_by_key[(gid, pid)] = tid
                keys_by_game[gid].add(pid)

    games_by_date_player: dict[tuple[date, int], list[Game]] = defaultdict(list)
    for gid, pids in keys_by_game.items():
        g = game_by_id[gid]
        for pid in pids:
            games_by_date_player[(g.game_date, pid)].append(g)

    # 組裝場次級摘要
    game_summaries: list[GameAggregationSummary] = []
    for g in games:
        g_caps = caps_by_game[g.id]
        # 場次層級：聯集主客隊當日出賽場次（任一隊同日雙重賽即受檢核）
        same_day_for_game_map = {
            sg.id: sg
            for sg in (
                games_by_date_team[(g.game_date, g.home_team_id)]
                + games_by_date_team[(g.game_date, g.away_team_id)]
            )
        }
        g_sort_key, g_ordering_reliable = _same_day_order_info(
            game=g,
            same_day_games=list(same_day_for_game_map.values()),
            caps_by_game=caps_by_game,
        )
        g_start_time_reliable = (
            g_caps.reliable_start_time is CapabilityState.COMPLETE and g.start_time is not None
        )
        game_summaries.append(
            GameAggregationSummary(
                league_id=g.league_id,
                season_id=g.season_id,
                game_id=g.id,
                code=g.code,
                game_date=g.game_date,
                start_time=g.start_time,
                finalized_at=g.finalized_at,
                data_version=g.data_version,
                home_team_id=g.home_team_id,
                away_team_id=g.away_team_id,
                official_score=official_score_by_game[g.id],
                sort_key=g_sort_key,
                ordering_reliable=g_ordering_reliable,
                start_time_reliable=g_start_time_reliable,
                capabilities=g_caps,
                observability=obs_by_game[g.id],
                ghost_batting_rows=ghost_batting_rows[g.id],
                ghost_pitching_rows=ghost_pitching_rows[g.id],
                mvp_player_id=mvp_player_by_game[g.id],
                unattributed_batting_rows=unattributed_batting_rows[g.id],
                unattributed_pitching_rows=unattributed_pitching_rows[g.id],
                unattributed_available_roster_players=unattributed_available_roster_players[g.id],
            )
        )
    game_summaries.sort(key=lambda s: s.sort_key)

    # 組裝每人每場聚合結果
    records: list[PlayerGameAggregate] = []
    for g in games:
        g_caps = caps_by_game[g.id]
        g_obs = obs_by_game[g.id]
        score = official_score_by_game[g.id]
        mvp_pid = mvp_player_by_game[g.id]
        g_start_time_reliable = (
            g_caps.reliable_start_time is CapabilityState.COMPLETE and g.start_time is not None
        )

        for pid in sorted(keys_by_game[g.id]):
            key = (g.id, pid)
            b_acc = batting_acc_by_key.get(key)
            p_acc = pitching_acc_by_key.get(key)

            if b_acc is not None or p_acc is not None:
                team_id = b_acc.team_id if b_acc is not None else p_acc.team_id  # type: ignore[union-attr]
                batting = b_acc.freeze() if b_acc is not None else EMPTY_BATTING
                pitching = p_acc.freeze() if p_acc is not None else EMPTY_PITCHING
                status, basis, is_two_way, has_indirect_pr = _classify_appearance(
                    batting=batting,
                    pitching=pitching,
                    capabilities=g_caps,
                )
            else:
                team_id = available_team_by_key[key]
                batting = EMPTY_BATTING
                pitching = EMPTY_PITCHING
                is_two_way = False
                has_indirect_pr = False
                if g_caps.game_available_roster is CapabilityState.COMPLETE:
                    status = AppearanceStatus.ABSENT_VERIFIED
                    basis = AppearanceBasis.VERIFIED_ABSENCE
                else:
                    # 沒有當場可出賽名單能力時，絕不輸出確定缺賽
                    status = AppearanceStatus.UNKNOWN
                    basis = AppearanceBasis.NOT_IN_GAME_RECORD

            opponent_team_id = g.away_team_id if team_id == g.home_team_id else g.home_team_id
            team_result = score.result_for_team(
                team_id,
                home_team_id=g.home_team_id,
                away_team_id=g.away_team_id,
            )

            # 球員層級同日排序可靠度：考量該球員與其當場球隊同日所有已定稿比賽
            same_day_player_map = {
                sg.id: sg
                for sg in (
                    games_by_date_player[(g.game_date, pid)]
                    + games_by_date_team[(g.game_date, team_id)]
                )
            }
            p_sort_key, p_ordering_reliable = _same_day_order_info(
                game=g,
                same_day_games=list(same_day_player_map.values()),
                caps_by_game=caps_by_game,
            )

            records.append(
                PlayerGameAggregate(
                    league_id=g.league_id,
                    season_id=g.season_id,
                    game_id=g.id,
                    game_code=g.code,
                    game_date=g.game_date,
                    start_time=g.start_time,
                    data_version=g.data_version,
                    player_id=pid,
                    team_id=team_id,
                    opponent_team_id=opponent_team_id,
                    official_score=score,
                    team_result=team_result,
                    appearance_status=status,
                    appearance_basis=basis,
                    is_two_way=is_two_way,
                    has_indirect_pinch_run_evidence=has_indirect_pr,
                    batting=batting,
                    pitching=pitching,
                    is_mvp=(mvp_pid is not None and mvp_pid == pid),
                    sort_key=p_sort_key,
                    ordering_reliable=p_ordering_reliable,
                    start_time_reliable=g_start_time_reliable,
                    observability=g_obs,
                )
            )

    records.sort(key=lambda r: (r.sort_key, r.player_id))

    return SeasonAggregationResult(
        league_id=league_id,
        season_id=season_id,
        capabilities=capabilities,
        games=tuple(game_summaries),
        records=tuple(records),
    )
