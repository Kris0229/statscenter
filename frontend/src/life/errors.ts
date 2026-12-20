import { ApiError } from "@/api/client";
import { ATTRIBUTE_LABELS, attributeName } from "@/life/catalog";
import type { AttributeCode } from "@/api/life";

/** 錯誤碼 → 中性的中文說明（handoff/bl06/README.md 的錯誤碼）。
 * attribute_dice_cap 直接用伺服器的說明（含哪一項、合計多少、上限 12）。 */
const MESSAGES: Record<string, string> = {
  player_unbound: "尚未連結球員，請聯絡聯盟管理員。",
  player_inactive: "球員或所屬球隊目前不是在隊狀態，暫時不能建立或繼續創角。草稿會保留，恢復在隊後可以繼續。",
  season_not_current: "這份草稿屬於已結束的賽季，不能再繼續。",
  no_current_season: "聯盟目前沒有進行中的賽季，暫時不能建立角色。",
  not_rolled: "還沒有擲骰，請先擲第一組骰子。",
  reroll_used: "整組重擲的機會已經用過了，畫面已更新為目前的骰子。",
  origin_locked: "已經擲骰，出身與流派已鎖定，畫面已更新為目前的草稿。",
  character_locked: "角色已確認，本季不能再更改。",
  version_conflict: "草稿已在其他地方更新，畫面已改成最新內容，請確認後再操作。",
  allocation_incomplete: "五顆骰子都配完才能確認。",
  die_used_twice: "每顆骰子只能用在一項，不能拆分。",
  invalid_die: "骰子序號不正確，請重新整理後再試。",
  invalid_attribute: "屬性代碼不正確，請重新整理後再試。",
  idempotency_key_required: "重擲需要一個識別碼，請重新整理後再試。",
  invalid_idempotency_key: "重擲識別碼格式不正確，請重新整理後再試。",
  not_found: "找不到這個角色，或這項功能目前沒有開放。",
  // BL11a（handoff/bl11a/README.md「錯誤碼對照」）
  card_not_ready: "這場的賽後卡還在建立中，請稍後再試。",
  busy: "伺服器正在處理其他更新，請稍後再試。",
  character_not_active: "角色還沒有確認，暫時不能變更這項設定。",
  character_archived: "本季角色已封存，不能再變更這項設定。",
  invalid_cursor: "列表的位置已失效，請重新整理後再試。",
};

export function isNetworkError(err: unknown): boolean {
  return !(err instanceof ApiError);
}

export function lifeErrorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return "無法連線到伺服器，已重新讀取目前狀態。請確認網路後再試。";
  if (err.code === "attribute_dice_cap" && err.message) {
    // The server names the attribute by code ("POW …"); show it as elsewhere: 力量（POW）.
    const text = err.message.replace(/^([A-Z]{3}) /, (whole, code: string) =>
      code in ATTRIBUTE_LABELS ? attributeName(code as AttributeCode) : whole,
    );
    return `${text}。`;
  }
  if (err.code && MESSAGES[err.code]) return MESSAGES[err.code];
  switch (err.status) {
    case 401:
      return "登入已過期，請重新登入。";
    case 403:
      return "你沒有權限進行這項操作。";
    case 404:
      return MESSAGES.not_found;
    case 409:
      return "資料已經變更，畫面已更新為最新內容。";
    case 422:
      return "送出的內容不符合條件，請檢查後再試。";
    case 503:
      return MESSAGES.busy;
    default:
      return "伺服器暫時無法處理，已重新讀取目前狀態，請稍後再試。";
  }
}
