// 挑戰、徽章與里程碑的查詢（BL13b）。鍵都在 LIFE_QUERY_KEY（["life"]）底下，
// 登入、登出、登入過期、切換聯盟時由 clearLifeData() 一起清掉。
import { useQuery } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";

import { fetchBadges, fetchChallenge, isLifeBound } from "@/api/life";
import type { ChallengeState, LifeMe, PutChallengeResult } from "@/api/life";

import { LIFE_ME_QUERY_KEY } from "./lifeCache";

export const lifeChallengeKey = (characterId: number) => ["life", "challenge", characterId] as const;
export const lifeBadgesKey = (characterId: number) => ["life", "badges", characterId] as const;

export function useChallenge(characterId: number) {
  return useQuery({
    queryKey: lifeChallengeKey(characterId),
    queryFn: () => fetchChallenge(characterId),
    retry: false,
  });
}

export function useBadges(characterId: number) {
  return useQuery({
    queryKey: lifeBadgesKey(characterId),
    queryFn: () => fetchBadges(characterId),
    retry: false,
  });
}

const OPEN = new Set(["selected", "personal_goal_only", "waiting_previous"]);

/** 選擇／改選／略過成功後，立刻把結果寫進挑戰頁與 /me（首頁的摘要），再向伺服器重新讀取確認。
 * 只改挑戰的欄位，不碰任何屬性數值。 */
export function applyChallengeChoice(queryClient: QueryClient, characterId: number, result: PutChallengeResult): void {
  const open = result.target_code !== null && OPEN.has(result.status);
  queryClient.setQueryData<ChallengeState>(lifeChallengeKey(characterId), (old) =>
    old
      ? {
          ...old,
          current: open
            ? {
                choice_id: result.choice_id,
                target_code: result.target_code!,
                status: result.status,
                reason_code: result.reason_code,
                selected_at: result.selected_at,
                effective_after: result.effective_after,
                game_id: null,
              }
            : null,
        }
      : old,
  );
  queryClient.setQueryData<LifeMe>(LIFE_ME_QUERY_KEY, (old) =>
    isLifeBound(old)
      ? {
          ...old,
          active_challenge: open
            ? {
                choice_id: result.choice_id,
                target_code: result.target_code!,
                status: result.status,
                reason_code: result.reason_code,
                selected_at: result.selected_at,
              }
            : null,
        }
      : old,
  );
  void queryClient.invalidateQueries({ queryKey: lifeChallengeKey(characterId) });
  void queryClient.invalidateQueries({ queryKey: LIFE_ME_QUERY_KEY });
}
