import type { QueryClient } from "@tanstack/react-query";

import { clearChallengeKeys } from "./challengeKey";
import { clearRerollKeys } from "./rerollKey";

/** 所有野球人生的 react-query 資料都放在這個鍵底下（私人資料）。 */
export const LIFE_QUERY_KEY = ["life"] as const;
export const LIFE_ME_QUERY_KEY = ["life", "me"] as const;

/** 登出、換帳號、切換聯盟時呼叫：清掉記憶體裡的 life 資料與暫存的重擲鍵、挑戰鍵
 * （規格 §13.2、§17.1 P01）。 */
export function clearLifeData(queryClient: QueryClient): void {
  queryClient.removeQueries({ queryKey: LIFE_QUERY_KEY });
  clearRerollKeys();
  clearChallengeKeys();
}
