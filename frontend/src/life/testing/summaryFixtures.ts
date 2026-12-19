// 年度球探報告、歷代角色的測試資料（BL14b）。全部是合成的虛構資料；模板姓名用明顯虛構的名字。
import type { CharacterHistoryItem, SeasonSummary, SummaryTemplateTrack } from "@/api/life";

const ATTRS = ["POW", "CON", "EYE", "SPD", "DEF", "ARM", "CTL", "STA"] as const;

function attrs(values: number[]): Record<string, string> {
  return Object.fromEntries(ATTRS.map((a, i) => [a, values[i].toFixed(2)]));
}

export function historyItem(partial: Partial<CharacterHistoryItem> & { character_id: number }): CharacterHistoryItem {
  return {
    season_id: 3,
    season_name: "2026 合成季",
    season_year: 2026,
    is_current_season: true,
    status: "archived",
    is_confirmed: true,
    origin_code: "city",
    lineage_code: "batter",
    activated_at: "2026-03-01T02:00:00Z",
    season_closed: true,
    season_closed_at: "2026-11-30T10:00:00Z",
    has_summary: true,
    summary_version: 1,
    summary_generated_at: "2026-11-30T10:05:00Z",
    ...partial,
  };
}

export function styleTrack(partial: Partial<SummaryTemplateTrack> = {}): SummaryTemplateTrack {
  return {
    side: "batter",
    outcome: "original_style",
    sample_actual: 38,
    sample_required: 20,
    sample_unit: "pa",
    cohort_size: 10,
    ref_pool_size: 0,
    display_name: null,
    name_visible: false,
    ref_source: null,
    ref_data_season: null,
    pool_tier: null,
    similarity: null,
    closest_dimensions: [],
    style_code: "growth_con_eye",
    top_growth_attributes: ["CON", "EYE"],
    evidence_stats: ["batting.h", "batting.ab", "batting.bb_hp"],
    ...partial,
  };
}

/** 一份已產生的報告（handoff/bl14a/README.md §2.4 的實跑回應格式）。
 * 第 502 場本人沒出賽：opponent 為 null（只顯示日期）。徽章的 awarded_at 一律 null，日期用比賽日。 */
export function readySummary(characterId: number, partial: Partial<SeasonSummary> = {}): SeasonSummary {
  return {
    character_id: characterId,
    season_id: 3,
    season_name: "2026 合成季",
    season_year: 2026,
    status: "ready",
    version: 1,
    is_updated: false,
    generated_at: "2026-11-30T10:05:00Z",
    trigger_reason: "season_closed",
    algorithm_version: "tm.v1",
    sample_size: 38,
    retry_after_seconds: null,
    attributes: {
      initial: attrs([34, 42, 37, 32, 30, 30, 30, 31]),
      final: attrs([36.5, 51.2, 44, 35, 30, 30, 30, 34.5]),
      season_peaks: attrs([36.5, 51.2, 44, 35, 30, 30, 30, 34.5]),
      deltas: attrs([2.5, 9.2, 7, 3, 0, 0, 0, 3.5]),
    },
    curve: [
      { game_id: 501, game_date: "2026-04-05", opponent: "合成藍隊", data_version: 1, counts_for_growth: true, after_attrs: attrs([34, 45.51, 37, 32, 30, 30, 30, 31.7]) },
      { game_id: 502, game_date: "2026-04-12", opponent: null, data_version: 1, counts_for_growth: false, after_attrs: attrs([34, 45.51, 37, 32, 30, 30, 30, 31.7]) },
      { game_id: 503, game_date: "2026-04-19", opponent: "合成黃隊", data_version: 1, counts_for_growth: true, after_attrs: attrs([36.5, 51.2, 44, 35, 30, 30, 30, 34.5]) },
    ],
    highlights: {
      milestone_badges: [{ badge_code: "season_first_hit", game_id: 501, game_date: "2026-04-05", opponent: "合成藍隊", awarded_at: null }],
      challenge_badges: [{ badge_code: "challenge_hit", game_id: 503, game_date: "2026-04-19", opponent: "合成黃隊", awarded_at: null }],
      top_growth_games: [{ game_id: 501, game_date: "2026-04-05", opponent: "合成藍隊", total_delta: "4.21", top_attr: "CON", top_attr_delta: "3.51" }],
      mvp_games: [],
      mvp_observable: false,
    },
    reality_stats: {
      games_appeared: 10,
      games_settled: 10,
      pitching_appearances: 0,
      batting: {
        pa: 38, ab: 32, h: 14, b2: 3, b3: 0, hr: 1, r: null, rbi: 7, bb: null, hp: null, bb_hp: 5, so: 4,
        sb: null, cs: null, sh: null, sf: null, e: null,
      },
      pitching: { outs: 0, bf: null, h: null, hr: null, bb: null, hp: null, so: 0, r: null, er: null },
      not_recorded: [
        "batting.r", "batting.bb", "batting.hp", "batting.sb", "batting.cs", "batting.sf", "batting.sh", "batting.e",
        "pitching.bf", "pitching.bb", "pitching.hp", "pitching.h", "pitching.hr", "pitching.r", "pitching.er",
      ],
    },
    style: {
      algorithm_version: "tm.v1",
      positioning_notice_code: "template_style_comparison_notice",
      tracks: [styleTrack()],
    },
    ...partial,
  };
}
