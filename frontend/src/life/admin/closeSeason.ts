// 封季流程的小工具（BL14b；handoff/bl14a/README.md §2.2）。
import { ApiError } from "@/api/client";
import type { CloseCheckItem, SeasonCloseCheck } from "@/api/lifeAdmin";

/** 例外的勾選以「代碼＋數量」為準：數量變了就要重新勾選。 */
export function exceptionSig(item: { code: string; count: number }): string {
  return `${item.code}:${item.count}`;
}

/** 409 season_close_blocked／close_check_stale 的回應帶有鎖定後的最新檢查結果。 */
export function checkFromError(err: unknown): SeasonCloseCheck | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const check = (err.body as { check?: unknown } | undefined)?.check;
  if (check && typeof check === "object" && "season_id" in check && "blockers" in check && "exceptions" in check) {
    return check as SeasonCloseCheck;
  }
  return null;
}

/** 伺服器確定處理過（4xx）就換新的識別碼；網路中斷、5xx（含 503 busy）沿用同一個，重送時伺服器回首次結果。 */
export function shouldKeepKey(err: unknown): boolean {
  return !(err instanceof ApiError) || err.status >= 500;
}

export function newIdempotencyKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/** 識別碼清單：「比賽 #12、#15」，超過 count 的部分（伺服器最多回 50 筆）註明「等」。 */
export function idsText(item: CloseCheckItem, kind: string): string {
  if (item.ids.length === 0) return "";
  const list = item.ids.map((id) => `#${id}`).join("、");
  return `${kind} ${list}${item.count > item.ids.length ? " 等" : ""}`;
}
