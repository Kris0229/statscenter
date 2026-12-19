// 封季、歷代角色、年度球探報告與風格的代碼 → 中性的中文說明（BL14b；handoff/bl14a/README.md §3）。
// 不認得的代碼一律用通用說明，不顯示原始代碼。
// src/life/seasonCodes.test.ts 會把這裡的表和 README 的完整值域、後端 schema 逐項比對。
import type { AttributeCode } from "@/api/life";

import { ATTRIBUTE_LABELS } from "./catalog";

/** 封季檢查的擋住項目（blockers[].code）。idKind：ids 是哪一種識別碼。 */
export const CLOSE_BLOCKERS: Record<string, { label: string; idKind: string }> = {
  reopened_games: { label: "仍有已重開、還沒重新定稿的比賽", idKind: "比賽" },
  open_jobs: { label: "仍有待處理或執行中的結算工作", idKind: "工作" },
  unsettled_final_games: { label: "仍有已定稿但還沒完成結算的比賽", idKind: "比賽" },
  lagging_characters: { label: "仍有已確認的角色還沒跟上最新的結算進度", idKind: "角色" },
};

/** 封季檢查的例外（exceptions[].code）：要逐項勾選確認才可封季。 */
export const CLOSE_EXCEPTIONS: Record<string, { label: string; idKind: string }> = {
  unfinished_games: { label: "仍有未開打、進行中或延賽的場次", idKind: "比賽" },
  failed_jobs: { label: "仍有失敗的結算工作", idKind: "工作" },
  needs_review_jobs: { label: "仍有待人工核實的結算工作", idKind: "工作" },
  draft_characters: { label: "仍有還沒確認創角的草稿角色（封季時會一併封存）", idKind: "角色" },
};

export function closeItemInfo(code: string, kind: "blocker" | "exception"): { label: string; idKind: string } {
  const table = kind === "blocker" ? CLOSE_BLOCKERS : CLOSE_EXCEPTIONS;
  return table[code] ?? { label: kind === "blocker" ? "仍有未完成的項目" : "仍有需要確認的項目", idKind: "項目" };
}

/** 封季檢查的未完成比賽（unfinished_games[].status）：只會是未開賽、進行中或延賽。 */
export const UNFINISHED_GAME_STATUSES: Record<string, string> = {
  scheduled: "未開賽",
  in_progress: "進行中",
  postponed: "延賽",
};

export function unfinishedGameStatus(code: string): string {
  return UNFINISHED_GAME_STATUSES[code] ?? "未完成";
}

/** 風格依據（style.tracks[].evidence_stats）：handoff/bl14a/README.md §3.5 的 16 個代碼。
 * pitching.bb、pitching.h 已從後端白名單移除（數字越大控球越差，與 CTL 成長語意相反）；舊報告若仍帶這兩個代碼，
 * 因為不在表內會被 evidenceTexts 略過，不顯示也不露出代碼。
 * side 是適用的 track；unit 為「場」時寫成「出賽 3 場」，其餘寫成「安打 4」（投球局數另轉成局）。
 * 四壞＋觸身沿用賽後卡與現實成績的「四死球（保送＋觸身）」，同一頁用同一個說法。 */
export const EVIDENCE_STATS: Record<string, { label: string; side: "batter" | "pitcher"; unit?: "場" }> = {
  games_appeared: { label: "出賽", side: "batter", unit: "場" },
  pitching_appearances: { label: "投球出賽", side: "pitcher", unit: "場" },
  "batting.h": { label: "安打", side: "batter" },
  "batting.ab": { label: "打數", side: "batter" },
  "batting.b2": { label: "二壘安打", side: "batter" },
  "batting.b3": { label: "三壘安打", side: "batter" },
  "batting.hr": { label: "全壘打", side: "batter" },
  "batting.rbi": { label: "打點", side: "batter" },
  "batting.bb": { label: "四壞保送", side: "batter" },
  "batting.bb_hp": { label: "四死球（保送＋觸身）", side: "batter" },
  "batting.sb": { label: "盜壘成功", side: "batter" },
  "batting.sh": { label: "犧牲觸擊", side: "batter" },
  "batting.sf": { label: "高飛犧牲打", side: "batter" },
  "pitching.outs": { label: "投球局數", side: "pitcher" },
  "pitching.bf": { label: "面對打席", side: "pitcher" },
  "pitching.so": { label: "奪三振", side: "pitcher" },
};

/** 年度報告的 status。 */
export const SUMMARY_STATUSES: Record<string, string> = {
  ready: "已產生",
  pending: "產生中",
};

/** 年度報告的 trigger_reason（這一版為什麼產生）。 */
export const TRIGGER_REASONS: Record<string, string> = {
  season_closed: "封季後第一次產生",
  game_revised: "比賽紀錄修訂或補登後更新",
  character_replayed: "角色重新計算後更新",
  reconcile: "系統核對後更新",
};

export function triggerReason(code: string | null): string {
  if (code === null) return "報告更新";
  return TRIGGER_REASONS[code] ?? "報告更新";
}

/** 風格比對的面向（tracks[].side）。二刀流會有兩份。 */
export const TRACK_SIDES: Record<string, string> = {
  batter: "打者",
  pitcher: "投手",
};

export function trackSide(code: string): string {
  return TRACK_SIDES[code] ?? "球員";
}

/** 風格比對的結果（tracks[].outcome）。 */
export const TRACK_OUTCOMES: Record<string, string> = {
  matched: "有對應的模板",
  unique: "獨特型球風",
  insufficient_sample: "樣本仍在累積",
  original_style: "原創風格",
  season_facts_only: "球季事實",
};

export function trackOutcome(code: string): string {
  return TRACK_OUTCOMES[code] ?? "球季事實";
}

/** 參照池（pool_tier）。畫面不顯示，只為了涵蓋值域；不做強弱排名。 */
export const POOL_TIERS: Record<string, string> = {
  base: "基礎參照池",
  expanded: "擴充參照池",
};

/** 最接近的維度（closest_dimensions[]）：前端用前兩個解釋相似的地方。 */
export const STYLE_DIMENSIONS: Record<string, string> = {
  slg: "長打火力",
  contact_proxy: "擊球掌握",
  bb_rate: "選球耐心",
  sb_rate: "壘間侵略性",
  so_rate: "三振壓制",
  bb_hp_rate: "控球穩定",
  h_rate: "壓制安打",
  outs_per_app: "吃局續航",
};

export function styleDimension(code: string): string | null {
  return STYLE_DIMENSIONS[code] ?? null;
}

/** 定位說明（positioning_notice_code）。照規格 §5.4 第 5 點的原文。 */
export const POSITIONING_NOTICES: Record<string, string> = {
  template_style_comparison_notice:
    "模板為系統依公開統計資料所做的風格比對，非該球員本人參與或授權，與其所屬球團無關。",
};

export function positioningNotice(code: string | null | undefined): string {
  return (code && POSITIONING_NOTICES[code]) || POSITIONING_NOTICES.template_style_comparison_notice;
}

const ATTR_CODES = Object.keys(ATTRIBUTE_LABELS) as AttributeCode[];

/** style_code → 原創風格的中文描述。
 * growth_con_eye →「接觸與選球」；growth_con →「接觸」；season_facts_only 或不認得 → null（只顯示球季事實）。 */
export function styleDescription(code: string): string | null {
  const m = /^growth_([a-z]+)(?:_([a-z]+))?$/.exec(code);
  if (!m) return null;
  const names = [m[1], m[2]]
    .filter((c): c is string => Boolean(c))
    .map((c) => c.toUpperCase() as AttributeCode)
    .map((c) => (ATTR_CODES.includes(c) ? ATTRIBUTE_LABELS[c] : null));
  if (names.some((n) => n === null)) return null;
  return names.join("與");
}

/** 封季、年度報告相關的錯誤碼（README §3.5）。 */
export const SEASON_ERROR_MESSAGES: Record<string, string> = {
  season_close_blocked: "這一季還有擋住封季的項目，已重新讀取檢查結果。",
  close_check_stale: "檢查結果在你確認後有變動，已重新讀取最新結果，請重新確認後再封季。",
  season_already_closed: "這一季已經封季，已重新讀取目前狀態。",
  season_closed: "這一季已經封季，不能再建立或修改角色。",
  season_not_closed: "年度球探報告在賽季封季後才會產生。",
  character_not_confirmed: "這一季的角色沒有完成創角，所以沒有年度球探報告。",
  idempotency_conflict: "同一次封季送出了不同的內容，已重新讀取檢查結果，請重新確認後再送出。",
  idempotency_key_required: "封季需要一個識別碼，請重新整理後再試。",
  invalid_idempotency_key: "封季的識別碼格式不正確，請重新整理後再試。",
  busy: "伺服器正在處理其他更新，請稍後再試。",
};

/** 角色狀態（歷代角色列表）。 */
export function characterStatusText(status: string, confirmed: boolean): string {
  if (status === "archived") return confirmed ? "已封存" : "已封存（沒有完成創角）";
  if (status === "active") return "進行中";
  if (status === "draft") return "創角中";
  return "處理中";
}

const TAIPEI_DATE = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  year: "numeric",
  month: "numeric",
  day: "numeric",
});

/** ISO 時間 → 台北的日期（「於某日更新」、「某日封季」）。 */
export function taipeiDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const t = Date.parse(iso);
  return Number.isFinite(t) ? TAIPEI_DATE.format(new Date(t)) : "—";
}
