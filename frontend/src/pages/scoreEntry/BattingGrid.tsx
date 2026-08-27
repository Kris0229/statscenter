import type { Player, Position } from "../../api/types";
import { useGridNav } from "./gridNavigation";
import { CELL_STATE_CLASS, cellState, hitsInconsistent } from "./validation";
import type { CellState } from "./validation";

/** Local editing shape for one batting row. `lineup_id` is null until the
 * lineup has been saved via PUT .../lineups/{team_id} — Save always does
 * that first, then submits batting keyed by the lineup_ids it gets back. */
export interface BattingRowLine {
  lineup_id: number | null;
  bat_order: number | null;
  sub_index: number;
  is_pinch: boolean;
  position_id: number | null; // §5.2: dropdown from /positions, never free text
  ab: number;
  bb: number;
  hp: number;
  sh: number;
  sf: number;
  r: number;
  h: number;
  b2: number;
  b3: number;
  hr: number;
  rbi: number;
  so: number;
  sb: number;
  cs: number;
  gidp: number;
  e: number;
}

export interface BattingRow {
  line: BattingRowLine;
  numberText: string;
}

export function blankBattingLine(batOrder: number | null = null): BattingRowLine {
  return {
    lineup_id: null, bat_order: batOrder, sub_index: 0, is_pinch: false, position_id: null,
    ab: 0, bb: 0, hp: 0, sh: 0, sf: 0,
    r: 0, h: 0, b2: 0, b3: 0, hr: 0, rbi: 0, so: 0, sb: 0, cs: 0, gidp: 0, e: 0,
  };
}

export function blankBattingRow(batOrder: number | null = null): BattingRow {
  return { line: blankBattingLine(batOrder), numberText: "" };
}

interface ColDef {
  key: keyof BattingRowLine;
  label: string;
}

const RESULT_COLUMNS: ColDef[] = [
  { key: "r", label: "得分" },
  { key: "h", label: "安打" },
  { key: "b2", label: "二壘打" },
  { key: "b3", label: "三壘打" },
  { key: "hr", label: "全壘打" },
  { key: "rbi", label: "打點" },
  { key: "so", label: "三振" },
  { key: "sb", label: "盜壘" },
  { key: "cs", label: "阻殺" },
  { key: "gidp", label: "雙殺打" },
  { key: "e", label: "失誤" },
];

const PA_COLUMNS: ColDef[] = [
  { key: "ab", label: "打數" },
  { key: "sh", label: "犧觸" },
  { key: "sf", label: "犧飛" },
  { key: "bb", label: "保送" },
  { key: "hp", label: "觸身" },
];

const STAT_COLUMNS: ColDef[] = [...RESULT_COLUMNS, ...PA_COLUMNS];

interface BattingGridProps {
  players: Player[];
  positions: Position[];
  rows: BattingRow[];
  savedRows: BattingRow[];
  readOnly: boolean;
  onChange: (index: number, field: keyof BattingRowLine, value: number | string | boolean | null) => void;
  onNumberChange: (index: number, value: string) => void;
  onNumberBlur: (index: number) => void;
  onAddRow: () => void;
}

const ERROR_STAT_KEYS: (keyof BattingRowLine)[] = ["h", "b2", "b3", "hr"];

export function BattingGrid({
  players, positions, rows, savedRows, readOnly, onChange, onNumberChange, onNumberBlur, onAddRow,
}: BattingGridProps) {
  const { registerCell, handleKeyDown } = useGridNav();

  return (
    <div>
      <table className="score-entry-table">
        <thead>
          <tr>
            <th rowSpan={2} className="name-cell">
              姓名
            </th>
            <th rowSpan={2}>打序</th>
            <th rowSpan={2}>背號</th>
            <th rowSpan={2}>守位</th>
            <th colSpan={RESULT_COLUMNS.length}>結果</th>
            <th colSpan={PA_COLUMNS.length}>打席內容</th>
            <th rowSpan={2}>狀態</th>
          </tr>
          <tr>
            {STAT_COLUMNS.map((col) => (
              <th key={col.key}>{col.label}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rowIndex) => {
            const { line } = row;
            const player = players.find((p) => p.number === Number(row.numberText));
            const hasError = hitsInconsistent(line);
            const savedRow = savedRows[rowIndex];
            const hasSnapshot = savedRow !== undefined;

            const batOrderState = cellState(
              line.bat_order, savedRow?.line.bat_order, hasSnapshot, null, false, readOnly,
            );
            const numberState = cellState(
              row.numberText, savedRow?.numberText, hasSnapshot, "", false, readOnly,
            );
            const positionState = cellState(
              line.position_id, savedRow?.line.position_id, hasSnapshot, null, false, readOnly,
            );
            const statStates = STAT_COLUMNS.map((col) =>
              cellState(
                line[col.key], savedRow?.line[col.key], hasSnapshot, 0,
                hasError && ERROR_STAT_KEYS.includes(col.key), readOnly,
              ),
            );
            const rowStatus = aggregateRowState([batOrderState, numberState, positionState, ...statStates]);

            return (
              <tr key={rowIndex} className={hasError ? "row-error" : undefined}>
                <td className="name-cell">{player?.name ?? ""}</td>
                <td>
                  <input
                    ref={registerCell(rowIndex, 0)}
                    type="number"
                    className={cellClass(batOrderState)}
                    value={line.bat_order ?? ""}
                    disabled={readOnly}
                    onChange={(e) =>
                      onChange(rowIndex, "bat_order", e.target.value === "" ? null : Number(e.target.value))
                    }
                    onKeyDown={handleKeyDown(rowIndex, 0)}
                  />
                </td>
                <td>
                  <input
                    ref={registerCell(rowIndex, 1)}
                    type="number"
                    className={cellClass(numberState)}
                    value={row.numberText}
                    disabled={readOnly}
                    onChange={(e) => onNumberChange(rowIndex, e.target.value)}
                    onBlur={() => onNumberBlur(rowIndex)}
                    onKeyDown={handleKeyDown(rowIndex, 1)}
                  />
                </td>
                <td>
                  <select
                    className={CELL_STATE_CLASS[positionState]}
                    value={line.position_id ?? ""}
                    disabled={readOnly}
                    onChange={(e) =>
                      onChange(rowIndex, "position_id", e.target.value === "" ? null : Number(e.target.value))
                    }
                  >
                    <option value="">—</option>
                    {positions.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name_zh}
                      </option>
                    ))}
                  </select>
                </td>
                {STAT_COLUMNS.map((col, i) => (
                  <td key={col.key}>
                    <input
                      ref={registerCell(rowIndex, i + 2)}
                      type="number"
                      className={cellClass(statStates[i])}
                      value={cellValue(line, col.key)}
                      disabled={readOnly}
                      onChange={(e) => onChange(rowIndex, col.key, e.target.value === "" ? 0 : Number(e.target.value))}
                      onKeyDown={handleKeyDown(rowIndex, i + 2)}
                    />
                  </td>
                ))}
                <td>
                  <RowStatusPill state={rowStatus} />
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <button type="button" onClick={onAddRow} className="text-sm text-primary hover:underline" disabled={readOnly}>
        + 新增打者
      </button>
    </div>
  );
}

function cellValue(line: BattingRowLine, key: keyof BattingRowLine): string | number {
  const v = line[key];
  return typeof v === "number" ? v : "";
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

const ROW_STATUS_LABEL: Record<CellState, string> = {
  error: "有誤",
  readonly: "唯讀",
  dirty: "未儲存",
  saved: "已儲存",
  neutral: "—",
};

export function RowStatusPill({ state }: { state: CellState }) {
  const modifier = state === "neutral" ? "is-neutral" : `is-${state === "readonly" ? "neutral" : state}`;
  return <span className={`row-status-pill ${modifier}`}>{ROW_STATUS_LABEL[state]}</span>;
}

export function ScoreEntryLegend() {
  return (
    <div className="score-entry-legend">
      <span>
        <span className="legend-swatch" style={{ background: "var(--amber)" }} /> 未儲存
      </span>
      <span>
        <span className="legend-swatch" style={{ background: "var(--mint)" }} /> 已儲存
      </span>
      <span>
        <span className="legend-swatch" style={{ background: "var(--red)" }} /> 錯誤
      </span>
      <span>
        <span className="legend-swatch" style={{ background: "var(--card-2)" }} /> 唯讀
      </span>
    </div>
  );
}
