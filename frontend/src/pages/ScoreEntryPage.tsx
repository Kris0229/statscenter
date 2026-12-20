import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Heading } from "@astryxdesign/core/Text";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";

import {
  ApiError,
  fetchBattingLines,
  fetchGame,
  fetchInnings,
  fetchLineup,
  fetchPitchingLines,
  fetchPositions,
  fetchSeasons,
  fetchTeam,
  fetchTeamPlayers,
  fetchTeamTotals,
  finalizeGame,
  putBattingLines,
  putInnings,
  putLineup,
  putPitchingLines,
  putTeamTotals,
  reopenGame,
  validateGame,
} from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { InningRow, TeamTotalsSide, ValidateCheck, ValidateResult } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import type { BattingRow, BattingRowLine } from "./scoreEntry/BattingGrid";
import { BattingGrid, ScoreEntryLegend, blankBattingRow } from "./scoreEntry/BattingGrid";
import { checkDetail, checkLabel } from "./scoreEntry/checkText";
import { CrossCheckList } from "./scoreEntry/CrossCheckList";
import { computeCrossChecks, countedBattingLines, countedPitchingLines } from "./scoreEntry/crossChecks";
import { LineScoreEntry } from "./scoreEntry/LineScoreEntry";
import type { PitchingRowLine, PitchingRowState } from "./scoreEntry/PitchingGrid";
import { PitchingGrid, blankPitchingLine, blankPitchingRow } from "./scoreEntry/PitchingGrid";
import "./scoreEntry/ScoreEntryPage.css";
import { TerminologyDialog } from "./scoreEntry/Terminology";
import {
  buildLineupRows,
  buildPitchingLines,
  nextGhostNo,
  sortByBattingOrder,
} from "./scoreEntry/validation";

const DEFAULT_BATTING_ROWS = 9;

// Pass/fail colours for the server's validation checks (Astryx theme tokens).
const CHECK_OK_CLASS = "text-[var(--color-text-success)]";
const CHECK_FAIL_CLASS = "text-[var(--color-text-error)]";

// Mirrors backend `_EDITABLE_STATUSES` (games.py) — drives the readonly cell
// state so the grids visually match what the server will actually accept.
const EDITABLE_STATUSES = new Set(["scheduled", "in_progress", "reopened"]);

/** Why a save got a 409: someone else wrote first (stale data_version), or
 * the game is no longer editable (finalized or voided meanwhile). The API
 * answers both with code "conflict", so the page asks for the game's status. */
type SaveConflict = { kind: "version" } | { kind: "locked"; status: string; dataVersion: number };

const REOPEN_REASON = "於計分表重新開放修訂";

/** One finalize try for one saved state: the data_version it targets and the
 * Idempotency-Key every (re)send of it uses. */
interface FinalizeAttempt {
  version: number;
  key: string;
  editSeq: number;
}

type SaveOutcome = { ok: true; version: number } | { ok: false };

function newIdempotencyKey(gameId: number): string {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `web-${gameId}-${random}`;
}

export function ScoreEntryPage() {
  const params = useParams<{ gameId: string }>();
  const gameId = Number(params.gameId);
  const navigate = useNavigate();

  const initialDataQuery = useQuery({
    queryKey: ["score-entry-init", gameId],
    queryFn: async () => {
      const game = await fetchGame(gameId);
      const [
        seasons, positions, homeTeam, awayTeam, homePlayers, awayPlayers,
        homeLineup, awayLineup, battingLines, homePitchingLines, awayPitchingLines, innings, teamTotals,
      ] = await Promise.all([
        fetchSeasons(),
        fetchPositions(),
        fetchTeam(game.home_team_id),
        fetchTeam(game.away_team_id),
        fetchTeamPlayers(game.home_team_id),
        fetchTeamPlayers(game.away_team_id),
        fetchLineup(gameId, game.home_team_id),
        fetchLineup(gameId, game.away_team_id),
        fetchBattingLines(gameId),
        fetchPitchingLines(gameId, game.home_team_id),
        fetchPitchingLines(gameId, game.away_team_id),
        fetchInnings(gameId),
        fetchTeamTotals(gameId),
      ]);
      return {
        game, seasons, positions, homeTeam, awayTeam, homePlayers, awayPlayers,
        homeLineup, awayLineup, battingLines, homePitchingLines, awayPitchingLines, innings, teamTotals,
      };
    },
    enabled: Number.isFinite(gameId),
  });

  const [seeded, setSeeded] = useState(false);
  const [innings, setInnings] = useState(7);
  // The game's data_version as of our last successful write (or load). A ref,
  // not state: the finalize flow saves and then finalizes within one click,
  // and must never act on a version captured by a stale render.
  const dataVersionRef = useRef(0);
  const [homeBatting, setHomeBatting] = useState<BattingRow[]>([]);
  const [awayBatting, setAwayBatting] = useState<BattingRow[]>([]);
  const [homePitching, setHomePitching] = useState<PitchingRowState[]>([]);
  const [awayPitching, setAwayPitching] = useState<PitchingRowState[]>([]);
  // "Last saved" snapshots for the cell save-state visuals (DESIGN_SPEC §6):
  // a cell is 已儲存/未儲存 based on whether its current value matches what
  // the server last acknowledged, not just whether the field was ever touched.
  const [homeBattingSaved, setHomeBattingSaved] = useState<BattingRow[]>([]);
  const [awayBattingSaved, setAwayBattingSaved] = useState<BattingRow[]>([]);
  const [homePitchingSaved, setHomePitchingSaved] = useState<PitchingRowState[]>([]);
  const [awayPitchingSaved, setAwayPitchingSaved] = useState<PitchingRowState[]>([]);
  const [awayRuns, setAwayRuns] = useState<number[]>([]);
  const [homeRuns, setHomeRuns] = useState<(number | null)[]>([]);
  const [homeTotals, setHomeTotals] = useState<TeamTotalsSide>({ errors: 0, lob: null });
  const [awayTotals, setAwayTotals] = useState<TeamTotalsSide>({ errors: 0, lob: null });
  const [awayRunsSaved, setAwayRunsSaved] = useState<number[]>([]);
  const [homeRunsSaved, setHomeRunsSaved] = useState<(number | null)[]>([]);
  const [homeTotalsSaved, setHomeTotalsSaved] = useState<TeamTotalsSide>({ errors: 0, lob: null });
  const [awayTotalsSaved, setAwayTotalsSaved] = useState<TeamTotalsSide>({ errors: 0, lob: null });

  const [validateResult, setValidateResult] = useState<ValidateResult | null>(null);
  const [saving, setSaving] = useState(false);
  const [validating, setValidating] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [conflict, setConflict] = useState<SaveConflict | null>(null);
  const [reopenConfirmOpen, setReopenConfirmOpen] = useState(false);
  const [reopening, setReopening] = useState(false);
  const [conflictNotice, setConflictNotice] = useState<string | null>(null);
  // Set when the server answered finalize with needs_confirmation. Holds the
  // attempt it answered, so "保留現有紀錄並完賽" re-sends that exact
  // data_version and Idempotency-Key. Any input edit clears it (markEdited).
  const [confirmation, setConfirmation] = useState<
    { checks: ValidateCheck[]; attempt: FinalizeAttempt } | null
  >(null);
  // Bumped by every input edit — lets the finalize flow notice edits made
  // while its saves were in flight, and invalidates a pending attempt.
  const editSeqRef = useRef(0);
  // The finalize attempt (version + Idempotency-Key) for the current saved
  // state. Kept after a network failure so a retry re-sends the same key.
  const pendingFinalizeRef = useRef<FinalizeAttempt | null>(null);
  // Synchronous guard against double clicks: state updates are async, so a
  // second click can land before isLoading re-renders the button.
  const busyRef = useRef(false);

  function markEdited() {
    editSeqRef.current += 1;
    pendingFinalizeRef.current = null;
    setConfirmation(null);
  }

  useEffect(() => {
    if (seeded || !initialDataQuery.data) return;
    const {
      game, seasons, homeLineup, awayLineup,
      battingLines, homePitchingLines, awayPitchingLines, innings: inningsData, teamTotals,
    } = initialDataQuery.data;

    const season = seasons.find((s) => s.id === game.season_id);
    const inn = season?.innings_per_game ?? 7;
    setInnings(inn);
    dataVersionRef.current = game.data_version;

    const battingByLineup = new Map(battingLines.map((l) => [l.lineup_id, l]));

    const seedBattingTeam = (lineup: typeof homeLineup): BattingRow[] => {
      const sorted = [...lineup].sort(
        (a, b) => a.bat_order - b.bat_order || a.sub_index - b.sub_index,
      );
      const rows: BattingRow[] = sorted.map((row) => {
        const bl = battingByLineup.get(row.id);
        const line: BattingRowLine = {
          lineup_id: row.id, bat_order: row.bat_order, sub_index: row.sub_index,
          is_pinch: row.is_pinch, position_id: row.position_id,
          ab: bl?.ab ?? 0, bb: bl?.bb ?? 0, hp: bl?.hp ?? 0, sh: bl?.sh ?? 0, sf: bl?.sf ?? 0,
          r: bl?.r ?? 0, h: bl?.h ?? 0, b2: bl?.b2 ?? 0, b3: bl?.b3 ?? 0, hr: bl?.hr ?? 0,
          rbi: bl?.rbi ?? 0, so: bl?.so ?? 0, sb: bl?.sb ?? 0, cs: bl?.cs ?? 0,
          gidp: bl?.gidp ?? 0, e: bl?.e ?? 0,
        };
        if (row.is_ghost && row.ghost_no !== null) {
          return { line, numberText: "", ghostNo: row.ghost_no };
        }
        return { line, numberText: row.number !== null ? String(row.number) : "", ghostNo: null };
      });
      // Pre-fill the standard 1-9 batting order on the empty rows so the
      // scorer only has to fill in jersey numbers — inserting a pinch
      // hitter (same bat_order, higher sub_index) or extending past 9 is
      // still a manual edit via "+ 新增打者".
      while (rows.length < DEFAULT_BATTING_ROWS) rows.push(blankBattingRow(rows.length + 1));
      return rows;
    };
    const seededHomeBatting = seedBattingTeam(homeLineup);
    const seededAwayBatting = seedBattingTeam(awayLineup);
    setHomeBatting(seededHomeBatting);
    setAwayBatting(seededAwayBatting);
    setHomeBattingSaved(seededHomeBatting);
    setAwayBattingSaved(seededAwayBatting);

    const seedPitchingTeam = (teamPitching: typeof homePitchingLines): PitchingRowState[] => {
      const rows: PitchingRowState[] = teamPitching.map((pl) => {
        const line: PitchingRowLine = {
          seq: pl.seq, outs: pl.outs, np: pl.np, bf: pl.bf, ab: pl.ab, h: pl.h, hr: pl.hr,
          bb: pl.bb, hp: pl.hp, so: pl.so, r: pl.r, er: pl.er, wp: pl.wp,
          gs: pl.gs, cg: pl.cg, sho: pl.sho,
          is_win: pl.is_win, is_loss: pl.is_loss, is_save: pl.is_save, is_hold: pl.is_hold,
          is_blown_save: pl.is_blown_save, is_save_opportunity: pl.is_save_opportunity,
        };
        if (pl.is_ghost && pl.ghost_no !== null) {
          return { line, numberText: "", ghostNo: pl.ghost_no };
        }
        return { line, numberText: pl.number !== null ? String(pl.number) : "", ghostNo: null };
      });
      return rows.length > 0 ? rows : [blankPitchingRow()];
    };
    const seededHomePitching = seedPitchingTeam(homePitchingLines);
    const seededAwayPitching = seedPitchingTeam(awayPitchingLines);
    setHomePitching(seededHomePitching);
    setAwayPitching(seededAwayPitching);
    setHomePitchingSaved(seededHomePitching);
    setAwayPitchingSaved(seededAwayPitching);

    const byInning = new Map(inningsData.map((i) => [i.inning_no, i]));
    const seededAwayRuns = Array.from({ length: inn }, (_, i) => byInning.get(i + 1)?.away_runs ?? 0);
    const seededHomeRuns = Array.from({ length: inn }, (_, i) => byInning.get(i + 1)?.home_runs ?? null);
    setAwayRuns(seededAwayRuns);
    setHomeRuns(seededHomeRuns);
    setAwayRunsSaved(seededAwayRuns);
    setHomeRunsSaved(seededHomeRuns);
    setHomeTotals(teamTotals.home);
    setAwayTotals(teamTotals.away);
    setHomeTotalsSaved(teamTotals.home);
    setAwayTotalsSaved(teamTotals.away);

    setSeeded(true);
  }, [initialDataQuery.data, seeded]);

  function handleBattingChange(
    team: "home" | "away",
    index: number,
    field: keyof BattingRowLine,
    value: number | string | boolean | null,
  ) {
    markEdited();
    const setter = team === "home" ? setHomeBatting : setAwayBatting;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, line: { ...row.line, [field]: value } } : row)));
  }

  function handleBattingNumberChange(team: "home" | "away", index: number, value: string) {
    markEdited();
    const setter = team === "home" ? setHomeBatting : setAwayBatting;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, numberText: value } : row)));
  }

  function handleAddBattingRow(team: "home" | "away") {
    markEdited();
    const setter = team === "home" ? setHomeBatting : setAwayBatting;
    setter((prev) => [...prev, blankBattingRow(prev.length + 1)]);
  }

  function handleToggleBattingGhost(team: "home" | "away", index: number) {
    markEdited();
    const batting = team === "home" ? homeBatting : awayBatting;
    const pitching = team === "home" ? homePitching : awayPitching;
    const setter = team === "home" ? setHomeBatting : setAwayBatting;
    const target = batting[index];
    if (!target) return;
    if (target.ghostNo !== null) {
      setter((prev) => prev.map((row, i) => (i === index ? { ...row, ghostNo: null } : row)));
      return;
    }
    const assigned = nextGhostNo(batting, pitching);
    setter((prev) =>
      prev.map((row, i) => (i === index ? { ...row, numberText: "", ghostNo: assigned } : row)),
    );
  }

  function handlePitchingChange(
    team: "home" | "away",
    index: number,
    field: keyof PitchingRowLine,
    value: number | boolean,
  ) {
    markEdited();
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, line: { ...row.line, [field]: value } } : row)));
  }

  function handlePitchingNumberChange(team: "home" | "away", index: number, value: string) {
    markEdited();
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, numberText: value } : row)));
  }

  function handleTogglePitchingGhost(team: "home" | "away", index: number) {
    markEdited();
    const batting = team === "home" ? homeBatting : awayBatting;
    const pitching = team === "home" ? homePitching : awayPitching;
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    const target = pitching[index];
    if (!target) return;
    if (target.ghostNo !== null) {
      setter((prev) => prev.map((row, i) => (i === index ? { ...row, ghostNo: null } : row)));
      return;
    }
    const assigned = nextGhostNo(batting, pitching);
    setter((prev) =>
      prev.map((row, i) =>
        i === index
          ? {
              ...row,
              numberText: "",
              ghostNo: assigned,
              line: {
                ...row.line,
                is_win: false,
                is_loss: false,
                is_save: false,
                is_hold: false,
                is_blown_save: false,
                is_save_opportunity: false,
              },
            }
          : row,
      ),
    );
  }

  function handleSelectPitchingGhostNo(team: "home" | "away", index: number, value: number | "new") {
    markEdited();
    const batting = team === "home" ? homeBatting : awayBatting;
    const pitching = team === "home" ? homePitching : awayPitching;
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    const nextNo = value === "new" ? nextGhostNo(batting, pitching) : value;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, ghostNo: nextNo } : row)));
  }

  function handleAddPitcher(team: "home" | "away") {
    markEdited();
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => [
      ...prev,
      { line: { ...blankPitchingLine(), seq: prev.length + 1 }, numberText: "", ghostNo: null },
    ]);
  }

  function handleRemovePitcher(team: "home" | "away", index: number) {
    markEdited();
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => prev.filter((_, i) => i !== index));
  }

  function handleRunsChange(side: "home" | "away", inningIndex: number, value: number | null) {
    markEdited();
    if (side === "away") {
      setAwayRuns((prev) => prev.map((v, i) => (i === inningIndex ? value ?? 0 : v)));
    } else {
      setHomeRuns((prev) => prev.map((v, i) => (i === inningIndex ? value : v)));
    }
  }

  function handleTotalsChange(side: "home" | "away", field: "errors", value: number) {
    markEdited();
    const setter = side === "home" ? setHomeTotals : setAwayTotals;
    setter((prev) => ({ ...prev, [field]: value }));
  }

  /** Saves every section in order. Each PUT only succeeds against the exact
   * current data_version and bumps it by one, so on success `version` is the
   * server's version after our last write. Stops at the first failure and
   * names the section that failed; sections before it stay saved. */
  async function saveAll(): Promise<SaveOutcome> {
    if (!initialDataQuery.data) return { ok: false };
    const { game, homeTeam, awayTeam } = initialDataQuery.data;
    let step = "";
    try {
      let v = dataVersionRef.current;
      const advance = () => {
        v += 1;
        dataVersionRef.current = v;
      };

      // Step 1: save lineups (rows with a resolvable jersey number or Ghost #n) —
      // this is what creates/updates the game_lineups the batting PUT keys off.
      step = `${homeTeam.name}（主隊）打線`;
      const homeLineupResult = await putLineup(game.id, homeTeam.id, buildLineupRows(homeBatting), v);
      advance();
      step = `${awayTeam.name}（客隊）打線`;
      const awayLineupResult = await putLineup(game.id, awayTeam.id, buildLineupRows(awayBatting), v);
      advance();

      // Re-attach the lineup_ids the server just assigned/reassigned.
      const reattach = (rows: BattingRow[], lineupResult: typeof homeLineupResult): BattingRow[] =>
        rows.map((row) => {
          if ((row.ghostNo === null && row.numberText.trim() === "") || row.line.bat_order === null) {
            return { ...row, line: { ...row.line, lineup_id: null } };
          }
          const match =
            row.ghostNo !== null
              ? lineupResult.find(
                  (l) =>
                    l.is_ghost &&
                    l.ghost_no === row.ghostNo &&
                    l.bat_order === row.line.bat_order &&
                    l.sub_index === row.line.sub_index,
                )
              : lineupResult.find(
                  (l) =>
                    !l.is_ghost &&
                    l.number === Number(row.numberText) &&
                    l.bat_order === row.line.bat_order &&
                    l.sub_index === row.line.sub_index,
                );
          return match ? { ...row, line: { ...row.line, lineup_id: match.id } } : row;
        });
      const homeBattingReattached = sortByBattingOrder(reattach(homeBatting, homeLineupResult));
      const awayBattingReattached = sortByBattingOrder(reattach(awayBatting, awayLineupResult));
      setHomeBatting(homeBattingReattached);
      setAwayBatting(awayBattingReattached);

      // Step 2: batting stats, keyed by the lineup_ids from step 1.
      const buildBattingLines = (rows: BattingRow[]) =>
        rows
          .filter((r) => r.line.lineup_id !== null)
          .map((r) => {
            const { lineup_id, bat_order: _bo, sub_index: _si, is_pinch: _ip, position_id: _pid, ...stats } = r.line;
            return { lineup_id: lineup_id as number, ...stats };
          });

      step = `${homeTeam.name}（主隊）打擊成績`;
      await putBattingLines(game.id, homeTeam.id, buildBattingLines(homeBattingReattached), v);
      advance();
      step = `${awayTeam.name}（客隊）打擊成績`;
      await putBattingLines(game.id, awayTeam.id, buildBattingLines(awayBattingReattached), v);
      advance();
      setHomeBattingSaved(homeBattingReattached);
      setAwayBattingSaved(awayBattingReattached);

      // Step 3: pitching, resolved by jersey number or ghost_no directly (no lineup dependency).
      step = `${homeTeam.name}（主隊）投手`;
      await putPitchingLines(game.id, homeTeam.id, buildPitchingLines(homePitching), v);
      advance();
      step = `${awayTeam.name}（客隊）投手`;
      await putPitchingLines(game.id, awayTeam.id, buildPitchingLines(awayPitching), v);
      advance();
      setHomePitchingSaved(homePitching);
      setAwayPitchingSaved(awayPitching);

      // Step 4: innings + team totals.
      const inningRows: InningRow[] = Array.from({ length: innings }, (_, i) => ({
        inning_no: i + 1, away_runs: awayRuns[i] ?? 0, home_runs: homeRuns[i] ?? null,
      }));
      step = "逐局比分";
      await putInnings(game.id, inningRows, v);
      advance();
      step = "球隊失誤";
      await putTeamTotals(game.id, homeTotals, awayTotals, v);
      advance();
      setAwayRunsSaved(awayRuns);
      setHomeRunsSaved(homeRuns);
      setHomeTotalsSaved(homeTotals);
      setAwayTotalsSaved(awayTotals);

      setValidateResult(null);
      return { ok: true, version: v };
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflict(await classifyConflict(game.id));
      } else {
        const reason = apiErrorMessage(err, "儲存失敗").replace(/。$/, "");
        setActionError(`「${step}」儲存失敗：${reason}。之前的段落已儲存，這一段和之後的輸入尚未儲存。`);
      }
      return { ok: false };
    }
  }

  async function handleSave() {
    if (busyRef.current) return;
    busyRef.current = true;
    setSaving(true);
    setActionError(null);
    setConflict(null);
    setConflictNotice(null);
    // Saving changes what the server would check — an earlier prompt no longer applies.
    setConfirmation(null);
    pendingFinalizeRef.current = null;
    try {
      await saveAll();
    } finally {
      busyRef.current = false;
      setSaving(false);
    }
  }

  async function handleValidate() {
    if (!initialDataQuery.data) return;
    setValidating(true);
    setActionError(null);
    try {
      setValidateResult(await validateGame(initialDataQuery.data.game.id));
    } catch (err) {
      setActionError(apiErrorMessage(err, "驗證失敗"));
    } finally {
      setValidating(false);
    }
  }

  /** Someone else changed the game (409). Drop any confirmation, reload the
   * latest data from the server and show what the checks say about it now. */
  async function reloadAfterConflict() {
    setConfirmation(null);
    pendingFinalizeRef.current = null;
    editSeqRef.current += 1;
    const refreshed = await initialDataQuery.refetch();
    if (!refreshed.data) {
      setConflict({ kind: "version" });
      return;
    }
    setSeeded(false); // the seeding effect reloads every grid from the fresh data
    if (!EDITABLE_STATUSES.has(refreshed.data.game.status)) {
      setConflictNotice("這場比賽已由其他人完賽或作廢，已重新載入最新資料，目前不能修改。");
      return;
    }
    setConflictNotice(
      "資料已被其他人更新，已重新載入最新資料。先前的確認已失效；下方是最新資料的檢查結果，請確認後再按「完賽」。",
    );
    try {
      setValidateResult(await validateGame(refreshed.data.game.id));
    } catch {
      setValidateResult(null);
    }
  }

  /** Sends one finalize request for `attempt`. A needs_confirmation answer
   * opens the prompt; success leaves the page. */
  async function sendFinalize(attempt: FinalizeAttempt, force: boolean) {
    if (!initialDataQuery.data) return;
    const { game } = initialDataQuery.data;
    try {
      const result = await finalizeGame(game.id, attempt.version, { force, idempotencyKey: attempt.key });
      if (result.needs_confirmation) {
        setConfirmation({ checks: result.checks.filter((c) => !c.ok), attempt });
        return;
      }
      pendingFinalizeRef.current = null;
      navigate(`/games/${game.id}/boxscore`);
    } catch (err) {
      setConfirmation(null);
      if (err instanceof ApiError && err.status === 409) {
        await reloadAfterConflict();
      } else if (err instanceof ApiError) {
        setActionError(apiErrorMessage(err, "完賽失敗"));
      } else {
        // No answer from the server: the finalize may or may not have landed.
        // pendingFinalizeRef keeps the same Idempotency-Key, so pressing
        // 完賽 again re-sends this exact request instead of a new one.
        setActionError("完賽請求沒有收到伺服器回應。請再按一次「完賽」重送，不會重複定稿。");
      }
    }
  }

  async function handleFinalize() {
    if (!initialDataQuery.data || busyRef.current) return;
    busyRef.current = true;
    setFinalizing(true);
    setActionError(null);
    setConflict(null);
    setConflictNotice(null);
    setConfirmation(null);
    try {
      let attempt = pendingFinalizeRef.current;
      if (!attempt || attempt.editSeq !== editSeqRef.current) {
        // Save everything first; finalize only if every section saved.
        const editSeqAtStart = editSeqRef.current;
        const saved = await saveAll();
        if (!saved.ok) return;
        if (editSeqRef.current !== editSeqAtStart) {
          setActionError("儲存期間又有新的修改，尚未完賽。請再按一次「完賽」。");
          return;
        }
        // Finalize against the version the server reports now; if it moved
        // past our own last write, someone else changed the game meanwhile.
        const latest = await fetchGame(initialDataQuery.data.game.id);
        if (latest.data_version !== saved.version) {
          await reloadAfterConflict();
          return;
        }
        attempt = {
          version: latest.data_version,
          key: newIdempotencyKey(latest.id),
          editSeq: editSeqAtStart,
        };
        pendingFinalizeRef.current = attempt;
      }
      await sendFinalize(attempt, false);
    } catch (err) {
      setActionError(apiErrorMessage(err, "完賽失敗"));
    } finally {
      busyRef.current = false;
      setFinalizing(false);
    }
  }

  async function handleConfirmFinalize() {
    if (!confirmation || busyRef.current) return;
    busyRef.current = true;
    setFinalizing(true);
    setActionError(null);
    try {
      // Same data_version and Idempotency-Key the server just checked; no reason needed.
      await sendFinalize(confirmation.attempt, true);
    } finally {
      busyRef.current = false;
      setFinalizing(false);
    }
  }

  async function classifyConflict(gameId: number): Promise<SaveConflict> {
    try {
      const latest = await fetchGame(gameId);
      if (!EDITABLE_STATUSES.has(latest.status)) {
        return { kind: "locked", status: latest.status, dataVersion: latest.data_version };
      }
    } catch {
      // Can't tell — treat it as an ordinary version conflict (reload only).
    }
    return { kind: "version" };
  }

  /** Reload the latest data from the server. Never writes anything — in
   * particular it does not reopen the game. */
  async function handleReloadLatest() {
    setConflict(null);
    setConflictNotice(null);
    setConfirmation(null);
    pendingFinalizeRef.current = null;
    editSeqRef.current += 1;
    const refreshed = await initialDataQuery.refetch();
    if (!refreshed.data) {
      setConflict({ kind: "version" });
      return;
    }
    setSeeded(false); // the seeding effect reloads every grid from the fresh data
  }

  /** Reopens a finalized game — only after the user confirmed the dialog. */
  async function handleConfirmReopen() {
    if (!initialDataQuery.data || conflict?.kind !== "locked" || busyRef.current) return;
    busyRef.current = true;
    setReopening(true);
    setActionError(null);
    try {
      await reopenGame(initialDataQuery.data.game.id, REOPEN_REASON, conflict.dataVersion);
      setReopenConfirmOpen(false);
      await handleReloadLatest();
    } catch (err) {
      setReopenConfirmOpen(false);
      setActionError(apiErrorMessage(err, "重新開放修訂失敗"));
    } finally {
      busyRef.current = false;
      setReopening(false);
    }
  }

  if (initialDataQuery.isLoading || !seeded) return <LoadingBlock />;
  if (initialDataQuery.isError || !initialDataQuery.data) {
    return <FormError message="無法載入比賽資料" />;
  }

  const { game, homeTeam, awayTeam, homePlayers, awayPlayers, positions } = initialDataQuery.data;
  const readOnly = !EDITABLE_STATUSES.has(game.status);
  const awayLineupGhostNos = Array.from(
    new Set(awayBatting.map((r) => r.ghostNo).filter((n): n is number => n !== null)),
  ).sort((a, b) => a - b);
  const homeLineupGhostNos = Array.from(
    new Set(homeBatting.map((r) => r.ghostNo).filter((n): n is number => n !== null)),
  ).sort((a, b) => a - b);
  const awayNextGhostNo = nextGhostNo(awayBatting, awayPitching);
  // Live cross-team totals from what is on screen (BL03) — same rules as the
  // server's check, pinned by fixtures/cross_checks/cases.json.
  const liveChecks = computeCrossChecks({
    home: {
      id: homeTeam.id, name: homeTeam.name, inningsRuns: homeRuns,
      batting: countedBattingLines(homeBatting), pitching: countedPitchingLines(homePitching),
    },
    away: {
      id: awayTeam.id, name: awayTeam.name, inningsRuns: awayRuns,
      batting: countedBattingLines(awayBatting), pitching: countedPitchingLines(awayPitching),
    },
  });
  const liveMismatches = liveChecks.flatMap((c) => c.comparisons).filter((c) => !c.ok).length;
  const homeNextGhostNo = nextGhostNo(homeBatting, homePitching);

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Heading level={1}>
          {awayTeam.name} @ {homeTeam.name} — 計分表
        </Heading>
        <TerminologyDialog />
      </div>

      {conflict?.kind === "version" && (
        <div role="alert" className="mt-4">
          <Banner
            status="error"
            title="資料已被其他人更新，無法直接儲存。"
            description="請重新載入最新資料後再繼續（未儲存的輸入可能需要重新輸入）。"
            endContent={<Button label="重新載入最新資料" size="sm" onClick={handleReloadLatest} />}
          />
        </div>
      )}
      {conflict?.kind === "locked" && (
        <div role="alert" className="mt-4">
          <Banner
            status="error"
            title={
              conflict.status === "final"
                ? "這場比賽已完賽，無法直接儲存。"
                : "這場比賽已作廢，無法儲存。"
            }
            description={
              conflict.status === "final"
                ? "可能有其他人已按下完賽。要修改成績，必須先重新開放修訂；也可以只重新載入最新資料查看。"
                : "請重新載入最新資料查看（未儲存的輸入不會保留）。"
            }
            endContent={
              <div className="flex flex-wrap gap-2">
                <Button label="重新載入最新資料" variant="secondary" size="sm" onClick={handleReloadLatest} />
                {conflict.status === "final" && (
                  <Button label="重新開放修訂" size="sm" onClick={() => setReopenConfirmOpen(true)} />
                )}
              </div>
            }
          />
        </div>
      )}
      <ConfirmDialog
        open={reopenConfirmOpen}
        onOpenChange={setReopenConfirmOpen}
        title="確定要重新開放修訂這場比賽？"
        description="比賽會改為「修訂中」，並暫時從排行榜與戰績移除；修改完成後需要重新按「完賽」才會再列入。"
        confirmLabel="重新開放修訂"
        onConfirm={handleConfirmReopen}
        busy={reopening}
        destructive
      />

      <div className="mt-4">
        <LineScoreEntry
          innings={innings}
          awayName={awayTeam.name}
          homeName={homeTeam.name}
          awayRuns={awayRuns}
          homeRuns={homeRuns}
          awayTotals={awayTotals}
          homeTotals={homeTotals}
          awayRunsSaved={awayRunsSaved}
          homeRunsSaved={homeRunsSaved}
          awayTotalsSaved={awayTotalsSaved}
          homeTotalsSaved={homeTotalsSaved}
          readOnly={readOnly}
          onRunsChange={handleRunsChange}
          onTotalsChange={handleTotalsChange}
        />
      </div>

      <Heading level={2} className="mt-6 mb-2">{awayTeam.name}（客隊）打擊</Heading>
      <BattingGrid
        side="away"
        players={awayPlayers}
        positions={positions}
        rows={awayBatting}
        savedRows={awayBattingSaved}
        readOnly={readOnly}
        onChange={(i, field, value) => handleBattingChange("away", i, field, value)}
        onNumberChange={(i, v) => handleBattingNumberChange("away", i, v)}
        onNumberBlur={() => {}}
        onToggleGhost={(i) => handleToggleBattingGhost("away", i)}
        onAddRow={() => handleAddBattingRow("away")}
      />
      <Heading level={2} className="mt-6 mb-2">{awayTeam.name} 投手</Heading>
      <PitchingGrid
        side="away"
        players={awayPlayers}
        rows={awayPitching}
        savedRows={awayPitchingSaved}
        lineupGhostNos={awayLineupGhostNos}
        nextNewGhostNo={awayNextGhostNo}
        readOnly={readOnly}
        onChange={(i, field, value) => handlePitchingChange("away", i, field, value)}
        onNumberChange={(i, v) => handlePitchingNumberChange("away", i, v)}
        onNumberBlur={() => {}}
        onToggleGhost={(i) => handleTogglePitchingGhost("away", i)}
        onSelectGhostNo={(i, v) => handleSelectPitchingGhostNo("away", i, v)}
        onAddPitcher={() => handleAddPitcher("away")}
        onRemovePitcher={(i) => handleRemovePitcher("away", i)}
      />

      <Heading level={2} className="mt-6 mb-2">{homeTeam.name}（主隊）打擊</Heading>
      <BattingGrid
        side="home"
        players={homePlayers}
        positions={positions}
        rows={homeBatting}
        savedRows={homeBattingSaved}
        readOnly={readOnly}
        onChange={(i, field, value) => handleBattingChange("home", i, field, value)}
        onNumberChange={(i, v) => handleBattingNumberChange("home", i, v)}
        onNumberBlur={() => {}}
        onToggleGhost={(i) => handleToggleBattingGhost("home", i)}
        onAddRow={() => handleAddBattingRow("home")}
      />
      <Heading level={2} className="mt-6 mb-2">{homeTeam.name} 投手</Heading>
      <PitchingGrid
        side="home"
        players={homePlayers}
        rows={homePitching}
        savedRows={homePitchingSaved}
        lineupGhostNos={homeLineupGhostNos}
        nextNewGhostNo={homeNextGhostNo}
        readOnly={readOnly}
        onChange={(i, field, value) => handlePitchingChange("home", i, field, value)}
        onNumberChange={(i, v) => handlePitchingNumberChange("home", i, v)}
        onNumberBlur={() => {}}
        onToggleGhost={(i) => handleTogglePitchingGhost("home", i)}
        onSelectGhostNo={(i, v) => handleSelectPitchingGhostNo("home", i, v)}
        onAddPitcher={() => handleAddPitcher("home")}
        onRemovePitcher={(i) => handleRemovePitcher("home", i)}
      />

      <ScoreEntryLegend />

      <section aria-labelledby="live-cross-check-heading" className="mt-6">
        <Heading level={2} id="live-cross-check-heading" className="mb-1">
          攻守合計對照（即時）
        </Heading>
        <p className="mb-2 text-sm" role="status">
          {liveMismatches === 0
            ? "✓ 目前輸入的攻守合計全部相符。"
            : `⚠ 目前有 ${liveMismatches} 組攻守合計不一致。`}
          包含尚未儲存的輸入。差異只表示兩邊合計不同，不代表哪一位球員記錯；點合計可跳到對應欄位。
        </p>
        <CrossCheckList comparisons={liveChecks.flatMap((c) => c.comparisons)} />
      </section>

      <div className="mt-4 flex flex-wrap gap-3">
        <Button
          label={saving ? "儲存中…" : "儲存"}
          variant="secondary"
          onClick={handleSave}
          isLoading={saving}
          isDisabled={readOnly}
        />
        <Button
          label={validating ? "驗證中…" : "伺服器驗證"}
          variant="secondary"
          onClick={handleValidate}
          isLoading={validating}
        />
        <Button
          label={finalizing ? "完賽中…" : "完賽"}
          variant="primary"
          onClick={handleFinalize}
          isLoading={finalizing}
          isDisabled={readOnly || saving}
        />
      </div>

      <FormError message={actionError} />

      {conflictNotice && (
        <div role="status" className="mt-4">
          <Banner status="info" title={conflictNotice} />
        </div>
      )}

      {validateResult && (
        <ul className="mt-4 grid gap-1 text-sm">
          {validateResult.checks.map((c) => (
            <li key={c.name} className={c.ok ? CHECK_OK_CLASS : CHECK_FAIL_CLASS}>
              {c.ok ? "✓" : "✗"} {checkLabel(c.name)}：{checkDetail(c)}
            </li>
          ))}
        </ul>
      )}

      {confirmation && (
        <div role="alertdialog" aria-label="完賽前確認" className="mt-4">
          <Banner
            status="warning"
            title={`完賽前提醒：以下 ${confirmation.checks.length} 項攻守合計不一致`}
            description="差異只表示兩邊合計不同，不代表哪位球員記錯。可返回編輯，或保留現有紀錄直接完賽（數字不會被修改）。"
            collapsible={false}
          >
            {confirmation.checks.map((c) =>
              c.comparisons && c.comparisons.length > 0 ? (
                <CrossCheckList key={c.name} comparisons={c.comparisons.filter((cmp) => !cmp.ok)} />
              ) : (
                // Checks without structured data (the advisory errors check, or an older server).
                <p key={c.name} className={`text-sm ${CHECK_FAIL_CLASS}`}>
                  ⚠ {checkLabel(c.name)}：{checkDetail(c)}
                </p>
              ),
            )}
            <div className="mt-3 flex flex-wrap gap-2">
              <Button
                label="返回編輯"
                variant="secondary"
                size="sm"
                onClick={() => setConfirmation(null)}
                isDisabled={finalizing}
              />
              <Button
                label="保留現有紀錄並完賽"
                variant="primary"
                size="sm"
                onClick={handleConfirmFinalize}
                isLoading={finalizing}
              />
            </div>
          </Banner>
        </div>
      )}
    </div>
  );
}
