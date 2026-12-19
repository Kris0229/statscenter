import type { CheckComparison, CheckStat, CheckTotal } from "../../api/types";

/** Live mirror of backend `services/game_validation.cross_team_checks`: the
 * four cross-team checks computed from what is on screen, before saving.
 * Pinned to the server by the shared fixture fixtures/cross_checks/cases.json
 * (crossChecks.test.ts here, tests/test_cross_check_fixture.py there). */

export type Side = "home" | "away";

export interface CrossCheckLine {
  h: number;
  r: number;
  so: number;
  bb: number;
  hp: number;
}

export interface CrossCheckTeamInput {
  id: number;
  name: string;
  batting: CrossCheckLine[];
  pitching: CrossCheckLine[];
  /** This team's own line score; null = not batted (X). */
  inningsRuns: (number | null)[];
}

export type CrossCheckInput = Record<Side, CrossCheckTeamInput>;

export interface CrossCheck {
  name: string;
  ok: boolean;
  comparisons: CheckComparison[];
}

export const CHECK_NAMES: Record<CheckStat, string> = {
  h: "batting_h_vs_opponent_pitching_h",
  r: "batting_r_vs_opponent_pitching_r_and_innings",
  so: "batting_so_vs_opponent_pitching_so",
  bb_hp: "batting_bbhp_vs_opponent_pitching_bbhp",
};

const STATS: CheckStat[] = ["h", "r", "so", "bb_hp"];

const FIELDS: Record<CheckStat, string[]> = { h: ["h"], r: ["r"], so: ["so"], bb_hp: ["bb", "hp"] };

const OTHER: Record<Side, Side> = { home: "away", away: "home" };

function statValue(line: CrossCheckLine, stat: CheckStat): number {
  return stat === "bb_hp" ? line.bb + line.hp : line[stat];
}

function sum(lines: CrossCheckLine[], stat: CheckStat): number {
  return lines.reduce((acc, line) => acc + statValue(line, stat), 0);
}

export function computeCrossChecks(input: CrossCheckInput): CrossCheck[] {
  const total = (side: Side, role: CheckTotal["role"], fields: string[], value: number): CheckTotal => ({
    side, team_id: input[side].id, team_name: input[side].name, role, fields: [...fields], value,
  });
  return STATS.map((stat) => {
    const comparisons = (["home", "away"] as Side[]).map((side): CheckComparison => {
      const battingValue = sum(input[side].batting, stat);
      const pitchingValue = sum(input[OTHER[side]].pitching, stat);
      const inningsValue =
        stat === "r" ? input[side].inningsRuns.reduce<number>((acc, v) => acc + (v ?? 0), 0) : null;
      return {
        stat,
        ok: battingValue === pitchingValue && (inningsValue === null || inningsValue === battingValue),
        batting: total(side, "batting", FIELDS[stat], battingValue),
        pitching: total(OTHER[side], "pitching", FIELDS[stat], pitchingValue),
        difference: battingValue - pitchingValue,
        innings: inningsValue === null ? null : total(side, "innings", ["runs"], inningsValue),
        innings_difference: inningsValue === null ? null : battingValue - inningsValue,
      };
    });
    return { name: CHECK_NAMES[stat], ok: comparisons.every((c) => c.ok), comparisons };
  });
}

interface RowWithIdentity<L> {
  numberText: string;
  ghostNo: number | null;
  line: L;
}

/** Only rows the save would actually send count — the same filters as
 * buildLineupRows / buildPitchingLines — so the live totals agree with what
 * the server will check after saving. */
export function countedBattingLines<L extends CrossCheckLine & { bat_order: number | null }>(
  rows: ReadonlyArray<RowWithIdentity<L>>,
): L[] {
  return rows
    .filter((r) => r.line.bat_order !== null && (r.ghostNo !== null || r.numberText.trim() !== ""))
    .map((r) => r.line);
}

export function countedPitchingLines<L extends CrossCheckLine>(rows: ReadonlyArray<RowWithIdentity<L>>): L[] {
  return rows.filter((r) => r.ghostNo !== null || r.numberText.trim() !== "").map((r) => r.line);
}

// --- wording -----------------------------------------------------------------

export const STAT_LABEL: Record<CheckStat, string> = {
  h: "安打",
  r: "得分",
  so: "三振",
  bb_hp: "保送＋觸身",
};

const ROLE_STAT_LABEL: Record<CheckTotal["role"], Record<CheckStat, string>> = {
  batting: { h: "打者安打合計", r: "打者得分合計", so: "打者三振合計", bb_hp: "打者保送＋觸身合計" },
  pitching: { h: "投手被安打合計", r: "投手失分合計", so: "投手三振合計", bb_hp: "投手保送＋觸身合計" },
  innings: { h: "逐局得分合計", r: "逐局得分合計", so: "逐局得分合計", bb_hp: "逐局得分合計" },
};

const SIDE_LABEL: Record<Side, string> = { home: "主隊", away: "客隊" };

/** e.g. "客隊測試（客隊）打者安打合計" — names both the team and whose total it is. */
export function totalLabel(total: CheckTotal, stat: CheckStat): string {
  return `${total.team_name}（${SIDE_LABEL[total.side]}）${ROLE_STAT_LABEL[total.role][stat]}`;
}

// --- locating a total's cells ---------------------------------------------------

/** The `data-locate` key the grids put on every cell of a column. */
export function locateKey(side: Side, role: CheckTotal["role"], field: string): string {
  return `${side}-${role}-${field}`;
}

/** Scrolls to and focuses the first editable cell of the column(s) a total is
 * summed from. Returns false if nothing on the page matches (e.g. read-only). */
export function focusTotal(total: CheckTotal, root: ParentNode = document): boolean {
  for (const field of total.fields) {
    const cells = root.querySelectorAll<HTMLInputElement>(`[data-locate="${locateKey(total.side, total.role, field)}"]`);
    const target = Array.from(cells).find((el) => !el.disabled) ?? cells[0];
    if (target) {
      target.scrollIntoView?.({ block: "center", behavior: "smooth" });
      target.focus({ preventScroll: true });
      return true;
    }
  }
  return false;
}
