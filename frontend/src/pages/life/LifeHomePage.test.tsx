import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  beforeActivationCard,
  cancelledCard,
  pendingCard,
  specExampleCard,
  twoWayCard,
} from "@/life/testing/cardFixtures";
import { FakeLifeServer } from "@/life/testing/fakeLifeServer";

import { LifeHomePage } from "./LifeHomePage";

// BL11b 驗收 1、2、7、9：角色首頁與成長歷程。

const meState = { role: "user" };
vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "player@life.test", display_name: "測試球員甲", role: meState.role,
      league_id: 1, league_name: "晨光測試聯盟", status: "active", memberships: [],
    },
  }),
}));

const INITIAL = { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 };
let server: FakeLifeServer;

function activeServer(): FakeLifeServer {
  const s = new FakeLifeServer();
  s.seed({ status: "active", rolls: [[6, 4, 3, 2, 1]], initial: INITIAL, activatedAt: "2026-04-01T04:00:00Z" });
  return s;
}

function renderHome() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/life"]}>
        <Routes>
          <Route path="/life" element={<LifeHomePage />} />
          <Route path="/life/create" element={<p>創角頁</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return queryClient;
}

function listItems() {
  return within(screen.getByRole("list", { name: /賽後卡/ })).getAllByRole("link");
}

beforeEach(() => {
  meState.role = "user";
  onlineManager.setOnline(true);
  Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
});
afterEach(() => vi.unstubAllGlobals());

describe("角色首頁", () => {
  it("尚未出賽：顯示新人球探報告，不顯示零分評比", async () => {
    server = activeServer();
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    expect(await screen.findByRole("heading", { name: "新人球探報告" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "目前八項屬性" })).not.toBeInTheDocument();
    expect(screen.getByText(/還沒有計入成長的比賽/)).toBeInTheDocument();
    expect(screen.getByText(/還沒有賽後卡/)).toBeInTheDocument();
    expect(screen.queryByText(/評比|0 分/)).not.toBeInTheDocument();
    // 本季、出身、流派
    expect(screen.getByText("2026 合成季（2026）")).toBeInTheDocument();
    expect(screen.getByText("出身").nextSibling).toHaveTextContent("城市");
    expect(screen.getByText("流派").nextSibling).toHaveTextContent("打者世家");
  });

  it("有結算後：目前八項屬性（雷達圖加數值表、小數字串）、本季高點、最新一場、未讀提示", async () => {
    server = activeServer();
    server.putCard(specExampleCard());
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    const section = await screen.findByRole("region", { name: "目前八項屬性" });
    const radar = within(section).getByRole("img");
    expect(radar.querySelector("desc")!.textContent).toContain("八項目前數值：");
    expect(radar.querySelector("desc")!.textContent).toContain("接觸 45.51");
    expect(radar.querySelector("desc")!.textContent).not.toContain("初始值");
    const table = within(section).getByRole("table");
    const con = within(table).getByText("接觸（CON）").closest("tr")!;
    expect(within(con).getAllByText("45.51")).toHaveLength(2); // 目前、本季高點
    expect(within(table).getByRole("columnheader", { name: "本季高點" })).toBeInTheDocument();
    expect(within(section).getByText(/已結算/)).toHaveTextContent("已結算 1 場");

    expect(screen.getByText(/有 1 張新的賽後卡/)).toBeInTheDocument();
    const latest = screen.getByRole("region", { name: "最新一場" });
    expect(within(latest).getByRole("link")).toHaveAttribute("href", "/life/games/24");
    expect(within(latest).getByText("未讀")).toBeInTheDocument();
    expect(within(latest).getByText("+3.51")).toBeInTheDocument();
  });

  it("成長歷程：依比賽時間倒序；摘要有日期、對手、比分與勝敗和、有變化的屬性、狀態", async () => {
    server = activeServer();
    server.putCard(beforeActivationCard(20, "2026-03-29"));
    server.putCard(specExampleCard(24, "2026-04-05"));
    server.putCard(twoWayCard(30, "2026-04-20"));
    server.putCard(cancelledCard(31, "2026-04-27"));
    server.putCard(pendingCard(specExampleCard(32, "2026-05-03")));
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    await screen.findByRole("heading", { name: "成長歷程" });
    await waitFor(() => expect(listItems()).toHaveLength(5));
    const items = listItems();
    expect(items.map((a) => a.getAttribute("href"))).toEqual([
      "/life/games/32", "/life/games/31", "/life/games/30", "/life/games/24", "/life/games/20",
    ]);
    expect(items[0]).toHaveTextContent("待結算");
    expect(items[0]).toHaveTextContent("成績已定稿，角色更新中");
    expect(items[1]).toHaveTextContent("已取消");
    expect(items[1]).toHaveTextContent("比賽已取消，這場不列入成果");
    expect(items[2]).toHaveTextContent("2026-04-20");
    expect(items[2]).toHaveTextContent("對 黃昏測試隊");
    expect(items[2]).toHaveTextContent("5：2（勝）");
    expect(items[2]).toHaveTextContent("接觸+0.80");
    expect(items[2]).toHaveTextContent("肩力+0.90");
    expect(items[3]).toHaveTextContent("1：3（敗）");
    expect(items[4]).toHaveTextContent("角色開通前開賽");
    for (const item of items) expect(item.querySelector(".life-state svg")).not.toBeNull();
  });

  it("cursor 分頁（載入更多）與只看置頂", async () => {
    server = activeServer();
    for (let i = 1; i <= 25; i++) {
      const day = String(i).padStart(2, "0");
      server.putCard({ ...specExampleCard(100 + i, `2026-05-${day}`), seen: true, pinned: i % 10 === 0 });
    }
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    await waitFor(() => expect(listItems()).toHaveLength(20));
    const more = screen.getByRole("button", { name: "載入更多" });
    fireEvent.click(more);
    await waitFor(() => expect(listItems()).toHaveLength(25));
    expect(screen.queryByRole("button", { name: "載入更多" })).not.toBeInTheDocument();
    const pages = server.calls.filter((c) => c.method === "GET" && c.path === "/life/characters/12/games");
    expect(pages.map((c) => new URLSearchParams(c.search).get("cursor"))).toEqual([null, "c20"]);

    fireEvent.click(screen.getByRole("checkbox", { name: "只看置頂" }));
    await waitFor(() => expect(listItems()).toHaveLength(2));
    expect(server.calls.at(-1)!.search).toContain("pinned=true");
    expect(listItems().map((a) => a.getAttribute("href"))).toEqual(["/life/games/120", "/life/games/110"]);
  });

  it("草稿：導向創角，不顯示角色首頁", async () => {
    server = new FakeLifeServer();
    server.seed({ rolls: [[6, 4, 3, 2, 1]] });
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    expect(await screen.findByRole("link", { name: "繼續創角" })).toHaveAttribute("href", "/life/create");
    expect(server.calls.some((c) => c.path.endsWith("/state"))).toBe(false);
  });

  it("還沒有角色：開始創角", async () => {
    server = new FakeLifeServer();
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    expect(await screen.findByRole("link", { name: "開始創角" })).toHaveAttribute("href", "/life/create");
  });

  it("功能未開啟：中性的空白頁，沒有錯誤訊息；未綁定：請聯絡管理員", async () => {
    server = new FakeLifeServer({ enabled: "404" });
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    expect(await screen.findByText("這個頁面目前沒有內容。")).toBeInTheDocument();
    expect(screen.queryByText(/錯誤|not found/)).not.toBeInTheDocument();
  });

  it("未綁定：顯示請聯絡聯盟管理員", async () => {
    server = new FakeLifeServer({ bound: false });
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    expect(await screen.findByText("尚未連結球員，請聯絡聯盟管理員")).toBeInTheDocument();
  });

  it("離線又沒有資料：說明需要連線", async () => {
    server = activeServer();
    vi.stubGlobal("fetch", server.fetch);
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    onlineManager.setOnline(false);
    renderHome();
    expect(await screen.findByText(/目前離線：野球人生需要連線/)).toBeInTheDocument();
  });

  it("沒有 hidden 與 paused 的開關", async () => {
    server = activeServer();
    server.putCard(specExampleCard());
    vi.stubGlobal("fetch", server.fetch);
    renderHome();
    await screen.findByRole("region", { name: "目前八項屬性" });
    expect(screen.queryByText(/隱藏|停玩/)).not.toBeInTheDocument();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
  });
});
