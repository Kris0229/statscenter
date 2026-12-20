import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Link } from "@astryxdesign/core/Link";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";

import { fetchGames, fetchSeasons, fetchTeams } from "@/api/client";
import { EmptyState } from "@/components/EmptyState";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { GameStatusBadge } from "@/components/StatusBadge";
import { useMe } from "@/hooks/useMe";

type SeasonSelection = "current" | "all" | number;

export function GamesListPage() {
  const [seasonSelection, setSeasonSelection] = useState<SeasonSelection>("current");
  const seasonsQuery = useQuery({ queryKey: ["seasons"], queryFn: fetchSeasons });
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });

  const seasons = seasonsQuery.data ?? [];
  const defaultSeasonId = seasons.find((s) => s.is_current)?.id ?? seasons[0]?.id;
  const effectiveSeasonId =
    seasonSelection === "all"
      ? undefined
      : seasonSelection === "current"
        ? defaultSeasonId
        : seasonSelection;
  const selectedSeason =
    effectiveSeasonId !== undefined ? seasons.find((s) => s.id === effectiveSeasonId) : undefined;

  // 細節 4：等賽季清單載入（或失敗降級）後再抓比賽，避免先多發一次全部賽季的請求
  const seasonsResolved = seasonsQuery.isSuccess || seasonsQuery.isError;
  const gamesQuery = useQuery({
    queryKey: ["games", effectiveSeasonId ?? "all"],
    queryFn: () =>
      effectiveSeasonId !== undefined ? fetchGames({ season_id: effectiveSeasonId }) : fetchGames(),
    enabled: seasonsResolved,
  });

  const teamNameById = useMemo(() => {
    const map = new Map<number, string>();
    teamsQuery.data?.forEach((t) => map.set(t.id, t.name));
    return map;
  }, [teamsQuery.data]);

  // Only league admins write games; super_admin's league view is read-only.
  const isAdmin = useMe().data?.role === "admin";

  const selectValue =
    seasonSelection === "all"
      ? "all"
      : seasonSelection === "current"
        ? defaultSeasonId !== undefined
          ? String(defaultSeasonId)
          : "all"
        : String(seasonSelection);

  const isLoading = seasonsQuery.isLoading || (seasonsResolved && gamesQuery.isLoading);
  const data = gamesQuery.data;
  const newGameHref =
    effectiveSeasonId !== undefined ? `/games/new?season_id=${effectiveSeasonId}` : "/games/new";
  const emptyMessage = selectedSeason
    ? `「${selectedSeason.name}」目前還沒有比賽。`
    : "目前沒有比賽。";

  return (
    <div>
      <PageHeader
        title="賽程"
        action={
          isAdmin && !isLoading && (
            <Button as={RouterLink} href={newGameHref} variant="primary" label="+ 新增比賽" />
          )
        }
      />
      {seasons.length > 0 && (
        <div className="mb-4 flex flex-wrap items-center gap-2">
          <label htmlFor="games-season-filter" className="text-sm font-medium text-ink-secondary">
            賽季
          </label>
          <select
            id="games-season-filter"
            aria-label="賽季"
            value={selectValue}
            onChange={(e) => {
              const v = e.target.value;
              setSeasonSelection(v === "all" ? "all" : Number(v));
            }}
            className="rounded-md border border-border bg-surface px-3 py-1.5 text-sm text-ink"
          >
            {seasons.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}（{s.year}
                {s.is_current ? "・目前賽季" : ""}）
              </option>
            ))}
            <option value="all">全部賽季</option>
          </select>
        </div>
      )}
      {isLoading && <LoadingBlock />}
      {gamesQuery.isError && <FormError message="無法載入賽程" />}
      {data && data.length === 0 && <EmptyState message={emptyMessage} />}
      {data && data.length > 0 && (
        <Card padding={0}>
          <div className="hidden border-b border-border px-4 py-2.5 text-xs font-medium text-ink-secondary md:grid md:grid-cols-[112px_minmax(0,1fr)_96px_88px_136px] md:items-center md:gap-4">
            <span>日期</span>
            <span>對戰（客 vs 主）</span>
            <span>賽事代碼</span>
            <span>狀態</span>
            <span className="text-right">操作</span>
          </div>
          <ul className="divide-y divide-border">
            {data.map((game) => {
              const awayName = teamNameById.get(game.away_team_id) ?? "—";
              const homeName = teamNameById.get(game.home_team_id) ?? "—";
              const hasScore =
                game.status === "final" && game.away_score != null && game.home_score != null;
              return (
                <li
                  key={game.id}
                  className="grid grid-cols-[1fr_auto] items-center gap-x-2 gap-y-1 px-4 py-3 hover:bg-surface-hover md:grid-cols-[112px_minmax(0,1fr)_96px_88px_136px] md:gap-4"
                >
                  <div className="whitespace-nowrap text-sm text-ink-secondary md:order-1 md:text-ink">
                    {game.game_date}
                  </div>

                  <div className="justify-self-end md:order-4 md:justify-self-start">
                    <GameStatusBadge status={game.status} dataVersion={game.data_version} />
                  </div>

                  <div className="col-span-2 min-w-0 text-sm font-medium text-ink md:order-2 md:col-span-1">
                    <span className="inline-flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
                      <span>{awayName}</span>
                      {hasScore ? (
                        <span className="stat-figure font-semibold">
                          {game.away_score}：{game.home_score}
                        </span>
                      ) : (
                        <span className="font-normal text-ink-muted">vs</span>
                      )}
                      <span>{homeName}</span>
                    </span>
                  </div>

                  <div className="text-xs text-ink-secondary md:order-3 md:text-sm">
                    {game.code ?? "—"}
                  </div>

                  <div className="flex items-center justify-end gap-3 whitespace-nowrap text-sm md:order-5">
                    {isAdmin && (
                      <Link as={RouterLink} href={`/games/${game.id}/score-entry`}>
                        計分
                      </Link>
                    )}
                    <Link as={RouterLink} href={`/games/${game.id}/boxscore`}>
                      比賽紀錄表
                    </Link>
                  </div>
                </li>
              );
            })}
          </ul>
        </Card>
      )}
    </div>
  );
}
