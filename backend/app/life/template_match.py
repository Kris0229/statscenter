"""野球人生年度球探報告「模板比對與原創風格」純函式引擎（BL14a，設計 §12.4、SPEC §5.3–§5.4、§15.2）。

純函式、不碰資料庫、不含任何真實球員姓名：
1. 樣本門檻：打者 PA >= 20、投手 OUTS >= 30；二刀流分開產出打者與投手兩份結果。
2. 四維度與缺值處理（分母為 0 或能力開關未記錄則為缺值）：
   - 打者：slg、contact_proxy (1 - SO/PA)、bb_rate (BB/PA)、sb_rate (SB/PA)，對應 POW/CON/EYE/SPD。
   - 投手：so_rate (SO/BF)、bb_hp_rate ((BB+HP)/BF)、h_rate (H/BF)、outs_per_app (OUTS/登板數)，
     對應 ARM/CTL/CTL/STA。
3. 百分位（0–1，同值採平均名次）：至少 10 名有效樣本且至少 3 個共同維度；
   玩家向量 = 80% 成績百分位 + 20% 正成長占比（負成長按 0；零成長則 100% 成績百分位）；
   參照球員向量 = 100% 成績百分位。
4. 等權餘弦相似度（零向量不比）；低於 0.80 判為獨特型（unique）；
   同分依守位重疊優先，再依 ref_id 升冪穩定排序；聯盟同類綜合百分位前 5% 且允許時擴充至 expanded 池；
   僅輸出兩個最接近維度（不公開強弱排名）。
5. 無核准參照資料、樣本不足或獨特型時，以成長最多的兩項屬性產生原創風格代碼與證據欄位；
   全無正成長時退回 season_facts_only（只顯示球季事實）。
"""
from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

from app.life.r1_params import ALL_ATTRIBUTES

ALGORITHM_VERSION = "tm.v1"
POSITIONING_NOTICE_CODE = "template_style_comparison_notice"

MIN_BATTER_PA = 20
MIN_PITCHER_OUTS = 30
MIN_COHORT_SIZE = 10
MIN_COMMON_DIMS = 3
MIN_COSINE_SIMILARITY = 0.80
EXPANDED_POOL_TOP_PERCENTILE = 0.95
STAT_WEIGHT = 0.80
GROWTH_WEIGHT = 0.20

PlayerSide = Literal["batter", "pitcher"]
TrackOutcome = Literal[
    "matched",
    "unique",
    "insufficient_sample",
    "original_style",
    "season_facts_only",
]

BATTER_DIMS: tuple[tuple[str, str], ...] = (
    ("slg", "POW"),
    ("contact_proxy", "CON"),
    ("bb_rate", "EYE"),
    ("sb_rate", "SPD"),
)
PITCHER_DIMS: tuple[tuple[str, str], ...] = (
    ("so_rate", "ARM"),
    ("bb_hp_rate", "CTL"),
    ("h_rate", "CTL"),
    ("outs_per_app", "STA"),
)
ALL_ATTR_ORDER: tuple[str, ...] = tuple(a.value for a in ALL_ATTRIBUTES)

# 依 track 面向（打者 / 投手）分開對應的現實統計證據欄位（給原創風格呈現使用）
# - 純打者 track 絕不出現任何 pitching.* / pitching_appearances 欄位
# - 投手 track 絕不出現任何 batting.* 欄位
# - DEF 不列失誤（batting.e 與守備成長語意相反）；核心尚無守備機會／刺殺／助殺欄位故為空
# - 打者 ARM 核心尚無外野助殺數字欄位故為空（不列 pitching.so 或非數值的 position_codes）
# - 投手 CTL 不列四壞（pitching.bb）與被安打（pitching.h），因數字越大控球越差、與控球成長語意相反；僅列 pitching.bf 代表樣本量
BATTER_EVIDENCE_STATS: dict[str, tuple[str, ...]] = {
    "POW": ("batting.hr", "batting.b2", "batting.b3", "batting.rbi"),
    "CON": ("batting.h", "batting.ab"),
    "EYE": ("batting.bb", "batting.bb_hp"),
    "SPD": ("batting.sb",),
    "DEF": (),
    "ARM": (),
    "CTL": (),
    "STA": ("games_appeared", "batting.sh", "batting.sf"),
}
PITCHER_EVIDENCE_STATS: dict[str, tuple[str, ...]] = {
    "POW": (),
    "CON": (),
    "EYE": (),
    "SPD": (),
    "DEF": (),
    "ARM": ("pitching.so",),
    "CTL": ("pitching.bf",),
    "STA": ("pitching.outs", "pitching_appearances"),
}

ALL_EVIDENCE_STAT_CODES: tuple[str, ...] = (
    "games_appeared",
    "pitching_appearances",
    "batting.h",
    "batting.ab",
    "batting.b2",
    "batting.b3",
    "batting.hr",
    "batting.rbi",
    "batting.bb",
    "batting.bb_hp",
    "batting.sb",
    "batting.sh",
    "batting.sf",
    "pitching.outs",
    "pitching.bf",
    "pitching.so",
)


@dataclass(frozen=True)
class BatterSeasonMetrics:
    """單名打者（玩家或參照球員）整季打擊原始計數；None 代表該項未記錄／不可用。"""

    pa: int
    ab: int | None
    h: int | None
    b2: int | None
    b3: int | None
    hr: int | None
    so: int | None
    bb: int | None
    sb: int | None
    positions: tuple[str, ...] = ()

    def dimensions(self) -> dict[str, float | None]:
        slg: float | None = None
        if (
            self.ab is not None
            and self.ab > 0
            and self.h is not None
            and self.b2 is not None
            and self.b3 is not None
            and self.hr is not None
        ):
            total_bases = self.h + self.b2 + 2 * self.b3 + 3 * self.hr
            slg = total_bases / self.ab

        contact_proxy: float | None = None
        if self.pa > 0 and self.so is not None:
            contact_proxy = 1.0 - (self.so / self.pa)

        bb_rate: float | None = None
        if self.pa > 0 and self.bb is not None:
            bb_rate = self.bb / self.pa

        sb_rate: float | None = None
        if self.pa > 0 and self.sb is not None:
            sb_rate = self.sb / self.pa

        return {
            "slg": slg,
            "contact_proxy": contact_proxy,
            "bb_rate": bb_rate,
            "sb_rate": sb_rate,
        }


@dataclass(frozen=True)
class PitcherSeasonMetrics:
    """單名投手（玩家或參照球員）整季投球原始計數；None 代表該項未記錄／不可用。"""

    outs: int
    bf: int | None
    so: int | None
    bb: int | None
    hp: int | None
    h: int | None
    appearances: int
    positions: tuple[str, ...] = ()

    def dimensions(self) -> dict[str, float | None]:
        so_rate: float | None = None
        if self.bf is not None and self.bf > 0 and self.so is not None:
            so_rate = self.so / self.bf

        bb_hp_rate: float | None = None
        if self.bf is not None and self.bf > 0 and self.bb is not None and self.hp is not None:
            bb_hp_rate = (self.bb + self.hp) / self.bf

        h_rate: float | None = None
        if self.bf is not None and self.bf > 0 and self.h is not None:
            h_rate = self.h / self.bf

        outs_per_app: float | None = None
        if self.appearances > 0 and self.outs >= 0:
            outs_per_app = self.outs / self.appearances

        return {
            "so_rate": so_rate,
            "bb_hp_rate": bb_hp_rate,
            "h_rate": h_rate,
            "outs_per_app": outs_per_app,
        }


@dataclass(frozen=True)
class RefPlayerCandidate:
    """已通過授權過濾的參照球員輸入（不含真實球員硬編碼）。"""

    ref_id: int
    source: str
    pool_tier: Literal["base", "expanded"]
    data_season: str
    player_type: PlayerSide
    batter: BatterSeasonMetrics | None = None
    pitcher: PitcherSeasonMetrics | None = None
    positions: tuple[str, ...] = ()


@dataclass(frozen=True)
class PeerSample:
    """同聯盟同季同類角色樣本（僅用於百分位計算，不輸出任何他人識別）。"""

    sample_id: int
    batter: BatterSeasonMetrics | None = None
    pitcher: PitcherSeasonMetrics | None = None


@dataclass(frozen=True)
class OriginalStyleResult:
    """SPEC §15.2 #5：原創風格代碼與佐證欄位。"""

    style_code: str
    top_growth_attributes: tuple[str, ...]
    evidence_stats: tuple[str, ...]


@dataclass(frozen=True)
class TemplateTrackResult:
    """單一面向（打者或投手）的模板比對與風格結果。"""

    side: PlayerSide
    outcome: TrackOutcome
    sample_actual: int
    sample_required: int
    sample_unit: Literal["pa", "outs"]
    cohort_size: int
    ref_pool_size: int
    algorithm_version: str
    ref_player_id: int | None
    ref_source: str | None
    ref_data_season: str | None
    pool_tier: str | None
    similarity: str | None
    closest_dimensions: tuple[str, ...]
    style_code: str
    top_growth_attributes: tuple[str, ...]
    evidence_stats: tuple[str, ...]

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "side": self.side,
            "outcome": self.outcome,
            "sample_actual": self.sample_actual,
            "sample_required": self.sample_required,
            "sample_unit": self.sample_unit,
            "cohort_size": self.cohort_size,
            "ref_pool_size": self.ref_pool_size,
            "algorithm_version": self.algorithm_version,
            "ref_player_id": self.ref_player_id,
            "ref_source": self.ref_source,
            "ref_data_season": self.ref_data_season,
            "pool_tier": self.pool_tier,
            "similarity": self.similarity,
            "closest_dimensions": list(self.closest_dimensions),
            "style_code": self.style_code,
            "top_growth_attributes": list(self.top_growth_attributes),
            "evidence_stats": list(self.evidence_stats),
        }


def compute_average_rank_percentiles(
    values_by_id: Mapping[int, float | None],
    *,
    min_samples: int = MIN_COHORT_SIZE,
) -> dict[int, float | None]:
    """依 SPEC §15.2 #3 計算 0–1 百分位（同值採平均名次）；有效樣本數 < min_samples 時全為 None。"""
    valid: list[tuple[int, float]] = [
        (sid, float(v)) for sid, v in values_by_id.items() if v is not None and math.isfinite(float(v))
    ]
    n = len(valid)
    out: dict[int, float | None] = {sid: None for sid in values_by_id}
    if n < min_samples:
        return out
    if n == 1:
        out[valid[0][0]] = 0.5
        return out

    sorted_vals = sorted(v for _, v in valid)
    denom = float(n - 1)
    for sid, v in valid:
        less = 0
        equal = 0
        for x in sorted_vals:
            if x < v:
                less += 1
            elif x == v:
                equal += 1
            else:
                break
        avg_rank = less + (equal - 1) / 2.0
        out[sid] = avg_rank / denom
    return out


def compute_cosine_similarity(vec_a: Sequence[float], vec_b: Sequence[float]) -> float | None:
    """等權餘弦相似度；任一為零向量時回傳 None（SPEC §15.2 #4：零向量不比）。"""
    if len(vec_a) != len(vec_b) or not vec_a:
        return None
    norm_a = math.sqrt(sum(x * x for x in vec_a))
    norm_b = math.sqrt(sum(y * y for y in vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return None
    dot = sum(x * y for x, y in zip(vec_a, vec_b, strict=True))
    # 避免浮點數誤差超出 [-1, 1]
    return max(-1.0, min(1.0, dot / (norm_a * norm_b)))


def _build_observed_values_from_metrics(
    *,
    player_batter: BatterSeasonMetrics | None,
    player_pitcher: PitcherSeasonMetrics | None,
) -> dict[str, int | None]:
    """未額外傳入 reality_stats 時，從打者／投手季彙總推導各證據欄位的實際觀測值。"""
    obs: dict[str, int | None] = {}
    if player_batter is not None:
        obs["batting.pa"] = player_batter.pa
        obs["batting.ab"] = player_batter.ab
        obs["batting.h"] = player_batter.h
        obs["batting.b2"] = player_batter.b2
        obs["batting.b3"] = player_batter.b3
        obs["batting.hr"] = player_batter.hr
        obs["batting.bb"] = player_batter.bb
        obs["batting.sb"] = player_batter.sb
        if player_batter.pa > 0:
            obs["games_appeared"] = 1
    else:
        obs["batting.pa"] = 0

    if player_pitcher is not None:
        obs["pitching_appearances"] = player_pitcher.appearances
        obs["pitching.outs"] = player_pitcher.outs
        obs["pitching.bf"] = player_pitcher.bf
        obs["pitching.so"] = player_pitcher.so
        if player_pitcher.appearances > 0 and obs.get("games_appeared") is None:
            obs["games_appeared"] = player_pitcher.appearances
    else:
        obs["pitching_appearances"] = 0
    return obs


def derive_original_style(
    *,
    initial_attrs: Mapping[str, Decimal | int | str],
    final_attrs: Mapping[str, Decimal | int | str],
    side: PlayerSide = "batter",
    not_recorded: Sequence[str] = (),
    observed_values: Mapping[str, int | None] | None = None,
) -> OriginalStyleResult:
    """SPEC §15.2 #5：取正成長最多的兩項屬性產生原創風格代碼；全無正成長回 season_facts_only。

    證據欄位（evidence_stats）依 track 面向（side）對照，並遵守以下過濾規則：
    1. 聯盟未記錄（not_recorded）者不列。
    2. 提供 observed_values 時：
       - 投球欄位（pitching.*、pitching_appearances）須 pitching_appearances > 0。
       - 打擊欄位（batting.*）須 batting.pa > 0。
       - 欄位本身實際值須為正數（> 0）；為 None 或 0 一律不列為成長依據。
    3. 過濾後若無依據欄位，保留風格代碼與 top_growth_attributes，evidence_stats 為空 tuple。
    """
    unrecorded_set = set(not_recorded)
    positive_deltas: list[tuple[Decimal, int, str]] = []
    for idx, code in enumerate(ALL_ATTR_ORDER):
        if code not in initial_attrs or code not in final_attrs:
            continue
        delta = Decimal(str(final_attrs[code])) - Decimal(str(initial_attrs[code]))
        if delta > Decimal("0"):
            positive_deltas.append((delta, idx, code))

    if not positive_deltas:
        return OriginalStyleResult(
            style_code="season_facts_only",
            top_growth_attributes=(),
            evidence_stats=(),
        )

    # 依正成長量由大到小排序，同分依標準屬性順序穩定排序
    positive_deltas.sort(key=lambda item: (-item[0], item[1]))
    top_codes = tuple(code for _, _, code in positive_deltas[:2])
    if len(top_codes) == 2:
        style_code = f"growth_{top_codes[0].lower()}_{top_codes[1].lower()}"
    else:
        style_code = f"growth_{top_codes[0].lower()}"

    side_map = PITCHER_EVIDENCE_STATS if side == "pitcher" else BATTER_EVIDENCE_STATS
    has_pitching_sample = (
        observed_values is None
        or ((observed_values.get("pitching_appearances") or 0) > 0)
    )
    has_batting_sample = (
        observed_values is None
        or ((observed_values.get("batting.pa") or 0) > 0)
    )

    evidence: list[str] = []
    for code in top_codes:
        for stat_key in side_map.get(code, ()):
            if stat_key in unrecorded_set or stat_key in evidence:
                continue
            if observed_values is not None:
                if (stat_key.startswith("pitching.") or stat_key == "pitching_appearances") and not has_pitching_sample:
                    continue
                if stat_key.startswith("batting.") and not has_batting_sample:
                    continue
                val = observed_values.get(stat_key)
                if val is None or val <= 0:
                    continue
            evidence.append(stat_key)
    return OriginalStyleResult(
        style_code=style_code,
        top_growth_attributes=top_codes,
        evidence_stats=tuple(evidence),
    )


def _compute_cohort_percentiles(
    dims_by_id: Mapping[int, Mapping[str, float | None]],
    dim_names: Sequence[str],
    *,
    min_samples: int = MIN_COHORT_SIZE,
) -> dict[int, dict[str, float | None]]:
    per_id: dict[int, dict[str, float | None]] = {sid: {} for sid in dims_by_id}
    for d in dim_names:
        col = {sid: dmap.get(d) for sid, dmap in dims_by_id.items()}
        pcts = compute_average_rank_percentiles(col, min_samples=min_samples)
        for sid, pct in pcts.items():
            per_id[sid][d] = pct
    return per_id


def _is_top_5_percent(
    target_id: int,
    cohort_pcts: Mapping[int, Mapping[str, float | None]],
) -> bool:
    """SPEC §15.2 #4：判斷玩家在聯盟同類綜合百分位是否位居前 5%（>= 0.95）。"""
    composites: dict[int, float | None] = {}
    for sid, pmap in cohort_pcts.items():
        vals = [v for v in pmap.values() if v is not None]
        composites[sid] = (sum(vals) / len(vals)) if len(vals) >= MIN_COMMON_DIMS else None
    ranked = compute_average_rank_percentiles(composites, min_samples=MIN_COHORT_SIZE)
    target_rank = ranked.get(target_id)
    return target_rank is not None and target_rank >= EXPANDED_POOL_TOP_PERCENTILE


def _positive_attr_growth_map(
    initial_attrs: Mapping[str, Decimal | int | str],
    final_attrs: Mapping[str, Decimal | int | str],
) -> dict[str, float]:
    """計算各屬性相對成長量，負成長一律按 0（SPEC §15.2 #3）。"""
    out: dict[str, float] = {}
    for code in ALL_ATTR_ORDER:
        if code in initial_attrs and code in final_attrs:
            diff = float(Decimal(str(final_attrs[code])) - Decimal(str(initial_attrs[code])))
            out[code] = max(0.0, diff)
        else:
            out[code] = 0.0
    return out


def match_player_template_side(
    *,
    side: PlayerSide,
    player_sample_id: int,
    player_batter: BatterSeasonMetrics | None,
    player_pitcher: PitcherSeasonMetrics | None,
    initial_attrs: Mapping[str, Decimal | int | str],
    final_attrs: Mapping[str, Decimal | int | str],
    peers: Sequence[PeerSample],
    ref_players: Sequence[RefPlayerCandidate],
    not_recorded: Sequence[str] = (),
    observed_stats: Mapping[str, int | None] | None = None,
) -> TemplateTrackResult:
    """依 SPEC §15.2 #1–#5 針對單一面向（打者或投手）執行模板比對與原創風格降級。"""
    eff_observed = (
        observed_stats
        if observed_stats is not None
        else _build_observed_values_from_metrics(
            player_batter=player_batter,
            player_pitcher=player_pitcher,
        )
    )
    fallback = derive_original_style(
        initial_attrs=initial_attrs,
        final_attrs=final_attrs,
        side=side,
        not_recorded=not_recorded,
        observed_values=eff_observed,
    )
    fallback_outcome: TrackOutcome = (
        "season_facts_only" if fallback.style_code == "season_facts_only" else "original_style"
    )

    if side == "batter":
        dim_specs = BATTER_DIMS
        min_req = MIN_BATTER_PA
        unit: Literal["pa", "outs"] = "pa"
        actual = player_batter.pa if player_batter is not None else 0
        player_positions = set(player_batter.positions) if player_batter is not None else set()
    else:
        dim_specs = PITCHER_DIMS
        min_req = MIN_PITCHER_OUTS
        unit = "outs"
        actual = player_pitcher.outs if player_pitcher is not None else 0
        player_positions = set(player_pitcher.positions) if player_pitcher is not None else set()

    dim_names = tuple(d for d, _ in dim_specs)
    dim_to_attr = dict(dim_specs)

    def _make_no_match(
        outcome: TrackOutcome,
        *,
        cohort_size: int = 0,
        ref_pool_size: int = 0,
    ) -> TemplateTrackResult:
        return TemplateTrackResult(
            side=side,
            outcome=outcome,
            sample_actual=actual,
            sample_required=min_req,
            sample_unit=unit,
            cohort_size=cohort_size,
            ref_pool_size=ref_pool_size,
            algorithm_version=ALGORITHM_VERSION,
            ref_player_id=None,
            ref_source=None,
            ref_data_season=None,
            pool_tier=None,
            similarity=None,
            closest_dimensions=(),
            style_code=fallback.style_code,
            top_growth_attributes=fallback.top_growth_attributes,
            evidence_stats=fallback.evidence_stats,
        )

    # §15.2 #1：未達樣本門檻（打者 20 打席／投手 30 出局）→ insufficient_sample
    if actual < min_req:
        return _make_no_match("insufficient_sample")

    # §15.2 #3：建立同季同類玩家有效樣本（確保包含本人且去重）
    eligible_peers_dims: dict[int, dict[str, float | None]] = {}
    for p in peers:
        if side == "batter" and p.batter is not None and p.batter.pa >= MIN_BATTER_PA:
            eligible_peers_dims[p.sample_id] = p.batter.dimensions()
        elif side == "pitcher" and p.pitcher is not None and p.pitcher.outs >= MIN_PITCHER_OUTS:
            eligible_peers_dims[p.sample_id] = p.pitcher.dimensions()

    if side == "batter" and player_batter is not None:
        eligible_peers_dims[player_sample_id] = player_batter.dimensions()
    elif side == "pitcher" and player_pitcher is not None:
        eligible_peers_dims[player_sample_id] = player_pitcher.dimensions()

    cohort_size = len(eligible_peers_dims)

    # 過濾符合門檻之同類參照球員
    eligible_refs: list[RefPlayerCandidate] = []
    ref_dims_by_id: dict[int, dict[str, float | None]] = {}
    for r in ref_players:
        if r.player_type != side:
            continue
        if side == "batter" and r.batter is not None and r.batter.pa >= MIN_BATTER_PA:
            eligible_refs.append(r)
            ref_dims_by_id[r.ref_id] = r.batter.dimensions()
        elif side == "pitcher" and r.pitcher is not None and r.pitcher.outs >= MIN_PITCHER_OUTS:
            eligible_refs.append(r)
            ref_dims_by_id[r.ref_id] = r.pitcher.dimensions()

    base_refs = [r for r in eligible_refs if r.pool_tier == "base"]
    if cohort_size < MIN_COHORT_SIZE or len(eligible_refs) < MIN_COHORT_SIZE or not base_refs:
        return _make_no_match(
            fallback_outcome,
            cohort_size=cohort_size,
            ref_pool_size=len(eligible_refs),
        )

    peer_pcts = _compute_cohort_percentiles(eligible_peers_dims, dim_names, min_samples=MIN_COHORT_SIZE)
    player_stat_pcts = peer_pcts.get(player_sample_id, {})
    player_valid_dims = [d for d in dim_names if player_stat_pcts.get(d) is not None]
    if len(player_valid_dims) < MIN_COMMON_DIMS:
        return _make_no_match(
            fallback_outcome,
            cohort_size=cohort_size,
            ref_pool_size=len(eligible_refs),
        )

    # 判定是否符合前 5% 擴池條件（SPEC §15.2 #4）
    allow_expanded = _is_top_5_percent(player_sample_id, peer_pcts)
    candidate_refs = eligible_refs if allow_expanded else base_refs
    if len(candidate_refs) < MIN_COHORT_SIZE:
        return _make_no_match(
            fallback_outcome,
            cohort_size=cohort_size,
            ref_pool_size=len(candidate_refs),
        )

    # BL14a 審查細節 8（SPEC §15.2 #3）：參照球員百分位須依「同一資料季、同一類型（side）」分組計算，不跨季混算
    refs_by_season: dict[str, dict[int, dict[str, float | None]]] = defaultdict(dict)
    for r in candidate_refs:
        refs_by_season[r.data_season][r.ref_id] = ref_dims_by_id[r.ref_id]

    ref_pcts_by_id: dict[int, dict[str, float | None]] = {}
    for _season_key, season_dims in refs_by_season.items():
        season_pcts = _compute_cohort_percentiles(season_dims, dim_names, min_samples=MIN_COHORT_SIZE)
        ref_pcts_by_id.update(season_pcts)
    growth_by_attr = _positive_attr_growth_map(initial_attrs, final_attrs)

    best_tuple: tuple[float, int, int] | None = None
    best_ref: RefPlayerCandidate | None = None
    best_sim: float = -1.0
    best_closest_dims: tuple[str, ...] = ()
    any_comparable = False

    for ref in candidate_refs:
        r_pcts = ref_pcts_by_id.get(ref.ref_id, {})
        common_dims = [
            d for d in dim_names if player_stat_pcts.get(d) is not None and r_pcts.get(d) is not None
        ]
        if len(common_dims) < MIN_COMMON_DIMS:
            continue

        # 80% 成績百分位 + 20% 成長占比（零成長則只用 100% 成績百分位）
        g_vals = [growth_by_attr.get(dim_to_attr[d], 0.0) for d in common_dims]
        total_g = sum(g_vals)
        p_vec: list[float] = []
        r_vec: list[float] = []
        for d, g_val in zip(common_dims, g_vals, strict=True):
            p_stat = float(player_stat_pcts[d])  # type: ignore[arg-type]
            r_stat = float(r_pcts[d])  # type: ignore[arg-type]
            if total_g > 0.0:
                p_vec.append(STAT_WEIGHT * p_stat + GROWTH_WEIGHT * (g_val / total_g))
            else:
                p_vec.append(p_stat)
            r_vec.append(r_stat)

        sim = compute_cosine_similarity(p_vec, r_vec)
        if sim is None:
            continue
        any_comparable = True

        # 同分排序：相似度降冪 → 守位重疊優先 → 參照資料識別碼升冪
        ref_positions = set(ref.positions)
        pos_rank = 0 if (player_positions and ref_positions and (player_positions & ref_positions)) else 1
        sort_key = (-round(sim, 12), pos_rank, ref.ref_id)

        if best_tuple is None or sort_key < best_tuple:
            best_tuple = sort_key
            best_ref = ref
            best_sim = sim
            # 兩個最接近維度（僅供解釋，不公開強弱排名）
            dim_diffs = [
                (abs(pv - rv), dim_names.index(d), d)
                for d, pv, rv in zip(common_dims, p_vec, r_vec, strict=True)
            ]
            dim_diffs.sort(key=lambda item: (item[0], item[1]))
            best_closest_dims = tuple(d for _, _, d in dim_diffs[:2])

    if not any_comparable or best_ref is None:
        return _make_no_match(
            fallback_outcome,
            cohort_size=cohort_size,
            ref_pool_size=len(candidate_refs),
        )

    # §15.2 #4：最高相似度低於 0.80 判為獨特型（unique），不硬湊模板
    if best_sim < MIN_COSINE_SIMILARITY:
        return _make_no_match(
            "unique",
            cohort_size=cohort_size,
            ref_pool_size=len(candidate_refs),
        )

    return TemplateTrackResult(
        side=side,
        outcome="matched",
        sample_actual=actual,
        sample_required=min_req,
        sample_unit=unit,
        cohort_size=cohort_size,
        ref_pool_size=len(candidate_refs),
        algorithm_version=ALGORITHM_VERSION,
        ref_player_id=best_ref.ref_id,
        ref_source=best_ref.source,
        ref_data_season=best_ref.data_season,
        pool_tier=best_ref.pool_tier,
        similarity=f"{best_sim:.4f}",
        closest_dimensions=best_closest_dims,
        style_code=fallback.style_code,
        top_growth_attributes=fallback.top_growth_attributes,
        evidence_stats=fallback.evidence_stats,
    )
