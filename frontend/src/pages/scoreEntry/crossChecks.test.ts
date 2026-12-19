import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import type { CheckStat } from "../../api/types";
import type { CrossCheckLine, Side } from "./crossChecks";
import {
  CHECK_NAMES,
  computeCrossChecks,
  countedBattingLines,
  countedPitchingLines,
  focusTotal,
  locateKey,
} from "./crossChecks";

/** The same file backend/tests/test_cross_check_fixture.py reads — so the
 * live totals here and the server's /validate answer from one set of cases. */
interface FixtureLine extends Partial<CrossCheckLine> {
  ghost?: boolean;
}
interface FixtureCase {
  id: string;
  input: Record<Side, { batting: FixtureLine[]; pitching: FixtureLine[]; innings_runs: (number | null)[] }>;
  expected: { failing: string[] } & Record<CheckStat, Record<Side, number[]>>;
}
const FIXTURE = JSON.parse(
  // vitest runs from frontend/ (jsdom gives import.meta.url a non-file scheme).
  readFileSync(resolve(process.cwd(), "../fixtures/cross_checks/cases.json"), "utf-8"),
) as { teams: Record<Side, { id: number; name: string }>; cases: FixtureCase[] };

const FIELDS: Record<CheckStat, string[]> = { h: ["h"], r: ["r"], so: ["so"], bb_hp: ["bb", "hp"] };
const OTHER: Record<Side, Side> = { home: "away", away: "home" };

function line(raw: FixtureLine): CrossCheckLine {
  return { h: raw.h ?? 0, r: raw.r ?? 0, so: raw.so ?? 0, bb: raw.bb ?? 0, hp: raw.hp ?? 0 };
}

describe("computeCrossChecks matches the shared fixture", () => {
  it("has the five required cases", () => {
    expect(FIXTURE.cases.map((c) => c.id)).toEqual(
      expect.arrayContaining(["all_match", "hits_9_vs_8", "multiple_mismatch", "with_ghosts", "all_zero"]),
    );
  });

  it.each(FIXTURE.cases.map((c) => [c.id, c] as const))("%s", (_id, c) => {
    const teams = FIXTURE.teams;
    const checks = computeCrossChecks({
      home: {
        ...teams.home, batting: c.input.home.batting.map(line), pitching: c.input.home.pitching.map(line),
        inningsRuns: c.input.home.innings_runs,
      },
      away: {
        ...teams.away, batting: c.input.away.batting.map(line), pitching: c.input.away.pitching.map(line),
        inningsRuns: c.input.away.innings_runs,
      },
    });
    const byName = new Map(checks.map((ch) => [ch.name, ch]));
    const failing = Object.values(CHECK_NAMES).filter((name) => !byName.get(name)!.ok);
    expect(failing.sort()).toEqual([...c.expected.failing].sort());

    for (const [stat, name] of Object.entries(CHECK_NAMES) as [CheckStat, string][]) {
      const check = byName.get(name)!;
      for (const side of ["home", "away"] as Side[]) {
        const values = c.expected[stat][side];
        const cmp = check.comparisons.find((x) => x.batting.side === side)!;
        const other = OTHER[side];
        expect(cmp.stat).toBe(stat);
        expect(cmp.batting).toEqual({
          side, team_id: teams[side].id, team_name: teams[side].name, role: "batting", fields: FIELDS[stat], value: values[0],
        });
        expect(cmp.pitching).toEqual({
          side: other, team_id: teams[other].id, team_name: teams[other].name, role: "pitching", fields: FIELDS[stat],
          value: values[1],
        });
        expect(cmp.difference).toBe(values[0] - values[1]);
        if (stat === "r") {
          expect(cmp.innings).toEqual({
            side, team_id: teams[side].id, team_name: teams[side].name, role: "innings", fields: ["runs"], value: values[2],
          });
          expect(cmp.innings_difference).toBe(values[0] - values[2]);
        } else {
          expect(cmp.innings).toBeNull();
          expect(cmp.innings_difference).toBeNull();
        }
        expect(cmp.ok).toBe(new Set(values).size === 1);
      }
      expect(check.ok).toBe(check.comparisons.every((x) => x.ok));
    }
  });
});

describe("which rows count", () => {
  const stats = { h: 1, r: 0, so: 0, bb: 0, hp: 0 };

  it("counts batting rows the save would send: jersey number or Ghost, with a batting order", () => {
    type Row = { numberText: string; ghostNo: number | null; line: typeof stats & { bat_order: number | null } };
    const rows: Row[] = [
      { numberText: "7", ghostNo: null, line: { ...stats, bat_order: 1 } },
      { numberText: "", ghostNo: 1, line: { ...stats, bat_order: 2 } }, // Ghost counts
      { numberText: "", ghostNo: null, line: { ...stats, bat_order: 3 } }, // no identity yet
      { numberText: "8", ghostNo: null, line: { ...stats, bat_order: null } }, // no batting order
    ];
    expect(countedBattingLines(rows)).toHaveLength(2);
  });

  it("counts pitching rows with a jersey number or Ghost", () => {
    const rows = [
      { numberText: "11", ghostNo: null, line: stats },
      { numberText: "", ghostNo: 2, line: stats },
      { numberText: " ", ghostNo: null, line: stats },
    ];
    expect(countedPitchingLines(rows)).toHaveLength(2);
  });
});

describe("focusTotal", () => {
  it("focuses the first editable cell of the total's column", () => {
    document.body.innerHTML = `
      <input data-locate="${locateKey("home", "pitching", "h")}" disabled />
      <input id="target" data-locate="${locateKey("home", "pitching", "h")}" />
      <input data-locate="${locateKey("away", "pitching", "h")}" />`;
    const ok = focusTotal({ side: "home", team_id: 1, team_name: "主", role: "pitching", fields: ["h"], value: 8 });
    expect(ok).toBe(true);
    expect(document.activeElement?.id).toBe("target");
  });

  it("falls through to the next field (bb, then hp) and reports a miss", () => {
    document.body.innerHTML = `<input id="hp" data-locate="${locateKey("away", "batting", "hp")}" />`;
    expect(
      focusTotal({ side: "away", team_id: 2, team_name: "客", role: "batting", fields: ["bb", "hp"], value: 1 }),
    ).toBe(true);
    expect(document.activeElement?.id).toBe("hp");
    expect(
      focusTotal({ side: "home", team_id: 1, team_name: "主", role: "innings", fields: ["runs"], value: 0 }),
    ).toBe(false);
  });
});
