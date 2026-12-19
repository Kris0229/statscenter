import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider, useAuth } from "@/auth/AuthContext";
import { LifeHomePage } from "@/pages/life/LifeHomePage";
import { LifeReportPage } from "@/pages/life/LifeReportPage";

import { LifeNavItem } from "./LifeNavItem";
import { specExampleCard } from "./testing/cardFixtures";
import { FakeLifeServer, milestone } from "./testing/fakeLifeServer";
import { historyItem, readySummary } from "./testing/summaryFixtures";

// BL11b 驗收 9：A 帳號看完換 B 帳號，畫面不會閃過 A 的卡片。
// BL07 審查細節 3：登出後同分頁改登 super_admin，不會發出 GET /life/me。
// 這裡用真的 AuthProvider 與 useMe（不 mock），假 API 依 Authorization 標頭決定是哪個帳號。

const INITIAL = { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 };

function accountServer(opponent: string): FakeLifeServer {
  const server = new FakeLifeServer();
  // 兩個帳號的角色 id 刻意相同（12），快取鍵相同，最容易閃現舊資料。
  server.seed({ status: "active", rolls: [[6, 4, 3, 2, 1]], initial: INITIAL, activatedAt: "2026-04-01T04:00:00Z" });
  server.putCard({ ...specExampleCard(24), opponent: { id: 2, name: opponent } });
  return server;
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

const lifeMeCalls: string[] = [];
let nextLoginToken = "tok-b";

function setup(configure?: (servers: Record<string, FakeLifeServer>) => void, initialPath = "/life") {
  const servers: Record<string, FakeLifeServer> = { "tok-a": accountServer("甲方對手隊"), "tok-b": accountServer("乙方對手隊") };
  configure?.(servers);
  const fetchImpl = async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    const token = new Headers(init.headers).get("Authorization")?.replace("Bearer ", "") ?? "";
    if (url.endsWith("/auth/login")) {
      return new Response(JSON.stringify({ access_token: nextLoginToken, token_type: "bearer" }), { status: 200 });
    }
    if (url.endsWith("/auth/logout")) return new Response(null, { status: 204 });
    if (url.endsWith("/life/me")) lifeMeCalls.push(token);
    if (token === "tok-s") {
      if (url.endsWith("/me")) {
        return new Response(
          JSON.stringify({ id: 9, email: "s@life.test", display_name: "系統管理員", role: "super_admin", league_id: null, league_name: null, status: "active", memberships: [] }),
          { status: 200 },
        );
      }
      return new Response(JSON.stringify({ detail: "forbidden", code: "forbidden" }), { status: 403 });
    }
    const server = servers[token];
    if (!server) return new Response(JSON.stringify({ detail: "unauthorized" }), { status: 401 });
    return server.fetch(input, init);
  };
  vi.stubGlobal("fetch", vi.fn(fetchImpl));
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <Capture onAuth={keep} />
        <MemoryRouter initialEntries={[initialPath]}>
          <nav>
            <LifeNavItem />
          </nav>
          <Routes>
            <Route path="/life" element={<LifeHomePage />} />
            <Route path="/life/seasons/:characterId/report" element={<LifeReportPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  localStorage.setItem("sc_access_token", "tok-a");
  lifeMeCalls.length = 0;
  captured.api = null;
  onlineManager.setOnline(true);
});
afterEach(() => vi.unstubAllGlobals());

describe("換帳號不留下上一個帳號的野球人生資料", () => {
  it("A 看完換 B：畫面從頭到尾不會閃過 A 的卡片", async () => {
    nextLoginToken = "tok-b";
    setup();
    expect((await screen.findAllByText(/甲方對手隊/)).length).toBeGreaterThan(0);

    const seenA: string[] = [];
    const observer = new MutationObserver(() => {
      if (document.body.textContent?.includes("甲方對手隊")) seenA.push(document.body.textContent);
    });
    await act(async () => {
      await captured.api!.logout();
    });
    expect(screen.queryByText(/甲方對手隊/)).not.toBeInTheDocument();
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    await act(async () => {
      await captured.api!.login("b@life.test", "pw");
    });
    expect((await screen.findAllByText(/乙方對手隊/)).length).toBeGreaterThan(0);
    observer.disconnect();
    expect(seenA).toEqual([]);
  });

  it("BL13b：A 的進行中挑戰、里程碑進度不會在換成 B 後閃現", async () => {
    nextLoginToken = "tok-b";
    setup((servers) => {
      servers["tok-a"].challenge.current = {
        choice_id: 1, target_code: "strikeout", status: "personal_goal_only", reason_code: "unreliable_game_time",
        selected_at: "2026-04-05T08:00:00Z", effective_after: "2026-04-05T08:00:00Z", game_id: null,
      };
      servers["tok-a"].nextMilestone = milestone("season_hits_20", { current: 17, remaining: 3 });
      servers["tok-b"].nextMilestone = milestone("season_games_10", { current: 4, remaining: 6 });
    });
    expect(await screen.findByText("拿下三振")).toBeInTheDocument();
    expect(await screen.findByText(/還差 3 支安打/)).toBeInTheDocument();

    const seenA: string[] = [];
    const observer = new MutationObserver(() => {
      const text = document.body.textContent ?? "";
      if (text.includes("拿下三振") || text.includes("還差 3 支安打")) seenA.push(text);
    });
    await act(async () => {
      await captured.api!.logout();
    });
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    await act(async () => {
      await captured.api!.login("b@life.test", "pw");
    });
    expect(await screen.findByText(/還差 6 場出賽/)).toBeInTheDocument();
    expect(screen.getByTestId("active-challenge")).toHaveTextContent("目前沒有選目標");
    observer.disconnect();
    expect(seenA).toEqual([]);
  });

  it("BL14b：A 的歷代角色與年度報告不會在換成 B 後閃現（角色 id 相同）", async () => {
    nextLoginToken = "tok-b";
    setup((servers) => {
      for (const [token, season] of [["tok-a", "甲方賽季"], ["tok-b", "乙方賽季"]] as const) {
        servers[token].seed({ status: "archived" });
        servers[token].history = [historyItem({ character_id: 12, season_name: season })];
        servers[token].summaries.set(12, { kind: "ready", body: readySummary(12, { season_name: season }) });
      }
    }, "/life/seasons/12/report");
    expect(await screen.findByRole("heading", { name: "年度球探報告：甲方賽季" })).toBeInTheDocument();

    const seenA: string[] = [];
    const observer = new MutationObserver(() => {
      const text = document.body.textContent ?? "";
      if (text.includes("甲方賽季")) seenA.push(text);
    });
    await act(async () => {
      await captured.api!.logout();
    });
    observer.observe(document.body, { childList: true, subtree: true, characterData: true });
    await act(async () => {
      await captured.api!.login("b@life.test", "pw");
    });
    expect(await screen.findByRole("heading", { name: "年度球探報告：乙方賽季" })).toBeInTheDocument();
    observer.disconnect();
    expect(seenA).toEqual([]);
  });

  it("登出後同分頁改登 super_admin：不發出 GET /life/me（審查細節 3）", async () => {
    nextLoginToken = "tok-s";
    setup();
    expect((await screen.findAllByText(/甲方對手隊/)).length).toBeGreaterThan(0);
    expect(lifeMeCalls).toContain("tok-a");
    await act(async () => {
      await captured.api!.logout();
    });
    await act(async () => {
      await captured.api!.login("s@life.test", "pw");
    });
    await waitFor(() => expect(screen.getByText("這個頁面目前沒有內容。")).toBeInTheDocument());
    await new Promise((r) => setTimeout(r, 50));
    expect(lifeMeCalls.filter((t) => t === "tok-s")).toEqual([]);
    expect(screen.queryByRole("link", { name: /野球人生/ })).not.toBeInTheDocument();
  });
});
