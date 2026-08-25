/** Mirrors the server's §4.1 h >= 2b+3b+hr DB check, for live row highlighting.
 * `pa` is no longer an enterable field (server-computed from ab+bb+hp+sh+sf),
 * so there's nothing left for the client to pre-check on that front. */
export function hitsInconsistent(line: { h: number; b2: number; b3: number; hr: number }): boolean {
  return line.h < line.b2 + line.b3 + line.hr;
}

export function rowHasError(line: { h: number; b2: number; b3: number; hr: number }): boolean {
  return hitsInconsistent(line);
}
