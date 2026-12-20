import { Card } from "@astryxdesign/core/Card";
import { CheckboxInput } from "@astryxdesign/core/CheckboxInput";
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
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQuery } from "@tanstack/react-query";
import { ArrowDown, ArrowUp } from "lucide-react";
import { useState } from "react";

import {
  fetchPublicBattingLeaderboard,
  fetchPublicPitchingLeaderboard,
  fetchPublicStandings,
} from "@/api/public";
import type {
  PublicBattingLeaderboardRow,
  PublicPitchingLeaderboardRow,
  PublicStandingsGroup,
} from "@/api/public";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { usePublicLeagueContext } from "./PublicLayout";

type Mode = "batting" | "pitching";

function fmtRate(v: number | null, decimals: number): string {
  if (v === null || v === undefined) return "—";
  if (decimals === 3) {
    const s = v.toFixed(3);
    return v < 1 && v >= 0 ? s.replace(/^0/, "") : s;
  }
  return v.toFixed(decimals);
}

function fmtPct(v: number | null): string {
  if (v === null) return "—";
  return v.toFixed(3).replace(/^0/, "");
}

function fmtGB(v: number | null): string {
  if (v === null) return "—";
  return v === 0 ? "0" : v.toFixed(1);
}

interface ColumnDef<T> {
  key: string;
  label: string;
  render: (row: T) => React.ReactNode;
}

const BATTING_COLUMNS: ColumnDef<PublicBattingLeaderboardRow>[] = [
  { key: "g", label: "出賽", render: (r) => r.g },
  { key: "pa", label: "打席", render: (r) => r.pa },
  { key: "ab", label: "打數", render: (r) => r.ab },
  { key: "h", label: "安打", render: (r) => r.h },
  { key: "hr", label: "全壘打", render: (r) => r.hr },
  { key: "rbi", label: "打點", render: (r) => r.rbi },
  { key: "sb", label: "盜壘", render: (r) => r.sb },
  { key: "avg", label: "打擊率", render: (r) => fmtRate(r.avg, 3) },
  { key: "obp", label: "上壘率", render: (r) => fmtRate(r.obp, 3) },
  { key: "slg", label: "長打率", render: (r) => fmtRate(r.slg, 3) },
  { key: "ops", label: "OPS", render: (r) => fmtRate(r.ops, 3) },
];

const PITCHING_COLUMNS: ColumnDef<PublicPitchingLeaderboardRow>[] = [
  { key: "g", label: "出賽", render: (r) => r.g },
  { key: "w", label: "勝", render: (r) => r.w },
  { key: "l", label: "敗", render: (r) => r.l },
  { key: "sho", label: "完封", render: (r) => r.sho },
  { key: "so", label: "奪三振", render: (r) => r.so },
  { key: "bb", label: "四壞", render: (r) => r.bb },
  { key: "era", label: "防禦率", render: (r) => fmtRate(r.era, 2) },
  { key: "whip", label: "WHIP", render: (r) => fmtRate(r.whip, 2) },
  { key: "oppavg", label: "被打擊率", render: (r) => fmtRate(r.oppavg, 3) },
];

export function PublicLeaguePage() {
  const { slug, league } = usePublicLeagueContext();
  const [seasonId, setSeasonId] = useState<number | undefined>(undefined);
  const [mode, setMode] = useState<Mode>("batting");
  const [qualified, setQualified] = useState(true);
  const [sort, setSort] = useState("hr");
  const [order, setOrder] = useState<"asc" | "desc">("desc");

  const defaultSeasonId = league.seasons.find((s) => s.is_current)?.id ?? league.seasons[0]?.id;
  const effectiveSeasonId = seasonId ?? defaultSeasonId;

  const standingsQuery = useQuery({
    queryKey: ["public", "standings", slug, effectiveSeasonId],
    queryFn: () => fetchPublicStandings(slug, effectiveSeasonId),
    enabled: effectiveSeasonId !== undefined,
  });

  const lbQueryParams = {
    season_id: effectiveSeasonId,
    sort,
    order,
    qualified,
    limit: 50,
  };

  const battingQuery = useQuery({
    queryKey: ["public", "batting", slug, lbQueryParams],
    queryFn: () => fetchPublicBattingLeaderboard(slug, lbQueryParams),
    enabled: mode === "batting" && effectiveSeasonId !== undefined,
  });

  const pitchingQuery = useQuery({
    queryKey: ["public", "pitching", slug, lbQueryParams],
    queryFn: () => fetchPublicPitchingLeaderboard(slug, lbQueryParams),
    enabled: mode === "pitching" && effectiveSeasonId !== undefined,
  });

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
      setOrder(key === "era" || key === "whip" || key === "oppavg" ? "asc" : "desc");
    }
  }

  if (league.seasons.length === 0) {
    return <EmptyState message="目前尚未建立賽季資料。" />;
  }

  const lbRows = (mode === "batting" ? battingQuery.data : pitchingQuery.data) ?? [];
  const lbLoading = mode === "batting" ? battingQuery.isLoading : pitchingQuery.isLoading;
  const seasonOptions = league.seasons.map((s) => ({
    value: String(s.id),
    label: `${s.name}${s.is_current ? "（本季）" : ""}`,
  }));

  return (
    <div className="grid min-w-0 gap-8">
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-3">
        <Heading level={1}>戰績與排行榜</Heading>
        <Selector
          label="選擇賽季"
          isLabelHidden
          placeholder="選擇賽季"
          value={effectiveSeasonId !== undefined ? String(effectiveSeasonId) : undefined}
          onChange={(v) => setSeasonId(Number(v))}
          options={seasonOptions}
          width={260}
        />
      </div>

      <section aria-labelledby="public-standings-heading" className="min-w-0">
        <div className="mb-3">
          <Heading id="public-standings-heading" level={2}>
            戰績排名
          </Heading>
        </div>
        {standingsQuery.isLoading ? (
          <LoadingBlock rows={4} />
        ) : !standingsQuery.data || standingsQuery.data.groups.every((g) => g.teams.length === 0) ? (
          <EmptyState message="目前沒有已完賽的比賽，尚無戰績資料。" />
        ) : (
          <div className="grid min-w-0 gap-4">
            {standingsQuery.data.groups.map((group) => (
              <PublicStandingsTable
                key={group.division ?? "__all__"}
                group={group}
                showDivisionLabel={standingsQuery.data!.grouped}
              />
            ))}
          </div>
        )}
      </section>

      <section aria-labelledby="public-leaderboards-heading" className="min-w-0">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <Heading id="public-leaderboards-heading" level={2}>
            個人排行榜
          </Heading>
          <div className="flex flex-wrap items-center gap-3">
            <SegmentedControl
              label="排行類型"
              value={mode}
              onChange={(v) => switchMode(v as Mode)}
            >
              <SegmentedControlItem value="batting" label="打擊" />
              <SegmentedControlItem value="pitching" label="投球" />
            </SegmentedControl>
            <CheckboxInput
              label="僅顯示達標球員"
              value={qualified}
              onChange={(checked) => setQualified(checked)}
            />
          </div>
        </div>

        {lbLoading ? (
          <LoadingBlock rows={6} />
        ) : lbRows.length === 0 ? (
          <EmptyState message="目前尚無符合條件的排行資料。" />
        ) : (
          <Card padding={0} className="min-w-0">
            <Table hasHover density="compact">
              <TableHeader>
                <TableRow isHeaderRow>
                  <TableHeaderCell className="whitespace-nowrap text-center">名次</TableHeaderCell>
                  <TableHeaderCell className="whitespace-nowrap">球員</TableHeaderCell>
                  <TableHeaderCell className="whitespace-nowrap">球隊</TableHeaderCell>
                  {(mode === "batting" ? BATTING_COLUMNS : PITCHING_COLUMNS).map((col) => (
                    <TableHeaderCell
                      key={col.key}
                      aria-sort={
                        sort === col.key ? (order === "asc" ? "ascending" : "descending") : "none"
                      }
                      className="whitespace-nowrap text-center"
                    >
                      <button
                        type="button"
                        onClick={() => handleSort(col.key)}
                        className="inline-flex cursor-pointer items-center gap-0.5"
                      >
                        <Text
                          size="sm"
                          weight={sort === col.key ? "semibold" : "medium"}
                          color={sort === col.key ? "accent" : "secondary"}
                        >
                          {col.label}
                        </Text>
                        {sort === col.key &&
                          (order === "asc" ? (
                            <ArrowUp className="size-3.5" />
                          ) : (
                            <ArrowDown className="size-3.5" />
                          ))}
                      </button>
                    </TableHeaderCell>
                  ))}
                </TableRow>
              </TableHeader>
              <TableBody>
                {mode === "batting"
                  ? (lbRows as PublicBattingLeaderboardRow[]).map((row, i) => (
                      <TableRow key={`${row.player_name}-${row.team_name}-${i}`}>
                        <TableCell className="stat-figure text-center">{row.rank}</TableCell>
                        <TableCell className="whitespace-nowrap">
                          <Text weight="medium">{row.player_name}</Text>
                        </TableCell>
                        <TableCell className="whitespace-nowrap">
                          <Text type="supporting">{row.team_name}</Text>
                        </TableCell>
                        {BATTING_COLUMNS.map((col) => (
                          <TableCell key={col.key} className="stat-figure text-center">
                            {col.render(row)}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))
                  : (lbRows as PublicPitchingLeaderboardRow[]).map((row, i) => (
                      <TableRow key={`${row.player_name}-${row.team_name}-${i}`}>
                        <TableCell className="stat-figure text-center">{row.rank}</TableCell>
                        <TableCell className="whitespace-nowrap">
                          <Text weight="medium">{row.player_name}</Text>
                        </TableCell>
                        <TableCell className="whitespace-nowrap">
                          <Text type="supporting">{row.team_name}</Text>
                        </TableCell>
                        {PITCHING_COLUMNS.map((col) => (
                          <TableCell key={col.key} className="stat-figure text-center">
                            {col.render(row)}
                          </TableCell>
                        ))}
                      </TableRow>
                    ))}
              </TableBody>
            </Table>
          </Card>
        )}
      </section>
    </div>
  );
}

function PublicStandingsTable({
  group,
  showDivisionLabel,
}: {
  group: PublicStandingsGroup;
  showDivisionLabel: boolean;
}) {
  return (
    <Card padding={0} className="min-w-0">
      {showDivisionLabel && (
        <div className="border-b border-border px-4 py-3">
          <Heading level={3}>{group.division ?? "未分組"}</Heading>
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
          {group.teams.map((row) => (
            <TableRow key={row.team_name}>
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
