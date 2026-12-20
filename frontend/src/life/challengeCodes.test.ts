import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import {
  BADGE_LABELS,
  CHALLENGE_REASONS,
  CHALLENGE_STATUSES,
  CHALLENGE_TARGETS,
  MILESTONES,
  MILESTONE_ORDER,
  REVISION_REASONS,
  TARGET_ORDER,
  badgeInfo,
  challengeReason,
  challengeStatus,
  milestoneInfo,
  revisionReason,
  targetInfo,
  waitingGameText,
} from "./challengeCodes";

// BL13b 驗收 9：前端中文對照表必須涵蓋 handoff/bl13a/README.md §2 列出的完整值域，少一個就失敗。
// 表格用表頭找出「代碼」那一欄（和 cardCodes.test.ts 同一種做法）；另外和後端 schema 的 Literal 比對。

const REPO = resolve(__dirname, "../../..");
const README = readFileSync(resolve(REPO, "handoff/bl13a/README.md"), "utf8");
const SCHEMAS_CHALLENGES = readFileSync(resolve(REPO, "backend/app/life/schemas_challenges.py"), "utf8");
const SCHEMAS_CARDS = readFileSync(resolve(REPO, "backend/app/life/schemas_cards.py"), "utf8");

const keys = (o: object) => Object.keys(o).sort();
const cells = (line: string) => line.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());

/** README 從 start 標題到下一個「### 」或「## 」標題之間的表格，取出表頭含 headerWord 那一欄的代碼。 */
function tableColumn(start: string, headerWord: string): { codes: string[]; rows: string[][]; header: string[] } {
  const from = README.indexOf(start);
  expect(from, `README 找不到 ${start}`).toBeGreaterThanOrEqual(0);
  const rest = README.slice(from + start.length);
  const end = rest.search(/\n#{2,3} /);
  const section = end < 0 ? rest : rest.slice(0, end);
  const lines = section.split("\n").filter((l) => l.trim().startsWith("|"));
  const header = cells(lines[0]);
  const column = header.findIndex((h) => h.includes(headerWord));
  expect(column, `${start} 的表頭找不到「${headerWord}」：${header.join(" / ")}`).toBeGreaterThanOrEqual(0);
  const rows = lines.slice(1).filter((l) => !/^\|\s*-/.test(l.trim())).map(cells);
  const codes = rows.map((r) => (r[column] ?? "").match(/`([a-z0-9_]+)`/)?.[1]).filter((c): c is string => !!c);
  return { codes, rows, header };
}

function literal(source: string, name: string): string[] {
  const start = source.indexOf(`${name} = Literal[`);
  expect(start, `找不到 ${name}`).toBeGreaterThanOrEqual(0);
  const block = source.slice(start, source.indexOf("]", start));
  return [...block.matchAll(/"([a-z_]+)"/g)].map((m) => m[1]);
}

describe("挑戰、徽章、修訂代碼對照涵蓋契約的完整值域", () => {
  it("徽章代碼（README §2.1）與類型", () => {
    const { codes, rows, header } = tableColumn("### 2.1 徽章代碼", "代碼");
    expect(codes).toHaveLength(9);
    expect(keys(BADGE_LABELS)).toEqual([...codes].sort());
    const kindCol = header.findIndex((h) => h.includes("kind"));
    expect(kindCol).toBeGreaterThanOrEqual(0);
    for (const row of rows) {
      const code = row[0].match(/`([a-z0-9_]+)`/)![1];
      expect(BADGE_LABELS[code].kind, code).toBe(row[kindCol].match(/`([a-z]+)`/)![1]);
    }
  });

  it("里程碑就是 kind=milestone 的四種徽章", () => {
    const milestones = Object.entries(BADGE_LABELS).filter(([, v]) => v.kind === "milestone").map(([k]) => k);
    expect(keys(MILESTONES)).toEqual(milestones.sort());
    expect([...MILESTONE_ORDER].sort()).toEqual(milestones.sort());
  });

  it("挑戰目標（README §2.2）", () => {
    const { codes } = tableColumn("### 2.2 挑戰目標代碼", "代碼");
    expect(codes).toHaveLength(5);
    expect(keys(CHALLENGE_TARGETS)).toEqual([...codes].sort());
    expect([...TARGET_ORDER].sort()).toEqual([...codes].sort());
    expect(keys(CHALLENGE_TARGETS)).toEqual(literal(SCHEMAS_CHALLENGES, "ChallengeTargetLiteral").sort());
  });

  it("挑戰狀態（README §2.3）", () => {
    const { codes } = tableColumn("### 2.3 挑戰狀態", "狀態代碼");
    expect(codes).toHaveLength(7);
    expect(keys(CHALLENGE_STATUSES)).toEqual([...codes].sort());
    expect(keys(CHALLENGE_STATUSES)).toEqual(literal(SCHEMAS_CHALLENGES, "ChallengeStatusLiteral").sort());
  });

  it("原因碼（README §2.4）：README 的每個代碼都有中文；前端多出來的只能是預告要補的 season_archived", () => {
    const { codes } = tableColumn("### 2.4 原因碼", "代碼");
    expect(codes.length).toBeGreaterThanOrEqual(8);
    for (const code of codes) expect(CHALLENGE_REASONS, code).toHaveProperty(code);
    const extra = keys(CHALLENGE_REASONS).filter((c) => !codes.includes(c));
    expect(extra.every((c) => c === "season_archived"), `README 沒有的代碼：${extra.join(", ")}`).toBe(true);
  });

  it("等待中的場次：有欄位就顯示比賽日、對手、場次；沒有就回 null", () => {
    expect(waitingGameText({ game_id: 9, game_date: "2026-04-12", opponent: "黃昏測試隊", game_code: "G-12" })).toBe(
      "2026-04-12 對 黃昏測試隊（場次 G-12）",
    );
    expect(waitingGameText({ game_date: "2026-04-12", opponent: { name: "黃昏測試隊" } })).toBe("2026-04-12 對 黃昏測試隊");
    expect(waitingGameText({ opponent_name: "黃昏測試隊" })).toBe("對 黃昏測試隊");
    expect(waitingGameText(null)).toBeNull();
    expect(waitingGameText(undefined)).toBeNull();
    expect(waitingGameText({})).toBeNull();
  });

  it("修訂原因（後端 RevisionReason；README §1.4 新增 game_reopened）", () => {
    const reasons = literal(SCHEMAS_CARDS, "RevisionReason");
    expect(reasons).toContain("game_reopened");
    expect(README).toContain('"game_reopened"');
    expect(keys(REVISION_REASONS)).toEqual(reasons.sort());
  });

  it("不認得的代碼：通用說明，不顯示原始代碼，不會出錯", () => {
    const outputs = [
      badgeInfo("brand_new_badge").label,
      milestoneInfo("brand_new_ms").label,
      targetInfo("brand_new_target").label,
      challengeStatus("brand_new_status").label,
      challengeStatus("brand_new_status").description,
      challengeReason("brand_new_reason")!,
      revisionReason("brand_new_revision"),
    ];
    for (const text of outputs) {
      expect(text).toMatch(/[一-鿿]/);
      expect(text).not.toMatch(/brand_new/);
    }
    expect(challengeReason(null)).toBeNull();
  });

  it("所有說明都是中文、中性：沒有失敗、懲罰字眼，也不暗示屬性加成", () => {
    const all = [
      ...Object.values(BADGE_LABELS).map((b) => b.label),
      ...Object.values(MILESTONES).flatMap((m) => [m.label, m.goal]),
      ...Object.values(CHALLENGE_TARGETS).flatMap((t) => [t.label, t.condition]),
      ...Object.values(CHALLENGE_STATUSES).flatMap((s) => [s.label, s.description]),
      ...Object.values(CHALLENGE_REASONS),
      ...Object.values(REVISION_REASONS),
    ];
    for (const text of all) {
      expect(text).toMatch(/[一-鿿]/);
      expect(text).not.toMatch(/失敗|懲罰|處罰|扣分|不扣|下降|退步|排名|墊底|最差|加成|屬性提升|獎勵屬性/);
    }
  });
});
