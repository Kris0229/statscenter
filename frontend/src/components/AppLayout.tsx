import { useState } from "react";
import { Avatar } from "@astryxdesign/core/Avatar";
import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import {
  DropdownMenu,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
} from "@astryxdesign/core/DropdownMenu";
import { TopNav, TopNavHeading, TopNavItem } from "@astryxdesign/core/TopNav";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Eye, KeyRound, LogOut } from "lucide-react";
import { matchPath, Outlet, useLocation, useNavigate } from "react-router-dom";

import { fetchLeagues, getToken, tokenRole } from "@/api/client";
import { useAuth } from "@/auth/AuthContext";
import { endViewLeague, startViewLeague, useViewLeague } from "@/auth/viewLeague";
import type { ViewLeague } from "@/auth/viewLeague";
import { useMe } from "@/hooks/useMe";
import { LeagueSwitcher } from "@/components/LeagueSwitcher";
import { OfflineBanner } from "@/components/OfflineBanner";
import { RouterLink } from "@/components/RouterLink";
import { LifeAdminNavItem } from "@/life/admin/LifeAdminNavItem";
import { LifeNavItem } from "@/life/LifeNavItem";
import { homePathFor, roleLabel } from "@/lib/roles";

/** Switching league (or the super_admin's viewed league) clears the query
 * cache, but `queryClient.clear()` doesn't make already-mounted observers
 * refetch. Changing the key remounts the whole shell (header `useMe()` and the
 * current page), so everything refetches for the new league. */
export function AppLayout() {
  const [leagueEpoch, setLeagueEpoch] = useState(0);
  const viewLeague = useViewLeague();
  return (
    <AppShell
      key={`${leagueEpoch}:${viewLeague?.id ?? ""}`}
      viewLeague={viewLeague}
      onLeagueSwitched={() => setLeagueEpoch((n) => n + 1)}
    />
  );
}

/** A header nav link, selected like react-router's NavLink (prefix match). */
function NavItem({ to, label }: { to: string; label: string }) {
  const { pathname } = useLocation();
  return (
    <TopNavItem
      as={RouterLink}
      href={to}
      label={label}
      isSelected={matchPath({ path: to, end: false }, pathname) !== null}
    />
  );
}

/** super_admin's 「查看聯盟」 picker (SPEC §3.7). */
function ViewLeagueMenu({ viewLeague, onPick }: { viewLeague: ViewLeague | null; onPick: (l: ViewLeague) => void }) {
  const leaguesQuery = useQuery({ queryKey: ["admin", "leagues"], queryFn: fetchLeagues });
  const leagues = leaguesQuery.data ?? [];
  return (
    <DropdownMenu button={{ label: "查看聯盟", variant: "ghost", size: "sm" }} alignment="start">
      {leagues.length > 0 ? (
        <DropdownMenuRadioGroup
          label="查看聯盟"
          value={viewLeague ? String(viewLeague.id) : undefined}
          onChange={(value) => {
            const league = leagues.find((l) => String(l.id) === value);
            if (league) onPick({ id: league.id, name: league.name });
          }}
        >
          {leagues.map((league) => (
            <DropdownMenuRadioItem key={league.id} value={String(league.id)} label={league.name} />
          ))}
        </DropdownMenuRadioGroup>
      ) : (
        <DropdownMenuItem label={leaguesQuery.isPending ? "載入中…" : "尚無聯盟"} isDisabled />
      )}
    </DropdownMenu>
  );
}

function AppShell({
  viewLeague,
  onLeagueSwitched,
}: {
  viewLeague: ViewLeague | null;
  onLeagueSwitched: () => void;
}) {
  const { isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const meQuery = useMe();
  const me = meQuery.data;

  const role = me?.role;
  const effectiveRole = role ?? tokenRole(getToken());
  const isSuperAdmin = effectiveRole === "super_admin";
  // A super_admin with a viewed league browses the league pages read-only.
  const viewing = isSuperAdmin && viewLeague !== null;
  const brandHref = homePathFor(effectiveRole, viewing);

  async function handleLogout() {
    if (viewLeague) endViewLeague(queryClient);
    await logout();
    navigate("/login");
  }

  function handlePickViewLeague(league: ViewLeague) {
    if (league.id === viewLeague?.id) return;
    startViewLeague(league, queryClient);
    navigate("/games");
  }

  function handleEndView() {
    endViewLeague(queryClient);
    navigate("/admin/leagues");
  }

  const navItems = isAuthenticated && role && (
    <>
      {(!isSuperAdmin || viewing) && (
        <>
          <NavItem to="/games" label="比賽" />
          <NavItem to="/leaderboards" label="排行榜" />
          <NavItem to="/standings" label="戰績排名" />
          <NavItem to="/teams" label="球隊" />
          {role === "power" && <NavItem to="/my-team" label="我的球隊" />}
          {role === "admin" && <NavItem to="/schedule" label="賽程管理" />}
          {!isSuperAdmin && <LifeNavItem />}
          {role === "admin" && <LifeAdminNavItem />}
        </>
      )}
      {isSuperAdmin && (
        <>
          <NavItem to="/admin/leagues" label="聯盟管理" />
          <ViewLeagueMenu viewLeague={viewing ? viewLeague : null} onPick={handlePickViewLeague} />
        </>
      )}
    </>
  );

  const userMenu = isAuthenticated && (
    <DropdownMenu
      button={{
        label: me?.display_name ?? "使用者選單",
        variant: "ghost",
        icon: <Avatar name={me?.display_name ?? ""} size="sm" tooltip={false} />,
        isIconOnly: true,
      }}
      hasChevron={false}
      placement="below"
      alignment="end"
      menuWidth={220}
      header={
        <div className="flex flex-col px-3 py-2">
          <span className="font-medium">{me?.display_name}</span>
          <span className="text-xs text-secondary">
            {role ? roleLabel(role) : ""}
            {me?.league_name ? ` · ${me.league_name}` : ""}
          </span>
        </div>
      }
    >
      {me && (
        <LeagueSwitcher
          memberships={me.memberships ?? []}
          activeLeagueId={me.league_id}
          onSwitched={onLeagueSwitched}
        />
      )}
      <DropdownMenuItem
        label="修改密碼"
        icon={<KeyRound className="size-4" />}
        onClick={() => navigate("/account/password")}
      />
      <DropdownMenuItem
        label="登出"
        variant="destructive"
        icon={<LogOut className="size-4" />}
        onClick={() => void handleLogout()}
      />
    </DropdownMenu>
  );

  return (
    <div className="min-h-screen bg-body">
      <OfflineBanner />
      <div className="no-print sticky top-0 z-40">
        <header className="border-b border-border bg-surface shadow-sm">
          <TopNav
            label="主選單"
            heading={
              <TopNavHeading
                as={RouterLink}
                heading="棒壘聯盟成績管理系統"
                headingHref={brandHref}
                subheading={(isAuthenticated && me?.league_name) || undefined}
              />
            }
            startContent={navItems || undefined}
            endContent={userMenu || undefined}
          />
        </header>
        {viewing && viewLeague && (
          <div role="status">
            <Banner
              status="info"
              container="section"
              icon={<Eye className="size-4" />}
              title={`唯讀檢視：${viewLeague.name}`}
              endContent={<Button label="結束檢視" size="sm" onClick={handleEndView} />}
            />
          </div>
        )}
      </div>
      <main className="p-6">
        <Outlet />
      </main>
    </div>
  );
}
