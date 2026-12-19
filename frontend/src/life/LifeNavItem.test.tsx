import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LifeNavItem } from "./LifeNavItem";
import { specExampleCard } from "./testing/cardFixtures";
import { FakeLifeServer } from "./testing/fakeLifeServer";

// BL11b 驗收 1：導覽列的直達入口（BL07 審查判斷 b-1）。

const meState = { role: "user" };
vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "p@life.test", display_name: "測試球員甲", role: meState.role,
      league_id: 1, league_name: "晨光測試聯盟", status: "active", memberships: [],
    },
  }),
}));

let fetchMock: ReturnType<typeof vi.fn>;

function renderNav(fetchImpl: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  fetchMock = vi.fn(fetchImpl);
  vi.stubGlobal("fetch", fetchMock);
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={["/games"]}>
        <nav>
          <LifeNavItem />
        </nav>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function settled() {
  await waitFor(() => expect(fetchMock.mock.calls.length > 0 || meState.role === "super_admin").toBe(true));
  await new Promise((r) => setTimeout(r, 20));
}

beforeEach(() => {
  meState.role = "user";
});
afterEach(() => vi.unstubAllGlobals());

describe("導覽列的野球人生入口", () => {
  it("功能開啟：顯示並連到角色首頁", async () => {
    const server = new FakeLifeServer();
    renderNav(server.fetch);
    expect(await screen.findByRole("link", { name: "野球人生" })).toHaveAttribute("href", "/life");
  });

  it("有未讀賽後卡：名稱與圖示都提示張數", async () => {
    const server = new FakeLifeServer();
    server.seed({ status: "active", rolls: [[6, 4, 3, 2, 1]], initial: { POW: 34, CON: 42, EYE: 37, SPD: 32, DEF: 30, ARM: 30, CTL: 30, STA: 31 } });
    server.putCard(specExampleCard(24));
    server.putCard(specExampleCard(25, "2026-04-12"));
    renderNav(server.fetch);
    const link = await screen.findByRole("link", { name: "野球人生（2 張未讀）" });
    expect(link.querySelector("svg")).not.toBeNull();
  });

  it.each([
    ["功能沒開（404）", () => new FakeLifeServer({ enabled: "404" }).fetch],
    ["聯盟沒開（enabled: false）", () => new FakeLifeServer({ enabled: false }).fetch],
    ["讀取失敗（500）", () => async () => new Response("{}", { status: 500 })],
    ["網路失敗", () => async () => Promise.reject(new TypeError("Failed to fetch"))],
  ])("%s：完全不顯示、不報錯", async (_, make) => {
    renderNav(make());
    await settled();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(document.body.textContent).toBe("");
  });

  it("super_admin：不顯示，也不呼叫 /life/me", async () => {
    meState.role = "super_admin";
    renderNav(new FakeLifeServer().fetch);
    await settled();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});
