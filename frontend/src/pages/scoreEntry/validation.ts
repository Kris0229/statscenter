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
