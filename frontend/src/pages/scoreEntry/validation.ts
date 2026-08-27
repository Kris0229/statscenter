/** Mirrors the server's §4.1 h >= 2b+3b+hr DB check, for live row highlighting.
 * `pa` is no longer an enterable field (server-computed from ab+bb+hp+sh+sf),
 * so there's nothing left for the client to pre-check on that front. */
export function hitsInconsistent(line: { h: number; b2: number; b3: number; hr: number }): boolean {
  return line.h < line.b2 + line.b3 + line.hr;
}

export function rowHasError(line: { h: number; b2: number; b3: number; hr: number }): boolean {
  return hitsInconsistent(line);
}

/** DESIGN_SPEC §6 per-cell save state: 未儲存(dirty)/已儲存(saved)/錯誤(error)/唯讀(readonly).
 * "neutral" (no highlight) covers cells that were never saved and still hold
 * their blank default — an untouched extra row shouldn't look "unsaved". */
export type CellState = "error" | "readonly" | "dirty" | "saved" | "neutral";

export function cellState<T>(
  current: T,
  saved: T | undefined,
  hasSnapshot: boolean,
  blankValue: T,
  isError: boolean,
  isReadOnly: boolean,
): CellState {
  if (isReadOnly) return "readonly";
  if (isError) return "error";
  // A blank cell that was never (or last known to be) non-blank stays
  // uncolored — otherwise a fresh, untouched grid paints itself entirely
  // "saved" on first load, which reads as noise rather than information.
  if (current === blankValue && (!hasSnapshot || saved === blankValue)) return "neutral";
  if (!hasSnapshot) return "dirty";
  return current === saved ? "saved" : "dirty";
}

export const CELL_STATE_CLASS: Record<CellState, string | undefined> = {
  error: "cell-error",
  readonly: "cell-readonly",
  dirty: "cell-dirty",
  saved: "cell-saved",
  neutral: undefined,
};

interface BattingOrderRow {
  line: { bat_order: number | null; sub_index: number };
}

/** After a save, re-sort batting rows by bat_order (then sub_index for a
 * pinch-hit slot) so a row added out of order — e.g. "+ 新增打者" then
 * given bat_order 4 to fill a gap — lands in its proper spot instead of
 * staying wherever it was appended. Rows with no bat_order yet (blank,
 * unfilled) sort to the end, keeping their relative order (stable sort). */
export function sortByBattingOrder<T extends BattingOrderRow>(rows: T[]): T[] {
  return [...rows].sort((a, b) => {
    if (a.line.bat_order === null) return b.line.bat_order === null ? 0 : 1;
    if (b.line.bat_order === null) return -1;
    return a.line.bat_order - b.line.bat_order || a.line.sub_index - b.line.sub_index;
  });
}
