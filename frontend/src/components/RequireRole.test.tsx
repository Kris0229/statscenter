import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";
import { AuthProvider } from "@/auth/AuthContext";

function fakeToken(role: string): string {
  const payload = btoa(JSON.stringify({ sub: "1", role, type: "access" })).replace(/=+$/, "");
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`;
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

let role = "admin";

/** Just enough of the API for routing: /me, login, and the league lists.
 * Like the real API, a super_admin's /games without league_id is a 422. */
function fakeApi(rawUrl: string) {
  const url = new URL(rawUrl);
  const path = url.pathname.replace(/^\/api\/v1/, "");
  if (path === "/auth/login") return json({ access_token: fakeToken(role), token_type: "bearer" });
  if (path === "/me") {
    const leagueScoped = role !== "super_admin";
    return json({
      id: 1, email: "x@example.test", display_name: "Kris", role, status: "active",
      league_id: leagueScoped ? 1 : null, league_name: leagueScoped ? "甲聯盟" : null,
      memberships: leagueScoped ? [{ league_id: 1, league_name: "甲聯盟", role }] : [],
    });
  }
  if (path === "/admin/leagues") return json([]);
  if (path === "/games") {
    if (role === "super_admin" && !url.searchParams.has("league_id")) {
      return json({ detail: "league_id required", code: "invalid_input" }, 422);
    }
    return json([]);
  }
  if (path === "/seasons" || path === "/teams") return json([]);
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

function signIn(r: string) {
  role = r;
  localStorage.setItem("sc_access_token", fakeToken(r));
}

beforeAll(() => {
  window.HTMLElement.prototype.hasPointerCapture = vi.fn();
  window.HTMLElement.prototype.releasePointerCapture = vi.fn();
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
});

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  vi.stubGlobal("fetch", vi.fn((url: string) => Promise.resolve(fakeApi(url))));
  // A desktop-width window, so RequireDesktop never redirects in these tests.
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: true, media: query, onchange: null,
    addEventListener: vi.fn(), removeEventListener: vi.fn(),
    addListener: vi.fn(), removeListener: vi.fn(), dispatchEvent: vi.fn(),
  }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("login lands on a page that fits the role (T33)", () => {
  async function logInAs(r: string) {
    role = r;
    renderApp("/login");
    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "x@example.test" } });
    fireEvent.change(screen.getByLabelText(/^密碼/), { target: { value: "pw" } });
    fireEvent.click(screen.getByRole("button", { name: "登入" }));
  }

  it("super_admin goes to league management, not /games", async () => {
    await logInAs("super_admin");
    await waitFor(() => expect(location()).toBe("/admin/leagues"));
    expect(screen.queryByText("無法載入賽程")).not.toBeInTheDocument();
  });

  it.each(["admin", "power", "user"])("%s goes to /games", async (r) => {
    await logInAs(r);
    await waitFor(() => expect(location()).toBe("/games"));
  });
});

describe("super_admin without a viewed league (T33)", () => {
  it.each(["/games", "/", "/leaderboards", "/standings", "/teams", "/games/5/boxscore", "/schedule"])(
    "%s sends it to league management instead of an error page",
    async (path) => {
      signIn("super_admin");
      renderApp(path);
      await waitFor(() => expect(location()).toBe("/admin/leagues"));
      expect(screen.queryByText("無法載入賽程")).not.toBeInTheDocument();
    },
  );

  it("while viewing a league, /games stays and loads read-only", async () => {
    signIn("super_admin");
    sessionStorage.setItem("viewLeagueId", "1");
    sessionStorage.setItem("viewLeagueName", "甲聯盟");
    renderApp("/games");
    expect(await screen.findByText("唯讀檢視：甲聯盟")).toBeInTheDocument();
    expect(location()).toBe("/games");
  });
});

describe("admin-only write pages (T33)", () => {
  const PAGES = ["/schedule", "/games/new", "/games/5/score-entry"];

  for (const r of ["power", "user"]) {
    it.each(PAGES)(`${r} opening %s is sent back to /games`, async (path) => {
      signIn(r);
      renderApp(path);
      await waitFor(() => expect(location()).toBe("/games"));
    });
  }

  it.each(PAGES)("admin can open %s", async (path) => {
    signIn("admin");
    renderApp(path);
    // /me has loaded (the role guard has decided) once the nav shows.
    expect(await screen.findByRole("link", { name: "賽程管理" })).toBeInTheDocument();
    expect(location()).toBe(path);
  });
});
