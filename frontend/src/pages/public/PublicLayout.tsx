import { useQuery } from "@tanstack/react-query";
import { useEffect } from "react";
import { Badge } from "@astryxdesign/core/Badge";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TopNav, TopNavHeading, TopNavItem } from "@astryxdesign/core/TopNav";
import { Outlet, matchPath, useLocation, useOutletContext, useParams } from "react-router-dom";

import { PublicApiError, fetchPublicLeague } from "@/api/public";
import type { PublicLeague } from "@/api/public";
import { LoadingBlock } from "@/components/Loading";
import { RouterLink } from "@/components/RouterLink";

export interface PublicLeagueOutletContext {
  slug: string;
  league: PublicLeague;
}

export function usePublicLeagueContext(): PublicLeagueOutletContext {
  return useOutletContext<PublicLeagueOutletContext>();
}

export function PublicLayout() {
  const { slug = "" } = useParams<{ slug: string }>();
  const { pathname } = useLocation();

  // SPEC §6.4 / Q3: prevent search engines from indexing public league pages.
  useEffect(() => {
    const meta = document.createElement("meta");
    meta.name = "robots";
    meta.content = "noindex";
    meta.setAttribute("data-public-noindex", "true");
    document.head.appendChild(meta);
    return () => {
      meta.remove();
    };
  }, []);

  const leagueQuery = useQuery({
    queryKey: ["public", "league", slug],
    queryFn: () => fetchPublicLeague(slug),
    enabled: slug.length > 0,
    retry: false,
  });

  if (leagueQuery.isLoading) {
    return (
      <div className="min-h-screen bg-body px-4 py-10">
        <div className="mx-auto max-w-5xl">
          <LoadingBlock rows={4} />
        </div>
      </div>
    );
  }

  if (leagueQuery.isError || !leagueQuery.data) {
    const isNotFound = leagueQuery.error instanceof PublicApiError && leagueQuery.error.status === 404;
    return (
      <div className="min-h-screen bg-body px-4 py-16">
        <div className="mx-auto max-w-md">
          <Card>
            <div className="py-6 text-center">
              <Heading level={1}>{isNotFound ? "此聯盟未開放公開頁面" : "無法載入聯盟資料"}</Heading>
              <Text as="p" type="supporting" className="mt-2">
                {isNotFound
                  ? "連結可能有誤，或系統管理員尚未開放這個聯盟的公開檢視。"
                  : "請稍後重新整理再試。"}
              </Text>
            </div>
          </Card>
        </div>
      </div>
    );
  }

  const league = leagueQuery.data;
  const sportLabel = league.sport === "softball" ? "壘球" : "棒球";
  const basePath = `/p/${encodeURIComponent(slug)}`;

  return (
    <div className="min-h-screen bg-body text-primary">
      <header className="border-b border-border bg-card">
        <div className="mx-auto max-w-5xl">
          <TopNav
            label="公開頁面導覽"
            heading={
              <TopNavHeading
                heading={league.name}
                headerEndContent={<Badge variant="neutral" label={sportLabel} />}
              />
            }
            startContent={
              <>
                <TopNavItem
                  as={RouterLink}
                  href={basePath}
                  label="戰績與排行"
                  isSelected={matchPath({ path: basePath, end: true }, pathname) !== null}
                />
                <TopNavItem
                  as={RouterLink}
                  href={`${basePath}/reports`}
                  label="賽後戰報"
                  isSelected={matchPath({ path: `${basePath}/reports`, end: false }, pathname) !== null}
                />
              </>
            }
          />
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <Outlet context={{ slug, league } satisfies PublicLeagueOutletContext} />
      </main>
    </div>
  );
}
