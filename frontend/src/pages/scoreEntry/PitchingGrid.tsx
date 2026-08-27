import type { Player } from "../../api/types";
import { useGridNav } from "./gridNavigation";
import { RowStatusPill } from "./BattingGrid";
import { CELL_STATE_CLASS, cellState } from "./validation";
import type { CellState } from "./validation";

/** Local editing shape for one pitching row. Resolved to a season_rosters
 * row server-side by jersey number (§5.2) — never by player_id directly. */
export interface PitchingRowLine {
  seq: number;
  outs: number;
  np: number;
  bf: number;
  ab: number;
  h: number;
  hr: number;
  bb: number;
  hp: number;
  so: number;
  r: number;
  er: number;
  wp: number;
  gs: boolean;
  cg: boolean;
  sho: boolean;
  is_win: boolean;
  is_loss: boolean;
  is_save: boolean;
  is_hold: boolean;
  is_blown_save: boolean;
  is_save_opportunity: boolean;
}

export interface PitchingRowState {
  line: PitchingRowLine;
  numberText: string;
}

export function blankPitchingLine(): PitchingRowLine {
  return {
    seq: 1, outs: 0, np: 0, bf: 0, ab: 0, h: 0, hr: 0, bb: 0, hp: 0, so: 0, r: 0, er: 0, wp: 0,
    gs: false, cg: false, sho: false,
    is_win: false, is_loss: false, is_save: false, is_hold: false,
    is_blown_save: false, is_save_opportunity: false,
  };
}

export function blankPitchingRow(): PitchingRowState {
  return { line: blankPitchingLine(), numberText: "" };
}

interface NumCol {
  key: keyof PitchingRowLine;
  label: string;
}

const NUMERIC_COLUMNS: NumCol[] = [
  { key: "outs", label: "出局數" },
  { key: "np", label: "投球數" },
  { key: "bf", label: "面對打者" },
  { key: "ab", label: "被打數" },
  { key: "h", label: "被安打" },
  { key: "hr", label: "被全壘打" },
  { key: "bb", label: "保送" },
  { key: "hp", label: "觸身" },
  { key: "so", label: "三振" },
  { key: "r", label: "失分" },
  { key: "er", label: "自責分" },
  { key: "wp", label: "暴投" },
];

// Independent decision flags (§2/§5.2) — never collapsed into one
// mutually-exclusive "decision" field; a pitcher can hold a blown save and a
// later win in the same appearance.
const FLAG_COLUMNS: NumCol[] = [
  { key: "gs", label: "先發" },
  { key: "cg", label: "完投" },
  { key: "sho", label: "完封" },
  { key: "is_win", label: "勝" },
  { key: "is_loss", label: "敗" },
  { key: "is_save", label: "救援成功" },
  { key: "is_hold", label: "中繼成功" },
  { key: "is_blown_save", label: "救援失敗" },
  { key: "is_save_opportunity", label: "救援機會" },
];

interface PitchingGridProps {
  players: Player[];
  rows: PitchingRowState[];
  savedRows: PitchingRowState[];
  readOnly: boolean;
  onChange: (index: number, field: keyof PitchingRowLine, value: number | boolean) => void;
  onNumberChange: (index: number, value: string) => void;
  onNumberBlur: (index: number) => void;
  onAddPitcher: () => void;
  onRemovePitcher: (index: number) => void;
}

function cellClass(state: CellState): string {
  const stateClass = CELL_STATE_CLASS[state];
  return stateClass ? `grid-cell ${stateClass}` : "grid-cell";
}

function aggregateRowState(states: CellState[]): CellState {
  if (states.some((s) => s === "readonly")) return "readonly";
  if (states.some((s) => s === "error")) return "error";
  if (states.some((s) => s === "dirty")) return "dirty";
  if (states.some((s) => s === "saved")) return "saved";
  return "neutral";
}

export function PitchingGrid({
  players, rows, savedRows, readOnly, onChange, onNumberChange, onNumberBlur, onAddPitcher, onRemovePitcher,
}: PitchingGridProps) {
  const { registerCell, handleKeyDown } = useGridNav();
  const numericColOffset = 1;
  const flagColOffset = numericColOffset + NUMERIC_COLUMNS.length;

  return (
    <div>
      <table className="score-entry-table">
        <thead>
          <tr>
            <th className="name-cell">投手</th>
            <th>背號</th>
            {NUMERIC_COLUMNS.map((c) => (
              <th key={c.key}>{c.label}</th>
            ))}
            {FLAG_COLUMNS.map((c) => (
              <th key={c.key}>{c.label}</th>
            ))}
            <th>狀態</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => {
            const { line } = row;
            const player = players.find((p) => p.number === Number(row.numberText));
            const savedRow = savedRows[rowIndex];
            const hasSnapshot = savedRow !== undefined;

            const numberState = cellState(row.numberText, savedRow?.numberText, hasSnapshot, "", false, readOnly);
            const numericStates = NUMERIC_COLUMNS.map((col) =>
              cellState(line[col.key], savedRow?.line[col.key], hasSnapshot, 0, false, readOnly),
            );
            const flagStates = FLAG_COLUMNS.map((col) =>
              cellState(line[col.key], savedRow?.line[col.key], hasSnapshot, false, false, readOnly),
            );
            const rowStatus = aggregateRowState([numberState, ...numericStates, ...flagStates]);

            return (
              <tr key={rowIndex}>
                <td className="name-cell">{player?.name ?? ""}</td>
                <td>
                  <input
                    ref={registerCell(rowIndex, 0)}
                    type="number"
                    className={cellClass(numberState)}
                    value={row.numberText}
                    disabled={readOnly}
                    onChange={(e) => onNumberChange(rowIndex, e.target.value)}
                    onBlur={() => onNumberBlur(rowIndex)}
                    onKeyDown={handleKeyDown(rowIndex, 0)}
                  />
                </td>
                {NUMERIC_COLUMNS.map((col, i) => (
                  <td key={col.key}>
                    <input
                      ref={registerCell(rowIndex, numericColOffset + i)}
                      type="number"
                      className={cellClass(numericStates[i])}
                      value={line[col.key] as number}
                      disabled={readOnly}
                      onChange={(e) => onChange(rowIndex, col.key, Number(e.target.value) || 0)}
                      onKeyDown={handleKeyDown(rowIndex, numericColOffset + i)}
                    />
                  </td>
                ))}
                {FLAG_COLUMNS.map((col, i) => (
                  <td key={col.key}>
                    <input
                      ref={registerCell(rowIndex, flagColOffset + i)}
                      type="checkbox"
                      className={CELL_STATE_CLASS[flagStates[i]]}
                      checked={line[col.key] as boolean}
                      disabled={readOnly}
                      onChange={(e) => onChange(rowIndex, col.key, e.target.checked)}
                      onKeyDown={handleKeyDown(rowIndex, flagColOffset + i)}
                    />
                  </td>
                ))}
                <td>
                  <RowStatusPill state={rowStatus} />
                </td>
                <td>
                  <button
                    type="button"
                    onClick={() => onRemovePitcher(rowIndex)}
                    className="text-xs text-destructive hover:underline"
                    disabled={readOnly}
                  >
                    移除
                  </button>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <button
        type="button"
        onClick={onAddPitcher}
        className="text-sm text-primary hover:underline"
        disabled={readOnly}
      >
        + 新增投手
      </button>
    </div>
  );
}
