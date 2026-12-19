// 歷代角色與年度球探報告的查詢（BL14b）。鍵都在 ["life"] 底下，
// 登入、登出、登入過期、切換聯盟時由 clearLifeData() 一起清掉；回應是 no-store，不進 service worker 快取。
import { useQuery } from "@tanstack/react-query";

import { fetchCharacterHistory, fetchSeasonSummary } from "@/api/life";

export const lifeHistoryKey = ["life", "history"] as const;
export const lifeSummaryKey = (characterId: number) => ["life", "summary", characterId] as const;

/** 報告產生中（202）自動重查的上限；超過就停，改成手動重新整理。 */
export const SUMMARY_POLL_LIMIT = 12;
export const SUMMARY_RETRY_DEFAULT_SECONDS = 5;
export const SUMMARY_RETRY_MAX_SECONDS = 60;

export function useCharacterHistory() {
  return useQuery({ queryKey: lifeHistoryKey, queryFn: fetchCharacterHistory, retry: false });
}

export function useSeasonSummary(characterId: number) {
  return useQuery({
    queryKey: lifeSummaryKey(characterId),
    queryFn: () => fetchSeasonSummary(characterId),
    retry: false,
    // 產生中只由頁面的計時器重查（有次數上限）。
    refetchOnWindowFocus: false,
  });
}
