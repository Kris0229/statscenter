import type { TeamTotalsSide } from "@/api/types";
import { CELL_STATE_CLASS, cellState } from "./validation";

interface LineScoreEntryProps {
  innings: number;
  awayName: string;
  homeName: string;
  awayRuns: number[];
  homeRuns: (number | null)[]; // null = bottom half not played (§4.3) — never conflate with 0
  awayTotals: TeamTotalsSide;
  homeTotals: TeamTotalsSide;
  awayRunsSaved: number[];
  homeRunsSaved: (number | null)[];
  awayTotalsSaved: TeamTotalsSide;
  homeTotalsSaved: TeamTotalsSide;
  readOnly: boolean;
  onRunsChange: (side: "home" | "away", inningIndex: number, value: number | null) => void;
  onTotalsChange: (side: "home" | "away", field: "errors" | "lob", value: number | null) => void;
}

export function LineScoreEntry({
  innings, awayName, homeName, awayRuns, homeRuns, awayTotals, homeTotals,
  awayRunsSaved, homeRunsSaved, awayTotalsSaved, homeTotalsSaved, readOnly,
  onRunsChange, onTotalsChange,
}: LineScoreEntryProps) {
  const inningNumbers = Array.from({ length: innings }, (_, i) => i + 1);

  return (
    <table className="score-entry-table">
      <thead>
        <tr>
          <th className="name-cell">局數</th>
          {inningNumbers.map((n) => (
            <th key={n}>{n}</th>
          ))}
          <th>失誤</th>
          <th>殘壘</th>
        </tr>
      </thead>
      <tbody>
        <LineScoreRow
          name={awayName}
          side="away"
          runs={awayRuns}
          runsSaved={awayRunsSaved}
          totals={awayTotals}
          totalsSaved={awayTotalsSaved}
          innings={innings}
          readOnly={readOnly}
          onRunsChange={onRunsChange}
          onTotalsChange={onTotalsChange}
        />
        <LineScoreRow
          name={homeName}
          side="home"
          runs={homeRuns}
          runsSaved={homeRunsSaved}
          totals={homeTotals}
          totalsSaved={homeTotalsSaved}
          innings={innings}
          readOnly={readOnly}
          onRunsChange={onRunsChange}
          onTotalsChange={onTotalsChange}
        />
      </tbody>
    </table>
  );
}

function LineScoreRow({
  name, side, runs, runsSaved, totals, totalsSaved, innings, readOnly, onRunsChange, onTotalsChange,
}: {
  name: string;
  side: "home" | "away";
  runs: (number | null)[];
  runsSaved: (number | null)[];
  totals: TeamTotalsSide;
  totalsSaved: TeamTotalsSide;
  innings: number;
  readOnly: boolean;
  onRunsChange: LineScoreEntryProps["onRunsChange"];
  onTotalsChange: LineScoreEntryProps["onTotalsChange"];
}) {
  // The page doesn't render this until initial seeding completes, so the
  // saved snapshot always exists (it's seeded from the same server payload
  // as the current values) — no "brand-new row" fallback case here.
  const hasSnapshot = true;
  const errorsState = cellState(totals.errors, totalsSaved.errors, hasSnapshot, 0, false, readOnly);
  const lobState = cellState(totals.lob, totalsSaved.lob, hasSnapshot, null, false, readOnly);

  return (
    <tr>
      <td className="name-cell">{name}</td>
      {Array.from({ length: innings }, (_, i) => {
        const state = cellState(runs[i] ?? null, runsSaved[i], hasSnapshot, null, false, readOnly);
        const stateClass = CELL_STATE_CLASS[state];
        return (
          <td key={i}>
            <input
              type="number"
              className={stateClass ? `grid-cell ${stateClass}` : "grid-cell"}
              placeholder="/"
              value={runs[i] ?? ""}
              disabled={readOnly}
              onChange={(ev) =>
                onRunsChange(side, i, ev.target.value === "" ? null : Number(ev.target.value) || 0)
              }
            />
          </td>
        );
      })}
      <td>
        <input
          type="number"
          className={CELL_STATE_CLASS[errorsState] ? `grid-cell ${CELL_STATE_CLASS[errorsState]}` : "grid-cell"}
          value={totals.errors}
          disabled={readOnly}
          onChange={(ev) => onTotalsChange(side, "errors", Number(ev.target.value) || 0)}
        />
      </td>
      <td>
        <input
          type="number"
          className={CELL_STATE_CLASS[lobState] ? `grid-cell ${CELL_STATE_CLASS[lobState]}` : "grid-cell"}
          value={totals.lob ?? ""}
          disabled={readOnly}
          onChange={(ev) => onTotalsChange(side, "lob", ev.target.value === "" ? null : Number(ev.target.value) || 0)}
        />
      </td>
    </tr>
  );
}
