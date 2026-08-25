import type { TeamTotalsSide } from "@/api/types";

interface LineScoreEntryProps {
  innings: number;
  awayName: string;
  homeName: string;
  awayRuns: number[];
  homeRuns: (number | null)[]; // null = bottom half not played (§4.3) — never conflate with 0
  awayTotals: TeamTotalsSide;
  homeTotals: TeamTotalsSide;
  onRunsChange: (side: "home" | "away", inningIndex: number, value: number | null) => void;
  onTotalsChange: (side: "home" | "away", field: "errors" | "lob", value: number | null) => void;
}

export function LineScoreEntry({
  innings, awayName, homeName, awayRuns, homeRuns, awayTotals, homeTotals,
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
          totals={awayTotals}
          innings={innings}
          onRunsChange={onRunsChange}
          onTotalsChange={onTotalsChange}
        />
        <LineScoreRow
          name={homeName}
          side="home"
          runs={homeRuns}
          totals={homeTotals}
          innings={innings}
          onRunsChange={onRunsChange}
          onTotalsChange={onTotalsChange}
        />
      </tbody>
    </table>
  );
}

function LineScoreRow({
  name, side, runs, totals, innings, onRunsChange, onTotalsChange,
}: {
  name: string;
  side: "home" | "away";
  runs: (number | null)[];
  totals: TeamTotalsSide;
  innings: number;
  onRunsChange: LineScoreEntryProps["onRunsChange"];
  onTotalsChange: LineScoreEntryProps["onTotalsChange"];
}) {
  return (
    <tr>
      <td className="name-cell">{name}</td>
      {Array.from({ length: innings }, (_, i) => (
        <td key={i}>
          <input
            type="number"
            className="grid-cell"
            placeholder="/"
            value={runs[i] ?? ""}
            onChange={(ev) =>
              onRunsChange(side, i, ev.target.value === "" ? null : Number(ev.target.value) || 0)
            }
          />
        </td>
      ))}
      <td>
        <input
          type="number"
          className="grid-cell"
          value={totals.errors}
          onChange={(ev) => onTotalsChange(side, "errors", Number(ev.target.value) || 0)}
        />
      </td>
      <td>
        <input
          type="number"
          className="grid-cell"
          value={totals.lob ?? ""}
          onChange={(ev) => onTotalsChange(side, "lob", ev.target.value === "" ? null : Number(ev.target.value) || 0)}
        />
      </td>
    </tr>
  );
}
