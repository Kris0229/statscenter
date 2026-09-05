import { LogOut } from "lucide-react";
import { Link, NavLink, Outlet, useNavigate } from "react-router-dom";

import { useAuth } from "@/auth/AuthContext";
import { useMe } from "@/hooks/useMe";
import { OfflineBanner } from "@/components/OfflineBanner";
import { Avatar, AvatarFallback } from "@/components/ui/avatar";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";

const ROLE_LABELS: Record<string, string> = {
  super_admin: "系統管理員",
  admin: "管理員",
  power: "進階使用者",
  user: "一般使用者",
};

function navLinkClassName({ isActive }: { isActive: boolean }) {
  return cn(
    "border-b-2 px-1 py-1 text-sm font-medium transition-colors",
    isActive
      ? "border-amber text-amber"
      : "border-transparent text-stage-text/70 hover:text-stage-text",
  );
}

function initials(name: string) {
  return name.trim().slice(0, 2).toUpperCase();
}

export function AppLayout() {
  const { isAuthenticated, logout } = useAuth();
  const navigate = useNavigate();
  const meQuery = useMe();

  function handleLogout() {
    logout();
    navigate("/login");
  }

  const role = meQuery.data?.role;

  return (
    <div className="min-h-screen bg-background">
      <OfflineBanner />
      <header className="no-print sticky top-0 z-40 flex items-center justify-between gap-4 bg-stage px-6 py-3 text-stage-text shadow-sm">
        <nav className="flex items-center gap-6">
          <Link to="/games" className="font-condensed text-lg font-bold tracking-tight text-stage-text">
            棒壘聯盟成績管理系統
          </Link>
          {isAuthenticated && meQuery.data?.league_name && (
            <span className="hidden text-sm text-stage-text/60 sm:inline">
              {meQuery.data.league_name}
            </span>
          )}
          {isAuthenticated && role && role !== "super_admin" && (
            <div className="flex items-center gap-5">
              <NavLink to="/games" className={navLinkClassName}>
                比賽
              </NavLink>
              <NavLink to="/leaderboards" className={navLinkClassName}>
                排行榜
              </NavLink>
              <NavLink to="/standings" className={navLinkClassName}>
                戰績排名
              </NavLink>
              <NavLink to="/teams" className={navLinkClassName}>
                球隊
              </NavLink>
              {role === "power" && (
                <NavLink to="/my-team" className={navLinkClassName}>
                  我的球隊
                </NavLink>
              )}
              <NavLink to="/schedule" className={navLinkClassName}>
                賽程管理
              </NavLink>
            </div>
          )}
          {isAuthenticated && role === "super_admin" && (
            <NavLink to="/admin/leagues" className={navLinkClassName}>
              聯盟管理
            </NavLink>
          )}
        </nav>
        {isAuthenticated && (
          <DropdownMenu>
            <DropdownMenuTrigger className="rounded-full outline-none ring-offset-stage focus-visible:ring-2 focus-visible:ring-amber/60">
              <Avatar>
                <AvatarFallback className="bg-amber/20 text-amber">
                  {meQuery.data ? initials(meQuery.data.display_name) : "…"}
                </AvatarFallback>
              </Avatar>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              <DropdownMenuLabel className="flex flex-col">
                <span className="font-medium">{meQuery.data?.display_name}</span>
                <span className="text-xs font-normal text-muted-foreground">
                  {role ? (ROLE_LABELS[role] ?? role) : ""}
                  {meQuery.data?.league_name ? ` · ${meQuery.data.league_name}` : ""}
                </span>
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem variant="destructive" onClick={handleLogout}>
                <LogOut />
                登出
              </DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        )}
      </header>
      <main className="p-6">
        <Outlet />
      </main>
    </div>
  );
}
