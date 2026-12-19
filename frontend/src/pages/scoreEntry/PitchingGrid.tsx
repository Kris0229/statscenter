import { Button } from "@astryxdesign/core/Button";
import type { KeyboardEvent } from "react";

import type { Player } from "../../api/types";
import { locateKey } from "./crossChecks";
import { useGridNav } from "./gridNavigation";
import { RowStatusPill } from "./BattingGrid";
import {
  CELL_STATE_CLASS,
  GHOST_FORBIDDEN_DECISIONS,
  cellState,
  ghostLabel,
  rowIdentityKey,
} from "./validation";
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
  ghostNo: number | null;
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
  return { line: blankPitchingLine(), numberText: "", ghostNo: null };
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
  /** Which team's pitchers this grid edits — tags cells for cross-check locating. */
  side?: "home" | "away";
  players: Player[];
  rows: PitchingRowState[];
  savedRows: PitchingRowState[];
  lineupGhostNos: number[];
  nextNewGhostNo: number;
  readOnly: boolean;
  onChange: (index: number, field: keyof PitchingRowLine, value: number | boolean) => void;
  onNumberChange: (index: number, value: string) => void;
  onNumberBlur: (index: number) => void;
  onToggleGhost: (index: number) => void;
  onSelectGhostNo: (index: number, value: number | "new") => void;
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
  side,
  players,
  rows,
  savedRows,
  lineupGhostNos,
  nextNewGhostNo,
  readOnly,
  onChange,
  onNumberChange,
  onNumberBlur,
  onToggleGhost,
  onSelectGhostNo,
  onAddPitcher,
  onRemovePitcher,
}: PitchingGridProps) {
  const { registerCell, handleKeyDown } = useGridNav();
  const numericColOffset = 1;
  const flagColOffset = numericColOffset + NUMERIC_COLUMNS.length;

  function handleNumberKeyDown(rowIndex: number) {
    const navHandler = handleKeyDown(rowIndex, 0);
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
            const isGhost = row.ghostNo !== null;
            const player =
              !isGhost && row.numberText.trim() !== ""
                ? players.find((p) => p.number === Number(row.numberText))
                : undefined;
            const displayName = isGhost ? ghostLabel(row.ghostNo as number) : (player?.name ?? "");
            const savedRow = savedRows[rowIndex];
            const hasSnapshot = savedRow !== undefined;
            const isGhostFromLineup = isGhost && lineupGhostNos.includes(row.ghostNo as number);

            const numberState = cellState(
              rowIdentityKey(row),
              savedRow ? rowIdentityKey(savedRow) : undefined,
              hasSnapshot,
              "",
              false,
              readOnly,
            );
            const numericStates = NUMERIC_COLUMNS.map((col) =>
              cellState(line[col.key], savedRow?.line[col.key], hasSnapshot, 0, false, readOnly),
            );
            const flagStates = FLAG_COLUMNS.map((col) =>
              cellState(line[col.key], savedRow?.line[col.key], hasSnapshot, false, false, readOnly),
            );
            const rowStatus = aggregateRowState([numberState, ...numericStates, ...flagStates]);

            return (
              <tr key={rowIndex}>
                <td className="name-cell">{displayName}</td>
                <td>
                  <div className="number-cell-wrap">
                    <input
                      ref={registerCell(rowIndex, 0)}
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
                      title={isGhost ? "還原為正式球員 (g)" : "切換為 Ghost (g)"}
                    >
                      G
                    </button>
                  </div>
                  {isGhost && lineupGhostNos.length > 0 && (
                    <select
                      className="ghost-select"
                      aria-label="選擇 Ghost 編號"
                      value={String(row.ghostNo)}
                      disabled={readOnly}
                      onChange={(e) =>
                        onSelectGhostNo(rowIndex, e.target.value === "new" ? "new" : Number(e.target.value))
                      }
                    >
                      {!isGhostFromLineup && (
                        <option value={String(row.ghostNo)}>
                          新的 Ghost（{ghostLabel(row.ghostNo as number)}）
                        </option>
                      )}
                      {lineupGhostNos.map((n) => (
                        <option key={n} value={String(n)}>
                          沿用打序 {ghostLabel(n)}
                        </option>
                      ))}
                      {isGhostFromLineup && (
                        <option value="new">新的 Ghost（{ghostLabel(nextNewGhostNo)}）</option>
                      )}
                    </select>
                  )}
                </td>
                {NUMERIC_COLUMNS.map((col, i) => (
                  <td key={col.key}>
                    <input
                      ref={registerCell(rowIndex, numericColOffset + i)}
                      type="number"
                      aria-label={col.label}
                      data-locate={side ? locateKey(side, "pitching", col.key) : undefined}
                      className={cellClass(numericStates[i])}
                      value={line[col.key] as number}
                      disabled={readOnly}
                      onChange={(e) => onChange(rowIndex, col.key, Number(e.target.value) || 0)}
                      onKeyDown={handleKeyDown(rowIndex, numericColOffset + i)}
                    />
                  </td>
                ))}
                {FLAG_COLUMNS.map((col, i) => {
                  const forbiddenForGhost = isGhost && GHOST_FORBIDDEN_DECISIONS.has(col.key);
                  return (
                    <td key={col.key}>
                      <input
                        ref={registerCell(rowIndex, flagColOffset + i)}
                        type="checkbox"
                        aria-label={col.label}
                        className={CELL_STATE_CLASS[flagStates[i]]}
                        checked={line[col.key] as boolean}
                        disabled={readOnly || forbiddenForGhost}
                        onChange={(e) => onChange(rowIndex, col.key, e.target.checked)}
                        onKeyDown={handleKeyDown(rowIndex, flagColOffset + i)}
                      />
                    </td>
                  );
                })}
                <td>
                  <RowStatusPill state={rowStatus} />
                </td>
                <td>
                  <button
                    type="button"
                    onClick={() => onRemovePitcher(rowIndex)}
                    className="row-remove-btn"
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
      <Button label="+ 新增投手" variant="ghost" size="sm" onClick={onAddPitcher} isDisabled={readOnly} />
    </div>
  );
}
