import { DropdownMenu, DropdownMenuItem } from "@astryxdesign/core/DropdownMenu";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { Toaster } from "sonner";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Membership } from "@/api/types";
import { LeagueSwitcher } from "@/components/LeagueSwitcher";

const TWO_LEAGUES: Membership[] = [
  { league_id: 1, league_name: "甲聯盟", role: "admin" },
  { league_id: 2, league_name: "乙聯盟", role: "user" },
];

const onSwitched = vi.fn();

function renderSwitcher(memberships: Membership[], queryClient = new QueryClient()) {
  render(
    <QueryClientProvider client={queryClient}>
      <Toaster />
      <MemoryRouter initialEntries={["/teams"]}>
        <Routes>
          <Route
            path="/teams"
            element={
              <DropdownMenu button={{ label: "選單" }}>
                <LeagueSwitcher
                  memberships={memberships}
                  activeLeagueId={1}
                  onSwitched={onSwitched}
                />
                <DropdownMenuItem label="登出" />
              </DropdownMenu>
            }
          />
          <Route path="/games" element={<p>比賽頁</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  const trigger = screen.getByRole("button", { name: "選單" });
  fireEvent.click(trigger);
  expect(trigger).toHaveAttribute("aria-expanded", "true");
  return queryClient;
}

describe("LeagueSwitcher", () => {
  const postMessage = vi.fn();
  const fetchMock = vi.fn();

  beforeEach(() => {
    localStorage.clear();
    postMessage.mockReset();
    onSwitched.mockReset();
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { controller: { postMessage } },
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("renders nothing for a single-league account", () => {
    renderSwitcher([TWO_LEAGUES[0]]);
    expect(screen.getByText("登出")).toBeInTheDocument();
    expect(screen.queryByText("切換聯盟")).not.toBeInTheDocument();
    expect(screen.queryByText("甲聯盟")).not.toBeInTheDocument();
  });

  it("lists every league with its role and marks the current one", () => {
    renderSwitcher(TWO_LEAGUES);
    expect(screen.getByText("切換聯盟")).toBeInTheDocument();
    const items = screen.getAllByRole("menuitemradio");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("甲聯盟");
    expect(items[0]).toHaveTextContent("（目前）");
    expect(items[0]).toHaveTextContent("管理員");
    expect(items[0]).toHaveAttribute("aria-checked", "true");
    expect(items[1]).toHaveTextContent("乙聯盟");
    expect(items[1]).not.toHaveTextContent("（目前）");
    expect(items[1]).toHaveTextContent("一般使用者");
    expect(items[1]).toHaveAttribute("aria-checked", "false");
  });

  it("switches league: calls the API, stores the token, clears caches, goes to /games", async () => {
    fetchMock.mockResolvedValue(
      new Response(
        JSON.stringify({
          access_token: "new-access",
          token_type: "bearer",
          active_league_id: 2,
          memberships: TWO_LEAGUES,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      ),
    );
    const queryClient = new QueryClient();
    queryClient.setQueryData(["me"], { league_id: 1 });
    const clearSpy = vi.spyOn(queryClient, "clear");

    renderSwitcher(TWO_LEAGUES, queryClient);
    fireEvent.click(screen.getByRole("menuitemradio", { name: /乙聯盟/ }));

    await waitFor(() => expect(screen.getByText("比賽頁")).toBeInTheDocument());
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toMatch(/\/auth\/switch-league$/);
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(new Headers(init.headers).get("X-Requested-With")).toBe("statscenter");
    expect(JSON.parse(init.body as string)).toEqual({ league_id: 2 });
    expect(localStorage.getItem("sc_access_token")).toBe("new-access");
    expect(clearSpy).toHaveBeenCalled();
    expect(queryClient.getQueryData(["me"])).toBeUndefined();
    expect(postMessage).toHaveBeenCalledWith("CLEAR_API_CACHE");
    expect(onSwitched).toHaveBeenCalledTimes(1);
  });

  it("shows an error toast after the menu has closed when the switch fails", async () => {
    localStorage.setItem("sc_access_token", "old-access");
    fetchMock.mockResolvedValue(
      new Response(JSON.stringify({ detail: "league not found", code: "not_found" }), {
        status: 404,
        headers: { "Content-Type": "application/json" },
      }),
    );
    const queryClient = new QueryClient();
    const clearSpy = vi.spyOn(queryClient, "clear");

    renderSwitcher(TWO_LEAGUES, queryClient);
    fireEvent.click(screen.getByRole("menuitemradio", { name: /乙聯盟/ }));

    expect(await screen.findByText("切換聯盟失敗，請重試")).toBeInTheDocument();
    // The menu has closed; the message is still visible.
    expect(screen.getByRole("button", { name: "選單" })).toHaveAttribute("aria-expanded", "false");
    expect(localStorage.getItem("sc_access_token")).toBe("old-access");
    expect(clearSpy).not.toHaveBeenCalled();
    expect(onSwitched).not.toHaveBeenCalled();
    expect(screen.queryByText("比賽頁")).not.toBeInTheDocument();
  });

  it("selecting the current league does nothing", () => {
    renderSwitcher(TWO_LEAGUES);
    fireEvent.click(screen.getByRole("menuitemradio", { name: /甲聯盟/ }));
    expect(fetchMock).not.toHaveBeenCalled();
    expect(onSwitched).not.toHaveBeenCalled();
  });
});
