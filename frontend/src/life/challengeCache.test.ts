import { QueryClient } from "@tanstack/react-query";
import { beforeEach, describe, expect, it } from "vitest";

import { challengeKeyFor, pendingChallengeTarget } from "./challengeKey";
import { lifeBadgesKey, lifeChallengeKey } from "./challengeQueries";
import { LIFE_QUERY_KEY, clearLifeData } from "./lifeCache";

// BL13b 驗收 12：挑戰、徽章的查詢都在 ["life"] 底下；登出、換帳號、切換聯盟（clearLifeData）時
// 連同暫存的挑戰鍵一起清掉，下一個人不會看到上一個人的挑戰或徽章。

beforeEach(() => sessionStorage.clear());

describe("挑戰與徽章的私人快取", () => {
  it("查詢鍵在 [\"life\"] 底下", () => {
    expect(lifeChallengeKey(12).slice(0, 1)).toEqual([...LIFE_QUERY_KEY]);
    expect(lifeBadgesKey(12).slice(0, 1)).toEqual([...LIFE_QUERY_KEY]);
  });

  it("clearLifeData 清掉挑戰、徽章資料與暫存的挑戰鍵；其他資料不動", () => {
    const qc = new QueryClient();
    qc.setQueryData(lifeChallengeKey(12), { current: { target_code: "hit" } });
    qc.setQueryData(lifeBadgesKey(12), { badges: [{ badge_code: "season_first_hit" }] });
    qc.setQueryData(["games"], ["public"]);
    challengeKeyFor(12, "hit");
    sessionStorage.setItem("unrelated", "keep");
    expect(pendingChallengeTarget(12)).toEqual({ target: "hit" });

    clearLifeData(qc);

    expect(qc.getQueryData(lifeChallengeKey(12))).toBeUndefined();
    expect(qc.getQueryData(lifeBadgesKey(12))).toBeUndefined();
    expect(pendingChallengeTarget(12)).toBeNull();
    expect(qc.getQueryData(["games"])).toEqual(["public"]);
    expect(sessionStorage.getItem("unrelated")).toBe("keep");
  });

  it("同一目標沿用同一個鍵；換目標換新鍵", () => {
    const a = challengeKeyFor(12, "hit");
    expect(challengeKeyFor(12, "hit")).toBe(a);
    expect(challengeKeyFor(12, "walk")).not.toBe(a);
    expect(challengeKeyFor(12, null)).not.toBe(a);
  });
});
