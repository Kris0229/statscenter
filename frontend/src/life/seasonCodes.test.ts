import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { ApiError } from "@/api/client";

import { lifeErrorMessage } from "./errors";
import {
  CLOSE_BLOCKERS,
  CLOSE_EXCEPTIONS,
  EVIDENCE_STATS,
  POOL_TIERS,
  POSITIONING_NOTICES,
  SEASON_ERROR_MESSAGES,
  STYLE_DIMENSIONS,
  SUMMARY_STATUSES,
  TRACK_OUTCOMES,
  TRACK_SIDES,
  TRIGGER_REASONS,
  UNFINISHED_GAME_STATUSES,
  characterStatusText,
  closeItemInfo,
  positioningNotice,
  styleDescription,
  styleDimension,
  trackOutcome,
  trackSide,
  triggerReason,
  unfinishedGameStatus,
} from "./seasonCodes";

// BL14b 驗收 8：前端中文對照表必須涵蓋 handoff/bl14a/README.md §3 的完整值域，少一個就失敗；
// 表格用表頭找欄位（和 cardCodes.test.ts、challengeCodes.test.ts 同一種做法），另外和後端原始碼比對。

const REPO = resolve(__dirname, "../../..");
const README = readFileSync(resolve(REPO, "handoff/bl14a/README.md"), "utf8");
const BACKEND = (p: string) => readFileSync(resolve(REPO, "backend/app/life", p), "utf8");

const keys = (o: object) => Object.keys(o).sort();
const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

/** README 從 start 標題到下一個標題之間的表格：回傳表頭與每一列。 */
function table(start: string): { header: string[]; rows: string[][] } {
  const from = README.indexOf(start);
  expect(from, `README 找不到 ${start}`).toBeGreaterThanOrEqual(0);
  const rest = README.slice(from + start.length);
  const end = rest.search(/\n#{2,3} /);
  const section = end < 0 ? rest : rest.slice(0, end);
  const lines = section.split("\n").filter((l) => l.trim().startsWith("|"));
  return { header: cells(lines[0]), rows: lines.slice(1).filter((l) => !/^\|\s*-/.test(l.trim())).map(cells) };
}

function col(header: string[], word: string): number {
  const i = header.findIndex((h) => h.includes(word));
  expect(i, `表頭找不到「${word}」：${header.join(" / ")}`).toBeGreaterThanOrEqual(0);
  return i;
}

const codesIn = (cell: string) => [...cell.matchAll(/`([a-z0-9_<>]+)`/g)].map((m) => m[1]);

/** 單一欄位表（§3.1、§3.2）：「代碼」欄的值。 */
function simpleCodes(start: string): string[] {
  const { header, rows } = table(start);
  const c = col(header, "代碼");
  return rows.flatMap((r) => codesIn(r[c] ?? ""));
}

/** 多欄位表（§3.3、§3.4）：「欄位」欄以 field 開頭的列，「代碼」欄的值。 */
function fieldCodes(start: string, field: string): string[] {
  const { header, rows } = table(start);
  const f = col(header, "欄位");
  const c = col(header, "代碼");
  return rows.filter((r) => (codesIn(r[f] ?? "")[0] ?? "") === field).flatMap((r) => codesIn(r[c] ?? ""));
}

function literal(source: string, marker: string): string[] {
  const start = source.indexOf(marker);
  expect(start, `找不到 ${marker}`).toBeGreaterThanOrEqual(0);
  const close = marker.endsWith("(") ? ")" : "]";
  const block = source.slice(start, source.indexOf(close, start));
  return [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
}

describe("封季、年度報告、風格代碼對照涵蓋契約的完整值域", () => {
  it("封季擋住項目（README §3.1；後端 CloseBlockerCode）", () => {
    const codes = simpleCodes("### 3.1 封季檢查");
    expect(codes).toHaveLength(4);
    expect(keys(CLOSE_BLOCKERS)).toEqual([...codes].sort());
    expect(keys(CLOSE_BLOCKERS)).toEqual(literal(BACKEND("schemas_admin.py"), "CloseBlockerCode = Literal[").sort());
  });

  it("封季例外（README §3.2；後端 CloseExceptionCode）", () => {
    const codes = simpleCodes("### 3.2 封季檢查");
    expect(codes).toHaveLength(4);
    expect(keys(CLOSE_EXCEPTIONS)).toEqual([...codes].sort());
    expect(keys(CLOSE_EXCEPTIONS)).toEqual(literal(BACKEND("schemas_admin.py"), "CloseExceptionCode = Literal[").sort());
  });

  it("報告狀態與觸發原因（README §3.3；後端 SummaryStatus、SUMMARY_TRIGGER_REASONS）", () => {
    expect(keys(SUMMARY_STATUSES)).toEqual(fieldCodes("### 3.3", "status").sort());
    expect(keys(SUMMARY_STATUSES)).toEqual(literal(BACKEND("schemas_summaries.py"), "SummaryStatus = Literal[").sort());
    const triggers = fieldCodes("### 3.3", "trigger_reason");
    expect(triggers).toHaveLength(4);
    expect(keys(TRIGGER_REASONS)).toEqual([...triggers].sort());
    expect(keys(TRIGGER_REASONS)).toEqual(literal(BACKEND("models.py"), "SUMMARY_TRIGGER_REASONS = (").sort());
  });

  it("風格：面向、結果、參照池、維度、定位說明（README §3.4；後端 schema 與 template_match.py）", () => {
    expect(keys(TRACK_SIDES)).toEqual(fieldCodes("### 3.4", "side").sort());
    const outcomes = fieldCodes("### 3.4", "outcome");
    expect(outcomes).toHaveLength(5);
    expect(keys(TRACK_OUTCOMES)).toEqual([...outcomes].sort());
    expect(keys(TRACK_OUTCOMES)).toEqual(literal(BACKEND("schemas_summaries.py"), "outcome: Literal[").sort());
    expect(keys(POOL_TIERS)).toEqual(fieldCodes("### 3.4", "pool_tier").sort());
    const dims = fieldCodes("### 3.4", "closest_dimensions");
    expect(dims).toHaveLength(8);
    expect(keys(STYLE_DIMENSIONS)).toEqual([...dims].sort());
    const tm = BACKEND("template_match.py");
    const backendDims = [...tm.slice(tm.indexOf("BATTER_DIMS"), tm.indexOf("ALL_ATTR_ORDER")).matchAll(/\("([a-z_]+)", "[A-Z]{3}"\)/g)].map(
      (m) => m[1],
    );
    expect(keys(STYLE_DIMENSIONS)).toEqual(backendDims.sort());
    expect(keys(POSITIONING_NOTICES)).toEqual(fieldCodes("### 3.4", "positioning_notice_code").sort());
    expect(tm).toContain(`POSITIONING_NOTICE_CODE = "${Object.keys(POSITIONING_NOTICES)[0]}"`);
  });

  it("定位說明照規格 §5.4 第 5 點的原文，且與 README §3.4 一致", () => {
    const spec = readFileSync(resolve(REPO, "BASEBALL_LIFE_SPEC_v1.2.md"), "utf8");
    const m = /5\. \*\*標示定位說明:\*\*「([^」]+)」/.exec(spec);
    expect(m, "規格找不到 §5.4 第 5 點").not.toBeNull();
    const normalize = (s: string) => s.replace(/,/g, "，").replace(/\s/g, "");
    const ours = POSITIONING_NOTICES.template_style_comparison_notice;
    expect(normalize(ours)).toBe(normalize(m![1]));
    const { header, rows } = table("### 3.4");
    const row = rows.find((r) => codesIn(r[col(header, "代碼")] ?? "").includes("template_style_comparison_notice"));
    expect(row, "README §3.4 找不到定位說明").toBeDefined();
    expect(row!.join("|")).toContain(`「${ours}」`);
  });

  it("未完成比賽的狀態（README §2.1 unfinished_games；後端 _UNFINISHED_GAME_STATUSES）", () => {
    const seasons = BACKEND("seasons.py");
    const block = seasons.slice(seasons.indexOf("_UNFINISHED_GAME_STATUSES = frozenset("));
    const codes = [...block.slice(0, block.indexOf(")")).matchAll(/"([a-z_]+)"/g)].map((x) => x[1]);
    expect(codes.length).toBeGreaterThanOrEqual(3);
    expect(keys(UNFINISHED_GAME_STATUSES)).toEqual(codes.sort());
    expect(unfinishedGameStatus("brand_new")).toBe("未完成");
  });

  it("style_code：成長最多的兩項（或一項）→ 中文；season_facts_only 與不認得的回 null", () => {
    expect(styleDescription("growth_con_eye")).toBe("接觸與選球");
    expect(styleDescription("growth_pow")).toBe("力量");
    for (const a of ["pow", "con", "eye", "spd", "def", "arm", "ctl", "sta"]) {
      expect(styleDescription(`growth_${a}`), a).toMatch(/^[一-鿿]+$/);
    }
    expect(styleDescription("season_facts_only")).toBeNull();
    expect(styleDescription("growth_xyz")).toBeNull();
    expect(styleDescription("brand_new_style")).toBeNull();
  });

  it("README 錯誤碼表（§3.6）的每個代碼都有中文說明", () => {
    const { header, rows } = table("### 3.6 錯誤碼");
    const c = col(header, "code");
    const codes = rows.flatMap((r) => codesIn(r[c] ?? ""));
    expect(codes.length).toBeGreaterThanOrEqual(9);
    // 封季與報告的錯誤用 SEASON_ERROR_MESSAGES；character_archived（挑戰頁）由 BL13b 的 lifeErrorMessage 處理。
    const generic = lifeErrorMessage(new ApiError(409, "x", "brand_new_code"));
    for (const code of codes) {
      const covered = code in SEASON_ERROR_MESSAGES || lifeErrorMessage(new ApiError(409, "x", code)) !== generic;
      expect(covered, code).toBe(true);
    }
  });

  it("風格依據代碼（README §3.5；後端 ALL_EVIDENCE_STAT_CODES 與打者、投手白名單）：完全相等，適用 track 一致", () => {
    const { header, rows } = table("### 3.5 風格依據代碼");
    const c = col(header, "代碼");
    const t = col(header, "適用 track");
    const dotted = (cell: string) => [...cell.matchAll(/`([a-z0-9_.]+)`/g)].map((m) => m[1]);
    const readme = rows.map((r) => ({ code: dotted(r[c] ?? "")[0], side: dotted(r[t] ?? "")[0] }));
    expect(readme).toHaveLength(16);
    expect(keys(EVIDENCE_STATS)).toEqual(readme.map((x) => x.code).sort());
    for (const { code, side } of readme) expect(EVIDENCE_STATS[code]?.side, code).toBe(side);

    const tm = BACKEND("template_match.py");
    const block = (marker: string, close: string) => {
      const start = tm.indexOf(marker);
      expect(start, `找不到 ${marker}`).toBeGreaterThanOrEqual(0);
      return [...tm.slice(start, tm.indexOf(close, start)).matchAll(/"([a-z0-9_.]+)"/g)].map((m) => m[1]);
    };
    expect(keys(EVIDENCE_STATS)).toEqual(block("ALL_EVIDENCE_STAT_CODES: tuple[str, ...] = (", "\n)").sort());
    const attrs = new Set(["POW", "CON", "EYE", "SPD", "DEF", "ARM", "CTL", "STA"]);
    const batter = block("BATTER_EVIDENCE_STATS: dict", "\n}").filter((x) => !attrs.has(x));
    const pitcher = block("PITCHER_EVIDENCE_STATS: dict", "\n}").filter((x) => !attrs.has(x));
    expect(batter.length + pitcher.length).toBe(16);
    for (const code of batter) expect(EVIDENCE_STATS[code]?.side, code).toBe("batter");
    for (const code of pitcher) expect(EVIDENCE_STATS[code]?.side, code).toBe("pitcher");
    // 已移除的代碼不在表裡
    expect(EVIDENCE_STATS).not.toHaveProperty("batting.e");
    expect(EVIDENCE_STATS).not.toHaveProperty("batting.position_codes");
    expect(EVIDENCE_STATS).not.toHaveProperty("pitching.bb");
    expect(EVIDENCE_STATS).not.toHaveProperty("pitching.h");
  });

  it("不認得的代碼：通用說明，不顯示原始代碼，不會出錯", () => {
    const outputs = [
      closeItemInfo("brand_new", "blocker").label,
      closeItemInfo("brand_new", "exception").label,
      triggerReason("brand_new"),
      triggerReason(null),
      trackSide("brand_new"),
      trackOutcome("brand_new"),
      positioningNotice("brand_new"),
      characterStatusText("brand_new", true),
    ];
    for (const text of outputs) {
      expect(text).toMatch(/[一-鿿]/);
      expect(text).not.toMatch(/brand_new/);
    }
    expect(styleDimension("brand_new")).toBeNull();
  });

  it("管理員看的封季說明都是中文", () => {
    for (const v of [...Object.values(CLOSE_BLOCKERS), ...Object.values(CLOSE_EXCEPTIONS)]) {
      expect(v.label).toMatch(/[一-鿿]/);
      expect(v.label).not.toMatch(/[a-z]_[a-z]/);
    }
  });

  it("玩家看的說明都是中文、中性：沒有失敗、懲罰、扣分、排名、能力等級的字眼", () => {
    const all = [
      ...Object.values(SUMMARY_STATUSES),
      ...Object.values(TRIGGER_REASONS),
      ...Object.values(TRACK_SIDES),
      ...Object.values(TRACK_OUTCOMES),
      ...Object.values(STYLE_DIMENSIONS),
      ...Object.values(POSITIONING_NOTICES),
    ];
    for (const text of all) {
      expect(text).toMatch(/[一-鿿]/);
      expect(text).not.toMatch(/失敗|懲罰|扣分|不扣|排名|墊底|最差|等級|實力|相似度/);
    }
  });
});
