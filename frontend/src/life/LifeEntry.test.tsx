import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LifeEntry } from "./LifeEntry";
import { specExampleCard } from "./testing/cardFixtures";
import { FakeLifeServer } from "./testing/fakeLifeServer";

const meState = { role: "user" };
vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "p@life.test", display_name: "測試球員甲", role: meState.role,
      league_id: 1, league_name: "晨光測試聯盟", status: "active", memberships: [],
    },
  }),
}));

let server: FakeLifeServer;

function renderEntry(playerId?: number) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <p>頁面其他內容</p>
        <LifeEntry playerId={playerId} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function settled() {
  await waitFor(() => expect(server.calls.some((c) => c.path === "/life/me") || meState.role === "super_admin").toBe(true));
  await new Promise((r) => setTimeout(r, 0));
}

beforeEach(() => {
  meState.role = "user";
});
afterEach(() => vi.unstubAllGlobals());

describe("LifeEntry（我的球隊、本人球員頁的入口）", () => {
  it("功能沒開（404）：完全不顯示，也沒有錯誤訊息", async () => {
    server = new FakeLifeServer({ enabled: "404" });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry();
    await settled();
    expect(screen.queryByRole("region", { name: "野球人生" })).not.toBeInTheDocument();
    expect(screen.queryByText(/錯誤|失敗|not found/)).not.toBeInTheDocument();
  });

  it("聯盟沒開（enabled: false）：完全不顯示", async () => {
    server = new FakeLifeServer({ enabled: false });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry();
    await settled();
    expect(screen.queryByRole("region", { name: "野球人生" })).not.toBeInTheDocument();
  });

  it("super_admin：不顯示，也不呼叫 /life/me", async () => {
    meState.role = "super_admin";
    server = new FakeLifeServer();
    vi.stubGlobal("fetch", server.fetch);
    renderEntry();
    await settled();
    expect(screen.queryByRole("region", { name: "野球人生" })).not.toBeInTheDocument();
    expect(server.calls).toHaveLength(0);
  });

  it("我的球隊、未綁定：顯示「尚未連結球員，請聯絡聯盟管理員」", async () => {
    server = new FakeLifeServer({ bound: false });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry();
    expect(await screen.findByText("尚未連結球員，請聯絡聯盟管理員")).toBeInTheDocument();
  });

  it("我的球隊、已綁定、還沒有角色：開始創角", async () => {
    server = new FakeLifeServer();
    vi.stubGlobal("fetch", server.fetch);
    renderEntry();
    expect(await screen.findByRole("link", { name: "開始創角" })).toHaveAttribute("href", "/life/create");
    expect(screen.getByText("本季還沒有角色")).toBeInTheDocument();
  });

  it("本人的球員頁：顯示；有草稿時是「繼續創角」", async () => {
    server = new FakeLifeServer({ playerId: 7 });
    server.seed({ rolls: [[6, 4, 3, 2, 1]] });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry(7);
    expect(await screen.findByRole("link", { name: "繼續創角" })).toBeInTheDocument();
  });

  it("別人的球員頁：不顯示", async () => {
    server = new FakeLifeServer({ playerId: 7 });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry(8);
    await settled();
    expect(screen.queryByRole("region", { name: "野球人生" })).not.toBeInTheDocument();
  });

  it("別人的球員頁、自己未綁定：不顯示", async () => {
    server = new FakeLifeServer({ bound: false });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry(8);
    await settled();
    expect(screen.queryByRole("region", { name: "野球人生" })).not.toBeInTheDocument();
  });

  it("已確認：導向角色首頁", async () => {
    server = new FakeLifeServer();
    server.seed({ status: "active", rolls: [[6, 4, 3, 2, 1]], initial: { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 } });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry(7);
    expect(await screen.findByRole("link", { name: "查看我的角色" })).toHaveAttribute("href", "/life");
  });

  it("已確認、有未讀賽後卡：文字加圖示提示張數", async () => {
    server = new FakeLifeServer();
    server.seed({ status: "active", rolls: [[6, 4, 3, 2, 1]], initial: { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 } });
    server.putCard(specExampleCard(24));
    vi.stubGlobal("fetch", server.fetch);
    renderEntry(7);
    const hint = await screen.findByText("有 1 張新的賽後卡");
    expect(hint.closest("p")!.querySelector("svg")).not.toBeNull();
  });

  it("角色已封存又不能建立：只顯示一句「已封存」，不重複說明（審查細節 1）", async () => {
    server = new FakeLifeServer({ canCreate: false });
    server.seed({ status: "archived", rolls: [[6, 4, 3, 2, 1]], initial: { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 } });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry();
    expect(await screen.findByText("本季角色已封存")).toBeInTheDocument();
    expect(screen.queryByText(/目前不能建立或繼續創角/)).not.toBeInTheDocument();
  });

  it("不能建立（離隊或沒有目前賽季）：說明原因、沒有按鈕", async () => {
    server = new FakeLifeServer({ canCreate: false });
    vi.stubGlobal("fetch", server.fetch);
    renderEntry();
    expect(await screen.findByText(/目前不能建立或繼續創角/)).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });
});
