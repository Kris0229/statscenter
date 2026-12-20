import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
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
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { fetchSeasons, fetchStandings, fetchTeams, setTeamDivision } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { StandingsGroup, StandingsTeamRow } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { useMe } from "@/hooks/useMe";

function fmtPct(v: number | null): string {
  if (v === null) return "—";
  return v.toFixed(3).replace(/^0/, "");
}

function fmtGB(v: number | null): string {
  if (v === null) return "—";
  return v === 0 ? "0" : v.toFixed(1);
}

export function StandingsPage() {
  const [seasonId, setSeasonId] = useState<number | undefined>(undefined);
  const [showDivisionEditor, setShowDivisionEditor] = useState(false);

  const meQuery = useMe();
  const isAdmin = meQuery.data?.role === "admin";

  const seasonsQuery = useQuery({ queryKey: ["seasons"], queryFn: fetchSeasons });
  const effectiveSeasonId = seasonId ?? seasonsQuery.data?.find((s) => s.is_current)?.id;

  const standingsQuery = useQuery({
    queryKey: ["standings", effectiveSeasonId],
    queryFn: () => fetchStandings(effectiveSeasonId),
    enabled: effectiveSeasonId !== undefined,
  });

  const seasonOptions = [
    { value: "current", label: "目前賽季" },
    ...(seasonsQuery.data ?? []).map((s) => ({ value: String(s.id), label: s.name })),
  ];

  return (
    <div>
      <PageHeader title="戰績排名" description="各球隊勝負戰績；和局不列入勝率計算" />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Selector
          label="賽季"
          isLabelHidden
          value={seasonId !== undefined ? String(seasonId) : "current"}
          onChange={(v) => setSeasonId(v === "current" ? undefined : Number(v))}
          options={seasonOptions}
          width={220}
        />

        {isAdmin && (
          <Button
            type="button"
            variant="secondary"
            label={showDivisionEditor ? "關閉分組設定" : "分組設定"}
            onClick={() => setShowDivisionEditor((v) => !v)}
          />
        )}
      </div>

      {isAdmin && showDivisionEditor && effectiveSeasonId !== undefined && (
        <DivisionEditor seasonId={effectiveSeasonId} standings={standingsQuery.data} />
      )}

      {standingsQuery.isLoading ? (
        <LoadingBlock rows={6} />
      ) : !standingsQuery.data || standingsQuery.data.groups.every((g) => g.teams.length === 0) ? (
        <EmptyState message="目前沒有已完賽的比賽，尚無戰績資料。" />
      ) : (
        <div className="grid gap-6">
          {standingsQuery.data.groups.map((group) => (
            <StandingsTable
              key={group.division ?? "__all__"}
              group={group}
              showDivisionLabel={standingsQuery.data!.grouped}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function StandingsTable({
  group,
  showDivisionLabel,
}: {
  group: StandingsGroup;
  showDivisionLabel: boolean;
}) {
  return (
    <Card padding={0}>
      {showDivisionLabel && (
        <div className="border-b border-border px-4 py-3">
          <Heading level={2}>{group.division ?? "未分組"}</Heading>
        </div>
      )}
      <Table hasHover density="compact">
        <TableHeader>
          <TableRow isHeaderRow>
            <TableHeaderCell className="whitespace-nowrap text-center">名次</TableHeaderCell>
            <TableHeaderCell className="sticky left-0 z-10 whitespace-nowrap bg-card md:static">
              球隊
            </TableHeaderCell>
            <TableHeaderCell className="whitespace-nowrap text-center">勝</TableHeaderCell>
            <TableHeaderCell className="whitespace-nowrap text-center">敗</TableHeaderCell>
            <TableHeaderCell className="whitespace-nowrap text-center">和</TableHeaderCell>
            <TableHeaderCell className="whitespace-nowrap text-center">勝率</TableHeaderCell>
            <TableHeaderCell className="whitespace-nowrap text-center">勝差</TableHeaderCell>
            <TableHeaderCell className="hidden whitespace-nowrap text-center md:table-cell">
              得分
            </TableHeaderCell>
            <TableHeaderCell className="hidden whitespace-nowrap text-center md:table-cell">
              失分
            </TableHeaderCell>
          </TableRow>
        </TableHeader>
        <TableBody>
          {group.teams.map((row: StandingsTeamRow) => (
            <TableRow key={row.team_id}>
              <TableCell className="stat-figure whitespace-nowrap text-center">{row.rank}</TableCell>
              <TableCell className="sticky left-0 z-10 whitespace-nowrap bg-card md:static">
                <Text weight="medium">{row.team_name}</Text>
              </TableCell>
              <TableCell className="stat-figure whitespace-nowrap text-center">{row.wins}</TableCell>
              <TableCell className="stat-figure whitespace-nowrap text-center">{row.losses}</TableCell>
              <TableCell className="stat-figure whitespace-nowrap text-center">{row.ties}</TableCell>
              <TableCell className="stat-figure whitespace-nowrap text-center">
                {fmtPct(row.win_pct)}
              </TableCell>
              <TableCell className="stat-figure whitespace-nowrap text-center">
                {fmtGB(row.games_back)}
              </TableCell>
              <TableCell className="stat-figure hidden whitespace-nowrap text-center md:table-cell">
                {row.runs_for}
              </TableCell>
              <TableCell className="stat-figure hidden whitespace-nowrap text-center md:table-cell">
                {row.runs_against}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Card>
  );
}

function DivisionEditor({
  seasonId,
  standings,
}: {
  seasonId: number;
  standings: { groups: StandingsGroup[] } | undefined;
}) {
  const queryClient = useQueryClient();
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });
  const [drafts, setDrafts] = useState<Record<number, string>>({});
  const [savingId, setSavingId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);

  const divisionByTeamId = new Map<number, string>();
  standings?.groups.forEach((g) => {
    if (g.division !== null) g.teams.forEach((t) => divisionByTeamId.set(t.team_id, g.division as string));
  });

  async function handleSave(teamId: number) {
    setSavingId(teamId);
    setError(null);
    try {
      const value = drafts[teamId] ?? divisionByTeamId.get(teamId) ?? "";
      await setTeamDivision(teamId, seasonId, value.trim() === "" ? null : value.trim());
      queryClient.invalidateQueries({ queryKey: ["standings", seasonId] });
    } catch (err) {
      setError(apiErrorMessage(err, "設定分組失敗"));
    } finally {
      setSavingId(null);
    }
  }

  return (
    <Card className="mb-4">
      <div className="grid gap-3">
        <Heading level={2}>分組設定</Heading>
        {teamsQuery.isLoading ? (
          <LoadingBlock rows={3} />
        ) : (
          teamsQuery.data?.map((team) => {
            const current = divisionByTeamId.get(team.id) ?? "";
            const draft = drafts[team.id] ?? current;
            return (
              <div key={team.id} className="flex flex-wrap items-center gap-2">
                <div className="min-w-32">
                  <Text weight="medium">{team.name}</Text>
                </div>
                <TextInput
                  label={`${team.name} 分組`}
                  isLabelHidden
                  value={draft}
                  placeholder="未分組（留空）"
                  onChange={(value) => setDrafts((prev) => ({ ...prev, [team.id]: value }))}
                  width={160}
                />
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  label={savingId === team.id ? "儲存中…" : "儲存"}
                  onClick={() => handleSave(team.id)}
                  isLoading={savingId === team.id}
                  isDisabled={draft === current}
                />
              </div>
            );
          })
        )}
        <FormError message={error} />
      </div>
    </Card>
  );
}
