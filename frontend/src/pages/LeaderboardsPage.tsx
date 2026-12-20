import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
import { Link } from "@astryxdesign/core/Link";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Selector } from "@astryxdesign/core/Selector";
import {
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHeaderCell,
  TableRow,
} from "@astryxdesign/core/Table";
import { Text } from "@astryxdesign/core/Text";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp, Download } from "lucide-react";
import { useMemo, useState } from "react";

import {
  downloadLeaderboardsExport,
  fetchBattingLeaderboard,
  fetchPitchingLeaderboard,
  fetchSeasons,
  fetchTeams,
} from "@/api/client";
import type { BattingLeaderboardRow, PitchingLeaderboardRow } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";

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

const LOWER_IS_BETTER_SORT_KEYS = new Set(["era", "whip", "oppavg"]);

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

  function handleMobileSortChange(key: string) {
    setSort(key);
    setOrder(LOWER_IS_BETTER_SORT_KEYS.has(key) ? "asc" : "desc");
  }

  const columns = mode === "batting" ? BATTING_COLUMNS : PITCHING_COLUMNS;
  const rows = (mode === "batting" ? battingQuery.data : pitchingQuery.data) ?? [];
  const isLoading = mode === "batting" ? battingQuery.isLoading : pitchingQuery.isLoading;
  const hasUnqualified = rows.some((r) => !r.qualified);

  const seasonOptions = [
    { value: "current", label: "目前賽季" },
    ...(seasonsQuery.data ?? []).map((s) => ({ value: String(s.id), label: s.name })),
  ];
  const teamOptions = [
    { value: "all", label: "全部球隊" },
    ...(teamsQuery.data ?? []).map((t) => ({ value: String(t.id), label: t.name })),
  ];

  return (
    <div>
      <PageHeader
        title="排行榜"
        description="全聯盟打擊與投手成績排行"
        action={
          <Button
            type="button"
            variant="secondary"
            icon={<Download className="size-4" />}
            label="匯出 Excel"
            onClick={() => downloadLeaderboardsExport({ season_id: effectiveSeasonId, team_id: teamId })}
            isDisabled={effectiveSeasonId === undefined}
          />
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-3">
        <SegmentedControl
          label="排行類型"
          value={mode}
          onChange={(v) => switchMode(v as Mode)}
        >
          <SegmentedControlItem value="batting" label="打擊排行" />
          <SegmentedControlItem value="pitching" label="投手排行" />
        </SegmentedControl>

        <Selector
          label="賽季"
          isLabelHidden
          value={seasonId !== undefined ? String(seasonId) : "current"}
          onChange={(v) => setSeasonId(v === "current" ? undefined : Number(v))}
          options={seasonOptions}
          width={160}
        />

        <Selector
          label="球隊"
          isLabelHidden
          value={teamId !== undefined ? String(teamId) : "all"}
          onChange={(v) => setTeamId(v === "all" ? undefined : Number(v))}
          options={teamOptions}
          width={160}
        />

        <CheckboxInput
          label="僅顯示達規定門檻"
          value={qualified}
          onChange={(checked) => setQualified(checked)}
        />

        <div className="flex items-center gap-2 md:hidden">
          <label
            htmlFor="mobile-leaderboard-sort"
            className="text-sm font-medium text-ink-secondary"
          >
            排序項目
          </label>
          <select
            id="mobile-leaderboard-sort"
            aria-label="排序項目"
            value={sort}
            onChange={(e) => handleMobileSortChange(e.target.value)}
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-sm text-ink"
          >
            {columns
              .filter((col) => col.sortable)
              .map((col) => (
                <option key={col.key} value={col.key}>
                  {col.label}
                </option>
              ))}
          </select>
        </div>
      </div>

      <Card padding={0}>
        {isLoading ? (
          <div className="p-4">
            <LoadingBlock rows={6} />
          </div>
        ) : rows.length === 0 ? (
          <div className="p-6">
            <EmptyState message="目前沒有符合條件的排行資料。" />
          </div>
        ) : (
          <Table hasHover>
            <TableHeader>
              <TableRow isHeaderRow>
                <TableHeaderCell className="text-center">名次</TableHeaderCell>
                <TableHeaderCell>球員</TableHeaderCell>
                <TableHeaderCell>球隊</TableHeaderCell>
                {columns.map((col) => (
                  <TableHeaderCell
                    key={col.key}
                    aria-sort={
                      sort === col.key ? (order === "asc" ? "ascending" : "descending") : "none"
                    }
                    className={col.key !== sort ? "hidden text-center md:table-cell" : "text-center"}
                  >
                    {col.sortable ? (
                      <button
                        type="button"
                        onClick={() => handleSort(col.key)}
                        className="inline-flex cursor-pointer items-center gap-1"
                      >
                        <Text
                          size="sm"
                          weight={sort === col.key ? "semibold" : "medium"}
                          color={sort === col.key ? "accent" : "secondary"}
                        >
                          {col.label}
                        </Text>
                        {sort === col.key &&
                          (order === "asc" ? <ArrowUp className="size-3" /> : <ArrowDown className="size-3" />)}
                      </button>
                    ) : (
                      col.label
                    )}
                  </TableHeaderCell>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {rows.map((row) => (
                <TableRow
                  key={`${row.player_id}-${row.team_id}`}
                  className={!row.qualified ? "opacity-55" : undefined}
                >
                  <TableCell className="stat-figure text-center">{row.rank}</TableCell>
                  <TableCell>
                    <Link as={RouterLink} href={`/players/${row.player_id}`} weight="medium">
                      {row.player_name}
                    </Link>
                    {!row.qualified && (
                      <Text as="span" type="supporting" size="sm" className="ml-1">
                        （未達門檻）
                      </Text>
                    )}
                  </TableCell>
                  <TableCell>
                    <Text type="supporting">{teamNameById.get(row.team_id) ?? ""}</Text>
                  </TableCell>
                  {columns.map((col) => (
                    <TableCell
                      key={col.key}
                      className={
                        col.key !== sort
                          ? "stat-figure hidden text-center md:table-cell"
                          : "stat-figure text-center"
                      }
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
          <div className="border-t border-border px-4 py-2">
            <Text as="p" type="supporting" size="sm">
              淡化列為未達本賽季規定打席／局數門檻的球員。
            </Text>
          </div>
        )}
      </Card>
    </div>
  );
}
