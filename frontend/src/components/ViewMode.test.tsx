import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";
import { AuthProvider } from "@/auth/AuthContext";
import { MediaWall } from "@/components/MediaWall";

function fakeToken(role: string): string {
  const payload = btoa(JSON.stringify({ sub: "1", role, type: "access" })).replace(/=+$/, "");
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`;
}

const LEAGUES = [
  { id: 1, name: "甲聯盟", slug: "a", sport: "baseball", logo_url: null, status: "active", created_at: "" },
  { id: 2, name: "乙聯盟", slug: "b", sport: "baseball", logo_url: null, status: "active", created_at: "" },
];

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

let role = "super_admin";

function fakeApi(rawUrl: string) {
  const url = new URL(rawUrl);
  const path = url.pathname.replace(/^\/api\/v1/, "");
  const leagueId = url.searchParams.get("league_id");
  if (path === "/me") {
    const leagueScoped = role !== "super_admin";
    return json({
      id: 1, email: "x@example.test", display_name: "Kris", role, status: "active",
      league_id: leagueScoped ? 1 : null, league_name: leagueScoped ? "甲聯盟" : null,
      memberships: leagueScoped ? [{ league_id: 1, league_name: "甲聯盟", role }] : [],
    });
  }
  if (path === "/admin/leagues") return json(LEAGUES);
  if (/^\/admin\/leagues\/\d+\/admins$/.test(path)) return json([]);
  if (path === "/teams") return json([]);
  if (path === "/media") {
    // Uploaded by the current user (id 1), so the uploader's delete rule applies too.
    return json([{
      id: 9, game_id: 5, player_id: null, uploader_id: 1, type: "link",
      url: "https://example.test/x", status: "active", created_at: "",
    }]);
  }
  if (path === "/games") {
    // Like the API: super_admin must name the league explicitly.
    if (role === "super_admin" && leagueId === null) return json({ detail: "league_id required" }, 422);
    return json([{
      id: 5, season_id: 1, game_date: "2026-04-01", start_time: null, venue: null, game_type: "regular",
      home_team_id: 1, away_team_id: 2, status: "final", data_version: 1, ended_early: false,
      end_reason: null, mvp_roster_id: null, reopen_reason: null, code: `G-league-${leagueId ?? 1}`,
      finalized_at: null,
    }]);
  }
  return json({ detail: "not found", code: "not_found" }, 404);
}

function LocationProbe() {
  return <span data-testid="location">{useLocation().pathname}</span>;
}

function renderApp(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <App />
          <LocationProbe />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

const location = () => screen.getByTestId("location").textContent;

beforeAll(() => {
  window.HTMLElement.prototype.hasPointerCapture = vi.fn();
  window.HTMLElement.prototype.releasePointerCapture = vi.fn();
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
});

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve(fakeApi(url))));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("super_admin read-only league view", () => {
  beforeEach(() => {
    role = "super_admin";
    localStorage.setItem("sc_access_token", fakeToken("super_admin"));
    sessionStorage.setItem("viewLeagueId", "2");
    sessionStorage.setItem("viewLeagueName", "乙聯盟");
  });

  it("shows the read-only banner, the league nav and no write controls", async () => {
    renderApp("/games");

    expect(await screen.findByText("唯讀檢視：乙聯盟")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "結束檢視" })).toBeInTheDocument();
    expect(await screen.findByText("G-league-2")).toBeInTheDocument();
    for (const link of ["比賽", "排行榜", "戰績排名", "球隊", "聯盟管理"]) {
      expect(screen.getByRole("link", { name: link })).toBeInTheDocument();
    }
    expect(screen.queryByRole("link", { name: "賽程管理" })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "我的球隊" })).not.toBeInTheDocument();
    expect(screen.queryByText("+ 新增比賽")).not.toBeInTheDocument();
    expect(screen.queryByText("計分")).not.toBeInTheDocument();
  });

  it.each(["/games/new", "/games/5/score-entry", "/schedule", "/my-team"])(
    "redirects %s to /games",
    async (path) => {
      renderApp(path);
      await waitFor(() => expect(location()).toBe("/games"));
      expect(await screen.findByText("G-league-2")).toBeInTheDocument();
    },
  );

  it("ending the view clears it and returns to league management", async () => {
    renderApp("/games");
    fireEvent.click(await screen.findByRole("button", { name: "結束檢視" }));

    await waitFor(() => expect(location()).toBe("/admin/leagues"));
    expect(screen.queryByText(/唯讀檢視/)).not.toBeInTheDocument();
    expect(sessionStorage.getItem("viewLeagueId")).toBeNull();
    expect(screen.queryByRole("link", { name: "比賽" })).not.toBeInTheDocument();
  });

  it("the 查看 button on league management starts viewing that league", async () => {
    sessionStorage.clear();
    renderApp("/admin/leagues");
    expect(screen.queryByText(/唯讀檢視/)).not.toBeInTheDocument();

    const viewButtons = await screen.findAllByRole("button", { name: "查看" });
    fireEvent.click(viewButtons[0]);

    expect(await screen.findByText("唯讀檢視：甲聯盟")).toBeInTheDocument();
    expect(location()).toBe("/games");
    expect(sessionStorage.getItem("viewLeagueId")).toBe("1");
    expect(await screen.findByText("G-league-1")).toBeInTheDocument();
  });
});

describe("admin-only controls are hidden for other roles", () => {
  it.each(["user", "power"])("%s sees no add-game, score-entry, add-team or schedule controls", async (r) => {
    role = r;
    localStorage.setItem("sc_access_token", fakeToken(r));
    renderApp("/games");

    expect(await screen.findByText("G-league-1")).toBeInTheDocument();
    expect(screen.queryByText("+ 新增比賽")).not.toBeInTheDocument();
    expect(screen.queryByText("計分")).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "賽程管理" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "球隊" }));
    expect(await screen.findByText("尚無球隊。")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "新增球隊" })).not.toBeInTheDocument();
  });

  it("admin still sees them", async () => {
    role = "admin";
    localStorage.setItem("sc_access_token", fakeToken("admin"));
    renderApp("/games");

    expect(await screen.findByText("+ 新增比賽")).toBeInTheDocument();
    expect(screen.getByText("計分")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "賽程管理" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("link", { name: "球隊" }));
    expect(await screen.findByRole("button", { name: "新增球隊" })).toBeInTheDocument();
  });
});

describe("MediaWall write controls", () => {
  function renderMediaWall() {
    render(
      <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
        <AuthProvider>
          <MediaWall gameId={5} />
        </AuthProvider>
      </QueryClientProvider>,
    );
  }

  it("super_admin's read-only view shows the media but no upload, add or delete", async () => {
    role = "super_admin";
    localStorage.setItem("sc_access_token", fakeToken("super_admin"));
    sessionStorage.setItem("viewLeagueId", "2");
    sessionStorage.setItem("viewLeagueName", "乙聯盟");
    renderMediaWall();

    expect(await screen.findByText("連結")).toBeInTheDocument();
    // Before /me arrives the role is unknown; wait until it is (the 「隱藏」
    // admin control and these write controls all depend on it).
    await waitFor(() => expect(screen.queryByText("上傳照片")).not.toBeInTheDocument());
    expect(screen.queryByRole("button", { name: "新增" })).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText("https://...")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "刪除" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "隱藏" })).not.toBeInTheDocument();
  });

  it("a league member still gets upload, add and delete-own", async () => {
    role = "user";
    localStorage.setItem("sc_access_token", fakeToken("user"));
    renderMediaWall();

    expect(await screen.findByRole("button", { name: "刪除" })).toBeInTheDocument();
    expect(screen.getByText("上傳照片")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "新增" })).toBeInTheDocument();
  });
});
