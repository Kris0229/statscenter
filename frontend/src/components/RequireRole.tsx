import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";

import { getToken, tokenRole } from "@/api/client";
import { useViewLeague } from "@/auth/viewLeague";
import { LoadingBlock } from "@/components/Loading";
import { useMe } from "@/hooks/useMe";
import { homePathFor } from "@/lib/roles";

/** Redirects `/` and unmatched (`*`) routes to the right home page for the
 * current role without flashing `/games` or firing a league-scoped request for
 * super_admin. */
export function HomeRedirect() {
  const viewLeague = useViewLeague();
  const jwtRole = tokenRole(getToken());
  const meQuery = useMe();

  const role = meQuery.data?.role ?? jwtRole;
  if (role === null && meQuery.isLoading) return <LoadingBlock />;
  return <Navigate to={homePathFor(role, viewLeague !== null)} replace />;
}

export function RequireRole({ roles, children }: { roles: string[]; children: ReactNode }) {
  const meQuery = useMe();
  const viewLeague = useViewLeague();

  if (meQuery.isLoading) return <LoadingBlock />;
  if (!meQuery.data || !roles.includes(meQuery.data.role)) {
    return <Navigate to={homePathFor(meQuery.data?.role ?? tokenRole(getToken()), viewLeague !== null)} replace />;
  }
  return <>{children}</>;
}

/** SPEC §3.7: write-only pages (score entry, new game, schedule, my team) send
 * super_admin back to /games while viewing a league, or /admin/leagues otherwise. */
export function RedirectSuperAdmin({ children }: { children: ReactNode }) {
  const meQuery = useMe();
  const viewLeague = useViewLeague();

  if (meQuery.isLoading) return <LoadingBlock />;
  if (meQuery.data?.role === "super_admin") {
    return <Navigate to={homePathFor("super_admin", viewLeague !== null)} replace />;
  }
  return <>{children}</>;
}

/** super_admin belongs to no league: league pages only work while it is
 * viewing one read-only (SPEC §3.7). Without a viewed league, send it to
 * league management instead of a page whose requests would fail. Checks both
 * the JWT role (fast path before child queries fire) and `/me` (handles opaque
 * or refreshed tokens whose role changed). */
export function RequireLeagueForSuperAdmin({ children }: { children: ReactNode }) {
  const viewLeague = useViewLeague();
  const jwtRole = tokenRole(getToken());
  const meQuery = useMe();

  const effectiveRole = meQuery.data?.role ?? jwtRole;
  if (effectiveRole === "super_admin" && viewLeague === null) {
    return <Navigate to="/admin/leagues" replace />;
  }
  if (effectiveRole === null && meQuery.isLoading) {
    return <LoadingBlock />;
  }
  return <>{children}</>;
}
