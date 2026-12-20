import { describe, expect, it } from "vitest";
import { ApiError, TemporaryAuthError } from "./client";
import { apiErrorMessage, importFieldLabel } from "./errorMessages";

const HAS_LATIN_WORDS = /[A-Za-z]{3,} [A-Za-z]{2,}/;

describe("apiErrorMessage (T35)", () => {
  it("known English details become Chinese", () => {
    expect(apiErrorMessage(new ApiError(401, "invalid email or password", "invalid_credentials"), "登入失敗")).toBe(
      "Email 或密碼不正確。",
    );
    expect(apiErrorMessage(new ApiError(409, "game is already final", "conflict"), "儲存失敗")).not.toMatch(
      HAS_LATIN_WORDS,
    );
  });

  it("details carrying values keep the numbers", () => {
    const err = new ApiError(409, "number 7 is already used on team 'Tigers'", "conflict");
    expect(apiErrorMessage(err, "轉隊失敗")).toBe("背號 7 在「Tigers」已經有人使用，請指定新的背號。");
  });

  it("a known code with an unknown English detail gets the code's Chinese sentence", () => {
    const cases: [string, number, string][] = [
      ["forbidden", 403, "你沒有權限進行這項操作。"],
      ["not_found", 404, "找不到這筆資料，可能已被刪除。"],
      ["conflict", 409, "資料狀態已經變更，請重新整理後再試。"],
      ["invalid_input", 422, "輸入的資料不正確，請檢查後再試。"],
      ["invalid_characters", 422, "輸入內容包含無效字元，請重新輸入。"],
      ["rate_limited", 429, "嘗試次數太多，請稍後再試。"],
      ["invalid_current_password", 400, "目前密碼不正確。"],
    ];
    for (const [code, status, chinese] of cases) {
      expect(apiErrorMessage(new ApiError(status, "some brand new english message", code), "操作失敗")).toBe(chinese);
    }
  });

  it("an unknown code falls back to the status, then to a generic Chinese sentence — never the English text", () => {
    expect(apiErrorMessage(new ApiError(409, "a totally new conflict reason", "brand_new_code"), "儲存失敗")).toBe(
      "資料狀態已經變更，請重新整理後再試。",
    );
    const generic = apiErrorMessage(new ApiError(500, "Internal Server Error", "brand_new_code"), "儲存失敗");
    expect(generic).toBe("儲存失敗，請稍後再試。");
    expect(generic).not.toContain("Internal");
  });

  it("FastAPI's own 422 list (no code, detail is an array) gets a Chinese sentence", () => {
    const body = { detail: [{ loc: ["body", "name"], msg: "String should have at least 1 character" }] };
    const err = new ApiError(422, String(body.detail), undefined, body);
    expect(apiErrorMessage(err, "建立失敗")).toBe("輸入的資料格式不正確，請檢查後再試。");
  });

  it("details the server already writes in Chinese pass through", () => {
    expect(apiErrorMessage(new ApiError(409, "這個年度已有同名賽季，請改用其他名稱。", "conflict"), "建立失敗")).toBe(
      "這個年度已有同名賽季，請改用其他名稱。",
    );
  });

  it("session check unavailable and network failures stay Chinese", () => {
    expect(apiErrorMessage(new TemporaryAuthError(503), "儲存失敗")).toBe("暫時無法確認登入狀態，請稍後再試。");
    expect(apiErrorMessage(new TypeError("Failed to fetch"), "儲存失敗")).toBe("儲存失敗，請檢查網路連線後再試。");
  });
});

describe("importFieldLabel (T35)", () => {
  it("shows the template column name for each field key", () => {
    expect(importFieldLabel("bats_throws")).toBe("打投");
    expect(importFieldLabel("home_team")).toBe("home_team（主隊）");
    expect(importFieldLabel("unknown_key")).toBe("unknown_key");
  });
});
