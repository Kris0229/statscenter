import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowDown, ArrowUp, Download } from "lucide-react";

import {
  downloadLeaderboardsExport,
  fetchBattingLeaderboard,
  fetchPitchingLeaderboard,
  fetchSeasons,
  fetchTeams,
} from "@/api/client";
import type { BattingLeaderboardRow, PitchingLeaderboardRow } from "@/api/types";
import { PageHeader } from "@/components/PageHeader";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { cn } from "@/lib/utils";

type Mode = "batting" | "pitching";

function fmtRate(v: number | null, decimals: number): string {
  if (v === null || v === undefined) return "—";
  if (decimals === 3) {
    const s = v.toFixed(3);
    return v < 1 && v >= 0 ? s.replace(/^0/, "") : s;
  }
  return v.toFixed(decimals);
}

interface ColumnDef<T> {
  key: string;
  label: string;
  sortable?: boolean;
  render: (row: T) => React.ReactNode;
  align?: "left" | "center";
}

const BATTING_COLUMNS: ColumnDef<BattingLeaderboardRow>[] = [
  { key: "g", label: "出賽", sortable: true, render: (r) => r.g },
  { key: "pa", label: "打席", sortable: true, render: (r) => r.pa },
  { key: "ab", label: "打數", sortable: true, render: (r) => r.ab },
  { key: "h", label: "安打", sortable: true, render: (r) => r.h },
  { key: "hr", label: "全壘打", sortable: true, render: (r) => r.hr },
  { key: "rbi", label: "打點", sortable: true, render: (r) => r.rbi },
  { key: "sb", label: "盜壘", sortable: true, render: (r) => r.sb },
  { key: "avg", label: "打擊率", sortable: true, render: (r) => fmtRate(r.avg, 3) },
  { key: "obp", label: "上壘率", sortable: true, render: (r) => fmtRate(r.obp, 3) },
  { key: "slg", label: "長打率", sortable: true, render: (r) => fmtRate(r.slg, 3) },
  { key: "ops", label: "OPS", sortable: true, render: (r) => fmtRate(r.ops, 3) },
];

const PITCHING_COLUMNS: ColumnDef<PitchingLeaderboardRow>[] = [
  { key: "g", label: "出賽", sortable: true, render: (r) => r.g },
  { key: "w", label: "勝", sortable: true, render: (r) => r.w },
  { key: "l", label: "敗", sortable: true, render: (r) => r.l },
  { key: "sho", label: "完封", sortable: true, render: (r) => r.sho },
  { key: "so", label: "奪三振", sortable: true, render: (r) => r.so },
  { key: "bb", label: "四壞", sortable: true, render: (r) => r.bb },
  { key: "era", label: "防禦率", sortable: true, render: (r) => fmtRate(r.era, 2) },
  { key: "whip", label: "WHIP", sortable: true, render: (r) => fmtRate(r.whip, 2) },
  { key: "oppavg", label: "被打擊率", sortable: true, render: (r) => fmtRate(r.oppavg, 3) },
];

export function LeaderboardsPage() {
  const [mode, setMode] = useState<Mode>("batting");
  const [seasonId, setSeasonId] = useState<number | undefined>(undefined);
  const [teamId, setTeamId] = useState<number | undefined>(undefined);
  const [qualified, setQualified] = useState(true);
  const [sort, setSort] = useState(mode === "batting" ? "hr" : "era");
  const [order, setOrder] = useState<"asc" | "desc">(mode === "batting" ? "desc" : "asc");

  const seasonsQuery = useQuery({ queryKey: ["seasons"], queryFn: fetchSeasons });
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });

  const effectiveSeasonId = seasonId ?? seasonsQuery.data?.find((s) => s.is_current)?.id;

  const query = {
    season_id: effectiveSeasonId,
    team_id: teamId,
    sort,
    order,
    qualified,
    limit: 100,
  };

  const battingQuery = useQuery({
    queryKey: ["leaderboard", "batting", query],
    queryFn: () => fetchBattingLeaderboard(query),
    enabled: mode === "batting" && effectiveSeasonId !== undefined,
  });
  const pitchingQuery = useQuery({
    queryKey: ["leaderboard", "pitching", query],
    queryFn: () => fetchPitchingLeaderboard(query),
    enabled: mode === "pitching" && effectiveSeasonId !== undefined,
  });

  const teamNameById = useMemo(() => {
    const map = new Map<number, string>();
    teamsQuery.data?.forEach((t) => map.set(t.id, t.name));
    return map;
  }, [teamsQuery.data]);

  function switchMode(next: Mode) {
    setMode(next);
    setSort(next === "batting" ? "hr" : "era");
    setOrder(next === "batting" ? "desc" : "asc");
  }

  function handleSort(key: string) {
    if (sort === key) {
      setOrder(order === "asc" ? "desc" : "asc");
    } else {
      setSort(key);
      setOrder("desc");
    }
  }

  const columns = mode === "batting" ? BATTING_COLUMNS : PITCHING_COLUMNS;
  const rows = (mode === "batting" ? battingQuery.data : pitchingQuery.data) ?? [];
  const isLoading = mode === "batting" ? battingQuery.isLoading : pitchingQuery.isLoading;
  const hasUnqualified = rows.some((r) => !r.qualified);

  return (
    <div>
      <PageHeader
        title="排行榜"
        description="全聯盟打擊與投手成績排行"
        action={
          <Button
            type="button"
            variant="outline"
            onClick={() => downloadLeaderboardsExport({ season_id: effectiveSeasonId, team_id: teamId })}
            disabled={effectiveSeasonId === undefined}
          >
            <Download />
            匯出 Excel
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <div className="inline-flex rounded-md border border-border bg-card p-0.5">
          <button
            type="button"
            onClick={() => switchMode("batting")}
            className={cn(
              "rounded-sm px-4 py-1.5 text-sm font-medium transition-colors",
              mode === "batting" ? "bg-amber text-ink-text" : "text-text-dim hover:text-foreground",
            )}
          >
            打擊排行
          </button>
          <button
            type="button"
            onClick={() => switchMode("pitching")}
            className={cn(
              "rounded-sm px-4 py-1.5 text-sm font-medium transition-colors",
              mode === "pitching" ? "bg-amber text-ink-text" : "text-text-dim hover:text-foreground",
            )}
          >
            投手排行
          </button>
        </div>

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

        <Select
          value={teamId !== undefined ? String(teamId) : "all"}
          onValueChange={(v) => setTeamId(v === "all" ? undefined : Number(v))}
        >
          <SelectTrigger className="w-40">
            <SelectValue placeholder="球隊" />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">全部球隊</SelectItem>
            {teamsQuery.data?.map((t) => (
              <SelectItem key={t.id} value={String(t.id)}>
                {t.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        <label className="flex items-center gap-2 text-sm text-text-mid">
          <Checkbox checked={qualified} onCheckedChange={(v) => setQualified(v === true)} />
          僅顯示達規定門檻
        </label>
      </div>

      <Card>
        <CardContent className="overflow-x-auto p-0">
          {isLoading ? (
            <div className="p-4">
              <LoadingBlock rows={6} />
            </div>
          ) : rows.length === 0 ? (
            <div className="p-6">
              <EmptyState message="目前沒有符合條件的排行資料。" />
            </div>
          ) : (
            <Table>
              <TableHeader>
                <TableRow className="table-header-row">
                  <TableHead className="text-center">名次</TableHead>
                  <TableHead>球員</TableHead>
                  <TableHead>球隊</TableHead>
                  {columns.map((col) => (
                    <TableHead
                      key={col.key}
                      role={col.sortable ? "columnheader" : undefined}
                      aria-sort={
                        sort === col.key ? (order === "asc" ? "ascending" : "descending") : "none"
                      }
                      className={cn("text-center", col.key !== sort && "hidden md:table-cell")}
                    >
                      {col.sortable ? (
                        <button
                          type="button"
                          onClick={() => handleSort(col.key)}
                          className={cn(
                            "inline-flex items-center gap-1 font-medium",
                            sort === col.key ? "text-amber-text" : "text-text-mid hover:text-foreground",
                          )}
                        >
                          {col.label}
                          {sort === col.key &&
                            (order === "asc" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}
                        </button>
                      ) : (
                        col.label
                      )}
                    </TableHead>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((row) => (
                  <TableRow
                    key={row.player_id}
                    className={!row.qualified ? "opacity-50" : undefined}
                  >
                    <TableCell className="stat-figure text-center">{row.rank}</TableCell>
                    <TableCell>
                      <Link to={`/players/${row.player_id}`} className="font-medium hover:underline">
                        {row.player_name}
                      </Link>
                      {!row.qualified && (
                        <span className="ml-1 text-xs text-text-faint">(未達門檻)</span>
                      )}
                    </TableCell>
                    <TableCell className="text-text-dim">
                      {teamNameById.get(row.team_id) ?? ""}
                    </TableCell>
                    {columns.map((col) => (
                      <TableCell
                        key={col.key}
                        className={cn("stat-figure text-center", col.key !== sort && "hidden md:table-cell")}
                      >
                        {col.render(row as never)}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
          {hasUnqualified && (
            <p className="border-t border-border px-4 py-2 text-xs text-text-faint">
              淡化列為未達本賽季規定打席／局數門檻的球員。
            </p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
