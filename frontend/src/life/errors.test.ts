import { describe, expect, it } from "vitest";

import { ApiError } from "@/api/client";

import { lifeErrorMessage } from "./errors";

// handoff/bl06/README.md 的錯誤碼都要有中性的中文說明（BL07 驗收 6）。
const CODES = [
  "player_unbound", "player_inactive", "season_not_current", "no_current_season", "not_rolled",
  "reroll_used", "origin_locked", "character_locked", "version_conflict", "allocation_incomplete",
  "die_used_twice", "invalid_die", "invalid_attribute", "idempotency_key_required", "not_found",
  // handoff/bl11a/README.md
  "card_not_ready", "busy", "character_not_active", "character_archived", "invalid_cursor",
];

describe("lifeErrorMessage", () => {
  it.each(CODES)("%s 有專屬的中文說明", (code) => {
    const text = lifeErrorMessage(new ApiError(422, "server text", code));
    expect(text).not.toBe("送出的內容不符合條件，請檢查後再試。");
    expect(text).toMatch(/[一-鿿]/);
    expect(text).not.toContain("server text");
  });

  it("attribute_dice_cap 直接說明伺服器給的原因（哪一項、合計多少、上限 12）", () => {
    const err = new ApiError(422, "POW 由骰子得到的點數合計 18，超過單項上限 12；請把骰子移到其他屬性", "attribute_dice_cap");
    expect(lifeErrorMessage(err)).toBe("力量（POW）由骰子得到的點數合計 18，超過單項上限 12；請把骰子移到其他屬性。");
  });

  it.each([
    [401, "登入已過期"],
    [403, "沒有權限"],
    [404, "找不到"],
    [409, "資料已經變更"],
    [422, "不符合條件"],
    [500, "伺服器暫時無法處理"],
  ])("沒有錯誤碼時依狀態碼說明：%i", (status, text) => {
    expect(lifeErrorMessage(new ApiError(status as number, "x"))).toContain(text);
  });

  it("網路錯誤", () => {
    expect(lifeErrorMessage(new TypeError("Failed to fetch"))).toContain("無法連線到伺服器");
  });
});
