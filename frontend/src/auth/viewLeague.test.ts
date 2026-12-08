import { QueryClient } from "@tanstack/react-query";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/** A JWT-shaped token; only the payload's `role` claim matters to the client. */
function fakeToken(role: string): string {
  const payload = btoa(JSON.stringify({ sub: "1", role, type: "access" }))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`;
}

function calledPath(fetchMock: ReturnType<typeof vi.fn>, n = 0): string {
  const url = new URL(fetchMock.mock.calls[n][0] as string);
  return `${url.pathname.replace(/^\/api\/v1/, "")}${url.search}`;
}

describe("super_admin view mode in the API client", () => {
  let fetchMock: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    vi.resetModules();
    localStorage.clear();
    sessionStorage.clear();
    fetchMock = vi.fn(() =>
      Promise.resolve(new Response("{}", { status: 200, headers: { "Content-Type": "application/json" } })),
    );
    vi.stubGlobal("fetch", fetchMock);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  async function setup(role: string, viewLeagueId: number | null) {
    localStorage.setItem("sc_access_token", fakeToken(role));
    if (viewLeagueId !== null) {
      sessionStorage.setItem("viewLeagueId", String(viewLeagueId));
      sessionStorage.setItem("viewLeagueName", "甲聯盟");
    }
    return import("@/api/client");
  }

  it("adds league_id to GET requests, also when the URL already has a query", async () => {
    const client = await setup("super_admin", 7);

    await client.fetchGames();
    await client.fetchStandings(3);
    await client.fetchBattingLeaderboard({ season_id: 3, team_id: 5 });

    expect(calledPath(fetchMock, 0)).toBe("/games?league_id=7");
    expect(calledPath(fetchMock, 1)).toBe("/standings?season_id=3&league_id=7");
    const leaderboard = new URL(fetchMock.mock.calls[2][0] as string);
    expect(leaderboard.pathname).toBe("/api/v1/leaderboards/batting");
    expect(leaderboard.searchParams.get("season_id")).toBe("3");
    expect(leaderboard.searchParams.get("team_id")).toBe("5");
    expect(leaderboard.searchParams.getAll("league_id")).toEqual(["7"]);
  });

  it("adds league_id to file downloads (GET), e.g. the leaderboard Excel export", async () => {
    // jsdom has no blob URLs or real navigation; this test only cares about the request.
    Object.assign(URL, { createObjectURL: vi.fn(() => "blob:x"), revokeObjectURL: vi.fn() });
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    const client = await setup("super_admin", 7);

    await client.downloadLeaderboardsExport({ season_id: 3 });

    expect(calledPath(fetchMock)).toMatch(/^\/exports\/.*season_id=3.*&league_id=7$/);
  });

  it("does not add league_id to POST / PUT / PATCH / DELETE", async () => {
    const client = await setup("super_admin", 7);

    await client.createTeam({ name: "x" });
    await client.patchGame(1, { venue: "x" });
    await client.putInnings(2, [], 0);
    await client.deleteMedia(3);

    const methods = fetchMock.mock.calls.map((c) => (c[1] as RequestInit).method);
    expect(methods).toEqual(["POST", "PATCH", "PUT", "DELETE"]);
    for (let i = 0; i < 4; i++) {
      expect(calledPath(fetchMock, i)).not.toContain("league_id");
    }
  });

  it.each(["admin", "power", "user"])("never adds league_id for %s, even with a stored viewLeagueId", async (role) => {
    const client = await setup(role, 7);

    await client.fetchGames();
    await client.fetchStandings(3);

    expect(calledPath(fetchMock, 0)).toBe("/games");
    expect(calledPath(fetchMock, 1)).toBe("/standings?season_id=3");
  });

  it("leaves GET requests alone for super_admin outside view mode", async () => {
    const client = await setup("super_admin", null);

    await client.fetchGames();

    expect(calledPath(fetchMock)).toBe("/games");
  });

  it("start/end view: stores the league, clears the query cache and the SW API cache", async () => {
    const postMessage = vi.fn();
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { controller: { postMessage } },
    });
    const { startViewLeague, endViewLeague, getViewLeagueId } = await import("@/auth/viewLeague");
    const queryClient = new QueryClient();
    const clearSpy = vi.spyOn(queryClient, "clear");

    startViewLeague({ id: 9, name: "乙聯盟" }, queryClient);
    expect(getViewLeagueId()).toBe(9);
    expect(sessionStorage.getItem("viewLeagueName")).toBe("乙聯盟");
    expect(clearSpy).toHaveBeenCalledTimes(1);
    expect(postMessage).toHaveBeenCalledWith("CLEAR_API_CACHE");

    endViewLeague(queryClient);
    expect(getViewLeagueId()).toBeNull();
    expect(clearSpy).toHaveBeenCalledTimes(2);
    expect(postMessage).toHaveBeenCalledTimes(2);
  });
});
