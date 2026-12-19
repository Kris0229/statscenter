import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { AUDIT_ACTIONS, CAPABILITIES, JOB_EVENT_TYPES, JOB_STATES, TRIAL_LIMITS } from "./adminCodes";

// BL15 驗收 11：能力開關的中文對照與後端、BL04 §4.1 一致；工作狀態、類型與稽核動作都有中文。

const ROOT = resolve(__dirname, "../../../..");
const read = (path: string) => readFileSync(resolve(ROOT, path), "utf-8");

describe("管理頁的代碼對照", () => {
  it("能力開關與後端 LeagueCapabilities 的欄位完全相同", () => {
    const source = read("backend/app/life/capabilities.py");
    const fields = [...source.matchAll(/^ {4}([a-z_]+): CapabilityState = /gm)].map((m) => m[1]);
    expect(fields.length).toBeGreaterThan(10);
    expect(CAPABILITIES.map((c) => c.key).sort()).toEqual([...fields].sort());
  });

  it("能力開關與 BL04 §4.1 的表格一致", () => {
    const doc = read("handoff/BL04_DATA_CAPABILITY.md");
    const start = doc.indexOf("### 4.1");
    const section = doc.slice(start, doc.indexOf("### 4.2", start));
    const keys = [...section.matchAll(/^\| `([a-z_]+)`/gm)].map((m) => m[1]);
    expect(CAPABILITIES.map((c) => c.key).sort()).toEqual([...keys].sort());
  });

  it("每個開關都寫出計入的成長來源；只有設計 §5 的兩項標為 M1 尚未支援", () => {
    for (const cap of CAPABILITIES) {
      expect(cap.name.length, cap.key).toBeGreaterThan(1);
      expect(cap.counts.length, cap.key).toBeGreaterThan(1);
    }
    expect(CAPABILITIES.filter((c) => c.unsupported).map((c) => c.key).sort()).toEqual([
      "game_available_roster",
      "season_frozen_dates",
    ]);
  });

  it("工作狀態與類型和後端 models.py 一致", () => {
    const models = read("backend/app/life/models.py");
    const tuple = (name: string) =>
      [...(models.match(new RegExp(`^${name} = \\(([^)]*)\\)`, "m"))?.[1] ?? "").matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
    expect(Object.keys(JOB_STATES).sort()).toEqual(tuple("JOB_STATES").sort());
    expect(Object.keys(JOB_EVENT_TYPES).sort()).toEqual(tuple("JOB_EVENT_TYPES").sort());
  });

  it("後端寫入的每個稽核動作都有中文名稱", () => {
    const sources = read("backend/app/life/admin.py") + read("backend/app/life/api.py");
    const actions = new Set(
      [...sources.matchAll(/action="([a-z_]+)"/g)].map((m) => m[1]),
    );
    expect(actions.size).toBeGreaterThanOrEqual(3);
    for (const action of actions) expect(AUDIT_ACTIONS[action], action).toBeTruthy();
  });
});

describe("稽核差異的顯示", () => {
  it("時間欄位以台北時間顯示，不顯示原始 ISO 字串", async () => {
    const { changeValueLabel } = await import("./adminCodes");
    const text = changeValueLabel({ key: "effective_at", before: null, after: "2026-12-19T09:02:50.770997+00:00" }, "2026-12-19T09:02:50.770997+00:00");
    expect(text).toContain("17:02");
    expect(text).not.toContain("T09");
  });
});

describe("規則試算的輸入上限", () => {
  it("與後端 schemas_admin 的上限一致（出局數 60，其他計數 99）", () => {
    const source = readFileSync(resolve(ROOT, "backend/app/life/schemas_admin.py"), "utf-8");
    expect(Number(source.match(/^TRIAL_COUNT_MAX = (\d+)/m)?.[1])).toBe(TRIAL_LIMITS.count);
    expect(Number(source.match(/^TRIAL_OUTS_MAX = (\d+)/m)?.[1])).toBe(TRIAL_LIMITS.outs);
  });
});
