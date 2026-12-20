/** T42: Unified display status for a game across games list, boxscore,
 * and Baseball Life season close-check.
 * A scheduled game that already has saved score-entry data (data_version > 0)
 * is displayed as "in_progress" without altering stored DB status. */
export function effectiveGameStatus(status: string, dataVersion?: number): string {
  return status === "scheduled" && (dataVersion ?? 0) > 0 ? "in_progress" : status;
}
