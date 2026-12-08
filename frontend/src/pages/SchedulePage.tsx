import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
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
import { Heading } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { TimeInput } from "@astryxdesign/core/TimeInput";
import type { TimeInputProps } from "@astryxdesign/core/TimeInput";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";

import {
  ApiError,
  createGame,
  createSeason,
  downloadScheduleTemplate,
  fetchSeasons,
  fetchTeams,
  importSchedule,
} from "@/api/client";
import type { ImportResult } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { FormError, FormSuccess } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";

interface ManualRow {
  gameDate: DateInputProps["value"];
  startTime: TimeInputProps["value"];
  venue: string;
  matchNo: string;
  awayTeamId: number | "";
  homeTeamId: number | "";
}

function emptyRow(): ManualRow {
  return {
    gameDate: undefined,
    startTime: undefined,
    venue: "",
    matchNo: "",
    awayTeamId: "",
    homeTeamId: "",
  };
}

export function SchedulePage() {
  const queryClient = useQueryClient();
  const seasonsQuery = useQuery({ queryKey: ["seasons"], queryFn: fetchSeasons });
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });

  const currentSeason = seasonsQuery.data?.find((s) => s.is_current) ?? seasonsQuery.data?.[0];
  const teamOptions = (teamsQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name }));

  // --- create season (only shown when none exists yet) ---
  const [seasonYear, setSeasonYear] = useState<number | null>(new Date().getFullYear());
  const [seasonYearEntryError, setSeasonYearEntryError] = useState(false);
  const [seasonName, setSeasonName] = useState("");
  const [seasonError, setSeasonError] = useState<string | null>(null);
  const [seasonSubmitting, setSeasonSubmitting] = useState(false);

  async function handleCreateSeason(e: FormEvent) {
    e.preventDefault();
    if (seasonYear === null || seasonYearEntryError || !seasonName.trim()) {
      setSeasonError("請輸入有效年度與球季名稱");
      return;
    }
    setSeasonError(null);
    setSeasonSubmitting(true);
    try {
      await createSeason({ year: seasonYear, name: seasonName.trim(), is_current: true });
      setSeasonName("");
      queryClient.invalidateQueries({ queryKey: ["seasons"] });
    } catch (err) {
      setSeasonError(err instanceof ApiError ? err.message : "建立球季失敗");
    } finally {
      setSeasonSubmitting(false);
    }
  }

  // --- manual multi-row schedule entry ---
  const [rows, setRows] = useState<ManualRow[]>([emptyRow()]);
  const [manualError, setManualError] = useState<string | null>(null);
  const [manualSubmitting, setManualSubmitting] = useState(false);
  const [manualResult, setManualResult] = useState<string | null>(null);

  function updateRow(index: number, patch: Partial<ManualRow>) {
    setRows((prev) => prev.map((r, i) => (i === index ? { ...r, ...patch } : r)));
  }

  async function handleSubmitManual(e: FormEvent) {
    e.preventDefault();
    if (!currentSeason) return;
    setManualError(null);
    setManualResult(null);
    setManualSubmitting(true);
    let created = 0;
    try {
      for (const row of rows) {
        if (!row.gameDate || row.awayTeamId === "" || row.homeTeamId === "") continue;
        await createGame({
          season_id: currentSeason.id,
          game_date: row.gameDate,
          start_time: row.startTime || undefined,
          venue: row.venue || undefined,
          code: row.matchNo || undefined,
          away_team_id: row.awayTeamId,
          home_team_id: row.homeTeamId,
        });
        created += 1;
      }
      setManualResult(`已建立 ${created} 場比賽。`);
      setRows([emptyRow()]);
      queryClient.invalidateQueries({ queryKey: ["games"] });
    } catch (err) {
      setManualError(
        (err instanceof ApiError ? err.message : "建立賽程失敗") + `(已成功建立 ${created} 場)`,
      );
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
    if (!file || !currentSeason) return;
    setImportError(null);
    setImportResult(null);
    setImportBusy(true);
    try {
      const result = await importSchedule(currentSeason.id, file);
      setImportResult(result);
      if (result.errors.length === 0 && !result.committed) {
        setPendingFile(file);
      }
    } catch (err) {
      setImportError(err instanceof ApiError ? err.message : "匯入失敗");
    } finally {
      setImportBusy(false);
    }
  }

  async function handleConfirmImport() {
    if (!pendingFile || !currentSeason) return;
    setImportBusy(true);
    setImportError(null);
    try {
      const result = await importSchedule(currentSeason.id, pendingFile, true);
      setImportResult(result);
      setPendingFile(null);
      queryClient.invalidateQueries({ queryKey: ["games"] });
    } catch (err) {
      setImportError(err instanceof ApiError ? err.message : "匯入失敗");
    } finally {
      setImportBusy(false);
    }
  }

  if (seasonsQuery.isLoading || teamsQuery.isLoading) return <LoadingBlock />;

  if (!currentSeason) {
    return (
      <div className="max-w-md">
        <PageHeader title="賽程管理" description="尚未建立球季，請先建立球季才能安排賽程。" />
        <Card>
          <form onSubmit={handleCreateSeason} className="grid gap-4">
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
              label="球季名稱"
              isRequired
              value={seasonName}
              onChange={(value) => setSeasonName(value)}
              width="100%"
            />
            <FormError message={seasonError} />
            <Button
              type="submit"
              variant="primary"
              label={seasonSubmitting ? "建立中…" : "建立球季"}
              isLoading={seasonSubmitting}
            />
          </form>
        </Card>
      </div>
    );
  }

  return (
    <div className="max-w-5xl">
      <PageHeader title="賽程管理" description={`球季：${currentSeason.name}（${currentSeason.year}）`} />

      <Card className="mb-6">
        <div className="grid gap-4">
          <Heading level={2}>手動新增賽程</Heading>
          <form onSubmit={handleSubmitManual} className="grid gap-3">
            <Table>
              <TableHeader>
                <TableRow isHeaderRow>
                  <TableHeaderCell>場次</TableHeaderCell>
                  <TableHeaderCell>日期</TableHeaderCell>
                  <TableHeaderCell>時間</TableHeaderCell>
                  <TableHeaderCell>場地</TableHeaderCell>
                  <TableHeaderCell>先攻（客隊）</TableHeaderCell>
                  <TableHeaderCell>後攻（主隊）</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((row, i) => (
                  <TableRow key={i}>
                    <TableCell>
                      <TextInput
                        label={`第 ${i + 1} 列場次`}
                        isLabelHidden
                        size="sm"
                        value={row.matchNo}
                        onChange={(value) => updateRow(i, { matchNo: value })}
                        width="100%"
                      />
                    </TableCell>
                    <TableCell>
                      <DateInput
                        label={`第 ${i + 1} 列日期`}
                        isLabelHidden
                        size="sm"
                        format="system_date"
                        value={row.gameDate}
                        onChange={(value) => updateRow(i, { gameDate: value })}
                        width="100%"
                      />
                    </TableCell>
                    <TableCell>
                      <TimeInput
                        label={`第 ${i + 1} 列時間`}
                        isLabelHidden
                        size="sm"
                        hourFormat="24h"
                        value={row.startTime}
                        onChange={(value) => updateRow(i, { startTime: value })}
                        width="100%"
                      />
                    </TableCell>
                    <TableCell>
                      <TextInput
                        label={`第 ${i + 1} 列場地`}
                        isLabelHidden
                        size="sm"
                        value={row.venue}
                        onChange={(value) => updateRow(i, { venue: value })}
                        width="100%"
                      />
                    </TableCell>
                    <TableCell>
                      <Selector
                        label={`第 ${i + 1} 列先攻（客隊）`}
                        isLabelHidden
                        size="sm"
                        placeholder="請選擇"
                        value={row.awayTeamId ? String(row.awayTeamId) : undefined}
                        onChange={(v) => updateRow(i, { awayTeamId: v ? Number(v) : "" })}
                        options={teamOptions}
                        width="100%"
                      />
                    </TableCell>
                    <TableCell>
                      <Selector
                        label={`第 ${i + 1} 列後攻（主隊）`}
                        isLabelHidden
                        size="sm"
                        placeholder="請選擇"
                        value={row.homeTeamId ? String(row.homeTeamId) : undefined}
                        onChange={(v) => updateRow(i, { homeTeamId: v ? Number(v) : "" })}
                        options={teamOptions}
                        width="100%"
                      />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <div className="flex flex-wrap items-center gap-3">
              <Button
                type="button"
                variant="secondary"
                label="+ 新增一列"
                onClick={() => setRows((prev) => [...prev, emptyRow()])}
              />
              <Button
                type="submit"
                variant="primary"
                label={manualSubmitting ? "建立中…" : "全部建立"}
                isLoading={manualSubmitting}
              />
            </div>
            <FormError message={manualError} />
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
              onClick={() => downloadScheduleTemplate(currentSeason.id)}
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
                    <TableCell>{e.field}</TableCell>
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
    </div>
  );
}
