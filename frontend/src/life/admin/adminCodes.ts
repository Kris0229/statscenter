// 野球人生管理頁的代碼與中文說明（BL15）。能力開關的說明對齊 handoff/BL04_DATA_CAPABILITY.md §4.1：
// 只有「有完整記錄」會讓對應的成長來源計入；「沒有記錄」「無法判定」都不計入。
import type { CapabilityValue, Change, JobState } from "@/api/lifeAdmin";

export interface CapabilityInfo {
  key: string;
  name: string;
  /** 開啟（有完整記錄）後計入的成長來源，或這個開關的作用。 */
  counts: string;
  /** M1 結算還不會帶入對應資料（設計 §5 BL15 (3)）：不可切換。 */
  unsupported?: boolean;
}

export const CAPABILITIES: CapabilityInfo[] = [
  { key: "batting_core", name: "打擊基本欄位（打席、打數、安打、四死球、三振）", counts: "出賽（八項）、安打（接觸）、單場三安（接觸）、保送與觸身（選球）" },
  { key: "pitching_core", name: "投球基本欄位（出局數、三振）", counts: "投球出賽、投球出局數（續航）、奪三振（肩力）" },
  { key: "official_score_innings", name: "正式比分（逐局得分）", counts: "球隊勝場" },
  { key: "batting_extra_base", name: "長打（二壘打、三壘打、全壘打）", counts: "二壘打、三壘打、全壘打（力量）" },
  { key: "batting_rbi", name: "打點", counts: "打點（力量）" },
  { key: "batting_steals", name: "盜壘（成功、出局）", counts: "盜壘成功（速度）" },
  { key: "batting_sacrifices", name: "犧牲觸擊與高飛犧牲打", counts: "犧牲觸擊、高飛犧牲打（接觸、續航）" },
  { key: "batting_bb_separate", name: "保送與觸身分開記錄", counts: "不增加八項成長來源；賽後卡改為分開顯示四壞與觸身" },
  { key: "player_fielding_errors", name: "個人失誤", counts: "有守備位置且個人零失誤（守備）" },
  { key: "outfield_appearance", name: "守備位置", counts: "外野守位出場（肩力）" },
  { key: "pitching_bf_control", name: "面對打者數與投手四死球、被安打", counts: "投手控球達標：零四死或低被安打（控球）" },
  { key: "game_mvp", name: "單場 MVP", counts: "正式單場 MVP（續航）" },
  { key: "reliable_start_time", name: "可信的開賽時間", counts: "不增加成長來源；季中創角改以開賽時間判斷從哪一場起算，同日比賽依時間排序" },
  { key: "reliable_doubleheader_order", name: "可信的雙重賽場序", counts: "不增加成長來源；同日雙重賽依場序排列" },
  { key: "accept_indirect_pinch_run", name: "只代跑也算出賽", counts: "沒有打席、但有得分或盜壘時也算出賽，計入出賽加成（八項）" },
  { key: "game_available_roster", name: "當場可出賽名單", counts: "缺賽調整（連續缺賽）", unsupported: true },
  { key: "season_frozen_dates", name: "賽季起訖日", counts: "素人出身的分段權重", unsupported: true },
];

const CAPABILITY_BY_KEY = new Map(CAPABILITIES.map((c) => [c.key, c]));

export function capabilityName(key: string): string {
  return CAPABILITY_BY_KEY.get(key)?.name ?? key;
}

export const CAPABILITY_VALUES: { value: CapabilityValue; label: string }[] = [
  { value: "complete", label: "有完整記錄（計入）" },
  { value: "undetermined", label: "無法判定（不計入）" },
  { value: "not_recorded", label: "沒有記錄（不計入）" },
];

export function capabilityValueLabel(value: string | null): string {
  if (value === null) return "—";
  return CAPABILITY_VALUES.find((v) => v.value === value)?.label ?? value;
}

export const JOB_STATES: Record<JobState, string> = {
  pending: "待處理",
  running: "處理中",
  done: "已完成",
  failed: "失敗",
  needs_review: "待核實",
};

export function jobStateLabel(state: string): string {
  return JOB_STATES[state as JobState] ?? state;
}

export const JOB_EVENT_TYPES: Record<string, string> = {
  game_changed: "比賽有更新",
  character_replay: "角色重算",
  reconcile: "定期對帳",
};

export function jobEventLabel(code: string): string {
  return JOB_EVENT_TYPES[code] ?? "其他工作";
}

export const AUDIT_ACTIONS: Record<string, string> = {
  update_settings: "變更聯盟設定",
  create_ruleset_version: "建立規則版本",
  retry_job: "重排工作",
};

export function auditActionLabel(code: string): string {
  return AUDIT_ACTIONS[code] ?? "其他操作";
}

export const WARNINGS: Record<string, string> = {
  scan_possibly_stopped: "結算程序可能沒有在執行：有已定稿超過 10 分鐘的比賽還沒被掃描，請確認排程。",
  oldest_pending_over_threshold: "有工作等待超過 10 分鐘：結算程序可能沒有按時執行。",
  jobs_failed: "有失敗的工作，請查看原因後重排。",
  jobs_needs_review: "有待核實的工作，請確認資料後重排。",
  settings_pending: "能力設定已儲存，尚未生效：建立新版本後，之後開賽的比賽才會使用。",
};

export function warningText(code: string): string {
  return WARNINGS[code] ?? "有需要注意的狀態。";
}

const CHANGE_KEYS: Record<string, string> = {
  enabled: "聯盟開關",
  timezone: "時區",
  version: "版本",
  state: "狀態",
  attempts: "嘗試次數",
  last_error_code: "原因碼",
  next_run_at: "下次執行",
  effective_at: "生效時間",
};

export function changeKeyLabel(key: string): string {
  if (key.startsWith("capabilities.")) return capabilityName(key.slice("capabilities.".length));
  if (key.startsWith("params.")) return `成長參數 ${key.slice("params.".length)}`;
  return CHANGE_KEYS[key] ?? key;
}

/** 一筆差異的值：能力開關用中文狀態，聯盟開關用開啟／停用，工作狀態用中文。 */
export function changeValueLabel(change: Change, value: string | null): string {
  if (value === null) return "—";
  if (change.key.startsWith("capabilities.")) return capabilityValueLabel(value);
  if (change.key === "enabled") return value === "true" ? "開啟" : "停用";
  if (change.key === "state") return jobStateLabel(value);
  if (change.key === "effective_at" || change.key === "next_run_at") return timeText(value);
  return value;
}

export function waitText(seconds: number | null): string {
  if (seconds === null) return "沒有等待中的工作";
  if (seconds < 60) return `${seconds} 秒`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} 分鐘`;
  return `${Math.floor(minutes / 60)} 小時 ${minutes % 60} 分鐘`;
}

const TAIPEI = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  minute: "2-digit",
  hour12: false,
});

export function timeText(iso: string | null): string {
  return iso ? TAIPEI.format(new Date(iso)) : "—";
}

/** 規則試算的輸入上限，與後端 schemas_admin 的 TRIAL_COUNT_MAX、TRIAL_OUTS_MAX 一致。 */
export const TRIAL_LIMITS = { count: 99, outs: 60 } as const;

export const ADMIN_ERROR_MESSAGES: Record<string, string> = {
  ruleset_conflict: "目前無法建立新版本，請重新整理後再試。",
  timezone_locked: "這個聯盟已有規則版本，時區不能再修改。",
  capability_unsupported: "「當場可出賽名單」與「賽季起訖日」M1 尚未支援，不能設為有完整記錄。",
  busy: "伺服器正在處理其他更新，請稍後再試。",
  ruleset_unchanged: "目前設定與生效中的版本相同，不需要建立新版本。",
  job_not_retryable: "這筆工作已不是失敗或待核實，畫面已更新。",
  job_already_queued: "已有相同對象的待辦工作，不需要重排。",
  idempotency_conflict: "這次送出的識別碼已用於另一個請求，請重新整理後再試。",
  idempotency_key_required: "重排需要一個識別碼，請重新整理後再試。",
  invalid_cursor: "列表的位置已失效，請重新整理後再試。",
  forbidden: "這個聯盟尚未獲准試辦，不能開啟。",
};
