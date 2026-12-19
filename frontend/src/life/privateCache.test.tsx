import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { DropdownMenu } from "@astryxdesign/core/DropdownMenu";

import { AuthProvider, useAuth } from "@/auth/AuthContext";
import { LeagueSwitcher } from "@/components/LeagueSwitcher";
import { RequireAuth } from "@/components/RequireAuth";

import { LIFE_ME_QUERY_KEY, clearLifeData } from "./lifeCache";
import { rerollKeyFor } from "./rerollKey";

// 切換聯盟、登出、換帳號時清掉前端記憶體裡的 life 資料（BL07 驗收 8；規格 §17.1 P01）。

const LIFE_DATA = { enabled: true, binding: { state: "bound" }, player: { id: 7, name: "測試球員甲" } };

function seededClient() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  queryClient.setQueryData(LIFE_ME_QUERY_KEY, LIFE_DATA);
  queryClient.setQueryData(["life", "characters", 12], { id: 12 });
  queryClient.setQueryData(["teams"], [{ id: 1 }]);
  return queryClient;
}

function token(role = "user") {
  const payload = btoa(JSON.stringify({ role })).replace(/=+$/, "");
  return `x.${payload}.y`;
}

type AuthApi = ReturnType<typeof useAuth>;
const captured: { api: AuthApi | null } = { api: null };
function Capture({ onAuth }: { onAuth: (api: AuthApi) => void }) {
  const auth = useAuth();
  useEffect(() => onAuth(auth), [auth, onAuth]);
  return null;
}
const keep = (api: AuthApi) => {
  captured.api = api;
};

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  captured.api = null;
});
afterEach(() => vi.unstubAllGlobals());

describe("清除私人的 life 資料", () => {
  it("clearLifeData：只清 life 底下的資料與暫存的重擲鍵，其他快取不動", () => {
    const queryClient = seededClient();
    rerollKeyFor(12);
    clearLifeData(queryClient);
    expect(queryClient.getQueryData(LIFE_ME_QUERY_KEY)).toBeUndefined();
    expect(queryClient.getQueryData(["life", "characters", 12])).toBeUndefined();
    expect(queryClient.getQueryData(["teams"])).toEqual([{ id: 1 }]);
    expect(sessionStorage.length).toBe(0);
  });

  it("登出時清掉", async () => {
    localStorage.setItem("sc_access_token", token());
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, { status: 204 })));
    const queryClient = seededClient();
    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <Capture onAuth={keep} />
        </AuthProvider>
      </QueryClientProvider>,
    );
    await act(async () => {
      await captured.api!.logout();
    });
    expect(queryClient.getQueryData(LIFE_ME_QUERY_KEY)).toBeUndefined();
  });

  it("換帳號（重新登入）時清掉", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify({ access_token: token(), token_type: "bearer" }), { status: 200 })),
    );
    const queryClient = seededClient();
    render(
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <Capture onAuth={keep} />
        </AuthProvider>
      </QueryClientProvider>,
    );
    await act(async () => {
      await captured.api!.login("other@life.test", "pw");
    });
    expect(queryClient.getQueryData(LIFE_ME_QUERY_KEY)).toBeUndefined();
  });

  it("401（登入過期）：清掉並導回登入頁", async () => {
    localStorage.setItem("sc_access_token", token());
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ detail: "x" }), { status: 401 })));
    const queryClient = seededClient();
    const { fetchLifeMe } = await import("@/api/life");
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/life/create"]}>
          <AuthProvider>
            <Routes>
              <Route path="/login" element={<p>登入頁</p>} />
              <Route
                path="/life/create"
                element={
                  <RequireAuth>
                    <button type="button" onClick={() => void fetchLifeMe().catch(() => undefined)}>
                      讀取
                    </button>
                  </RequireAuth>
                }
              />
            </Routes>
          </AuthProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "讀取" }));
    expect(await screen.findByText("登入頁")).toBeInTheDocument();
    await waitFor(() => expect(queryClient.getQueryData(LIFE_ME_QUERY_KEY)).toBeUndefined());
  });

  it("切換聯盟時清掉", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () =>
        new Response(JSON.stringify({ access_token: token(), token_type: "bearer", active_league_id: 2, memberships: [] }), {
          status: 200,
        }),
      ),
    );
    const queryClient = seededClient();
    rerollKeyFor(12);
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={["/life/create"]}>
          <Routes>
            <Route
              path="/life/create"
              element={
                <DropdownMenu button={{ label: "選單" }}>
                  <LeagueSwitcher
                    memberships={[
                      { league_id: 1, league_name: "甲聯盟", role: "user" },
                      { league_id: 2, league_name: "乙聯盟", role: "user" },
                    ]}
                    activeLeagueId={1}
                    onSwitched={() => undefined}
                  />
                </DropdownMenu>
              }
            />
            <Route path="/games" element={<p>比賽頁</p>} />
          </Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "選單" }));
    fireEvent.click(screen.getByRole("menuitemradio", { name: /乙聯盟/ }));
    expect(await screen.findByText("比賽頁")).toBeInTheDocument();
    expect(queryClient.getQueryData(LIFE_ME_QUERY_KEY)).toBeUndefined();
    expect(sessionStorage.length).toBe(0);
  });
});
