import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/auth/AuthContext";
import { AppLayout } from "@/components/AppLayout";
import { GamesListPage } from "@/pages/GamesListPage";

const MEMBERSHIPS = [
  { league_id: 1, league_name: "甲聯盟", role: "admin" },
  { league_id: 2, league_name: "乙聯盟", role: "user" },
];

// The fake API answers per access token, like the real one answers per league.
const BY_TOKEN: Record<string, { leagueId: number; leagueName: string; role: string; gameCode: string }> = {
  "tok-a": { leagueId: 1, leagueName: "甲聯盟", role: "admin", gameCode: "A-001" },
  "tok-b": { leagueId: 2, leagueName: "乙聯盟", role: "user", gameCode: "B-001" },
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

function fakeApi(url: string, init: RequestInit = {}) {
  const token = new Headers(init.headers).get("Authorization")?.replace("Bearer ", "") ?? "";
  const ctx = BY_TOKEN[token];
  if (url.endsWith("/auth/switch-league")) {
    return json({ access_token: "tok-b", token_type: "bearer", active_league_id: 2, memberships: MEMBERSHIPS });
  }
  if (!ctx) return json({ detail: "unauthorized", code: "unauthorized" }, 401);
  if (url.endsWith("/me")) {
    return json({
      id: 1, email: "a@example.test", display_name: "Kris", role: ctx.role,
      league_id: ctx.leagueId, league_name: ctx.leagueName, status: "active", memberships: MEMBERSHIPS,
    });
  }
  if (url.endsWith("/games")) {
    return json([{
      id: ctx.leagueId, season_id: 1, game_date: "2026-04-01", start_time: null, venue: null,
      game_type: "regular", home_team_id: 1, away_team_id: 2, status: "draft", data_version: 0,
      ended_early: false, end_reason: null, mvp_roster_id: null, reopen_reason: null,
      code: ctx.gameCode, finalized_at: null,
    }]);
  }
  return json({ detail: "not found", code: "not_found" }, 404);
}

function openUserMenu() {
  fireEvent.click(screen.getByRole("button", { name: "Kris" }));
  // The popover holds the identity header above the menu itself.
  const menu = screen.getByRole("menu");
  return (menu.closest("[popover]") as HTMLElement | null) ?? menu;
}

describe("AppLayout league switching", () => {
  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("sc_access_token", "tok-a");
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => Promise.resolve(fakeApi(url, init))));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("refetches the header and the mounted /games page for the new league", async () => {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/games"]}>
            <Routes>
              <Route element={<AppLayout />}>
                <Route path="/games" element={<GamesListPage />} />
              </Route>
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );

    // The shell remounts on switch, so always look up the current header.
    const header = () => screen.getByRole("banner", { hidden: true });
    // The user menu's rows stay in the DOM while it is closed; skip them.
    const headerLeague = (name: string) =>
      within(header()).queryAllByText(name).filter((el) => !el.closest('[role="menu"]'));
    await waitFor(() => expect(headerLeague("甲聯盟")).toHaveLength(1));
    expect(await screen.findByText("A-001")).toBeInTheDocument();
    expect(openUserMenu()).toHaveTextContent("管理員 · 甲聯盟");

    fireEvent.click(screen.getByRole("menuitemradio", { name: /乙聯盟/ }));

    // Already on /games: the header and the games list both move to league B.
    await waitFor(() => expect(headerLeague("乙聯盟")).toHaveLength(1));
    expect(await screen.findByText("B-001")).toBeInTheDocument();
    expect(screen.queryByText("A-001")).not.toBeInTheDocument();
    expect(headerLeague("甲聯盟")).toHaveLength(0);

    const menu = openUserMenu();
    expect(menu).toHaveTextContent("一般使用者 · 乙聯盟");
    const current = within(menu).getByRole("menuitemradio", { name: /乙聯盟/ });
    expect(current).toHaveTextContent("（目前）");
    expect(current).toHaveAttribute("aria-checked", "true");
  });
});
