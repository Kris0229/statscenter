import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { ApiError, fetchSeasons, fetchStandings, fetchTeams, setTeamDivision } from "@/api/client";
import type { StandingsGroup, StandingsTeamRow } from "@/api/types";
import { PageHeader } from "@/components/PageHeader";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { FormError } from "@/components/FormStatus";
import { useMe } from "@/hooks/useMe";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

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

  return (
    <div>
      <PageHeader title="戰績排名" description="各球隊勝負戰績；和局不列入勝率計算" />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Select
          value={seasonId !== undefined ? String(seasonId) : "current"}
          onValueChange={(v) => setSeasonId(v === "current" ? undefined : Number(v))}
        >
          <SelectTrigger className="w-40">
            <SelectValue placeholder="賽季" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="current">目前賽季</SelectItem>
            {seasonsQuery.data?.map((s) => (
              <SelectItem key={s.id} value={String(s.id)}>
                {s.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {isAdmin && (
          <Button type="button" variant="outline" onClick={() => setShowDivisionEditor((v) => !v)}>
            {showDivisionEditor ? "關閉分組設定" : "分組設定"}
          </Button>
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
            <StandingsTable key={group.division ?? "__all__"} group={group} showDivisionLabel={standingsQuery.data!.grouped} />
          ))}
        </div>
      )}
    </div>
  );
}

function StandingsTable({ group, showDivisionLabel }: { group: StandingsGroup; showDivisionLabel: boolean }) {
  return (
    <Card>
      {showDivisionLabel && (
        <CardHeader>
          <CardTitle>{group.division ?? "未分組"}</CardTitle>
        </CardHeader>
      )}
      <CardContent className="overflow-x-auto p-0">
        <Table>
          <TableHeader>
            <TableRow className="table-header-row">
              <TableHead className="text-center">名次</TableHead>
              <TableHead>球隊</TableHead>
              <TableHead className="text-center">勝</TableHead>
              <TableHead className="text-center">敗</TableHead>
              <TableHead className="text-center">和</TableHead>
              <TableHead className="text-center">勝率</TableHead>
              <TableHead className="text-center">勝差</TableHead>
              <TableHead className="hidden text-center md:table-cell">得分</TableHead>
              <TableHead className="hidden text-center md:table-cell">失分</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {group.teams.map((row: StandingsTeamRow) => (
              <TableRow key={row.team_id}>
                <TableCell className="stat-figure text-center">{row.rank}</TableCell>
                <TableCell className="font-medium">{row.team_name}</TableCell>
                <TableCell className="stat-figure text-center">{row.wins}</TableCell>
                <TableCell className="stat-figure text-center">{row.losses}</TableCell>
                <TableCell className="stat-figure text-center">{row.ties}</TableCell>
                <TableCell className="stat-figure text-center">{fmtPct(row.win_pct)}</TableCell>
                <TableCell className="stat-figure text-center">{fmtGB(row.games_back)}</TableCell>
                <TableCell className="stat-figure hidden text-center md:table-cell">{row.runs_for}</TableCell>
                <TableCell className="stat-figure hidden text-center md:table-cell">{row.runs_against}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </CardContent>
    </Card>
  );
}

function DivisionEditor({
  seasonId, standings,
}: { seasonId: number; standings: { groups: StandingsGroup[] } | undefined }) {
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
      setError(err instanceof ApiError ? err.message : "設定分組失敗");
    } finally {
      setSavingId(null);
    }
  }

  return (
    <Card className="mb-4">
      <CardHeader>
        <CardTitle>分組設定</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {teamsQuery.isLoading ? (
          <LoadingBlock rows={3} />
        ) : (
          teamsQuery.data?.map((team) => {
            const current = divisionByTeamId.get(team.id) ?? "";
            const draft = drafts[team.id] ?? current;
            return (
              <div key={team.id} className="flex flex-wrap items-center gap-2">
                <span className="min-w-32 font-medium">{team.name}</span>
                <Input
                  value={draft}
                  placeholder="未分組（留空）"
                  onChange={(e) => setDrafts((prev) => ({ ...prev, [team.id]: e.target.value }))}
                  className="w-40"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => handleSave(team.id)}
                  disabled={savingId === team.id || draft === current}
                >
                  {savingId === team.id ? "儲存中…" : "儲存"}
                </Button>
              </div>
            );
          })
        )}
        <FormError message={error} />
      </CardContent>
    </Card>
  );
}
