import { Button } from "@astryxdesign/core/Button";
import type { KeyboardEvent } from "react";

import type { Player, Position } from "../../api/types";
import { locateKey } from "./crossChecks";
import { useGridNav } from "./gridNavigation";
import { CELL_STATE_CLASS, cellState, ghostLabel, hitsInconsistent, rowIdentityKey } from "./validation";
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
  ghostNo: number | null;
}

export function blankBattingLine(batOrder: number | null = null): BattingRowLine {
  return {
    lineup_id: null, bat_order: batOrder, sub_index: 0, is_pinch: false, position_id: null,
    ab: 0, bb: 0, hp: 0, sh: 0, sf: 0,
    r: 0, h: 0, b2: 0, b3: 0, hr: 0, rbi: 0, so: 0, sb: 0, cs: 0, gidp: 0, e: 0,
  };
}

export function blankBattingRow(batOrder: number | null = null): BattingRow {
  return { line: blankBattingLine(batOrder), numberText: "", ghostNo: null };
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
  { key: "cs", label: "盜壘失敗" },
  { key: "gidp", label: "雙殺打" },
  { key: "e", label: "失誤" },
];

const PA_COLUMNS: ColDef[] = [
  { key: "ab", label: "打數" },
  { key: "sh", label: "犧觸" },
  { key: "sf", label: "犧飛" },
  { key: "bb", label: "四壞" },
  { key: "hp", label: "觸身" },
];

const STAT_COLUMNS: ColDef[] = [...RESULT_COLUMNS, ...PA_COLUMNS];

interface BattingGridProps {
  /** Which team this grid edits — tags cells for cross-check locating. */
  side?: "home" | "away";
  players: Player[];
  positions: Position[];
  rows: BattingRow[];
  savedRows: BattingRow[];
  readOnly: boolean;
  onChange: (index: number, field: keyof BattingRowLine, value: number | string | boolean | null) => void;
  onNumberChange: (index: number, value: string) => void;
  onNumberBlur: (index: number) => void;
  onToggleGhost: (index: number) => void;
  onAddRow: () => void;
}

const ERROR_STAT_KEYS: (keyof BattingRowLine)[] = ["h", "b2", "b3", "hr"];

export function BattingGrid({
  side,
  players,
  positions,
  rows,
  savedRows,
  readOnly,
  onChange,
  onNumberChange,
  onNumberBlur,
  onToggleGhost,
  onAddRow,
}: BattingGridProps) {
  const { registerCell, handleKeyDown } = useGridNav();

  function handleNumberKeyDown(rowIndex: number) {
    const navHandler = handleKeyDown(rowIndex, 1);
    return (e: KeyboardEvent<HTMLInputElement>) => {
      if (!readOnly && !e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "g" || e.key === "G")) {
        e.preventDefault();
        onToggleGhost(rowIndex);
        return;
      }
      navHandler(e);
    };
  }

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
            const isGhost = row.ghostNo !== null;
            const player =
              !isGhost && row.numberText.trim() !== ""
                ? players.find((p) => p.number === Number(row.numberText))
                : undefined;
            const displayName = isGhost ? ghostLabel(row.ghostNo as number) : (player?.name ?? "");
            const hasError = hitsInconsistent(line);
            const savedRow = savedRows[rowIndex];
            const hasSnapshot = savedRow !== undefined;

            const batOrderState = cellState(
              line.bat_order, savedRow?.line.bat_order, hasSnapshot, null, false, readOnly,
            );
            const numberState = cellState(
              rowIdentityKey(row),
              savedRow ? rowIdentityKey(savedRow) : undefined,
              hasSnapshot,
              "",
              false,
              readOnly,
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
                <td className="name-cell">{displayName}</td>
                <td>
                  <input
                    ref={registerCell(rowIndex, 0)}
                    type="number"
                    aria-label="打序"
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
                  <div className="number-cell-wrap">
                    <input
                      ref={registerCell(rowIndex, 1)}
                      type={isGhost ? "text" : "number"}
                      aria-label="背號"
                      className={isGhost ? `${cellClass(numberState)} is-ghost` : cellClass(numberState)}
                      value={isGhost ? ghostLabel(row.ghostNo as number) : row.numberText}
                      readOnly={isGhost}
                      disabled={readOnly}
                      onChange={(e) => {
                        if (!isGhost) onNumberChange(rowIndex, e.target.value);
                      }}
                      onBlur={() => onNumberBlur(rowIndex)}
                      onKeyDown={handleNumberKeyDown(rowIndex)}
                    />
                    <button
                      type="button"
                      className={isGhost ? "ghost-toggle-btn is-active" : "ghost-toggle-btn"}
                      onClick={() => onToggleGhost(rowIndex)}
                      disabled={readOnly}
                      tabIndex={-1}
                      aria-label={isGhost ? "還原為正式球員" : "切換為 Ghost"}
                      aria-pressed={isGhost}
                      title={isGhost ? "還原為正式球員（g）" : "切換為 Ghost（g）"}
                    >
                      G
                    </button>
                  </div>
                </td>
                <td>
                  <select
                    aria-label="守位"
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
                      aria-label={col.label}
                      data-locate={side ? locateKey(side, "batting", col.key) : undefined}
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
      <Button label="+ 新增打者" variant="ghost" size="sm" onClick={onAddRow} isDisabled={readOnly} />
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
        <span className="legend-swatch" style={{ background: "var(--color-warning)" }} /> 未儲存
      </span>
      <span>
        <span className="legend-swatch" style={{ background: "var(--color-success)" }} /> 已儲存
      </span>
      <span>
        <span className="legend-swatch" style={{ background: "var(--color-error)" }} /> 錯誤
      </span>
      <span>
        <span className="legend-swatch" style={{ background: "var(--color-background-muted)" }} /> 唯讀
      </span>
      <span>背號欄按 G 切換 Ghost</span>
    </div>
  );
}
