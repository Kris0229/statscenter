import { describe, expect, it } from "vitest";

import { formatDate, formatDateTime, formatTaipeiDate, formatTaipeiDateTime } from "./dateFormat";

describe("dateFormat — 統一 YYYY-MM-DD 與 YYYY-MM-DD HH:MM（T42）", () => {
  it("純日期字串補零並保留原日期（不受時區影響）", () => {
    expect(formatDate("2026-03-07")).toBe("2026-03-07");
    expect(formatDate("2026-3-7")).toBe("2026-03-07");
    expect(formatDate("2026-12-27")).toBe("2026-12-27");
  });

  it("ISO 時間戳轉台北日期與時間一律用連字號與補零", () => {
    expect(formatTaipeiDate("2026-03-07T02:05:00Z")).toBe("2026-03-07");
    expect(formatTaipeiDate("2026-12-26T20:30:00Z")).toBe("2026-12-27");
    expect(formatTaipeiDateTime("2026-03-07T02:05:00Z")).toBe("2026-03-07 10:05");
    expect(formatTaipeiDateTime("2026-03-07T16:00:00Z")).toBe("2026-03-08 00:00");
  });

  it("空值或無效日期時間一致回傳破折號，並驗證真實公曆日期", () => {
    expect(formatDate(null)).toBe("—");
    expect(formatDate("")).toBe("—");
    expect(formatDate("not-a-date")).toBe("—");
    expect(formatDate("2026-02-30")).toBe("—");
    expect(formatDate("2026-02-29")).toBe("—");
    expect(formatDate("2026-13-01")).toBe("—");
    expect(formatDate("2024-02-29")).toBe("2024-02-29");
    expect(formatDateTime(undefined)).toBe("—");
    expect(formatDateTime("not-a-date")).toBe("—");
  });
});
