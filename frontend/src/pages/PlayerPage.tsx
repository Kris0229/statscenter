import { Badge } from "@astryxdesign/core/Badge";
import { Card } from "@astryxdesign/core/Card";
import { Link } from "@astryxdesign/core/Link";
import {
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHeaderCell,
  TableRow,
} from "@astryxdesign/core/Table";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router-dom";

import { fetchPlayerDetail, fetchPlayerStats, fetchTeam } from "@/api/client";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { LifeEntry } from "@/life/LifeEntry";

const TITLE_LABELS: Record<string, string> = {
  manager: "領隊",
  coach: "教練",
  captain: "隊長",
  member: "隊員",
};

function fmtRate(v: unknown, decimals: number): string {
  if (v === null || v === undefined || typeof v !== "number") return "—";
  if (decimals === 3) {
    const s = v.toFixed(3);
    return v < 1 && v >= 0 ? s.replace(/^0/, "") : s;
  }
  return v.toFixed(decimals);
}

function num(row: Record<string, unknown> | null | undefined, key: string): string {
  if (!row) return "—";
  const v = row[key];
  return typeof v === "number" ? String(v) : "—";
}

export function PlayerPage() {
  const { playerId: playerIdParam } = useParams();
  const playerId = Number(playerIdParam);
  const [seasonId, setSeasonId] = useState<number | undefined>(undefined);
  const [activeTab, setActiveTab] = useState<"season" | "gamelog">("season");

  const playerQuery = useQuery({
    queryKey: ["player", playerId],
    queryFn: () => fetchPlayerDetail(playerId),
  });
  const statsQuery = useQuery({
    queryKey: ["player", playerId, "stats", seasonId],
    queryFn: () => fetchPlayerStats(playerId, seasonId),
  });
  const teamQuery = useQuery({
    queryKey: ["team", playerQuery.data?.team_id],
    queryFn: () => fetchTeam(playerQuery.data!.team_id),
    enabled: playerQuery.data !== undefined,
  });

  if (playerQuery.isLoading) return <LoadingBlock />;
  if (!playerQuery.data) return <EmptyState message="找不到球員資料。" />;

  const player = playerQuery.data;
  const career = statsQuery.data?.career;
  const hasBatting = career && typeof career.batting.pa === "number" && (career.batting.pa as number) > 0;
  const hasPitching = career && typeof career.pitching.outs === "number" && (career.pitching.outs as number) > 0;

  return (
    <div className="max-w-4xl">
      <PageHeader
        title={player.name}
        description={
          teamQuery.data ? `${teamQuery.data.name} · ${TITLE_LABELS[player.title] ?? player.title}` : undefined
        }
        action={<Badge label={`#${player.number}`} variant="neutral" />}
      />

      <LifeEntry playerId={player.id} />

      <div className="mb-6 grid gap-4 sm:grid-cols-2">
        {hasBatting && (
          <Card variant="muted" padding={5}>
            <Text as="p" type="supporting" size="sm" className="mb-3">
              生涯打擊三圍
            </Text>
            <div className="grid grid-cols-3 gap-3 text-center">
              <div>
                <div className="stat-figure text-2xl">{fmtRate(career!.batting.avg, 3)}</div>
                <Text as="div" type="supporting" size="sm" className="mt-1">
                  打擊率
                </Text>
              </div>
              <div>
                <div className="stat-figure text-2xl">{fmtRate(career!.batting.obp, 3)}</div>
                <Text as="div" type="supporting" size="sm" className="mt-1">
                  上壘率
                </Text>
              </div>
              <div>
                <div className="stat-figure text-2xl">{fmtRate(career!.batting.slg, 3)}</div>
                <Text as="div" type="supporting" size="sm" className="mt-1">
                  長打率
                </Text>
              </div>
            </div>
          </Card>
        )}
        {hasPitching && (
          <Card variant="muted" padding={5}>
            <Text as="p" type="supporting" size="sm" className="mb-3">
              生涯投手成績
            </Text>
            <div className="grid grid-cols-3 gap-3 text-center">
              <div>
                <div className="stat-figure text-2xl">{fmtRate(career!.pitching.era, 2)}</div>
                <Text as="div" type="supporting" size="sm" className="mt-1">
                  防禦率
                </Text>
              </div>
              <div>
                <div className="stat-figure text-2xl">{fmtRate(career!.pitching.whip, 2)}</div>
                <Text as="div" type="supporting" size="sm" className="mt-1">
                  WHIP
                </Text>
              </div>
              <div>
                <div className="stat-figure text-2xl">{num(career!.pitching, "so")}</div>
                <Text as="div" type="supporting" size="sm" className="mt-1">
                  奪三振
                </Text>
              </div>
            </div>
          </Card>
        )}
        {!hasBatting && !hasPitching && !statsQuery.isLoading && (
          <div className="sm:col-span-2">
            <EmptyState message="這位球員目前沒有已定稿的比賽成績。" />
          </div>
        )}
      </div>

      <div className="grid gap-4">
        <TabList
          role="tablist"
          hasDivider
          value={activeTab}
          onChange={(v) => setActiveTab(v as "season" | "gamelog")}
        >
          <Tab value="season" label="賽季成績" panelId="player-panel-season" />
          <Tab value="gamelog" label="逐場記錄" panelId="player-panel-gamelog" />
        </TabList>

        {activeTab === "season" ? (
          <div id="player-panel-season" role="tabpanel">
            <Card padding={0}>
              <div className="border-b border-border px-4 py-3">
                <Heading level={2}>各賽季成績</Heading>
              </div>
              {statsQuery.isLoading ? (
                <div className="p-4">
                  <LoadingBlock rows={3} />
                </div>
              ) : !statsQuery.data?.per_season.length ? (
                <div className="p-6">
                  <EmptyState message="尚無賽季成績。" />
                </div>
              ) : (
                <Table hasHover>
                  <TableHeader>
                    <TableRow isHeaderRow>
                      <TableHeaderCell>賽季</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">打數</TableHeaderCell>
                      <TableHeaderCell className="text-center">安打</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">全壘打</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">打點</TableHeaderCell>
                      <TableHeaderCell className="text-center">打擊率</TableHeaderCell>
                      <TableHeaderCell className="text-center">防禦率</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">奪三振</TableHeaderCell>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {statsQuery.data.per_season.map((row) => (
                      <TableRow key={row.season_id}>
                        <TableCell>
                          <Link onClick={() => setSeasonId(row.season_id)}>{row.season_name}</Link>
                        </TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(row.batting, "ab")}
                        </TableCell>
                        <TableCell className="stat-figure text-center">{num(row.batting, "h")}</TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(row.batting, "hr")}
                        </TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(row.batting, "rbi")}
                        </TableCell>
                        <TableCell className="stat-figure text-center">
                          {fmtRate(row.batting?.avg, 3)}
                        </TableCell>
                        <TableCell className="stat-figure text-center">
                          {fmtRate(row.pitching?.era, 2)}
                        </TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(row.pitching, "so")}
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </Card>
          </div>
        ) : (
          <div id="player-panel-gamelog" role="tabpanel">
            <Card padding={0}>
              <div className="border-b border-border px-4 py-3">
                <Heading level={2}>
                  逐場記錄{seasonId ? "（已篩選賽季，點選上方賽季名稱可切換）" : ""}
                </Heading>
              </div>
              {statsQuery.isLoading ? (
                <div className="p-4">
                  <LoadingBlock rows={4} />
                </div>
              ) : !statsQuery.data?.gamelog.length ? (
                <div className="p-6">
                  <EmptyState message="尚無比賽記錄。" />
                </div>
              ) : (
                <Table hasHover>
                  <TableHeader>
                    <TableRow isHeaderRow>
                      <TableHeaderCell>日期</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">打數</TableHeaderCell>
                      <TableHeaderCell className="text-center">安打</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">全壘打</TableHeaderCell>
                      <TableHeaderCell className="text-center">打點</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">保送</TableHeaderCell>
                      <TableHeaderCell className="hidden text-center md:table-cell">三振</TableHeaderCell>
                      <TableHeaderCell />
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {statsQuery.data.gamelog.map((g) => (
                      <TableRow key={g.game_id}>
                        <TableCell>{g.game_date}</TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(g.batting, "ab")}
                        </TableCell>
                        <TableCell className="stat-figure text-center">{num(g.batting, "h")}</TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(g.batting, "hr")}
                        </TableCell>
                        <TableCell className="stat-figure text-center">{num(g.batting, "rbi")}</TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(g.batting, "bb")}
                        </TableCell>
                        <TableCell className="stat-figure hidden text-center md:table-cell">
                          {num(g.batting, "so")}
                        </TableCell>
                        <TableCell>
                          <Link as={RouterLink} href={`/games/${g.game_id}/boxscore`} size="sm">
                            Boxscore
                          </Link>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </Card>
          </div>
        )}
      </div>
    </div>
  );
}
