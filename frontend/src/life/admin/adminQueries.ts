import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { ApiError } from "@/api/client";
import {
  type JobState,
  fetchLifeAdminOverview,
  fetchLifeAdminSettings,
  fetchLifeAudit,
  fetchLifeJobs,
  fetchLifeRulesets,
  fetchSeasonCloseCheck,
} from "@/api/lifeAdmin";
import { fetchSeasons } from "@/api/client";
import { useMe } from "@/hooks/useMe";
import { lifeErrorMessage } from "@/life/errors";

import { ADMIN_ERROR_MESSAGES } from "./adminCodes";

/** 全部放在 ["life"] 底下：登出、換帳號、切換聯盟時由 clearLifeData 一起清掉。 */
export const LIFE_ADMIN_KEY = ["life", "admin"] as const;
export const lifeAdminOverviewKey = [...LIFE_ADMIN_KEY, "overview"] as const;
export const lifeAdminSettingsKey = [...LIFE_ADMIN_KEY, "settings"] as const;
export const lifeAdminRulesetsKey = [...LIFE_ADMIN_KEY, "rulesets"] as const;
export const lifeAdminJobsKey = (state: JobState | null) => [...LIFE_ADMIN_KEY, "jobs", state ?? "all"] as const;
export const lifeAdminAuditKey = [...LIFE_ADMIN_KEY, "audit"] as const;
/** 封季（BL14b）：賽季清單也放在 ["life", "admin"] 底下，跟著管理頁的其他資料一起清。 */
export const lifeAdminSeasonsKey = [...LIFE_ADMIN_KEY, "seasons"] as const;
export const lifeAdminCloseCheckKey = (seasonId: number) => [...LIFE_ADMIN_KEY, "close-check", seasonId] as const;

/** 總覽。只有 admin 會查；聯盟不在試辦名單或全域關閉時伺服器回 404，入口就不顯示。 */
export function useLifeAdminOverview() {
  const role = useMe().data?.role;
  const allowed = role === "admin";
  const query = useQuery({
    queryKey: lifeAdminOverviewKey,
    queryFn: fetchLifeAdminOverview,
    enabled: allowed,
    retry: false,
    staleTime: 0,
  });
  return { ...query, allowed };
}

export function useLifeAdminSettings() {
  return useQuery({ queryKey: lifeAdminSettingsKey, queryFn: fetchLifeAdminSettings, retry: false });
}

export function useLifeRulesets() {
  return useQuery({ queryKey: lifeAdminRulesetsKey, queryFn: fetchLifeRulesets, retry: false });
}

export function useLifeJobs(state: JobState | null) {
  return useInfiniteQuery({
    queryKey: lifeAdminJobsKey(state),
    queryFn: ({ pageParam }) => fetchLifeJobs({ state, cursor: pageParam }),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

export function useLifeAudit() {
  return useInfiniteQuery({
    queryKey: lifeAdminAuditKey,
    queryFn: ({ pageParam }) => fetchLifeAudit(pageParam),
    initialPageParam: null as string | null,
    getNextPageParam: (last) => last.next_cursor,
    retry: false,
  });
}

export function useAdminSeasons() {
  return useQuery({ queryKey: lifeAdminSeasonsKey, queryFn: fetchSeasons, retry: false });
}

/** 封季前檢查。每次打開都向伺服器重新讀取（staleTime 0），結果只有識別碼與計數。 */
export function useSeasonCloseCheck(seasonId: number) {
  return useQuery({
    queryKey: lifeAdminCloseCheckKey(seasonId),
    queryFn: () => fetchSeasonCloseCheck(seasonId),
    retry: false,
    staleTime: 0,
  });
}

/** 管理頁的錯誤說明：先看管理端點的代碼，422 列出伺服器的檢查訊息，其他沿用野球人生的通用說明。 */
export function adminErrorMessage(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.code && ADMIN_ERROR_MESSAGES[err.code]) return ADMIN_ERROR_MESSAGES[err.code];
    if (err.status === 422) {
      const detail = (err.body as { detail?: unknown } | undefined)?.detail;
      if (Array.isArray(detail)) {
        const msgs = detail
          .map((d) => (typeof d === "object" && d && "msg" in d ? String((d as { msg: unknown }).msg) : ""))
          .map((m) => m.replace(/^Value error, /, ""))
          // Our validators speak Chinese; pydantic's own limit messages (le=, max_length=) are English.
          .map((m) => (m && !/[\u3400-\u9fff]/.test(m) ? "有欄位的數值或長度超出允許的範圍" : m))
          .filter((m, i, all) => m && all.indexOf(m) === i);
        if (msgs.length) return `送出的內容不符合條件：${msgs.join("；")}`;
      }
      if (typeof detail === "string" && /[\u3400-\u9fff]/.test(detail)) return detail;
    }
    if (err.status === 404) return "這個聯盟目前沒有開放野球人生管理，或資料已不存在。";
  }
  return lifeErrorMessage(err);
}
