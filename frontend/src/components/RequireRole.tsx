import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";

import { getToken, tokenRole } from "@/api/client";
import { useViewLeague } from "@/auth/viewLeague";
import { useMe } from "@/hooks/useMe";
import { LoadingBlock } from "@/components/Loading";

export function RequireRole({ roles, children }: { roles: string[]; children: ReactNode }) {
  const meQuery = useMe();

  if (meQuery.isLoading) return <LoadingBlock />;
  if (!meQuery.data || !roles.includes(meQuery.data.role)) {
    return <Navigate to="/games" replace />;
  }
  return <>{children}</>;
}

/** SPEC §3.7: write-only pages (score entry, new game, schedule, my team) send
 * super_admin back to /games — its view of a league is read-only. */
export function RedirectSuperAdmin({ children }: { children: ReactNode }) {
  const meQuery = useMe();

  if (meQuery.isLoading) return <LoadingBlock />;
  if (meQuery.data?.role === "super_admin") {
    return <Navigate to="/games" replace />;
  }
  return <>{children}</>;
}

/** super_admin belongs to no league: league pages only work while it is
 * viewing one read-only (SPEC §3.7). Without a viewed league, send it to
 * league management instead of a page whose requests would fail. Uses the
 * same token role the API client uses to add `league_id`. */
export function RequireLeagueForSuperAdmin({ children }: { children: ReactNode }) {
  const viewLeague = useViewLeague();
  if (tokenRole(getToken()) === "super_admin" && viewLeague === null) {
    return <Navigate to="/admin/leagues" replace />;
  }
  return <>{children}</>;
}
