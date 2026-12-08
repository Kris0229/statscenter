import { Card } from "@astryxdesign/core/Card";
import { Link } from "@astryxdesign/core/Link";
import { Selector } from "@astryxdesign/core/Selector";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { fetchPublicReports } from "@/api/public";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { RouterLink } from "@/components/RouterLink";
import { usePublicLeagueContext } from "./PublicLayout";

export function PublicReportsPage() {
  const { slug, league } = usePublicLeagueContext();
  const [seasonId, setSeasonId] = useState<number | undefined>(undefined);

  const reportsQuery = useQuery({
    queryKey: ["public", "reports", slug, seasonId],
    queryFn: () => fetchPublicReports(slug, seasonId),
  });

  const reports = reportsQuery.data ?? [];
  const basePath = `/p/${encodeURIComponent(slug)}`;
  const seasonOptions = [
    { value: "all", label: "全部賽季" },
    ...league.seasons.map((s) => ({ value: String(s.id), label: s.name })),
  ];

  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Heading level={1}>賽後戰報</Heading>
        {league.seasons.length > 0 && (
          <Selector
            label="篩選賽季"
            isLabelHidden
            placeholder="全部賽季"
            value={seasonId !== undefined ? String(seasonId) : "all"}
            onChange={(v) => setSeasonId(v === "all" ? undefined : Number(v))}
            options={seasonOptions}
            width={180}
          />
        )}
      </div>

      {reportsQuery.isLoading ? (
        <LoadingBlock rows={4} />
      ) : reports.length === 0 ? (
        <EmptyState message="目前尚無已發布的賽後戰報。" />
      ) : (
        <div className="grid gap-3">
          {reports.map((report) => (
            <Card key={report.id}>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0 grid gap-1">
                  <Link
                    as={RouterLink}
                    href={`${basePath}/reports/${report.id}`}
                    weight="semibold"
                  >
                    {report.title}
                  </Link>
                  <Text as="p" type="supporting">
                    {report.away_team_name} {report.away_score} – {report.home_score}{" "}
                    {report.home_team_name}
                  </Text>
                </div>
                <Text type="supporting" size="sm">
                  比賽日期：{report.game_date}
                </Text>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
