import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { DateInput } from "@astryxdesign/core/DateInput";
import type { DateInputProps } from "@astryxdesign/core/DateInput";
import { FileInput } from "@astryxdesign/core/FileInput";
import { NumberInput } from "@astryxdesign/core/NumberInput";
import { Selector } from "@astryxdesign/core/Selector";
import {
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHeaderCell,
  TableRow,
} from "@astryxdesign/core/Table";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TimeInput } from "@astryxdesign/core/TimeInput";
import type { TimeInputProps } from "@astryxdesign/core/TimeInput";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  ApiError,
  createGame,
  createSeason,
  downloadScheduleTemplate,
  fetchSeasons,
  fetchTeams,
  importSchedule,
  setCurrentSeason,
} from "@/api/client";
import { apiErrorMessage, importFieldLabel } from "@/api/errorMessages";
import type { SeasonCreateInput } from "@/api/client";
import type { ImportResult, Season } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { FormError, FormSuccess } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { SeasonSettingsDialog } from "@/components/SeasonSettingsDialog";

interface ManualRow {
  id: number;
  gameDate: DateInputProps["value"];
  startTime: TimeInputProps["value"];
  venue: string;
  matchNo: string;
  awayTeamId: number | "";
  homeTeamId: number | "";
}

let nextManualRowId = 1;

function emptyRow(): ManualRow {
  return {
    id: nextManualRowId++,
    gameDate: undefined,
    startTime: undefined,
    venue: "",
    matchNo: "",
    awayTeamId: "",
    homeTeamId: "",
  };
}

function isManualRowBlank(row: ManualRow): boolean {
  return (
    !row.gameDate &&
    !row.startTime &&
    row.venue.trim() === "" &&
    row.matchNo.trim() === "" &&
    row.awayTeamId === "" &&
    row.homeTeamId === ""
  );
}

function missingManualRowFields(row: ManualRow): string[] {
  const missing: string[] = [];
  if (!row.gameDate) missing.push("日期");
  if (row.awayTeamId === "") missing.push("先攻（客隊）");
  if (row.homeTeamId === "") missing.push("後攻（主隊）");
  return missing;
}

type PendingCurrentAction =
  | { kind: "create"; payload: SeasonCreateInput }
  | { kind: "switch"; season: Season };

function currentSeasonImpactDescription(seasonName: string): string {
  return (
    `將「${seasonName}」設為目前賽季後，公開頁、排行榜、戰績與賽程列表會預設顯示此賽季；` +
    "野球人生的玩家首頁與建立角色會改以此賽季為準，舊賽季進行中的角色只能從歷代角色查看（舊賽季的創角草稿將無法繼續）。" +
    "舊賽季的資料不會遺失，之後也可以隨時再切換回來。"
  );
}

export function SchedulePage() {
  const queryClient = useQueryClient();
  const seasonsQuery = useQuery({ queryKey: ["seasons"], queryFn: fetchSeasons });
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });

  const seasons = seasonsQuery.data ?? [];
  const defaultSeason = seasons.find((s) => s.is_current) ?? seasons[0];
  const [selectedSeasonId, setSelectedSeasonId] = useState<number | null>(null);
  const targetSeason = seasons.find((s) => s.id === selectedSeasonId) ?? defaultSeason;
  const teamOptions = (teamsQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name }));

  // --- create season (shown inline when none exists, or toggled via "+ 建立新賽季") ---
  const [showNewSeasonForm, setShowNewSeasonForm] = useState(false);
  const [seasonYear, setSeasonYear] = useState<number | null>(new Date().getFullYear());
  const [seasonYearEntryError, setSeasonYearEntryError] = useState(false);
  const [seasonName, setSeasonName] = useState("");
  const [inningsPerGame, setInningsPerGame] = useState<number | null>(7);
  const [inningsEntryError, setInningsEntryError] = useState(false);
  const [paFactor, setPaFactor] = useState<number | null>(2);
  const [paFactorEntryError, setPaFactorEntryError] = useState(false);
  const [ipFactor, setIpFactor] = useState<number | null>(1);
  const [ipFactorEntryError, setIpFactorEntryError] = useState(false);
  // 已有賽季時預設不勾選，避免誤將進行中聯盟切到空賽季
  const [setAsCurrent, setSetAsCurrent] = useState(false);
  const [seasonError, setSeasonError] = useState<string | null>(null);
  const [seasonSuccess, setSeasonSuccess] = useState<string | null>(null);
  const [seasonSubmitting, setSeasonSubmitting] = useState(false);
  const [pendingCurrentAction, setPendingCurrentAction] = useState<PendingCurrentAction | null>(null);
  const [editingSeason, setEditingSeason] = useState<Season | null>(null);

  async function submitCreateSeason(payload: SeasonCreateInput) {
    setSeasonError(null);
    setSeasonSuccess(null);
    setSeasonSubmitting(true);
    try {
      const created = await createSeason(payload);
      setSeasonName("");
      setInningsPerGame(7);
      setPaFactor(2);
      setIpFactor(1);
      setSetAsCurrent(false);
      setSelectedSeasonId(created.id);
      setShowNewSeasonForm(false);
      setPendingCurrentAction(null);
      setSeasonSuccess(`已建立賽季「${created.name}」。`);
      queryClient.invalidateQueries({ queryKey: ["seasons"] });
      queryClient.invalidateQueries({ queryKey: ["games"] });
    } catch (err) {
      setPendingCurrentAction(null);
      setSeasonError(apiErrorMessage(err, "建立賽季失敗"));
    } finally {
      setSeasonSubmitting(false);
    }
  }

  async function submitSwitchCurrentSeason(season: Season) {
    setSeasonError(null);
    setSeasonSuccess(null);
    setSeasonSubmitting(true);
    try {
      const updated = await setCurrentSeason(season.id);
      setPendingCurrentAction(null);
      setSelectedSeasonId(updated.id);
      setSeasonSuccess(`已將「${updated.name}」設為目前賽季。`);
      queryClient.invalidateQueries({ queryKey: ["seasons"] });
      queryClient.invalidateQueries({ queryKey: ["games"] });
    } catch (err) {
      setPendingCurrentAction(null);
      setSeasonError(apiErrorMessage(err, "切換目前賽季失敗"));
    } finally {
      setSeasonSubmitting(false);
    }
  }

  async function handleCreateSeason(e: FormEvent) {
    e.preventDefault();
    const trimmedName = seasonName.trim();
    if (seasonYear === null || seasonYearEntryError || seasonYear < 1900 || seasonYear > 2100) {
      setSeasonError("年度須介於 1900 至 2100 之間。");
      return;
    }
    if (!trimmedName || trimmedName.length > 100) {
      setSeasonError("請輸入 1 至 100 字的賽季名稱。");
      return;
    }
    if (inningsPerGame === null || inningsEntryError || inningsPerGame < 1 || inningsPerGame > 20) {
      setSeasonError("每場局數須介於 1 至 20 局之間。");
      return;
    }
    if (paFactor === null || paFactorEntryError || paFactor < 0 || paFactor > 99.99) {
      setSeasonError("打擊門檻係數須介於 0 至 99.99 之間。");
      return;
    }
    if (ipFactor === null || ipFactorEntryError || ipFactor < 0 || ipFactor > 99.99) {
      setSeasonError("投手門檻係數須介於 0 至 99.99 之間。");
      return;
    }

    const isFirstSeason = seasons.length === 0;
    const payload: SeasonCreateInput = {
      year: seasonYear,
      name: trimmedName,
      innings_per_game: inningsPerGame,
      pa_qualifier_factor: paFactor,
      ip_qualifier_factor: ipFactor,
      is_current: isFirstSeason ? true : setAsCurrent,
    };

    if (!isFirstSeason && payload.is_current) {
      setSeasonError(null);
      setPendingCurrentAction({ kind: "create", payload });
      return;
    }
    await submitCreateSeason(payload);
  }

  async function handleConfirmCurrentAction() {
    if (!pendingCurrentAction) return;
    if (pendingCurrentAction.kind === "create") {
      await submitCreateSeason(pendingCurrentAction.payload);
    } else {
      await submitSwitchCurrentSeason(pendingCurrentAction.season);
    }
  }

  // --- manual multi-row schedule entry ---
  const [rows, setRows] = useState<ManualRow[]>(() => [emptyRow()]);
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({});
  const [manualFormError, setManualFormError] = useState<string | null>(null);
  const [manualSubmitting, setManualSubmitting] = useState(false);
  const [manualResult, setManualResult] = useState<string | null>(null);
  const pendingFocusRef = useRef<{ kind: "row"; rowId: number } | { kind: "summary" } | null>(null);
  const rowCardRefs = useRef<Record<number, HTMLDivElement | null>>({});
  const manualErrorsRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (manualSubmitting || !pendingFocusRef.current) return;
    const target = pendingFocusRef.current;
    pendingFocusRef.current = null;
    if (target.kind === "row") {
      rowCardRefs.current[target.rowId]?.focus();
    } else {
      manualErrorsRef.current?.focus();
    }
  }, [manualSubmitting, rows, rowErrors, manualFormError]);

  function clearRowError(rowId: number) {
    setRowErrors((prev) => {
      if (!(rowId in prev)) return prev;
      const next = { ...prev };
      delete next[rowId];
      return next;
    });
  }

  function updateRow(index: number, patch: Partial<ManualRow>) {
    if (manualSubmitting) return;
    const target = rows[index];
    setRows((prev) => prev.map((r, i) => (i === index ? { ...r, ...patch } : r)));
    if (target) clearRowError(target.id);
    setManualFormError(null);
  }

  function removeRow(index: number) {
    if (manualSubmitting) return;
    const target = rows[index];
    setRows((prev) => (prev.length > 1 ? prev.filter((_, i) => i !== index) : prev));
    if (target) clearRowError(target.id);
  }

  function addRow() {
    if (manualSubmitting) return;
    setRows((prev) => [...prev, emptyRow()]);
    setManualFormError(null);
  }

  async function handleSubmitManual(e: FormEvent) {
    e.preventDefault();
    if (!targetSeason || manualSubmitting) return;
    const seasonId = targetSeason.id;
    const snapshot = rows;

    setRowErrors({});
    setManualFormError(null);
    setManualResult(null);
    pendingFocusRef.current = null;
    setManualSubmitting(true);

    let created = 0;
    const succeededIds = new Set<number>();
    const nextRowErrors: Record<number, string> = {};

    try {
      for (const row of snapshot) {
        if (isManualRowBlank(row)) continue;

        const missing = missingManualRowFields(row);
        if (missing.length > 0) {
          nextRowErrors[row.id] = `尚未填完（缺少${missing.join("、")}），未建立。`;
          continue;
        }

        try {
          await createGame({
            season_id: seasonId,
            game_date: row.gameDate!,
            start_time: row.startTime || undefined,
            venue: row.venue || undefined,
            code: row.matchNo || undefined,
            away_team_id: row.awayTeamId as number,
            home_team_id: row.homeTeamId as number,
          });
          succeededIds.add(row.id);
          created += 1;
        } catch (err) {
          if (!(err instanceof ApiError)) {
            nextRowErrors[row.id] = "連線中斷，這一場可能已經建立，請先到比賽列表確認後再重送。";
          } else if (err.status >= 500) {
            nextRowErrors[row.id] = "伺服器暫時發生錯誤，這一場可能已經建立，請先到比賽列表確認後再重送。";
          } else {
            nextRowErrors[row.id] = apiErrorMessage(err, "建立賽程失敗");
          }
        }
      }

      if (created > 0) {
        queryClient.invalidateQueries({ queryKey: ["games"] });
      }

      const errorIds = Object.keys(nextRowErrors);
      if (errorIds.length === 0) {
        if (created > 0) {
          setManualResult(`已建立 ${created} 場比賽。`);
          setRows([emptyRow()]);
        } else {
          setManualFormError("請至少填寫一列完整的賽程資料（日期、先攻（客隊）、後攻（主隊））。");
          pendingFocusRef.current = { kind: "summary" };
        }
      } else {
        const remaining = snapshot.filter((r) => !succeededIds.has(r.id));
        const nextRows = remaining.length > 0 ? remaining : [emptyRow()];
        setRows(nextRows);
        setRowErrors(nextRowErrors);
        if (created > 0) {
          setManualResult(`已建立 ${created} 場比賽，已自表單移除。`);
        }
        const firstFailed = nextRows.find((r) => r.id in nextRowErrors);
        pendingFocusRef.current = firstFailed ? { kind: "row", rowId: firstFailed.id } : { kind: "summary" };
      }
    } finally {
      setManualSubmitting(false);
    }
  }

  // --- excel schedule import ---
  const [importResult, setImportResult] = useState<ImportResult | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const [importBusy, setImportBusy] = useState(false);
  const [pendingFile, setPendingFile] = useState<File | null>(null);

  async function handleImportFile(files: File | File[] | null) {
    const file = Array.isArray(files) ? files[0] : files;
    if (!file || !targetSeason) return;
    setImportError(null);
    setImportResult(null);
    setImportBusy(true);
    try {
      const result = await importSchedule(targetSeason.id, file);
      setImportResult(result);
      if (result.errors.length === 0 && !result.committed) {
        setPendingFile(file);
      }
    } catch (err) {
      setImportError(apiErrorMessage(err, "匯入失敗"));
    } finally {
      setImportBusy(false);
    }
  }

  async function handleConfirmImport() {
    if (!pendingFile || !targetSeason) return;
    setImportBusy(true);
    setImportError(null);
    try {
      const result = await importSchedule(targetSeason.id, pendingFile, true);
      setImportResult(result);
      setPendingFile(null);
      queryClient.invalidateQueries({ queryKey: ["games"] });
    } catch (err) {
      setImportError(apiErrorMessage(err, "匯入失敗"));
    } finally {
      setImportBusy(false);
    }
  }

  if (seasonsQuery.isLoading || teamsQuery.isLoading) return <LoadingBlock />;

  const createSeasonForm = (
    <form onSubmit={handleCreateSeason} className="grid gap-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <NumberInput
          id="season-year"
          label="年度"
          isRequired
          isIntegerOnly
          value={seasonYear}
          onChange={(value) => setSeasonYear(value)}
          onEntryErrorChange={(entryError) => setSeasonYearEntryError(entryError !== null)}
          width="100%"
        />
        <TextInput
          id="season-name"
          label="賽季名稱"
          isRequired
          value={seasonName}
          onChange={(value) => setSeasonName(value)}
          width="100%"
        />
      </div>
      <div className="grid items-end gap-4 lg:grid-cols-3">
        <NumberInput
          id="season-innings"
          label="每場局數"
          isRequired
          isIntegerOnly
          value={inningsPerGame}
          onChange={(value) => setInningsPerGame(value)}
          onEntryErrorChange={(entryError) => setInningsEntryError(entryError !== null)}
          width="100%"
        />
        <NumberInput
          id="season-pa-factor"
          label="打擊門檻係數（每場打席）"
          isRequired
          step={0.1}
          value={paFactor}
          onChange={(value) => setPaFactor(value)}
          onEntryErrorChange={(entryError) => setPaFactorEntryError(entryError !== null)}
          width="100%"
        />
        <NumberInput
          id="season-ip-factor"
          label="投手門檻係數（每場局數）"
          isRequired
          step={0.1}
          value={ipFactor}
          onChange={(value) => setIpFactor(value)}
          onEntryErrorChange={(entryError) => setIpFactorEntryError(entryError !== null)}
          width="100%"
        />
      </div>
      {seasons.length > 0 && (
        <CheckboxInput
          label="設為目前賽季（建立後立即成為各頁預設賽季；未勾選則先建為預備賽季）"
          value={setAsCurrent}
          onChange={(checked) => setSetAsCurrent(checked)}
        />
      )}
      <FormError message={seasonError} />
      <div className="flex flex-wrap items-center gap-3">
        <Button
          type="submit"
          variant="primary"
          label={seasonSubmitting ? "建立中…" : "建立賽季"}
          isLoading={seasonSubmitting}
        />
        {seasons.length > 0 && (
          <Button
            type="button"
            variant="secondary"
            label="取消"
            onClick={() => {
              setShowNewSeasonForm(false);
              setSeasonError(null);
            }}
          />
        )}
      </div>
    </form>
  );

  if (!targetSeason) {
    return (
      <div className="max-w-4xl">
        <PageHeader title="賽程管理" description="尚未建立賽季，請先建立賽季才能安排賽程。" />
        <Card>{createSeasonForm}</Card>
      </div>
    );
  }

  return (
    <div className="max-w-5xl">
      <PageHeader
        title="賽程管理"
        description={`賽季：${targetSeason.name}（${targetSeason.year}）`}
        action={
          <Button
            type="button"
            variant="secondary"
            label={showNewSeasonForm ? "收合新賽季表單" : "+ 建立新賽季"}
            onClick={() => {
              setShowNewSeasonForm((prev) => !prev);
              setSeasonError(null);
              setSeasonSuccess(null);
            }}
          />
        }
      />

      {seasonSuccess && (
        <div className="mb-4">
          <FormSuccess message={seasonSuccess} />
        </div>
      )}

      {!showNewSeasonForm && seasonError && (
        <div className="mb-4">
          <FormError message={seasonError} />
        </div>
      )}

      {showNewSeasonForm && (
        <Card className="mb-6">
          <div className="grid gap-4">
            <Heading level={2}>建立新賽季</Heading>
            {createSeasonForm}
          </div>
        </Card>
      )}

      <Card className="mb-6">
        <div className="grid gap-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Heading level={2}>賽季管理</Heading>
            <div className="flex flex-wrap items-center gap-2">
              <label htmlFor="schedule-target-season" className="text-sm font-medium text-ink-secondary">
                目標賽季
              </label>
              <select
                id="schedule-target-season"
                aria-label="目標賽季"
                value={String(targetSeason.id)}
                onChange={(e) => {
                  setSelectedSeasonId(Number(e.target.value));
                  setManualResult(null);
                  setRowErrors({});
                  setManualFormError(null);
                  setImportResult(null);
                  setImportError(null);
                }}
                className="rounded-md border border-border bg-surface px-3 py-1.5 text-sm text-ink"
              >
                {seasons.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.name}（{s.year}
                    {s.is_current ? "・目前賽季" : ""}）
                  </option>
                ))}
              </select>
            </div>
          </div>
          <ul className="divide-y divide-border rounded-md border border-border">
            {seasons.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium text-ink">
                    {s.name}（{s.year}）
                  </span>
                  {s.is_current && (
                    <span className="rounded-full bg-accent/15 px-2 py-0.5 text-xs font-medium text-accent">
                      目前賽季
                    </span>
                  )}
                  <Text type="supporting" size="sm">
                    每場 {s.innings_per_game} 局・打擊門檻 {s.pa_qualifier_factor}・投手門檻{" "}
                    {s.ip_qualifier_factor}
                  </Text>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    label="編輯"
                    aria-label={`編輯賽季設定：${s.name}`}
                    onClick={() => {
                      setSeasonError(null);
                      setSeasonSuccess(null);
                      setEditingSeason(s);
                    }}
                    isDisabled={seasonSubmitting}
                  />
                  {!s.is_current && (
                    <Button
                      type="button"
                      variant="secondary"
                      size="sm"
                      label="設為目前賽季"
                      onClick={() => {
                        setSeasonError(null);
                        setPendingCurrentAction({ kind: "switch", season: s });
                      }}
                      isDisabled={seasonSubmitting}
                    />
                  )}
                </div>
              </li>
            ))}
          </ul>
        </div>
      </Card>

      <Card className="mb-6">
        <div className="grid min-w-0 gap-4">
          <Heading level={2}>手動新增賽程</Heading>
          <form onSubmit={handleSubmitManual} className="grid min-w-0 gap-3">
            <fieldset disabled={manualSubmitting} className="m-0 grid min-w-0 gap-3 border-0 p-0">
              <div className="grid min-w-0 gap-3">
                {rows.map((row, i) => {
                  const rowError = rowErrors[row.id];
                  const headingId = `manual-row-heading-${row.id}`;
                  const rowErrorId = rowError ? `manual-row-error-${row.id}` : undefined;
                  return (
                    <div
                      key={row.id}
                      ref={(el) => {
                        rowCardRefs.current[row.id] = el;
                      }}
                      role="group"
                      aria-labelledby={headingId}
                      aria-describedby={rowErrorId}
                      tabIndex={-1}
                      data-testid={`manual-schedule-row-${i}`}
                      className="grid min-w-0 gap-3 rounded-lg border border-border p-3"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <Text id={headingId} weight="semibold" size="sm">
                          第 {i + 1} 列
                        </Text>
                        {rows.length > 1 && (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            label="移除"
                            aria-label={`移除第 ${i + 1} 列`}
                            isDisabled={manualSubmitting}
                            onClick={() => removeRow(i)}
                          />
                        )}
                      </div>
                      {rowError && (
                        <p
                          id={rowErrorId}
                          data-testid={`manual-row-error-${i}`}
                          className="text-sm font-medium text-error"
                        >
                          {rowError}
                        </p>
                      )}
                      <div className="grid min-w-0 grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-3">
                        <div className="min-w-0">
                          <TextInput
                            label="場次"
                            aria-label={`第 ${i + 1} 列場次`}
                            aria-describedby={rowErrorId}
                            size="sm"
                            isDisabled={manualSubmitting}
                            value={row.matchNo}
                            onChange={(value) => updateRow(i, { matchNo: value })}
                            width="100%"
                          />
                        </div>
                        <div className="min-w-0">
                          <DateInput
                            label="日期"
                            aria-label={`第 ${i + 1} 列日期`}
                            aria-describedby={rowErrorId}
                            size="sm"
                            isDisabled={manualSubmitting}
                            format="system_date"
                            value={row.gameDate}
                            onChange={(value) => updateRow(i, { gameDate: value })}
                            width="100%"
                          />
                        </div>
                        <div className="min-w-0">
                          <TimeInput
                            label="時間"
                            aria-label={`第 ${i + 1} 列時間`}
                            aria-describedby={rowErrorId}
                            size="sm"
                            isDisabled={manualSubmitting}
                            hourFormat="24h"
                            value={row.startTime}
                            onChange={(value) => updateRow(i, { startTime: value })}
                            width="100%"
                          />
                        </div>
                        <div className="min-w-0">
                          <TextInput
                            label="場地"
                            aria-label={`第 ${i + 1} 列場地`}
                            aria-describedby={rowErrorId}
                            size="sm"
                            isDisabled={manualSubmitting}
                            value={row.venue}
                            onChange={(value) => updateRow(i, { venue: value })}
                            width="100%"
                          />
                        </div>
                        <div className="min-w-0">
                          <Selector
                            label="先攻（客隊）"
                            aria-label={`第 ${i + 1} 列先攻（客隊）`}
                            aria-describedby={rowErrorId}
                            size="sm"
                            isDisabled={manualSubmitting}
                            placeholder="請選擇"
                            value={row.awayTeamId ? String(row.awayTeamId) : undefined}
                            onChange={(v) => updateRow(i, { awayTeamId: v ? Number(v) : "" })}
                            options={teamOptions}
                            width="100%"
                          />
                        </div>
                        <div className="min-w-0">
                          <Selector
                            label="後攻（主隊）"
                            aria-label={`第 ${i + 1} 列後攻（主隊）`}
                            aria-describedby={rowErrorId}
                            size="sm"
                            isDisabled={manualSubmitting}
                            placeholder="請選擇"
                            value={row.homeTeamId ? String(row.homeTeamId) : undefined}
                            onChange={(v) => updateRow(i, { homeTeamId: v ? Number(v) : "" })}
                            options={teamOptions}
                            width="100%"
                          />
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  type="button"
                  variant="secondary"
                  label="+ 新增一列"
                  isDisabled={manualSubmitting}
                  onClick={addRow}
                />
                <Button
                  type="submit"
                  variant="primary"
                  label={manualSubmitting ? "建立中…" : "全部建立"}
                  isDisabled={manualSubmitting}
                  isLoading={manualSubmitting}
                />
              </div>
            </fieldset>
            {(() => {
              const summaryErrors = manualFormError
                ? [manualFormError]
                : rows
                    .map((row, idx) => (rowErrors[row.id] ? `第 ${idx + 1} 列：${rowErrors[row.id]}` : null))
                    .filter((msg): msg is string => msg !== null);
              if (summaryErrors.length === 0) return null;
              if (summaryErrors.length === 1) {
                return (
                  <div ref={manualErrorsRef} tabIndex={-1} data-testid="manual-schedule-errors">
                    <FormError message={summaryErrors[0]} />
                  </div>
                );
              }
              return (
                <div ref={manualErrorsRef} tabIndex={-1} role="alert" data-testid="manual-schedule-errors">
                  <Banner
                    status="error"
                    title={`以下 ${summaryErrors.length} 列尚未建立，請修正後再送出：`}
                    description={
                      <ul className="mt-1 list-disc space-y-1 pl-5">
                        {summaryErrors.map((msg, idx) => (
                          <li key={idx}>{msg}</li>
                        ))}
                      </ul>
                    }
                  />
                </div>
              );
            })()}
            <FormSuccess message={manualResult} />
          </form>
        </div>
      </Card>

      <Card>
        <div className="grid gap-4">
          <Heading level={2}>Excel 批次匯入賽程</Heading>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              type="button"
              variant="secondary"
              label="下載範本"
              onClick={() => downloadScheduleTemplate(targetSeason.id)}
            />
            <div className="w-72">
              <FileInput
                label="匯入賽程 Excel"
                isLabelHidden
                accept=".xlsx"
                placeholder="選擇 .xlsx 檔案"
                value={null}
                onChange={(files) => void handleImportFile(files)}
                isDisabled={importBusy}
                isLoading={importBusy}
                width="100%"
              />
            </div>
          </div>
          <FormError message={importError} />
          {importResult && importResult.errors.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow isHeaderRow>
                  <TableHeaderCell>列</TableHeaderCell>
                  <TableHeaderCell>欄位</TableHeaderCell>
                  <TableHeaderCell>錯誤</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                {importResult.errors.map((e, i) => (
                  <TableRow key={i}>
                    <TableCell>{e.row}</TableCell>
                    <TableCell>{importFieldLabel(e.field)}</TableCell>
                    <TableCell>{e.msg}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {importResult && importResult.committed && (
            <FormSuccess message={`匯入成功，共 ${importResult.valid_rows} 場。`} />
          )}
        </div>
      </Card>

      <ConfirmDialog
        open={pendingFile !== null}
        onOpenChange={(open) => {
          if (!open) setPendingFile(null);
        }}
        title="確認建立這些比賽？"
        description={`預覽通過，共 ${importResult?.valid_rows ?? 0} 場。`}
        confirmLabel="確認建立"
        onConfirm={handleConfirmImport}
        busy={importBusy}
      />

      <ConfirmDialog
        open={pendingCurrentAction !== null}
        onOpenChange={(open) => {
          if (!open) setPendingCurrentAction(null);
        }}
        title={
          pendingCurrentAction?.kind === "create"
            ? "確定要將新賽季設為目前賽季？"
            : "確定要切換目前賽季？"
        }
        description={
          pendingCurrentAction
            ? currentSeasonImpactDescription(
                pendingCurrentAction.kind === "create"
                  ? pendingCurrentAction.payload.name
                  : pendingCurrentAction.season.name,
              )
            : ""
        }
        confirmLabel={pendingCurrentAction?.kind === "create" ? "確認建立並切換" : "確認切換"}
        onConfirm={handleConfirmCurrentAction}
        busy={seasonSubmitting}
      />

      <SeasonSettingsDialog
        season={editingSeason}
        onClose={() => setEditingSeason(null)}
        onSaved={(updated) => setSeasonSuccess(`已更新「${updated.name}」的賽季設定。`)}
      />
    </div>
  );
}
