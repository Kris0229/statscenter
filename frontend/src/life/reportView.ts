// 年度球探報告的呈現小工具（BL14b）：風格依據、成長曲線的座標。只做排版，不計算任何評分。
import type { AttributeCode, SeasonSummary, SummaryRealityStats } from "@/api/life";

import { gameDateText, inningsText } from "./cardCodes";
import { ATTRIBUTE_ORDER } from "./catalog";
import { EVIDENCE_STATS } from "./seasonCodes";

/** 一場比賽的稱呼：「2026/4/5 對 合成藍隊」；沒有對手（本人沒出賽或資料沒有）時只有日期。 */
export function gameLabel(date: string, opponent: string | null | undefined): string {
  return opponent ? `${gameDateText(date)} 對 ${opponent}` : gameDateText(date);
}

function statValue(stats: SummaryRealityStats, code: string): number | null {
  if (code === "games_appeared") return stats.games_appeared;
  if (code === "pitching_appearances") return stats.pitching_appearances;
  if (stats.not_recorded.includes(code)) return null;
  const [side, field] = code.split(".");
  const group = side === "batting" ? stats.batting : side === "pitching" ? stats.pitching : null;
  const v = group?.[field];
  return typeof v === "number" ? v : null;
}

/** 風格的依據欄位（evidence_stats）→「安打 14」「投球出賽 5 場」。
 * 防禦：只列適用於這個 track 的代碼（打者 track 不列投球類）；本人沒有投球出賽時不列任何投球類；
 * 沒有記錄、值是 null 或不認得的代碼略過。 */
export function evidenceTexts(
  stats: SummaryRealityStats | null,
  track: { side: string; evidence_stats: string[] },
): string[] {
  if (!stats) return [];
  return track.evidence_stats.flatMap((code) => {
    const meta = EVIDENCE_STATS[code];
    if (!meta || meta.side !== track.side) return [];
    if (meta.side === "pitcher" && stats.pitching_appearances <= 0) return [];
    const v = statValue(stats, code);
    if (v === null) return [];
    if (meta.unit) return [`${meta.label} ${v} ${meta.unit}`];
    return [`${meta.label} ${code === "pitching.outs" ? inningsText(v) : v}`];
  });
}

export function sampleUnitText(unit: string): string {
  return unit === "outs" ? "個出局" : unit === "pa" ? "個打席" : "筆紀錄";
}

/** 成長曲線預設顯示：本季成長最多的屬性（同分照標準順序）；都沒成長就用第一項。 */
export function defaultCurveAttribute(summary: SeasonSummary): AttributeCode {
  const deltas = summary.attributes?.deltas ?? {};
  let best: AttributeCode = ATTRIBUTE_ORDER[0];
  let bestValue = -Infinity;
  for (const code of ATTRIBUTE_ORDER) {
    const v = Number(deltas[code]);
    if (Number.isFinite(v) && v > bestValue) {
      best = code;
      bestValue = v;
    }
  }
  return best;
}

export interface CurvePoint {
  label: string;
  value: number;
  gameId: number | null;
  opponent: string | null;
  countsForGrowth: boolean;
}

/** 一項屬性的逐場數值：第一點是創角時的數值，之後每場比賽後的數值（取自卡片）。 */
export function curvePoints(summary: SeasonSummary, attr: AttributeCode): CurvePoint[] {
  const points: CurvePoint[] = [];
  const initial = Number(summary.attributes?.initial[attr]);
  if (Number.isFinite(initial)) {
    points.push({ label: "創角時", value: initial, gameId: null, opponent: null, countsForGrowth: true });
  }
  for (const p of summary.curve) {
    const v = Number(p.after_attrs[attr]);
    if (Number.isFinite(v)) {
      points.push({ label: p.game_date, value: v, gameId: p.game_id, opponent: p.opponent, countsForGrowth: p.counts_for_growth });
    }
  }
  return points;
}

/** 數值軸的範圍與三條刻度（整數，至少 2 的跨度，避免平線被放大成劇烈起伏）。 */
export function valueScale(values: number[]): { min: number; max: number; ticks: number[] } {
  const lo = Math.floor(Math.min(...values));
  const hi = Math.ceil(Math.max(...values));
  const span = Math.max(hi - lo, 2);
  const min = lo;
  const max = lo + span;
  return { min, max, ticks: [min, Math.round((min + max) / 2), max] };
}
