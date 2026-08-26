import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";

import { fetchPlayerDetail, fetchPlayerStats, fetchTeam } from "@/api/client";
import { PageHeader } from "@/components/PageHeader";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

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
        description={teamQuery.data ? `${teamQuery.data.name} · ${TITLE_LABELS[player.title] ?? player.title}` : undefined}
        action={<span className="jersey-badge">{player.number}</span>}
      />

      <div className="mb-6 grid gap-4 sm:grid-cols-2">
        {hasBatting && (
          <div className="stage-panel p-5">
            <p className="mb-3 text-xs tracking-wide text-stage-text/70">生涯打擊三圍</p>
            <div className="grid grid-cols-3 gap-3 text-center">
              <div>
                <div className="stage-figure text-3xl">{fmtRate(career!.batting.avg, 3)}</div>
                <div className="mt-1 text-[11px] text-stage-text/70">打擊率</div>
              </div>
              <div>
                <div className="stage-figure text-3xl">{fmtRate(career!.batting.obp, 3)}</div>
                <div className="mt-1 text-[11px] text-stage-text/70">上壘率</div>
              </div>
              <div>
                <div className="stage-figure text-3xl">{fmtRate(career!.batting.slg, 3)}</div>
                <div className="mt-1 text-[11px] text-stage-text/70">長打率</div>
              </div>
            </div>
          </div>
        )}
        {hasPitching && (
          <div className="stage-panel p-5">
            <p className="mb-3 text-xs tracking-wide text-stage-text/70">生涯投手成績</p>
            <div className="grid grid-cols-3 gap-3 text-center">
              <div>
                <div className="stage-figure text-3xl">{fmtRate(career!.pitching.era, 2)}</div>
                <div className="mt-1 text-[11px] text-stage-text/70">防禦率</div>
              </div>
              <div>
                <div className="stage-figure text-3xl">{fmtRate(career!.pitching.whip, 2)}</div>
                <div className="mt-1 text-[11px] text-stage-text/70">WHIP</div>
              </div>
              <div>
                <div className="stage-figure text-3xl">{num(career!.pitching, "so")}</div>
                <div className="mt-1 text-[11px] text-stage-text/70">奪三振</div>
              </div>
            </div>
          </div>
        )}
        {!hasBatting && !hasPitching && !statsQuery.isLoading && (
          <div className="sm:col-span-2">
            <EmptyState message="這位球員目前沒有已定稿的比賽成績。" />
          </div>
        )}
      </div>

      <Tabs defaultValue="season">
        <TabsList>
          <TabsTrigger value="season">賽季成績</TabsTrigger>
          <TabsTrigger value="gamelog">逐場記錄</TabsTrigger>
        </TabsList>

        <TabsContent value="season">
          <Card>
            <CardHeader>
              <CardTitle>各賽季成績</CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {statsQuery.isLoading ? (
                <LoadingBlock rows={3} />
              ) : !statsQuery.data?.per_season.length ? (
                <EmptyState message="尚無賽季成績。" />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow className="table-header-row">
                      <TableHead>賽季</TableHead>
                      <TableHead className="hidden text-center md:table-cell">打數</TableHead>
                      <TableHead className="text-center">安打</TableHead>
                      <TableHead className="hidden text-center md:table-cell">全壘打</TableHead>
                      <TableHead className="hidden text-center md:table-cell">打點</TableHead>
                      <TableHead className="text-center">打擊率</TableHead>
                      <TableHead className="text-center">防禦率</TableHead>
                      <TableHead className="hidden text-center md:table-cell">奪三振</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {statsQuery.data.per_season.map((row) => (
                      <TableRow key={row.season_id}>
                        <TableCell>
                          <button
                            type="button"
                            className="hover:underline"
                            onClick={() => setSeasonId(row.season_id)}
                          >
                            {row.season_name}
                          </button>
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
            </CardContent>
          </Card>
        </TabsContent>

        <TabsContent value="gamelog">
          <Card>
            <CardHeader>
              <CardTitle>
                逐場記錄{seasonId ? "（已篩選賽季，點選上方賽季名稱可切換）" : ""}
              </CardTitle>
            </CardHeader>
            <CardContent className="overflow-x-auto">
              {statsQuery.isLoading ? (
                <LoadingBlock rows={4} />
              ) : !statsQuery.data?.gamelog.length ? (
                <EmptyState message="尚無比賽記錄。" />
              ) : (
                <Table>
                  <TableHeader>
                    <TableRow className="table-header-row">
                      <TableHead>日期</TableHead>
                      <TableHead className="hidden text-center md:table-cell">打數</TableHead>
                      <TableHead className="text-center">安打</TableHead>
                      <TableHead className="hidden text-center md:table-cell">全壘打</TableHead>
                      <TableHead className="text-center">打點</TableHead>
                      <TableHead className="hidden text-center md:table-cell">保送</TableHead>
                      <TableHead className="hidden text-center md:table-cell">三振</TableHead>
                      <TableHead />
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
                          <Link
                            to={`/games/${g.game_id}/boxscore`}
                            className="text-sm text-amber-text hover:underline"
                          >
                            Boxscore
                          </Link>
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
            </CardContent>
          </Card>
        </TabsContent>
      </Tabs>
    </div>
  );
}
