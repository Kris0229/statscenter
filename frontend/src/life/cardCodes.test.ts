import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import {
  APPEARANCE_STATUSES,
  CARD_STATES,
  EVENT_LABELS,
  SKIPPED_REASONS,
  SKIP_GROWTH_REASONS,
  STAT_FIELD_KEYS,
  TEAM_RESULTS,
  appearanceStatus,
  cardState,
  eventLabel,
  skipGrowthReason,
  skippedReason,
  teamResult,
} from "./cardCodes";
import { PILOT_DEFAULT_NOT_RECORDED } from "./testing/cardFixtures";
import { lifeErrorMessage } from "./errors";
import { ApiError } from "@/api/client";

// BL11b 驗收 5：前端的中文對照表必須涵蓋 handoff/bl11a/README.md 列出的完整值域，
// 少一個就失敗。另外也和後端 engine.py 的列舉比對。

const REPO = resolve(__dirname, "../../..");
const README = readFileSync(resolve(REPO, "handoff/bl11a/README.md"), "utf8");
const ENGINE = readFileSync(resolve(REPO, "backend/app/life/engine.py"), "utf8");

function codesIn(text: string): string[] {
  return [...text.matchAll(/`([a-z0-9_.]+)`/g)].map((m) => m[1]);
}

/** README 裡從 start 標題開始、到它之後第一個 end 標題為止的段落。 */
function between(start: string, end: string): string {
  const from = README.indexOf(start);
  expect(from, `README 找不到 ${start}`).toBeGreaterThanOrEqual(0);
  const to = README.indexOf(end, from + start.length);
  return README.slice(from, to < 0 ? undefined : to);
}

/** README「全部代碼值域」裡，某個欄位標題之後那一行列出的代碼。 */
function domain(field: string): string[] {
  const section = between("### 2. 全部代碼值域", "### 3.");
  const start = section.indexOf(`**\`${field}\`**`);
  expect(start, `README 找不到 ${field}`).toBeGreaterThanOrEqual(0);
  const valuesLine = section.slice(start).split("\n")[1];
  // 代碼後面的全形括號是說明（例如「非 `complete`」），不是值域。
  return codesIn(valuesLine.split("（")[0]).filter((c) => c !== "null");
}

function enumValues(className: string): string[] {
  const block = ENGINE.slice(ENGINE.indexOf(`class ${className}(`)).split(/\n\n\n/)[0];
  return [...block.matchAll(/=\s*"([a-z_]+)"/g)].map((m) => m[1]);
}

const keys = (o: object) => Object.keys(o).sort();

describe("賽後卡代碼對照涵蓋契約的完整值域", () => {
  it.each([
    ["events[].code", EVENT_LABELS, 16],
    ["skipped_events[].reason", SKIPPED_REASONS, 1],
    ["skip_growth_reason", SKIP_GROWTH_REASONS, 7],
    ["score.team_result", TEAM_RESULTS, 4],
    ["stats.appearance_status", APPEARANCE_STATUSES, 3],
  ] as const)("%s", (field, table, count) => {
    const fromReadme = domain(field);
    expect(fromReadme).toHaveLength(count);
    expect(keys(table)).toEqual([...fromReadme].sort());
  });

  it("卡片 state（README 狀態表）", () => {
    const section = between("### 1. 卡片 `state`", "### 2.");
    const states = [...section.matchAll(/^\| `([a-z_]+)` \|/gm)].map((m) => m[1]).filter((c) => c !== "state");
    expect(states).toHaveLength(5);
    expect(keys(CARD_STATES)).toEqual([...states].sort());
  });

  it("stats.not_recorded 可能出現的欄位（README 對照表；用表頭找出欄位那一欄）", () => {
    const section = between("### 3. `stats.not_recorded`", "## 錯誤碼對照");
    const rows = section.split("\n").filter((line) => line.trim().startsWith("|"));
    const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
    const header = cells(rows[0]);
    const column = header.findIndex((h) => h.includes("`stats`") && h.includes("欄位"));
    expect(column, `表頭找不到「stats 欄位」：${header.join(" / ")}`).toBeGreaterThanOrEqual(0);
    const fields = rows
      .slice(1)
      .filter((line) => !/^\|\s*-/.test(line.trim()))
      .flatMap((line) => codesIn(cells(line)[column] ?? ""));
    expect(fields.length).toBeGreaterThan(20);
    expect([...STAT_FIELD_KEYS].sort()).toEqual([...new Set(fields)].sort());
  });

  it("假伺服器測試資料的試辦預設 not_recorded 清單與 README 一致", () => {
    const section = between("### 3. `stats.not_recorded`", "## 錯誤碼對照");
    const rows = section.split("\n").filter((line) => line.trim().startsWith("|"));
    const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
    const header = cells(rows[0]);
    const fieldCol = header.findIndex((h) => h.includes("`stats`") && h.includes("欄位"));
    const defaultCol = header.findIndex((h) => h.includes("試辦預設"));
    expect(fieldCol).toBeGreaterThanOrEqual(0);
    expect(defaultCol).toBeGreaterThanOrEqual(0);
    const listed = rows
      .slice(1)
      .filter((line) => !/^\|\s*-/.test(line.trim()))
      .filter((line) => /是|列入/.test(cells(line)[defaultCol] ?? "") && !/^否/.test(cells(line)[defaultCol] ?? ""))
      .flatMap((line) => codesIn(cells(line)[fieldCol] ?? ""));
    expect(listed).toContain("pitching.h");
    expect([...PILOT_DEFAULT_NOT_RECORDED].sort()).toEqual([...new Set(listed)].sort());
  });

  it("README 錯誤碼表的每個代碼都有中文說明", () => {
    const section = between("## 錯誤碼對照", "## 給 BL11b");
    const codes = [...section.matchAll(/^\| `\d{3}` \| `([a-z_]+)` \|/gm)].map((m) => m[1]);
    expect(codes).toEqual(
      expect.arrayContaining(["forbidden", "not_found", "card_not_ready", "character_not_active", "character_archived", "invalid_cursor", "busy"]),
    );
    for (const code of codes.filter((c) => c !== "forbidden")) {
      const text = lifeErrorMessage(new ApiError(409, "server text", code));
      expect(text, code).not.toContain("server text");
      expect(text, code).not.toBe("資料已經變更，畫面已更新為最新內容。");
    }
  });

  it("和後端 engine.py 的列舉一致", () => {
    expect(keys(EVENT_LABELS)).toEqual(enumValues("EventCode").sort());
    expect(keys(SKIPPED_REASONS)).toEqual(enumValues("EventSkipReason").sort());
    for (const reason of enumValues("GrowthSkipReason")) expect(SKIP_GROWTH_REASONS).toHaveProperty(reason);
  });

  it("不認得的代碼：通用說明，不顯示原始代碼", () => {
    const outputs = [
      eventLabel("brand_new_event"),
      skippedReason("brand_new_reason"),
      skipGrowthReason("brand_new_skip"),
      teamResult("brand_new_result"),
      appearanceStatus("brand_new_status"),
      cardState("brand_new_state").label,
      cardState("brand_new_state").description,
    ];
    for (const text of outputs) {
      expect(text).toMatch(/[一-鿿]/);
      expect(text).not.toMatch(/brand_new/);
    }
  });

  it("所有說明都是中文、中性，沒有排名或貶損字眼", () => {
    const all = [
      ...Object.values(EVENT_LABELS),
      ...Object.values(SKIPPED_REASONS),
      ...Object.values(SKIP_GROWTH_REASONS),
      ...Object.values(TEAM_RESULTS),
      ...Object.values(APPEARANCE_STATUSES),
      ...Object.values(CARD_STATES).flatMap((s) => [s.label, s.description]),
    ];
    for (const text of all) {
      expect(text).toMatch(/[一-鿿]/);
      expect(text).not.toMatch(/失敗|懲罰|下降|退步|排名|墊底|最差|弱/);
    }
  });
});
