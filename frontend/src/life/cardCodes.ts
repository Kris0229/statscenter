// 賽後卡代碼 → 中性的中文說明（handoff/bl11a/README.md「全部代碼值域」）。
// 遇到不認得的代碼一律用通用說明，不顯示原始代碼。
// src/life/cardCodes.test.ts 會把這裡的表和 README 的完整值域逐項比對。
import type { CardScore, CardState, CardTeam } from "@/api/life";

/** 屬性來源事件（events[].code、skipped_events[].code）。 */
export const EVENT_LABELS: Record<string, string> = {
  appearance: "出賽",
  team_win: "球隊獲勝",
  hit: "安打",
  extra_base_hit: "長打",
  rbi: "打點",
  walk_or_hbp: "四壞或觸身",
  stolen_base: "盜壘成功",
  fielding_zero_error: "守備零失誤",
  pitching_so: "投手三振",
  outfield_appearance: "外野守備出賽",
  pitching_control: "投球控制",
  pitching_outs: "投球出局數",
  sacrifice: "犧牲觸擊或高飛",
  three_hit_game: "單場三安",
  mvp: "單場 MVP",
  absence_adjustment: "狀態調整期",
};

export function eventLabel(code: string): string {
  return EVENT_LABELS[code] ?? "其他紀錄";
}

/** skipped_events[].reason */
export const SKIPPED_REASONS: Record<string, string> = {
  league_not_recorded: "本聯盟未記錄",
};

export function skippedReason(reason: string): string {
  return SKIPPED_REASONS[reason] ?? "這項紀錄這場沒有採用";
}

/** skip_growth_reason：這場不計成長的原因。中性說明，不寫成失敗或懲罰。 */
export const SKIP_GROWTH_REASONS: Record<string, string> = {
  before_activation: "這場在角色開通前開賽：保留賽後紀錄，不計入屬性成長。",
  appearance_unknown: "出賽紀錄不足，無法確認這場的出賽情形，所以不計入屬性成長。",
  absence_below_threshold: "這場沒有出賽紀錄；聯盟的出勤資料還不足以套用缺賽規則，屬性維持不變。",
  absence_capability_disabled: "這場沒有出賽紀錄；本聯盟未記錄當日可出賽名單，屬性維持不變。",
  game_reopened: "記錄員正在修訂這場比賽，重新定稿後會再計算。",
  game_void: "比賽已取消，這場不列入成果。",
  removed_from_game: "更新後的出賽名單沒有你，這場不列入成果。",
};

export function skipGrowthReason(reason: string | null): string | null {
  if (reason === null) return null;
  return SKIP_GROWTH_REASONS[reason] ?? "這場不計入屬性成長。";
}

/** score.team_result */
export const TEAM_RESULTS: Record<string, string> = {
  win: "勝",
  loss: "敗",
  tie: "和",
  unknown: "結果未定",
};

export function teamResult(code: string): string {
  return TEAM_RESULTS[code] ?? "結果未定";
}

/** stats.appearance_status */
export const APPEARANCE_STATUSES: Record<string, string> = {
  appeared: "已出賽",
  unknown: "出賽紀錄不足",
  absent_verified: "這場沒有出賽",
};

export function appearanceStatus(code: string): string {
  return APPEARANCE_STATUSES[code] ?? "出賽情形未確認";
}

/** 卡片狀態（規格 §13.3）。文字＋圖示一起顯示，不只靠顏色。 */
export const CARD_STATES: Record<CardState, { label: string; description: string }> = {
  ready: { label: "已完成", description: "角色已依這場的正式紀錄更新。" },
  pending: { label: "待結算", description: "成績已定稿，角色更新中。" },
  revising: { label: "修訂中", description: "記錄員正在修訂這場比賽，重新定稿後會再計算。" },
  cancelled: { label: "已取消", description: "比賽已取消，這場不列入成果。" },
  needs_review: { label: "待核實", description: "這場的計算需要聯盟管理員核實，核實後會更新。" },
};

export function cardState(state: string): { label: string; description: string } {
  return CARD_STATES[state as CardState] ?? { label: "處理中", description: "這場的資料正在處理，請稍後再看。" };
}

export function isWaitingState(state: string): boolean {
  return state === "pending" || state === "revising";
}

/** 個人成績欄位（stats.not_recorded 用的是同一組鍵）。 */
export const BATTING_FIELDS: [string, string][] = [
  ["pa", "打席"],
  ["ab", "打數"],
  ["h", "安打"],
  ["b2", "二壘安打"],
  ["b3", "三壘安打"],
  ["hr", "全壘打"],
  ["r", "得分"],
  ["rbi", "打點"],
  ["bb", "四壞"],
  ["hp", "觸身"],
  ["so", "三振"],
  ["sb", "盜壘"],
  ["cs", "盜壘出局"],
  ["sh", "犧牲觸擊"],
  ["sf", "犧牲高飛"],
  ["e", "失誤"],
];

export const PITCHING_FIELDS: [string, string][] = [
  ["outs", "投球局數"],
  ["bf", "面對打者"],
  ["h", "被安打"],
  ["hr", "被全壘打"],
  ["bb", "四壞"],
  ["hp", "觸身"],
  ["so", "三振"],
  ["r", "失分"],
  ["er", "自責分"],
];

/** 保送、觸身沒有分開記錄時改顯示的合計欄（值用後端的 batting.bb_hp，前端不加總）。 */
export const BB_HP_LABEL = "四死球（保送＋觸身）";

export const NOT_RECORDED_TEXT = "本聯盟未記錄";

/** 一格成績：key 是 not_recorded 用的完整鍵（batting.h）；missing 時 value 是「本聯盟未記錄」。 */
export interface StatCell {
  key: string;
  label: string;
  value: string;
  missing: boolean;
}

function statCell(
  group: Record<string, unknown>,
  side: "batting" | "pitching",
  field: string,
  label: string,
  missing: Set<string>,
): StatCell {
  const key = `${side}.${field}`;
  const v = group[field];
  if (missing.has(key) || typeof v !== "number") return { key, label, value: NOT_RECORDED_TEXT, missing: true };
  return { key, label, value: key === "pitching.outs" ? inningsText(v) : String(v), missing: false };
}

/** 打擊各格（賽後卡與年度報告共用）。保送與觸身沒有分開記錄時（試辦預設），兩格改成一格合計，值直接用後端的 bb_hp。 */
export function battingCells(batting: Record<string, unknown>, notRecorded: string[]): StatCell[] {
  const missing = new Set(notRecorded);
  const combineBbHp = missing.has("batting.bb") || missing.has("batting.hp");
  return BATTING_FIELDS.flatMap(([field, label]) => {
    if (combineBbHp && field === "hp") return [];
    if (combineBbHp && field === "bb") return [statCell(batting, "batting", "bb_hp", BB_HP_LABEL, missing)];
    return [statCell(batting, "batting", field, label, missing)];
  });
}

export function pitchingCells(pitching: Record<string, unknown>, notRecorded: string[]): StatCell[] {
  const missing = new Set(notRecorded);
  return PITCHING_FIELDS.map(([field, label]) => statCell(pitching, "pitching", field, label, missing));
}

/** stats.not_recorded 可能出現的全部欄位鍵。 */
export const STAT_FIELD_KEYS: string[] = [
  ...BATTING_FIELDS.map(([k]) => `batting.${k}`),
  "batting.bb_hp",
  "batting.position_codes",
  ...PITCHING_FIELDS.map(([k]) => `pitching.${k}`),
  "is_mvp",
];

/** 出局數 → 「2 又 1/3 局」。 */
export function inningsText(outs: number): string {
  const whole = Math.floor(outs / 3);
  const rest = outs % 3;
  if (rest === 0) return `${whole} 局`;
  return whole > 0 ? `${whole} 又 ${rest}/3 局` : `${rest}/3 局`;
}

/** 字串增量前面補「+」；負數維持原樣（只會出現在狀態調整期）。 */
export function signed(delta: string): string {
  return delta.startsWith("-") ? delta : `+${delta}`;
}

export function isNegative(delta: string): boolean {
  return delta.startsWith("-") && /[1-9]/.test(delta);
}

export function isZero(delta: string): boolean {
  return !/[1-9]/.test(delta);
}

/** "2026-04-05" → "2026/4/5"（只拆字串，不受時區影響）。 */
export function gameDateText(date: string): string {
  const [y, m, d] = date.split("-");
  return y && m && d ? `${y}/${Number(m)}/${Number(d)}` : date;
}

export function opponentText(opponent: CardTeam | null): string {
  return opponent ? `對 ${opponent.name}` : "對手未提供";
}

export function scoreText(score: CardScore | null): string {
  if (!score) return "比分未提供";
  return `${score.team_runs}：${score.opponent_runs}（${teamResult(score.team_result)}）`;
}
