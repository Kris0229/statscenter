"""野球人生年度球探報告產生器與歷代角色／報告 API（BL14a，設計 §12.3–§12.5）。

兩項職責：
1. 供結算程序呼叫的 `sync_season_summaries_for_characters()`：
   - 僅於已封季賽季執行；不載入全季事件，只讀既有 ready 卡片快照、有效徽章、角色現值與授權參照池。
   - 呼叫純函式 `template_match.match_player_template_side()` 產出報告內容與決定性雜湊。
   - 以 `advisory_xact_lock(life_summary:{league}:{char})` 串行並發寫入，僅內容雜湊有變才寫入新版本（舊版本保留）。
2. 玩家本人端點（掛於 `/api/v1/life`）：
   - `GET /characters`：本人的歷代角色（跨季列表，固定查詢次數）。
   - `GET /characters/{character_id}/summary`：本人的年度報告最新版；讀取當下即時檢查參照球員授權（S01），
     未封季回 409、未產生回 202 + Retry-After。
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Principal
from app.core.errors import ApiError
from app.db.session import get_db
from app.life.access import (
    advisory_xact_lock,
    bound_player,
    get_life_principal,
    league_capabilities,
    require_league_life_on,
)
from app.life.capabilities import CapabilityState, LeagueCapabilities
from app.life.cards import (
    _owned_character_readonly,
    _retry_after_seconds,
)
from app.life.milestones import MilestoneCode
from app.life.models import (
    LifeBadge,
    LifeCharacter,
    LifeCharacterState,
    LifeGameResult,
    LifeLeagueSettings,
    LifeRefPlayer,
    LifeSeasonClosure,
    LifeSeasonSummary,
)
from app.life.r1_params import ALL_ATTRIBUTES, LineageCode
from app.life.rulesets import list_ruleset_versions
from app.life.schemas_summaries import (
    CharacterHistoryItemOut,
    CharacterHistoryListOut,
    SeasonSummaryOut,
    SummaryAttributesOut,
    SummaryBadgeHighlightOut,
    SummaryBattingTotalsOut,
    SummaryCurvePointOut,
    SummaryHighlightsOut,
    SummaryMvpGameOut,
    SummaryPitchingTotalsOut,
    SummaryRealityStatsOut,
    SummaryStyleOut,
    SummaryTemplateTrackOut,
    SummaryTopGameOut,
)
from app.life.template_match import (
    ALGORITHM_VERSION,
    POSITIONING_NOTICE_CODE,
    BatterSeasonMetrics,
    PeerSample,
    PitcherSeasonMetrics,
    PlayerSide,
    RefPlayerCandidate,
    match_player_template_side,
)
from app.models.game import Game
from app.models.roster import Season, Team

router = APIRouter()

_ATTR_ORDER: tuple[str, ...] = tuple(a.value for a in ALL_ATTRIBUTES)
_MILESTONE_CODE_SET = frozenset(m.value for m in MilestoneCode)
_PERSONAL_VIEW_USE = "personal_view"
_SUMMARY_CHUNK_SIZE = 50


def is_ref_player_display_allowed(ref: LifeRefPlayer | None, *, now: datetime) -> bool:
    """SPEC §5.4、§11、S01：讀取與比對當下逐項驗證參照球員可否顯示姓名與使用。"""
    if ref is None:
        return False
    if not ref.enabled:
        return False
    if ref.taken_down_at is not None:
        return False
    if ref.expires_at is not None and ref.expires_at <= now:
        return False
    allowed = ref.allowed_uses if isinstance(ref.allowed_uses, list) else []
    return _PERSONAL_VIEW_USE in allowed


def _q2_str(val: Decimal | int | str) -> str:
    return f"{Decimal(str(val)):.2f}"


def _ref_row_to_candidate(ref: LifeRefPlayer) -> RefPlayerCandidate | None:
    stats = ref.stats if isinstance(ref.stats, dict) else {}
    positions = tuple(str(p) for p in (ref.positions or ()))

    def _opt_int(key: str) -> int | None:
        v = stats.get(key)
        return None if v is None else int(v)

    if ref.player_type == "batter":
        pa = int(stats.get("pa", 0))
        return RefPlayerCandidate(
            ref_id=ref.id,
            source=ref.source,
            pool_tier=ref.pool_tier,  # type: ignore[arg-type]
            data_season=ref.data_season,
            player_type="batter",
            batter=BatterSeasonMetrics(
                pa=pa,
                ab=_opt_int("ab"),
                h=_opt_int("h"),
                b2=_opt_int("b2"),
                b3=_opt_int("b3"),
                hr=_opt_int("hr"),
                so=_opt_int("so"),
                bb=_opt_int("bb"),
                sb=_opt_int("sb"),
                positions=positions,
            ),
            positions=positions,
        )
    if ref.player_type == "pitcher":
        outs = int(stats.get("outs", 0))
        return RefPlayerCandidate(
            ref_id=ref.id,
            source=ref.source,
            pool_tier=ref.pool_tier,  # type: ignore[arg-type]
            data_season=ref.data_season,
            player_type="pitcher",
            pitcher=PitcherSeasonMetrics(
                outs=outs,
                bf=_opt_int("bf"),
                so=_opt_int("so"),
                bb=_opt_int("bb"),
                hp=_opt_int("hp"),
                h=_opt_int("h"),
                appearances=int(stats.get("appearances", 0)),
                positions=positions,
            ),
            positions=positions,
        )
    return None


def _aggregate_card_snapshots_for_character(
    cards: Sequence[tuple[int, str, int | None, dict[str, Any]]],
    *,
    caps_by_rs_id: dict[int, LeagueCapabilities],
    fallback_caps: LeagueCapabilities,
) -> tuple[dict[str, Any], BatterSeasonMetrics, PitcherSeasonMetrics, list[str], bool]:
    """依單一角色整季 ready 卡片快照彙總現實成績（逐欄尊重每場規則版本開關）與模板維度輸入。

    每筆輸入為 `(game_id, game_date_iso, ruleset_id, stat_snapshot)`。
    """
    games_appeared = 0
    pitching_appearances = 0

    bat_sums: dict[str, int] = {
        k: 0
        for k in ("pa", "ab", "h", "b2", "b3", "hr", "r", "rbi", "bb", "hp", "bb_hp", "so", "sb", "cs", "sh", "sf", "e")
    }
    pit_sums: dict[str, int] = {k: 0 for k in ("outs", "bf", "h", "hr", "bb", "hp", "so", "r", "er")}
    bat_obs: dict[str, bool] = {k: False for k in bat_sums}
    pit_obs: dict[str, bool] = {k: False for k in pit_sums}
    pos_set: list[str] = []
    any_mvp_obs = False
    mvp_games: list[dict[str, Any]] = []

    for gid, gdate_iso, rs_id, snap in cards:
        if not isinstance(snap, dict):
            continue
        caps = caps_by_rs_id.get(rs_id, fallback_caps) if rs_id is not None else fallback_caps
        bat = snap.get("batting") if isinstance(snap.get("batting"), dict) else {}
        pit = snap.get("pitching") if isinstance(snap.get("pitching"), dict) else {}

        if str(snap.get("appearance_status", "unknown")) == "appeared":
            games_appeared += 1

        if caps.game_mvp is CapabilityState.COMPLETE:
            any_mvp_obs = True
            if bool(snap.get("is_mvp", False)):
                mvp_games.append({"game_id": gid, "game_date": gdate_iso})

        if caps.batting_core is CapabilityState.COMPLETE:
            for k in ("pa", "ab", "h", "so"):
                bat_obs[k] = True
                bat_sums[k] += int(bat.get(k, 0))
            bat_obs["bb_hp"] = True
            bat_sums["bb_hp"] += int(bat.get("bb", 0)) + int(bat.get("hp", 0))
            if caps.batting_bb_separate is CapabilityState.COMPLETE:
                for k in ("bb", "hp"):
                    bat_obs[k] = True
                    bat_sums[k] += int(bat.get(k, 0))

        if caps.batting_extra_base is CapabilityState.COMPLETE:
            for k in ("b2", "b3", "hr"):
                bat_obs[k] = True
                bat_sums[k] += int(bat.get(k, 0))
        if caps.batting_rbi is CapabilityState.COMPLETE:
            bat_obs["rbi"] = True
            bat_sums["rbi"] += int(bat.get("rbi", 0))
        if caps.batting_steals is CapabilityState.COMPLETE:
            for k in ("sb", "cs"):
                bat_obs[k] = True
                bat_sums[k] += int(bat.get(k, 0))
        if caps.batting_sacrifices is CapabilityState.COMPLETE:
            for k in ("sh", "sf"):
                bat_obs[k] = True
                bat_sums[k] += int(bat.get(k, 0))
        if caps.player_fielding_errors is CapabilityState.COMPLETE:
            bat_obs["e"] = True
            bat_sums["e"] += int(bat.get("e", 0))
        if caps.outfield_appearance is CapabilityState.COMPLETE:
            for code in bat.get("position_codes", ()):
                cs = str(code)
                if cs and cs not in pos_set:
                    pos_set.append(cs)

        p_outs = int(pit.get("outs", 0))
        p_bf = int(pit.get("bf", 0))
        p_so = int(pit.get("so", 0))
        p_h = int(pit.get("h", 0))
        p_bb = int(pit.get("bb", 0))
        p_hp = int(pit.get("hp", 0))
        if p_outs > 0 or p_bf > 0 or p_so > 0:
            pitching_appearances += 1

        if caps.pitching_core is CapabilityState.COMPLETE:
            pit_obs["outs"] = True
            pit_obs["so"] = True
            pit_sums["outs"] += p_outs
            pit_sums["so"] += p_so
        if caps.pitching_bf_control is CapabilityState.COMPLETE:
            for k, val in (("bf", p_bf), ("h", p_h), ("bb", p_bb), ("hp", p_hp)):
                pit_obs[k] = True
                pit_sums[k] += val

    # 若完全無 ready 卡片，依 fallback_caps 決定哪些欄位可觀測
    if not cards:
        if fallback_caps.batting_core is CapabilityState.COMPLETE:
            for k in ("pa", "ab", "h", "so", "bb_hp"):
                bat_obs[k] = True
            if fallback_caps.batting_bb_separate is CapabilityState.COMPLETE:
                bat_obs["bb"] = True
                bat_obs["hp"] = True
        if fallback_caps.batting_extra_base is CapabilityState.COMPLETE:
            for k in ("b2", "b3", "hr"):
                bat_obs[k] = True
        if fallback_caps.batting_rbi is CapabilityState.COMPLETE:
            bat_obs["rbi"] = True
        if fallback_caps.batting_steals is CapabilityState.COMPLETE:
            bat_obs["sb"] = True
            bat_obs["cs"] = True
        if fallback_caps.batting_sacrifices is CapabilityState.COMPLETE:
            bat_obs["sh"] = True
            bat_obs["sf"] = True
        if fallback_caps.player_fielding_errors is CapabilityState.COMPLETE:
            bat_obs["e"] = True
        if fallback_caps.pitching_core is CapabilityState.COMPLETE:
            pit_obs["outs"] = True
            pit_obs["so"] = True
        if fallback_caps.pitching_bf_control is CapabilityState.COMPLETE:
            for k in ("bf", "h", "bb", "hp"):
                pit_obs[k] = True
        if fallback_caps.game_mvp is CapabilityState.COMPLETE:
            any_mvp_obs = True

    not_recorded: list[str] = []
    batting_totals: dict[str, int | None] = {}
    for k, val in bat_sums.items():
        if bat_obs[k]:
            batting_totals[k] = val
        else:
            batting_totals[k] = None
            not_recorded.append(f"batting.{k}")

    pitching_totals: dict[str, int | None] = {}
    for k, val in pit_sums.items():
        if pit_obs[k]:
            pitching_totals[k] = val
        else:
            pitching_totals[k] = None
            not_recorded.append(f"pitching.{k}")

    if not any_mvp_obs:
        not_recorded.append("is_mvp")

    reality_stats = {
        "games_appeared": games_appeared,
        "games_settled": len(cards),
        "pitching_appearances": pitching_appearances,
        "batting": batting_totals,
        "pitching": pitching_totals,
        "not_recorded": not_recorded,
        "_mvp_games": mvp_games,
    }

    batter_metrics = BatterSeasonMetrics(
        pa=bat_sums["pa"] if bat_obs["pa"] else 0,
        ab=bat_sums["ab"] if bat_obs["ab"] else None,
        h=bat_sums["h"] if bat_obs["h"] else None,
        b2=bat_sums["b2"] if bat_obs["b2"] else None,
        b3=bat_sums["b3"] if bat_obs["b3"] else None,
        hr=bat_sums["hr"] if bat_obs["hr"] else None,
        so=bat_sums["so"] if bat_obs["so"] else None,
        bb=bat_sums["bb"] if bat_obs["bb"] else None,
        sb=bat_sums["sb"] if bat_obs["sb"] else None,
        positions=tuple(pos_set),
    )
    pitcher_metrics = PitcherSeasonMetrics(
        outs=pit_sums["outs"] if pit_obs["outs"] else 0,
        bf=pit_sums["bf"] if pit_obs["bf"] else None,
        so=pit_sums["so"] if pit_obs["so"] else None,
        bb=pit_sums["bb"] if pit_obs["bb"] else None,
        hp=pit_sums["hp"] if pit_obs["hp"] else None,
        h=pit_sums["h"] if pit_obs["h"] else None,
        appearances=pitching_appearances,
        positions=tuple(pos_set),
    )
    return reality_stats, batter_metrics, pitcher_metrics, not_recorded, any_mvp_obs


def _decide_template_sides(
    *,
    lineage_code: str | None,
    batter: BatterSeasonMetrics,
    pitcher: PitcherSeasonMetrics,
) -> tuple[PlayerSide, ...]:
    """SPEC §15.2 #1：二刀流（或同時有打擊與投球紀錄）分開產出打者與投手兩份結果。"""
    has_bat = batter.pa > 0
    has_pit = pitcher.outs > 0 or pitcher.appearances > 0
    if lineage_code == LineageCode.TWO_WAY.value or (has_bat and has_pit):
        return ("batter", "pitcher")
    if has_pit or lineage_code == LineageCode.PITCHER.value:
        return ("pitcher",)
    return ("batter",)


def _compute_summary_hash(content: dict[str, Any]) -> str:
    """計算報告內容雜湊（排除不影響報告呈現意義的欄位，如 curve[].data_version 與徽章 awarded_at）。"""
    normalized = dict(content)
    if isinstance(content.get("curve"), list):
        normalized["curve"] = [
            {k: v for k, v in pt.items() if k != "data_version"}
            if isinstance(pt, dict)
            else pt
            for pt in content["curve"]
        ]
    if isinstance(content.get("highlights"), dict):
        hl = dict(content["highlights"])
        for key in ("milestone_badges", "challenge_badges"):
            if isinstance(hl.get(key), list):
                hl[key] = [
                    {k: v for k, v in b.items() if k != "awarded_at"}
                    if isinstance(b, dict)
                    else b
                    for b in hl[key]
                ]
        normalized["highlights"] = hl
    canonical = json.dumps(normalized, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sync_season_summaries_for_characters(
    db: Session,
    *,
    league_id: int,
    season_id: int,
    characters: Sequence[LifeCharacter],
    trigger_reason: str,
    batch_id_by_cid: dict[int, int] | None = None,
    now: datetime | None = None,
) -> int:
    """為已封季的確認角色同步年度球探報告版本（內容雜湊有變才寫入新版本，舊版本保留）。

    效能與記憶體保護：
    - 絕不載入 life_events。
    - 依角色分批（每批 50 人）處理卡片與徽章；同季同儕百分位僅讀取輕量 (character_id, stat_snapshot, ruleset_id)。
    - 寫入前取 advisory_xact_lock 防止並發 worker 寫出重複版本。
    """
    confirmed_chars = [c for c in characters if c.activated_at is not None and c.initial_attributes]
    if not confirmed_chars:
        return 0

    ts = now or datetime.now(timezone.utc)
    settings = db.get(LifeLeagueSettings, league_id)
    rs_versions = list_ruleset_versions(db, league_id)
    caps_by_rs_id = {rs.id: LeagueCapabilities.from_mapping(rs.capabilities) for rs in rs_versions}
    fallback_caps = (
        LeagueCapabilities.from_mapping(rs_versions[-1].capabilities)
        if rs_versions
        else league_capabilities(settings)
    )

    # 0. 批次載入本聯盟隊名對照（固定 1 次查詢；後續只限本人出賽場次帶出對手隊名）
    team_names_by_id: dict[int, str] = {
        int(tid): str(tname)
        for tid, tname in db.execute(
            select(Team.id, Team.name).where(Team.league_id == league_id)
        ).all()
    }

    # 1. 載入目前通過授權檢查的全域參照球員池（正式環境為空，0 列）
    ref_rows = db.execute(
        select(LifeRefPlayer)
        .where(
            LifeRefPlayer.enabled.is_(True),
            LifeRefPlayer.taken_down_at.is_(None),
        )
        .order_by(LifeRefPlayer.id.asc())
    ).scalars().all()
    ref_candidates: list[RefPlayerCandidate] = []
    for ref in ref_rows:
        if is_ref_player_display_allowed(ref, now=ts):
            cand = _ref_row_to_candidate(ref)
            if cand is not None:
                ref_candidates.append(cand)

    # 2. 若存在可用參照球員，才批次載入同季同儕輕量統計（無參照球員時省去額外掃描）
    peers: list[PeerSample] = []
    if ref_candidates:
        peer_char_ids = [
            int(r[0])
            for r in db.execute(
                select(LifeCharacter.id).where(
                    LifeCharacter.league_id == league_id,
                    LifeCharacter.season_id == season_id,
                    LifeCharacter.activated_at.is_not(None),
                )
            ).all()
        ]
        if peer_char_ids:
            peer_cards_by_cid: dict[int, list[tuple[int, str, int | None, dict[str, Any]]]] = defaultdict(list)
            for idx in range(0, len(peer_char_ids), _SUMMARY_CHUNK_SIZE):
                chunk_ids = peer_char_ids[idx : idx + _SUMMARY_CHUNK_SIZE]
                rows = db.execute(
                    select(
                        LifeGameResult.character_id,
                        LifeGameResult.game_id,
                        Game.game_date,
                        LifeGameResult.ruleset_id,
                        LifeGameResult.stat_snapshot,
                    )
                    .join(Game, (Game.id == LifeGameResult.game_id) & (Game.league_id == league_id))
                    .where(
                        LifeGameResult.league_id == league_id,
                        LifeGameResult.character_id.in_(chunk_ids),
                        LifeGameResult.state == "ready",
                        Game.status == "final",
                    )
                ).all()
                for cid, gid, gdate, rs_id, snap in rows:
                    peer_cards_by_cid[int(cid)].append(
                        (int(gid), gdate.isoformat(), int(rs_id) if rs_id is not None else None, snap or {})
                    )
            for cid in peer_char_ids:
                _rs, b_met, p_met, _nr, _mvp = _aggregate_card_snapshots_for_character(
                    peer_cards_by_cid.get(cid, ()),
                    caps_by_rs_id=caps_by_rs_id,
                    fallback_caps=fallback_caps,
                )
                peers.append(PeerSample(sample_id=cid, batter=b_met, pitcher=p_met))

    written_count = 0

    # 3. 逐批組裝目標角色報告並以交易鎖原子比對雜湊寫入
    for idx in range(0, len(confirmed_chars), _SUMMARY_CHUNK_SIZE):
        chunk = confirmed_chars[idx : idx + _SUMMARY_CHUNK_SIZE]
        chunk_cids = [c.id for c in chunk]

        states_by_cid = {
            st.character_id: st
            for st in db.execute(
                select(LifeCharacterState).where(
                    LifeCharacterState.league_id == league_id,
                    LifeCharacterState.character_id.in_(chunk_cids),
                )
            ).scalars().all()
        }

        cards_by_cid: dict[int, list[tuple[LifeGameResult, Game]]] = defaultdict(list)
        for card, game in db.execute(
            select(LifeGameResult, Game)
            .join(Game, (Game.id == LifeGameResult.game_id) & (Game.league_id == league_id))
            .where(
                LifeGameResult.league_id == league_id,
                LifeGameResult.character_id.in_(chunk_cids),
                LifeGameResult.state == "ready",
                Game.status == "final",
            )
            .order_by(Game.game_date.asc(), Game.start_time.asc().nulls_last(), Game.id.asc())
        ).all():
            cards_by_cid[card.character_id].append((card, game))

        badges_by_cid: dict[int, list[tuple[LifeBadge, Any]]] = defaultdict(list)
        for badge, gdate in db.execute(
            select(LifeBadge, Game.game_date)
            .outerjoin(Game, (Game.id == LifeBadge.game_id) & (Game.league_id == league_id))
            .where(
                LifeBadge.league_id == league_id,
                LifeBadge.character_id.in_(chunk_cids),
                LifeBadge.superseded_at.is_(None),
            )
            .order_by(Game.game_date.asc().nulls_last(), LifeBadge.game_id.asc(), LifeBadge.id.asc())
        ).all():
            badges_by_cid[badge.character_id].append((badge, gdate))

        for char in chunk:
            cstate = states_by_cid.get(char.id)
            raw_init = char.initial_attributes or {}
            init_map = {a: _q2_str(raw_init[a]) for a in _ATTR_ORDER if a in raw_init}
            final_raw = (cstate.current_attributes if cstate is not None else None) or init_map
            peaks_raw = (cstate.season_peaks if cstate is not None else None) or init_map
            final_map = {a: _q2_str(final_raw[a]) for a in _ATTR_ORDER if a in final_raw}
            peaks_map = {a: _q2_str(peaks_raw[a]) for a in _ATTR_ORDER if a in peaks_raw}
            deltas_map = {
                a: _q2_str(Decimal(final_map[a]) - Decimal(init_map[a]))
                for a in _ATTR_ORDER
                if a in init_map and a in final_map
            }

            char_cards = cards_by_cid.get(char.id, [])
            # 只限本人實際出賽的場次建立對手隊名對照（不暴露本人未出賽比賽的資訊）
            opponent_by_gid: dict[int, str | None] = {}
            for c, g in char_cards:
                snap_c = c.stat_snapshot if isinstance(c.stat_snapshot, dict) else {}
                if str(snap_c.get("appearance_status", "unknown")) == "appeared":
                    opp_tid = snap_c.get("opponent_team_id")
                    opponent_by_gid[g.id] = (
                        team_names_by_id.get(int(opp_tid)) if isinstance(opp_tid, int) else None
                    )
                else:
                    opponent_by_gid[g.id] = None

            snap_inputs = [
                (
                    g.id,
                    g.game_date.isoformat(),
                    c.ruleset_id,
                    c.stat_snapshot if isinstance(c.stat_snapshot, dict) else {},
                )
                for c, g in char_cards
            ]
            reality_raw, batter_m, pitcher_m, not_recorded, mvp_obs = _aggregate_card_snapshots_for_character(
                snap_inputs,
                caps_by_rs_id=caps_by_rs_id,
                fallback_caps=fallback_caps,
            )
            mvp_games = [
                {
                    "game_id": m["game_id"],
                    "game_date": m["game_date"],
                    "opponent": opponent_by_gid.get(int(m["game_id"])),
                }
                for m in reality_raw.pop("_mvp_games")
            ]

            # 逐場曲線與單場成長最多的前 3 場
            curve: list[dict[str, Any]] = []
            top_growth_candidates: list[tuple[Decimal, int, str, str | None, Decimal]] = []
            for card, game in char_cards:
                before_m = card.before_attrs if isinstance(card.before_attrs, dict) else {}
                after_m = card.after_attrs if isinstance(card.after_attrs, dict) else {}
                curve.append(
                    {
                        "game_id": game.id,
                        "game_date": game.game_date.isoformat(),
                        "opponent": opponent_by_gid.get(game.id),
                        "data_version": card.data_version,
                        "counts_for_growth": bool(card.counts_for_growth),
                        "after_attrs": {a: _q2_str(after_m[a]) for a in _ATTR_ORDER if a in after_m},
                    }
                )
                if card.counts_for_growth:
                    total_pos = Decimal("0.00")
                    best_attr: str | None = None
                    best_attr_delta = Decimal("0.00")
                    for a in _ATTR_ORDER:
                        if a in before_m and a in after_m:
                            d = Decimal(str(after_m[a])) - Decimal(str(before_m[a]))
                            if d > Decimal("0"):
                                total_pos += d
                                if d > best_attr_delta:
                                    best_attr_delta = d
                                    best_attr = a
                    if total_pos > Decimal("0"):
                        top_growth_candidates.append(
                            (total_pos, game.id, game.game_date.isoformat(), best_attr, best_attr_delta)
                        )

            top_growth_candidates.sort(key=lambda item: (-item[0], item[2], item[1]))
            top_growth_games = [
                {
                    "game_id": gid,
                    "game_date": gd,
                    "opponent": opponent_by_gid.get(gid),
                    "total_delta": _q2_str(tot),
                    "top_attr": ba,
                    "top_attr_delta": _q2_str(bd),
                }
                for tot, gid, gd, ba, bd in top_growth_candidates[:3]
            ]

            # BL14a 審查細節 3：報告內容以比賽日（game_date）為準，不包含清空衍生表重建會變動的 awarded_at
            milestone_badges: list[dict[str, Any]] = []
            challenge_badges: list[dict[str, Any]] = []
            for b, gd in badges_by_cid.get(char.id, ()):
                entry = {
                    "badge_code": b.badge_code,
                    "game_id": b.game_id,
                    "game_date": gd.isoformat() if gd is not None else None,
                    "opponent": opponent_by_gid.get(b.game_id),
                }
                if b.badge_code in _MILESTONE_CODE_SET:
                    milestone_badges.append(entry)
                else:
                    challenge_badges.append(entry)

            observed_stats: dict[str, int | None] = {
                "games_appeared": int(reality_raw.get("games_appeared", 0)),
                "pitching_appearances": int(reality_raw.get("pitching_appearances", 0)),
                **{f"batting.{k}": v for k, v in (reality_raw.get("batting") or {}).items()},
                **{f"pitching.{k}": v for k, v in (reality_raw.get("pitching") or {}).items()},
            }
            sides = _decide_template_sides(
                lineage_code=char.lineage_code,
                batter=batter_m,
                pitcher=pitcher_m,
            )
            tracks = [
                match_player_template_side(
                    side=side,
                    player_sample_id=char.id,
                    player_batter=batter_m,
                    player_pitcher=pitcher_m,
                    initial_attrs=init_map,
                    final_attrs=final_map,
                    peers=peers,
                    ref_players=ref_candidates,
                    not_recorded=not_recorded,
                    observed_stats=observed_stats,
                ).to_storage_dict()
                for side in sides
            ]

            max_sample = max((int(t["cohort_size"]) for t in tracks), default=0)
            content = {
                "attributes": {
                    "initial": init_map,
                    "final": final_map,
                    "season_peaks": peaks_map,
                    "deltas": deltas_map,
                },
                "curve": curve,
                "highlights": {
                    "milestone_badges": milestone_badges,
                    "challenge_badges": challenge_badges,
                    "top_growth_games": top_growth_games,
                    "mvp_games": mvp_games,
                    "mvp_observable": mvp_obs,
                },
                "reality_stats": reality_raw,
                "style": {
                    "algorithm_version": ALGORITHM_VERSION,
                    "positioning_notice_code": POSITIONING_NOTICE_CODE,
                    "tracks": tracks,
                },
            }
            content_hash = _compute_summary_hash(content)

            # 並發保護：同角色報告寫入序列化，兩個 worker 同時執行只留一個版本
            advisory_xact_lock(db, f"life_summary:{league_id}:{char.id}")
            latest = db.execute(
                select(LifeSeasonSummary)
                .where(
                    LifeSeasonSummary.league_id == league_id,
                    LifeSeasonSummary.character_id == char.id,
                )
                .order_by(LifeSeasonSummary.version.desc())
                .limit(1)
            ).scalar_one_or_none()

            if latest is not None and latest.content_hash == content_hash:
                continue

            next_ver = 1 if latest is None else (latest.version + 1)
            eff_reason = "season_closed" if latest is None else trigger_reason
            eff_batch_id = (
                batch_id_by_cid.get(char.id)
                if batch_id_by_cid is not None and char.id in batch_id_by_cid
                else (cstate.active_batch_id if cstate is not None else None)
            )
            db.add(
                LifeSeasonSummary(
                    league_id=league_id,
                    season_id=season_id,
                    character_id=char.id,
                    version=next_ver,
                    generated_at=ts,
                    content=content,
                    content_hash=content_hash,
                    algorithm_version=ALGORITHM_VERSION,
                    sample_size=max_sample,
                    trigger_reason=eff_reason,
                    batch_id=eff_batch_id,
                    created_at=ts,
                )
            )
            db.flush()
            written_count += 1

    return written_count


# ---------------------------------------------------------------------------
# 端點 1：GET /life/characters（本人的歷代角色，固定查詢次數）
# ---------------------------------------------------------------------------

@router.get("/characters", response_model=CharacterHistoryListOut)
def list_my_characters(
    db: Session = Depends(get_db),
    user: Principal = Depends(get_life_principal),
) -> CharacterHistoryListOut:
    """回傳本人在所屬聯盟的所有歷代角色（各季一筆，按年份與賽季 id 倒序）。"""
    league_id = user.league_id
    assert league_id is not None
    require_league_life_on(db, league_id)
    player = bound_player(db, user)
    if player is None:
        return CharacterHistoryListOut(items=[])

    latest_summary_sq = (
        select(
            LifeSeasonSummary.character_id.label("character_id"),
            func.max(LifeSeasonSummary.version).label("max_version"),
            func.max(LifeSeasonSummary.generated_at).label("last_generated_at"),
        )
        .where(LifeSeasonSummary.league_id == league_id)
        .group_by(LifeSeasonSummary.character_id)
        .subquery("bl14_latest_summary")
    )

    rows = db.execute(
        select(
            LifeCharacter,
            Season,
            LifeSeasonClosure.closed_at,
            latest_summary_sq.c.max_version,
            latest_summary_sq.c.last_generated_at,
        )
        .join(Season, (Season.id == LifeCharacter.season_id) & (Season.league_id == league_id))
        .outerjoin(
            LifeSeasonClosure,
            (LifeSeasonClosure.season_id == Season.id) & (LifeSeasonClosure.league_id == league_id),
        )
        .outerjoin(latest_summary_sq, latest_summary_sq.c.character_id == LifeCharacter.id)
        .where(
            LifeCharacter.league_id == league_id,
            LifeCharacter.player_id == player.id,
        )
        .order_by(Season.year.desc(), Season.id.desc())
    ).all()

    items = [
        CharacterHistoryItemOut(
            character_id=char.id,
            season_id=season.id,
            season_name=season.name,
            season_year=season.year,
            is_current_season=bool(season.is_current),
            status=char.status,
            is_confirmed=(char.activated_at is not None),
            origin_code=char.origin_code,
            lineage_code=char.lineage_code,
            activated_at=char.activated_at,
            season_closed=(closed_at is not None),
            season_closed_at=closed_at,
            has_summary=(max_ver is not None),
            summary_version=(int(max_ver) if max_ver is not None else None),
            summary_generated_at=last_gen,
        )
        for char, season, closed_at, max_ver, last_gen in rows
    ]
    return CharacterHistoryListOut(items=items)


# ---------------------------------------------------------------------------
# 端點 2：GET /life/characters/{character_id}/summary（最新版年度球探報告，即時驗授權）
# ---------------------------------------------------------------------------

@router.get("/characters/{character_id}/summary", response_model=SeasonSummaryOut)
def get_character_summary(
    response: Response,
    ctx: tuple[LifeCharacter, LifeLeagueSettings] = Depends(_owned_character_readonly),
    db: Session = Depends(get_db),
) -> SeasonSummaryOut:
    """回傳本人的年度球探報告最新版；未封季 409、尚未產生 202、讀取當下即時驗證模板授權（S01）。"""
    character, _settings = ctx
    league_id = character.league_id

    row = db.execute(
        select(Season, LifeSeasonClosure)
        .outerjoin(
            LifeSeasonClosure,
            (LifeSeasonClosure.season_id == Season.id) & (LifeSeasonClosure.league_id == league_id),
        )
        .where(Season.id == character.season_id, Season.league_id == league_id)
    ).first()
    if row is None:
        raise ApiError(404, "not found", "not_found")
    season, closure = row

    if closure is None:
        raise ApiError(409, "本賽季尚未封季，封季後將產生年度球探報告", "season_not_closed")

    if character.activated_at is None:
        raise ApiError(409, "本季角色未完成確認建立，沒有年度球探報告", "character_not_confirmed")

    summary = db.execute(
        select(LifeSeasonSummary)
        .where(
            LifeSeasonSummary.league_id == league_id,
            LifeSeasonSummary.character_id == character.id,
        )
        .order_by(LifeSeasonSummary.version.desc())
        .limit(1)
    ).scalar_one_or_none()

    if summary is None:
        retry_sec = _retry_after_seconds(revising=False)
        response.status_code = 202
        response.headers["Retry-After"] = str(retry_sec)
        return SeasonSummaryOut(
            character_id=character.id,
            season_id=season.id,
            season_name=season.name,
            season_year=season.year,
            status="pending",
            retry_after_seconds=retry_sec,
        )

    content = summary.content if isinstance(summary.content, dict) else {}
    style_raw = content.get("style") if isinstance(content.get("style"), dict) else {}
    raw_tracks = style_raw.get("tracks") if isinstance(style_raw.get("tracks"), list) else []

    # S01：讀取當下即時驗證參照球員授權狀態（啟用、未下架、未過期、允許用途含 personal_view）
    ref_ids = [
        int(t["ref_player_id"])
        for t in raw_tracks
        if isinstance(t, dict) and isinstance(t.get("ref_player_id"), int)
    ]
    refs_by_id: dict[int, LifeRefPlayer] = {}
    if ref_ids:
        refs_by_id = {
            r.id: r
            for r in db.execute(
                select(LifeRefPlayer).where(LifeRefPlayer.id.in_(ref_ids))
            ).scalars().all()
        }

    now = datetime.now(timezone.utc)
    tracks_out: list[SummaryTemplateTrackOut] = []
    for t in raw_tracks:
        if not isinstance(t, dict):
            continue
        outcome = str(t.get("outcome", "season_facts_only"))
        ref_id = t.get("ref_player_id")
        style_code = str(t.get("style_code", "season_facts_only"))
        top_growth = [str(x) for x in t.get("top_growth_attributes", ())]
        evidence = [str(x) for x in t.get("evidence_stats", ())]

        display_name: str | None = None
        name_visible = False
        ref_source: str | None = None
        ref_data_season: str | None = None
        pool_tier: str | None = None
        similarity: str | None = None
        closest_dims: list[str] = []

        if outcome == "matched" and isinstance(ref_id, int):
            ref_obj = refs_by_id.get(ref_id)
            if is_ref_player_display_allowed(ref_obj, now=now):
                assert ref_obj is not None
                display_name = ref_obj.display_name
                name_visible = True
                ref_source = ref_obj.source
                ref_data_season = ref_obj.data_season
                pool_tier = str(t.get("pool_tier") or ref_obj.pool_tier)
                similarity = str(t["similarity"]) if t.get("similarity") is not None else None
                closest_dims = [str(d) for d in t.get("closest_dimensions", ())]
            else:
                # 授權撤下／停用／過期：立刻隱藏姓名，降級為原創風格描述（S01）
                outcome = "season_facts_only" if style_code == "season_facts_only" else "original_style"

        tracks_out.append(
            SummaryTemplateTrackOut(
                side=t["side"],
                outcome=outcome,  # type: ignore[arg-type]
                sample_actual=int(t.get("sample_actual", 0)),
                sample_required=int(t.get("sample_required", 0)),
                sample_unit=t["sample_unit"],
                cohort_size=int(t.get("cohort_size", 0)),
                ref_pool_size=int(t.get("ref_pool_size", 0)),
                display_name=display_name,
                name_visible=name_visible,
                ref_source=ref_source,
                ref_data_season=ref_data_season,
                pool_tier=pool_tier,
                similarity=similarity,
                closest_dimensions=closest_dims,
                style_code=style_code,
                top_growth_attributes=top_growth,
                evidence_stats=evidence,
            )
        )

    attrs_raw = content.get("attributes") or {}
    hl_raw = content.get("highlights") or {}
    rs_raw = content.get("reality_stats") or {}

    return SeasonSummaryOut(
        character_id=character.id,
        season_id=season.id,
        season_name=season.name,
        season_year=season.year,
        status="ready",
        version=summary.version,
        is_updated=(summary.version > 1),
        generated_at=summary.generated_at,
        trigger_reason=summary.trigger_reason,
        algorithm_version=summary.algorithm_version,
        sample_size=summary.sample_size,
        attributes=SummaryAttributesOut(
            initial=dict(attrs_raw.get("initial") or {}),
            final=dict(attrs_raw.get("final") or {}),
            season_peaks=dict(attrs_raw.get("season_peaks") or {}),
            deltas=dict(attrs_raw.get("deltas") or {}),
        ),
        curve=[
            SummaryCurvePointOut(
                game_id=int(p["game_id"]),
                game_date=str(p["game_date"]),
                opponent=p.get("opponent"),
                data_version=int(p["data_version"]),
                counts_for_growth=bool(p["counts_for_growth"]),
                after_attrs=dict(p.get("after_attrs") or {}),
            )
            for p in (content.get("curve") or ())
        ],
        highlights=SummaryHighlightsOut(
            milestone_badges=[SummaryBadgeHighlightOut(**b) for b in (hl_raw.get("milestone_badges") or ())],
            challenge_badges=[SummaryBadgeHighlightOut(**b) for b in (hl_raw.get("challenge_badges") or ())],
            top_growth_games=[SummaryTopGameOut(**g) for g in (hl_raw.get("top_growth_games") or ())],
            mvp_games=[SummaryMvpGameOut(**m) for m in (hl_raw.get("mvp_games") or ())],
            mvp_observable=bool(hl_raw.get("mvp_observable", False)),
        ),
        reality_stats=SummaryRealityStatsOut(
            games_appeared=int(rs_raw.get("games_appeared", 0)),
            games_settled=int(rs_raw.get("games_settled", 0)),
            pitching_appearances=int(rs_raw.get("pitching_appearances", 0)),
            batting=SummaryBattingTotalsOut(**(rs_raw.get("batting") or {})),
            pitching=SummaryPitchingTotalsOut(**(rs_raw.get("pitching") or {})),
            not_recorded=[str(x) for x in (rs_raw.get("not_recorded") or ())],
        ),
        style=SummaryStyleOut(
            algorithm_version=str(style_raw.get("algorithm_version", summary.algorithm_version)),
            positioning_notice_code=str(style_raw.get("positioning_notice_code", POSITIONING_NOTICE_CODE)),
            tracks=tracks_out,
        ),
    )
