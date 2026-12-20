import { describe, expect, it } from "vitest";

import {
  PASSWORD_BLANK_MESSAGE,
  PASSWORD_INVALID_CHAR_MESSAGE,
  PASSWORD_TOO_LONG_MESSAGE,
  PASSWORD_TOO_SHORT_MESSAGE,
  validateNewPassword,
} from "./passwordPolicy";

describe("validateNewPassword — 與 Python 後端字數、空白與位元組規則一致（T37）", () => {
  it("以 Unicode code point 計數（4 個表情符號不算 8 字元，8 個表情符號通過）", () => {
    expect(validateNewPassword("😀😀😀😀")).toBe(PASSWORD_TOO_SHORT_MESSAGE);
    expect(validateNewPassword("😀".repeat(7))).toBe(PASSWORD_TOO_SHORT_MESSAGE);
    expect(validateNewPassword("😀".repeat(8))).toBeNull();
  });

  it("以 UTF-8 位元組數計上限（72 bytes 通過，73 bytes 被拒）", () => {
    expect(validateNewPassword("a".repeat(72))).toBeNull();
    expect(validateNewPassword("a".repeat(73))).toBe(PASSWORD_TOO_LONG_MESSAGE);
    expect(validateNewPassword("中".repeat(24))).toBeNull();
    expect(validateNewPassword(`${"中".repeat(24)}a`)).toBe(PASSWORD_TOO_LONG_MESSAGE);
    expect(validateNewPassword("😀".repeat(18))).toBeNull();
    expect(validateNewPassword(`${"😀".repeat(18)}a`)).toBe(PASSWORD_TOO_LONG_MESSAGE);
  });

  it("空白判斷對齊 Python str.strip()（含 \\x1c、\\x85，不含 U+FEFF）", () => {
    expect(validateNewPassword("        ")).toBe(PASSWORD_BLANK_MESSAGE);
    expect(validateNewPassword("\u001c".repeat(8))).toBe(PASSWORD_BLANK_MESSAGE);
    expect(validateNewPassword("\u0085".repeat(8))).toBe(PASSWORD_BLANK_MESSAGE);
    expect(validateNewPassword("\u3000".repeat(8))).toBe(PASSWORD_BLANK_MESSAGE);
    expect(validateNewPassword("\uFEFF".repeat(8))).toBeNull();
  });

  it("拒絕 NUL 字元", () => {
    expect(validateNewPassword("abcd\u0000efgh")).toBe(PASSWORD_INVALID_CHAR_MESSAGE);
  });
});
