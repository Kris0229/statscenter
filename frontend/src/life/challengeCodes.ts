// 里程碑、挑戰、徽章、修訂原因的代碼 → 中性的中文說明（BL13b；handoff/bl13a/README.md §2）。
// 不認得的代碼一律用通用說明，不顯示原始代碼。
// src/life/challengeCodes.test.ts 會把這裡的表和 README 的完整值域逐項比對。
import type { MilestoneProgress, WaitingGame } from "@/api/life";

import { NOT_RECORDED_TEXT, gameDateText } from "./cardCodes";

export { NOT_RECORDED_TEXT };

/** 徽章（badge_code）。kind：milestone 里程碑章、challenge 挑戰紀念章。 */
export const BADGE_LABELS: Record<string, { label: string; kind: "milestone" | "challenge" }> = {
  season_first_hit: { label: "本季首安", kind: "milestone" },
  season_hits_20: { label: "單季 20 安", kind: "milestone" },
  season_first_so: { label: "本季首次奪三振", kind: "milestone" },
  season_games_10: { label: "本季第 10 場出賽", kind: "milestone" },
  challenge_plate_appearance: { label: "挑戰達成：踏上打擊區", kind: "challenge" },
  challenge_hit: { label: "挑戰達成：敲出安打", kind: "challenge" },
  challenge_walk: { label: "挑戰達成：選到保送", kind: "challenge" },
  challenge_strikeout: { label: "挑戰達成：拿下三振", kind: "challenge" },
  challenge_appearance: { label: "挑戰達成：一起上場", kind: "challenge" },
};

export function badgeInfo(code: string): { label: string; kind: "milestone" | "challenge" | "other" } {
  return BADGE_LABELS[code] ?? { label: "紀念章", kind: "other" };
}

/** 四種季里程碑（milestones[].code、next_milestone.code）。unit 用在「還差 N 〇」。 */
export const MILESTONES: Record<string, { label: string; unit: string; goal: string }> = {
  season_first_hit: { label: "本季首安", unit: "支安打", goal: "本季第 1 支安打" },
  season_hits_20: { label: "單季 20 安", unit: "支安打", goal: "本季累計 20 支安打" },
  season_first_so: { label: "本季首次奪三振", unit: "次三振", goal: "本季第 1 次投手三振" },
  season_games_10: { label: "本季第 10 場出賽", unit: "場出賽", goal: "本季正式出賽 10 場" },
};

export const MILESTONE_ORDER = ["season_first_hit", "season_hits_20", "season_first_so", "season_games_10"];

export function milestoneInfo(code: string): { label: string; unit: string; goal: string } {
  return MILESTONES[code] ?? { label: "里程碑", unit: "", goal: "本季的里程碑" };
}

/** 五種下一場目標（target_code）：名稱與達成條件（規格 §3.1.3）。 */
export const CHALLENGE_TARGETS: Record<string, { label: string; condition: string; record: string }> = {
  plate_appearance: {
    label: "踏上打擊區",
    condition: "正式打席至少 1 次，犧牲打也算。",
    record: "系統計算的個人打席",
  },
  hit: { label: "敲出安打", condition: "安打至少 1 支。", record: "個人打擊紀錄" },
  walk: {
    label: "選到保送",
    condition: "四壞球保送至少 1 次，觸身球不算。",
    record: "需要聯盟把四壞球和觸身球分開記錄",
  },
  strikeout: {
    label: "拿下三振",
    condition: "當場有投球，奪三振至少 1 次。沒有投球的場次會順延。",
    record: "個人投手紀錄",
  },
  appearance: {
    label: "一起上場",
    condition: "有正式出賽紀錄。只登錄在名單或排定先發不算。",
    record: "正式出賽紀錄",
  },
};

export const TARGET_ORDER = ["plate_appearance", "hit", "walk", "strikeout", "appearance"] as const;

export function targetInfo(code: string | null): { label: string; condition: string; record: string } {
  if (code === null) return { label: "略過這次挑戰", condition: "", record: "" };
  return CHALLENGE_TARGETS[code] ?? { label: "其他目標", condition: "", record: "" };
}

/** 挑戰狀態（status）。文字＋圖示一起顯示（圖示在 ChallengeParts.tsx）。 */
export const CHALLENGE_STATUSES: Record<string, { label: string; description: string }> = {
  selected: {
    label: "已選定，等待下一場",
    description: "會在選定之後開賽的下一場適用比賽判定。",
  },
  personal_goal_only: {
    label: "只顯示個人目標",
    description: "這個目標會顯示在你的頁面上當作提醒，但不會自動授章。不是出了問題。",
  },
  waiting_previous: {
    label: "等待前場結果",
    description: "球隊還有較早開賽的比賽沒有定稿，定稿後會依實際比賽順序判定。仍然可以改選下一場目標。",
  },
  achieved: { label: "挑戰達成", description: "在這場比賽達成目標，賽後卡上蓋了紀念章。" },
  not_achieved: {
    label: "這場未達成",
    description: "這場紀錄完整但沒有達到目標。不影響任何屬性，可以再選一次。",
  },
  superseded: { label: "已被取代", description: "已改選其他目標或略過，這個目標不再判定。" },
  archived: { label: "季末封存", description: "賽季結束時還沒判定的目標，保留紀錄、不再判定，也不影響任何屬性。" },
};

export function challengeStatus(code: string): { label: string; description: string } {
  return CHALLENGE_STATUSES[code] ?? { label: "處理中", description: "這個目標的狀態正在更新，請稍後再看。" };
}

/** 原因碼（reason_code、personal_goal_reason、available_targets[].reason_code、milestones[].reason_code）。 */
export const CHALLENGE_REASONS: Record<string, string> = {
  unreliable_game_time:
    "本聯盟目前還沒有可信的開賽時間與雙重賽場序紀錄，無法確定哪一場是「選定之後的下一場」，所以不自動授章。",
  unreliable_game_order: "那天的比賽缺少開賽時間，或同日場序不可靠，所以那場不自動判定。",
  league_not_recorded: "本聯盟未記錄這項數據，所以無法自動判定。",
  target_not_met: "這場紀錄完整，但沒有達到目標。不影響任何屬性。",
  previous_game_not_final: "球隊還有較早開賽的比賽沒有定稿，定稿後會依實際比賽順序判定。",
  replaced_by_new_choice: "已改選其他目標。",
  skipped_by_player: "已略過這個目標。",
  skipped: "選擇略過這次挑戰。",
  season_archived: "賽季結束時還沒有判定，保留紀錄、不再判定，也不影響任何屬性。",
};

export function challengeReason(code: string | null): string | null {
  if (code === null) return null;
  return CHALLENGE_REASONS[code] ?? "這項目前無法自動判定。";
}

/** 等待中的那一場 → 「4/12 對 黃昏測試隊（場次 G-12）」。讀不到任何欄位時回 null，畫面退回一般說明。 */
export function waitingGameText(game: WaitingGame | null | undefined): string | null {
  if (!game || typeof game !== "object") return null;
  const date = typeof game.game_date === "string" && game.game_date ? game.game_date : null;
  const opp =
    typeof game.opponent === "string"
      ? game.opponent
      : game.opponent && typeof game.opponent === "object" && typeof game.opponent.name === "string"
        ? game.opponent.name
        : typeof game.opponent_name === "string"
          ? game.opponent_name
          : null;
  const code = typeof game.game_code === "string" && game.game_code ? game.game_code : null;
  if (!date && !opp && !code) return null;
  const [y, m, d] = (date ?? "").split("-");
  const dateText = date && y && m && d ? `${y}/${Number(m)}/${Number(d)}` : date;
  return [dateText, opp ? `對 ${opp}` : null].filter(Boolean).join(" ") + (code ? `（場次 ${code}）` : "");
}

/** 修訂原因（revision.reason）。 */
export const REVISION_REASONS: Record<string, string> = {
  game_revised: "比賽紀錄更正",
  game_reopened: "比賽重新開啟修訂",
  game_void: "比賽作廢",
  removed_from_game: "已從這場的出賽名單移除",
  upstream_replayed: "先前場次更正，連帶重新計算",
  ruleset_changed: "比賽時間異動，改用另一版規則",
};

export function revisionReason(code: string): string {
  return REVISION_REASONS[code] ?? "紀錄更新後重新計算";
}

/** ISO 時間比較（後端一律 UTC ISO-8601）；無法解析時當作不晚。 */
export function isLater(a: string | null | undefined, b: string | null | undefined): boolean {
  if (!a || !b) return false;
  const ta = Date.parse(a);
  const tb = Date.parse(b);
  return Number.isFinite(ta) && Number.isFinite(tb) && ta > tb;
}

const TAIPEI = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  year: "numeric",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** UTC ISO 時間 → 台北時間文字。 */
export function taipeiTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const t = Date.parse(iso);
  return Number.isFinite(t) ? `${TAIPEI.format(new Date(t))}（台北時間）` : "—";
}

/** 一個里程碑的進度文字。資料不可用時「本聯盟未記錄」，不顯示 0。 */
export function milestoneText(m: MilestoneProgress): string {
  const info = milestoneInfo(m.code);
  if (m.achieved) return `${info.label}：已達成${m.game_date ? `（${gameDateText(m.game_date)}）` : ""}`;
  if (!m.observable || m.current === null || m.remaining === null) return `${info.label}：${NOT_RECORDED_TEXT}`;
  return `${info.label}：目前 ${m.current}／${m.target}，還差 ${m.remaining} ${info.unit}`;
}
