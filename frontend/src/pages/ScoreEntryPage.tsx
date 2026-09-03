import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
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
import type { InningRow, LineupRowIn, TeamTotalsSide, ValidateResult } from "@/api/types";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import type { BattingRow, BattingRowLine } from "./scoreEntry/BattingGrid";
import { BattingGrid, ScoreEntryLegend, blankBattingRow } from "./scoreEntry/BattingGrid";
import { LineScoreEntry } from "./scoreEntry/LineScoreEntry";
import type { PitchingRowLine, PitchingRowState } from "./scoreEntry/PitchingGrid";
import { PitchingGrid, blankPitchingLine, blankPitchingRow } from "./scoreEntry/PitchingGrid";
import "./scoreEntry/ScoreEntryPage.css";
import { TerminologyDialog } from "./scoreEntry/Terminology";
import { sortByBattingOrder } from "./scoreEntry/validation";

const DEFAULT_BATTING_ROWS = 9;

// Mirrors backend `_EDITABLE_STATUSES` (games.py) — drives the readonly cell
// state so the grids visually match what the server will actually accept.
const EDITABLE_STATUSES = new Set(["scheduled", "in_progress", "reopened"]);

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
        homeLineup, awayLineup, battingLines, pitchingLines, innings, teamTotals,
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
        fetchPitchingLines(gameId),
        fetchInnings(gameId),
        fetchTeamTotals(gameId),
      ]);
      return {
        game, seasons, positions, homeTeam, awayTeam, homePlayers, awayPlayers,
        homeLineup, awayLineup, battingLines, pitchingLines, innings, teamTotals,
      };
    },
    enabled: Number.isFinite(gameId),
  });

  const [seeded, setSeeded] = useState(false);
  const [innings, setInnings] = useState(7);
  const [dataVersion, setDataVersion] = useState(0);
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
  const [conflict, setConflict] = useState(false);
  const [needsConfirmation, setNeedsConfirmation] = useState<ValidateResult["checks"] | null>(null);

  useEffect(() => {
    if (seeded || !initialDataQuery.data) return;
    const {
      game, seasons, homePlayers, awayPlayers, homeLineup, awayLineup,
      battingLines, pitchingLines, innings: inningsData, teamTotals,
    } = initialDataQuery.data;

    const season = seasons.find((s) => s.id === game.season_id);
    const inn = season?.innings_per_game ?? 7;
    setInnings(inn);
    setDataVersion(game.data_version);

    const battingByRoster = new Map(battingLines.map((l) => [l.roster_id, l]));

    const seedBattingTeam = (lineup: typeof homeLineup): BattingRow[] => {
      const sorted = [...lineup].sort((a, b) => a.bat_order - b.bat_order);
      const rows: BattingRow[] = sorted.map((row) => {
        const bl = battingByRoster.get(row.roster_id);
        const line: BattingRowLine = {
          lineup_id: row.id, bat_order: row.bat_order, sub_index: row.sub_index,
          is_pinch: row.is_pinch, position_id: row.position_id,
          ab: bl?.ab ?? 0, bb: bl?.bb ?? 0, hp: bl?.hp ?? 0, sh: bl?.sh ?? 0, sf: bl?.sf ?? 0,
          r: bl?.r ?? 0, h: bl?.h ?? 0, b2: bl?.b2 ?? 0, b3: bl?.b3 ?? 0, hr: bl?.hr ?? 0,
          rbi: bl?.rbi ?? 0, so: bl?.so ?? 0, sb: bl?.sb ?? 0, cs: bl?.cs ?? 0,
          gidp: bl?.gidp ?? 0, e: bl?.e ?? 0,
        };
        return { line, numberText: String(row.number) };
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

    const seedPitchingTeam = (teamPitching: typeof pitchingLines): PitchingRowState[] => {
      const rows: PitchingRowState[] = teamPitching.map((pl) => {
        const line: PitchingRowLine = {
          seq: pl.seq, outs: pl.outs, np: pl.np, bf: pl.bf, ab: pl.ab, h: pl.h, hr: pl.hr,
          bb: pl.bb, hp: pl.hp, so: pl.so, r: pl.r, er: pl.er, wp: pl.wp,
          gs: pl.gs, cg: pl.cg, sho: pl.sho,
          is_win: pl.is_win, is_loss: pl.is_loss, is_save: pl.is_save, is_hold: pl.is_hold,
          is_blown_save: pl.is_blown_save, is_save_opportunity: pl.is_save_opportunity,
        };
        return { line, numberText: String(pl.number) };
      });
      return rows.length > 0 ? rows : [blankPitchingRow()];
    };
    const seededHomePitching = seedPitchingTeam(
      pitchingLines.filter((p) => homePlayers.some((hp) => hp.id === p.player_id)),
    );
    const seededAwayPitching = seedPitchingTeam(
      pitchingLines.filter((p) => awayPlayers.some((ap) => ap.id === p.player_id)),
    );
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
    const setter = team === "home" ? setHomeBatting : setAwayBatting;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, line: { ...row.line, [field]: value } } : row)));
  }

  function handleBattingNumberChange(team: "home" | "away", index: number, value: string) {
    const setter = team === "home" ? setHomeBatting : setAwayBatting;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, numberText: value } : row)));
  }

  function handleAddBattingRow(team: "home" | "away") {
    const setter = team === "home" ? setHomeBatting : setAwayBatting;
    setter((prev) => [...prev, blankBattingRow(prev.length + 1)]);
  }

  function handlePitchingChange(
    team: "home" | "away",
    index: number,
    field: keyof PitchingRowLine,
    value: number | boolean,
  ) {
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, line: { ...row.line, [field]: value } } : row)));
  }

  function handlePitchingNumberChange(team: "home" | "away", index: number, value: string) {
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => prev.map((row, i) => (i === index ? { ...row, numberText: value } : row)));
  }

  function handleAddPitcher(team: "home" | "away") {
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => [...prev, { line: { ...blankPitchingLine(), seq: prev.length + 1 }, numberText: "" }]);
  }

  function handleRemovePitcher(team: "home" | "away", index: number) {
    const setter = team === "home" ? setHomePitching : setAwayPitching;
    setter((prev) => prev.filter((_, i) => i !== index));
  }

  function handleRunsChange(side: "home" | "away", inningIndex: number, value: number | null) {
    if (side === "away") {
      setAwayRuns((prev) => prev.map((v, i) => (i === inningIndex ? value ?? 0 : v)));
    } else {
      setHomeRuns((prev) => prev.map((v, i) => (i === inningIndex ? value : v)));
    }
  }

  function handleTotalsChange(side: "home" | "away", field: "errors", value: number) {
    const setter = side === "home" ? setHomeTotals : setAwayTotals;
    setter((prev) => ({ ...prev, [field]: value }));
  }

  async function handleSave() {
    if (!initialDataQuery.data) return;
    const { game, homeTeam, awayTeam } = initialDataQuery.data;
    setSaving(true);
    setActionError(null);
    setConflict(false);
    try {
      let v = dataVersion;

      // Step 1: save lineups (only rows with a resolvable jersey number) —
      // this is what creates/updates the game_lineups the batting PUT keys off.
      const buildLineupRows = (rows: BattingRow[]): LineupRowIn[] =>
        rows
          .filter((r) => r.numberText.trim() !== "" && r.line.bat_order !== null)
          .map((r) => ({
            number: Number(r.numberText), bat_order: r.line.bat_order as number,
            sub_index: r.line.sub_index, is_pinch: r.line.is_pinch, position_id: r.line.position_id,
          }));

      const homeLineupResult = await putLineup(game.id, homeTeam.id, buildLineupRows(homeBatting), v);
      v += 1;
      setDataVersion(v);
      const awayLineupResult = await putLineup(game.id, awayTeam.id, buildLineupRows(awayBatting), v);
      v += 1;
      setDataVersion(v);

      // Re-attach the lineup_ids the server just assigned/reassigned.
      const reattach = (rows: BattingRow[], lineupResult: typeof homeLineupResult): BattingRow[] =>
        rows.map((row) => {
          if (row.numberText.trim() === "" || row.line.bat_order === null) return row;
          const match = lineupResult.find(
            (l) => l.number === Number(row.numberText) && l.bat_order === row.line.bat_order,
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

      await putBattingLines(game.id, homeTeam.id, buildBattingLines(homeBattingReattached), v);
      v += 1;
      setDataVersion(v);
      await putBattingLines(game.id, awayTeam.id, buildBattingLines(awayBattingReattached), v);
      v += 1;
      setDataVersion(v);
      setHomeBattingSaved(homeBattingReattached);
      setAwayBattingSaved(awayBattingReattached);

      // Step 3: pitching, resolved by jersey number directly (no lineup dependency).
      const buildPitchingLines = (rows: PitchingRowState[]) =>
        rows
          .filter((r) => r.numberText.trim() !== "")
          .map((r) => ({ number: Number(r.numberText), ...r.line }));

      await putPitchingLines(game.id, homeTeam.id, buildPitchingLines(homePitching), v);
      v += 1;
      setDataVersion(v);
      await putPitchingLines(game.id, awayTeam.id, buildPitchingLines(awayPitching), v);
      v += 1;
      setDataVersion(v);
      setHomePitchingSaved(homePitching);
      setAwayPitchingSaved(awayPitching);

      // Step 4: innings + team totals.
      const inningRows: InningRow[] = Array.from({ length: innings }, (_, i) => ({
        inning_no: i + 1, away_runs: awayRuns[i] ?? 0, home_runs: homeRuns[i] ?? null,
      }));
      await putInnings(game.id, inningRows, v);
      v += 1;
      setDataVersion(v);
      await putTeamTotals(game.id, homeTotals, awayTotals, v);
      v += 1;
      setDataVersion(v);
      setAwayRunsSaved(awayRuns);
      setHomeRunsSaved(homeRuns);
      setHomeTotalsSaved(homeTotals);
      setAwayTotalsSaved(awayTotals);

      setValidateResult(null);
      setNeedsConfirmation(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
      } else {
        setActionError(err instanceof ApiError ? err.message : "儲存失敗");
      }
    } finally {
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
      setActionError(err instanceof ApiError ? err.message : "驗證失敗");
    } finally {
      setValidating(false);
    }
  }

  async function handleFinalize(force = false) {
    if (!initialDataQuery.data) return;
    setFinalizing(true);
    setActionError(null);
    try {
      const { game } = initialDataQuery.data;
      const idempotencyKey = `web-${game.id}-${Date.now()}`;
      const result = await finalizeGame(game.id, dataVersion, { force, idempotencyKey });
      if (result.needs_confirmation) {
        setNeedsConfirmation(result.checks);
        return;
      }
      navigate(`/games/${game.id}/boxscore`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        setConflict(true);
      } else {
        setActionError(err instanceof ApiError ? err.message : "完賽失敗");
      }
    } finally {
      setFinalizing(false);
    }
  }

  async function handleReopenAndReload() {
    if (!initialDataQuery.data) return;
    try {
      await reopenGame(initialDataQuery.data.game.id, "資料版本衝突，重新載入修正", dataVersion);
    } catch {
      // ignore — even if reopen itself races, the reload below picks up whatever is current
    }
    window.location.reload();
  }

  if (initialDataQuery.isLoading || !seeded) return <LoadingBlock />;
  if (initialDataQuery.isError || !initialDataQuery.data) {
    return <FormError message="無法載入比賽資料" />;
  }

  const { game, homeTeam, awayTeam, homePlayers, awayPlayers, positions } = initialDataQuery.data;
  const readOnly = !EDITABLE_STATUSES.has(game.status);

  return (
    <div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold tracking-tight text-foreground">
          {awayTeam.name} @ {homeTeam.name} — 計分表
        </h1>
        <TerminologyDialog />
      </div>

      {conflict && (
        <div className="mt-4 rounded-md border border-destructive bg-destructive/10 p-4 text-sm text-destructive">
          <p className="font-semibold">資料已被其他人更新，無法直接儲存。</p>
          <p className="mt-1">請重新載入最新資料後再繼續（未儲存的輸入可能需要重新輸入）。</p>
          <Button type="button" variant="outline" size="sm" className="mt-2" onClick={handleReopenAndReload}>
            重新載入最新資料
          </Button>
        </div>
      )}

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

      <h2 className="mt-6 mb-2 text-lg font-semibold text-foreground">{awayTeam.name}（客隊）打擊</h2>
      <BattingGrid
        players={awayPlayers}
        positions={positions}
        rows={awayBatting}
        savedRows={awayBattingSaved}
        readOnly={readOnly}
        onChange={(i, field, value) => handleBattingChange("away", i, field, value)}
        onNumberChange={(i, v) => handleBattingNumberChange("away", i, v)}
        onNumberBlur={() => {}}
        onAddRow={() => handleAddBattingRow("away")}
      />
      <h2 className="mt-6 mb-2 text-lg font-semibold text-foreground">{awayTeam.name} 投手</h2>
      <PitchingGrid
        players={awayPlayers}
        rows={awayPitching}
        savedRows={awayPitchingSaved}
        readOnly={readOnly}
        onChange={(i, field, value) => handlePitchingChange("away", i, field, value)}
        onNumberChange={(i, v) => handlePitchingNumberChange("away", i, v)}
        onNumberBlur={() => {}}
        onAddPitcher={() => handleAddPitcher("away")}
        onRemovePitcher={(i) => handleRemovePitcher("away", i)}
      />

      <h2 className="mt-6 mb-2 text-lg font-semibold text-foreground">{homeTeam.name}（主隊）打擊</h2>
      <BattingGrid
        players={homePlayers}
        positions={positions}
        rows={homeBatting}
        savedRows={homeBattingSaved}
        readOnly={readOnly}
        onChange={(i, field, value) => handleBattingChange("home", i, field, value)}
        onNumberChange={(i, v) => handleBattingNumberChange("home", i, v)}
        onNumberBlur={() => {}}
        onAddRow={() => handleAddBattingRow("home")}
      />
      <h2 className="mt-6 mb-2 text-lg font-semibold text-foreground">{homeTeam.name} 投手</h2>
      <PitchingGrid
        players={homePlayers}
        rows={homePitching}
        savedRows={homePitchingSaved}
        readOnly={readOnly}
        onChange={(i, field, value) => handlePitchingChange("home", i, field, value)}
        onNumberChange={(i, v) => handlePitchingNumberChange("home", i, v)}
        onNumberBlur={() => {}}
        onAddPitcher={() => handleAddPitcher("home")}
        onRemovePitcher={(i) => handleRemovePitcher("home", i)}
      />

      <ScoreEntryLegend />

      <div className="mt-4 flex flex-wrap gap-3">
        <Button type="button" variant="outline" onClick={handleSave} disabled={saving}>
          {saving ? "儲存中…" : "儲存"}
        </Button>
        <Button type="button" variant="outline" onClick={handleValidate} disabled={validating}>
          {validating ? "驗證中…" : "伺服器驗證"}
        </Button>
        <Button type="button" onClick={() => handleFinalize(false)} disabled={finalizing || !validateResult?.ok}>
          {finalizing ? "完賽中…" : "完賽"}
        </Button>
      </div>

      <FormError message={actionError} />

      {validateResult && (
        <ul className="mt-4 grid gap-1 text-sm">
          {validateResult.checks.map((c) => (
            <li key={c.name} className={cn(c.ok ? "text-success" : "text-destructive")}>
              {c.ok ? "✓" : "✗"} {c.name}:{c.detail}
            </li>
          ))}
        </ul>
      )}

      {needsConfirmation && (
        <div className="mt-4 rounded-md border border-warning bg-warning/10 p-4 text-sm">
          <p className="font-semibold">定稿前有以下項目雙方數字不一致，請確認：</p>
          <ul className="mt-2 grid gap-1">
            {needsConfirmation.map((c) => (
              <li key={c.name} className={c.ok ? "text-success" : "text-destructive"}>
                {c.ok ? "✓" : "✗"} {c.name}:{c.detail}
              </li>
            ))}
          </ul>
          <div className="mt-3 flex gap-2">
            <Button type="button" variant="outline" size="sm" onClick={() => setNeedsConfirmation(null)}>
              返回修改
            </Button>
            <Button
              type="button"
              variant="destructive"
              size="sm"
              onClick={() => handleFinalize(true)}
              disabled={finalizing}
            >
              已知悉，仍要定稿
            </Button>
          </div>
        </div>
      )}
    </div>
  );
}
