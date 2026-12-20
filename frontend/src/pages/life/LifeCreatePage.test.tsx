import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import shared from "@/life/__fixtures__/creation-catalog.shared.json";
import { FakeLifeServer } from "@/life/testing/fakeLifeServer";

import { LifeCreatePage } from "./LifeCreatePage";

const meState = { role: "user" };
vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "player@life.test", display_name: "測試球員甲", role: meState.role,
      league_id: 1, league_name: "晨光測試聯盟", status: "active", memberships: [],
    },
  }),
}));

let server: FakeLifeServer;

function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/life/create"]}>
        <Routes>
          <Route path="/life/create" element={<LifeCreatePage />} />
          <Route path="/players/:playerId" element={<p>球員頁</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return queryClient;
}

/** Astryx 的按鈕停用時是 aria-disabled（仍可聚焦、點了不動作）；原生按鈕用 disabled。 */
function expectOff(el: HTMLElement) {
  expect(el.hasAttribute("disabled") || el.getAttribute("aria-disabled") === "true").toBe(true);
}

function lifeWrites() {
  return server.calls.filter((c) => c.method !== "GET");
}

function setReducedMotion(reduce: boolean) {
  window.matchMedia = ((query: string) => ({
    matches: reduce && query.includes("reduce"),
    media: query,
    onchange: null,
    addEventListener() {},
    removeEventListener() {},
    addListener() {},
    removeListener() {},
    dispatchEvent: () => false,
  })) as typeof window.matchMedia;
}

async function placeDie(die: number, value: number, attrLabel: string) {
  fireEvent.click(await screen.findByRole("button", { name: `第 ${die} 顆：${value} 點` }));
  const placeButton = screen.getByRole("button", { name: `把第 ${die} 顆（${value} 點）放入${attrLabel}` });
  await waitFor(() => expect(placeButton).toBeEnabled());
  fireEvent.click(placeButton);
  await screen.findByRole("button", { name: new RegExp(`^第 ${die} 顆：${value} 點，已放在${attrLabel}`) });
}

beforeEach(() => {
  meState.role = "user";
  localStorage.clear();
  sessionStorage.clear();
  setReducedMotion(true);
  Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  onlineManager.setOnline(true); // 離線測試觸發的 offline 事件會讓 react-query 全域暫停查詢
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("LifeCreatePage — 規格算例（§13.1）", () => {
  it("城市球場＋打者世家，骰子 6、4、3、2、1 分給 CON、POW、EYE、SPD、STA，合計 266", async () => {
    server = new FakeLifeServer();
    vi.stubGlobal("fetch", server.fetch);
    renderPage();

    // 確認聯盟、賽季、球員與隊名
    expect(await screen.findByText("晨光測試聯盟")).toBeInTheDocument();
    expect(screen.getByText("2026 合成季（2026）")).toBeInTheDocument();
    expect(screen.getByText("測試球員甲")).toBeInTheDocument();
    expect(screen.getByText("晨光測試隊")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "資料正確，開始創角" }));

    // 出身：五個並列，列出增量與總點數
    const compare = await screen.findByRole("table", { name: "五個出身的初始值比較（擲骰前）" });
    const totalRow = within(compare).getByRole("row", { name: /總點數/ });
    expect(within(totalRow).getAllByRole("cell").map((c) => c.textContent)).toEqual(["250", "250", "250", "256", "250"]);
    fireEvent.click(screen.getByRole("radio", { name: /城市球場/ }));
    fireEvent.click(screen.getByRole("button", { name: "下一步：選流派" }));

    // 流派：上限、加權、聯盟沒有記錄的訊號
    fireEvent.click(await screen.findByRole("radio", { name: /打者世家/ }));
    expect(screen.getByText("加權屬性：力量、接觸、選球")).toBeInTheDocument();
    expect(screen.getByText(/長打（二壘打、三壘打、全壘打）：無法判定是否完整/)).toBeInTheDocument();
    // 中性說明（BL13b 小修提出、BL14b 修正）：只說來源暫停、屬性不會因此下降，沒有「扣分」「失敗」。
    const checkSection = screen.getByRole("region", { name: "這個流派用到的紀錄" });
    expect(within(checkSection).getByText("以下紀錄聯盟目前沒有完整提供，對應的成長來源會暫停，屬性不會因此下降：")).toBeInTheDocument();
    expect(checkSection.textContent).not.toMatch(/扣分|不扣|失敗|懲罰/);
    fireEvent.click(screen.getByRole("button", { name: "下一步：擲骰" }));

    // 擲骰
    fireEvent.click(await screen.findByRole("button", { name: "擲骰" }));
    expect(await screen.findByText("擲出 6、4、3、2、1。出身與流派已鎖定。")).toBeInTheDocument();

    const { allocation, attributes, total } = shared.spec_example;
    const labels: Record<string, string> = { CON: "接觸", POW: "力量", EYE: "選球", SPD: "速度", STA: "續航" };
    for (const p of allocation) {
      await placeDie(p.die, shared.spec_example.dice[p.die - 1], labels[p.attribute]);
    }
    fireEvent.click(screen.getByRole("button", { name: "下一步：確認" }));

    // 確認：八項合計、流派、開通時間、季內鎖定
    const table = await screen.findByRole("table", { name: "八項初始值" });
    for (const [attr, value] of Object.entries(attributes)) {
      const row = within(table).getByRole("row", { name: new RegExp(`\\(${attr}\\)|（${attr}）`) });
      expect(within(row).getAllByRole("cell").at(-1)!.textContent).toBe(String(value));
    }
    expect(within(table).getByRole("row", { name: /合計/ })).toHaveTextContent(String(total));
    expect(screen.getByText(/打者世家（打擊傾向，單項上限 99）/)).toBeInTheDocument();
    expect(screen.getByText(/開通時間：按下確認的那一刻/)).toBeInTheDocument();
    expect(screen.getByText(/季內鎖定/)).toBeInTheDocument();
    // 季中創角（規格 §2.1、§10.1；BL07 審查判斷 b-2）
    expect(
      screen.getByText("季中創角：八項屬性只計入確認之後開賽的比賽。本季先前已定稿的場次仍會有賽後紀錄卡，但不回補屬性。"),
    ).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "確認建立角色" }));

    // 新人球探報告
    expect(await screen.findByRole("heading", { name: "新人球探報告" })).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /八項初始值雷達圖/ })).toBeInTheDocument();
    expect(screen.getByText(/接觸（CON） 42、選球（EYE） 37/)).toBeInTheDocument();
    expect(screen.getByText(/總點數/)).toHaveTextContent("266");
    expect(screen.getByRole("link", { name: "回到球員頁" })).toHaveAttribute("href", "/players/7");
    expect(screen.getByRole("link", { name: "前往角色首頁" })).toHaveAttribute("href", "/life");

    const confirmCall = lifeWrites().find((c) => c.path.endsWith("/confirm"));
    expect(confirmCall?.body).toEqual({ version: 7 });
    expect(server.state?.initial).toEqual(attributes);
  });
});

describe("LifeCreatePage — 草稿恢復與衝突", () => {
  it("重整或換裝置：回到同一份草稿的同一步（已擲骰、配了兩顆）", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 4, rolls: [[6, 4, 3, 2, 1]], allocation: [{ die: 1, attribute: "CON" }, { die: 2, attribute: "POW" }] });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    expect(await screen.findByRole("heading", { name: "配點" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /第 1 顆：6 點，已放在接觸/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "第 3 顆：3 點" })).toBeEnabled();
    expect(screen.getByText("已放 2 / 5 顆。")).toBeInTheDocument();
    expect(screen.getByText("整組重擲（剩 1 次）", { exact: false })).toBeInTheDocument();
  });

  it("五顆都配完的草稿直接回到確認；已確認的角色顯示新人球探報告", async () => {
    server = new FakeLifeServer();
    server.seed({
      rolls: [[6, 4, 3, 2, 1]],
      allocation: shared.spec_example.allocation as never,
    });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    expect(await screen.findByRole("heading", { name: "確認角色" })).toBeInTheDocument();
  });

  it("重整後的新人球探報告與剛確認時一致（用 /me 的 total 與 top_attributes）", async () => {
    server = new FakeLifeServer();
    server.seed({
      status: "active",
      version: 8,
      rolls: [[6, 4, 3, 2, 1]],
      initial: shared.spec_example.attributes as never,
      activatedAt: "2026-12-19T04:30:00Z",
    });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    expect(await screen.findByRole("heading", { name: "新人球探報告" })).toBeInTheDocument();
    expect(screen.getByText(/接觸（CON） 42、選球（EYE） 37/)).toBeInTheDocument();
    expect(screen.getByText(/2026年12月19日.*12:30/)).toBeInTheDocument();
  });

  it("409：用回應帶的最新草稿重畫並提示", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 3, rolls: [[6, 4, 3, 2, 1]] });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    await screen.findByRole("heading", { name: "配點" });
    // 另一台裝置先放了第 1 顆
    server.state!.allocation = [{ die: 1, attribute: "EYE" }];
    server.state!.version = 4;
    fireEvent.click(screen.getByRole("button", { name: "第 2 顆：4 點" }));
    fireEvent.click(screen.getByRole("button", { name: "把第 2 顆（4 點）放入力量" }));
    expect(await screen.findByText(/草稿已在其他地方更新，畫面已改成最新內容/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /第 1 顆：6 點，已放在選球/ })).toBeDisabled();
    expect(screen.getByRole("button", { name: "第 2 顆：4 點" })).toBeEnabled();
  });

  it("單項超過 +12 時說明原因，撤回後可以繼續", async () => {
    server = new FakeLifeServer({ dice: [[6, 6, 6, 1, 1]] });
    server.seed({ version: 2, rolls: [[6, 6, 6, 1, 1]] });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    await placeDie(1, 6, "力量");
    await placeDie(2, 6, "力量");
    fireEvent.click(screen.getByRole("button", { name: "第 3 顆：6 點" }));
    fireEvent.click(screen.getByRole("button", { name: "把第 3 顆（6 點）放入力量" }));
    expect(await screen.findByText(/力量（POW）由骰子得到的點數合計 18，超過單項上限 12/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "第 3 顆：6 點" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "撤回第 2 顆（6 點）" }));
    await screen.findByRole("button", { name: "第 2 顆：6 點" });
    expect(server.state!.allocation).toEqual([{ die: 1, attribute: "POW" }]);
  });
});

describe("LifeCreatePage — 重送安全", () => {
  it("送出期間停用按鈕，連點確認只送一次", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 7, rolls: [[6, 4, 3, 2, 1]], allocation: shared.spec_example.allocation as never });
    let release!: () => void;
    const gate = new Promise<void>((r) => (release = r));
    vi.stubGlobal("fetch", async (input: RequestInfo | URL, init?: RequestInit) => {
      if (String(input).endsWith("/confirm")) await gate;
      return server.fetch(input, init);
    });
    renderPage();
    const button = await screen.findByRole("button", { name: "確認建立角色" });
    fireEvent.click(button);
    fireEvent.click(button);
    fireEvent.click(button);
    await waitFor(() => expectOff(screen.getByRole("button", { name: /處理中|確認建立角色/ })));
    release();
    await screen.findByRole("heading", { name: "新人球探報告" });
    expect(lifeWrites().filter((c) => c.path.endsWith("/confirm"))).toHaveLength(1);
  });

  it("重擲要先確認；取消不送出也不消耗", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 2, rolls: [[6, 4, 3, 2, 1]] });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "整組重擲（剩 1 次）" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/按「取消」不會用掉重擲機會/)).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(lifeWrites()).toHaveLength(0);
    expect(screen.getByRole("button", { name: "整組重擲（剩 1 次）" })).toBeInTheDocument();
  });

  it("重擲帶 Idempotency-Key；網路失敗後重試用同一個鍵，且先重新讀取狀態", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 2, rolls: [[6, 4, 3, 2, 1]] });
    // 第一次：伺服器其實已經重擲了，但回應在路上掉了。
    server.failNext.push({ match: (c) => c.path.endsWith("/rolls"), kind: "after-commit-network" });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "整組重擲（剩 1 次）" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "放棄並重擲" }));
    expect(await screen.findByText(/無法連線到伺服器，已重新讀取目前狀態/)).toBeInTheDocument();
    const rolls = server.calls.filter((c) => c.path.endsWith("/rolls"));
    expect(rolls).toHaveLength(1);
    const firstKey = rolls[0].headers["idempotency-key"];
    expect(firstKey).toBeTruthy();
    // 失敗後先重新讀取 /life/me：畫面已是第二組骰子，重擲次數用完。
    const lastGetIndex = server.calls.map((c) => c.path).lastIndexOf("/life/me");
    expect(lastGetIndex).toBeGreaterThan(server.calls.indexOf(rolls[0]));
    expect(await screen.findByText("整組重擲的機會已用完。")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "第 1 顆：5 點" })).toBeInTheDocument();
    expect(server.state!.rolls).toHaveLength(2);
  });

  it("重擲網路失敗、伺服器沒收到：重試用同一個鍵，只抽一次", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 2, rolls: [[6, 4, 3, 2, 1]] });
    server.failNext.push({ match: (c) => c.path.endsWith("/rolls"), kind: "network" });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();

    const reroll = async () => {
      fireEvent.click(await screen.findByRole("button", { name: "整組重擲（剩 1 次）" }));
      fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "放棄並重擲" }));
    };
    await reroll();
    expect(await screen.findByText(/無法連線到伺服器/)).toBeInTheDocument();
    await reroll();
    expect(await screen.findByText(/重擲結果：5、5、5、5、5/)).toBeInTheDocument();
    const keys = server.calls.filter((c) => c.path.endsWith("/rolls")).map((c) => c.headers["idempotency-key"]);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBe(keys[1]);
    expect(server.state!.rolls).toHaveLength(2);
    expect(sessionStorage.length).toBe(0); // 成功後丟掉暫存的鍵
  });
});

describe("LifeCreatePage — 錯誤、離線、動畫", () => {
  it("403 player_inactive 等錯誤顯示中性的中文說明", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 1 });
    server.failNext.push({
      match: (c) => c.path.endsWith("/rolls"),
      kind: new Response(JSON.stringify({ detail: "x", code: "player_inactive" }), { status: 403 }),
    });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "擲骰" }));
    expect(await screen.findByText(/暫時不能建立或繼續創角。草稿會保留/)).toBeInTheDocument();
  });

  it("can_create 為 false 時先說明，不能送出", async () => {
    server = new FakeLifeServer({ canCreate: false });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    expect(await screen.findByText(/目前不能建立或繼續創角/)).toBeInTheDocument();
    expectOff(screen.getByRole("button", { name: "資料正確，開始創角" }));
  });

  it("離線時擲骰與確認不可操作，並說明需要連線", async () => {
    server = new FakeLifeServer();
    server.seed({ version: 1 });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    const rollButton = await screen.findByRole("button", { name: "擲骰" });
    expect(rollButton).toBeEnabled();
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    act(() => {
      window.dispatchEvent(new Event("offline"));
    });
    expect(await screen.findByText(/目前離線：擲骰、配點與確認需要連線/)).toBeInTheDocument();
    expectOff(screen.getByRole("button", { name: "擲骰" }));
    fireEvent.click(screen.getByRole("button", { name: "擲骰" }));
    expect(lifeWrites()).toHaveLength(0);
  });

  it("擲骰動畫可以略過；減少動態偏好時不播放", async () => {
    setReducedMotion(false);
    server = new FakeLifeServer();
    server.seed({ version: 1 });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "擲骰" }));
    const skip = await screen.findByRole("button", { name: "略過動畫" });
    expect(screen.getByRole("button", { name: "第 1 顆：6 點" })).toHaveTextContent("?");
    fireEvent.click(skip);
    expect(screen.queryByRole("button", { name: "略過動畫" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "第 1 顆：6 點" })).toHaveTextContent("6");
  });

  it("減少動態偏好：擲出後直接顯示點數", async () => {
    setReducedMotion(true);
    server = new FakeLifeServer();
    server.seed({ version: 1 });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "擲骰" }));
    expect(await screen.findByRole("button", { name: "第 1 顆：6 點" })).toHaveTextContent("6");
    expect(screen.queryByRole("button", { name: "略過動畫" })).not.toBeInTheDocument();
  });

  it("離線時直接開啟：說明需要連線，不卡在載入中", async () => {
    server = new FakeLifeServer();
    vi.stubGlobal("fetch", server.fetch);
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    onlineManager.setOnline(false);
    renderPage();
    expect(await screen.findByText(/目前離線：創角需要連線/)).toBeInTheDocument();
  });

  it("功能未開啟（404）時不顯示錯誤，只顯示中性的空白頁", async () => {
    server = new FakeLifeServer({ enabled: "404" });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    expect(await screen.findByText("這個頁面目前沒有內容。")).toBeInTheDocument();
  });

  it("未綁定：顯示「尚未連結球員，請聯絡聯盟管理員」", async () => {
    server = new FakeLifeServer({ bound: false });
    vi.stubGlobal("fetch", server.fetch);
    renderPage();
    expect(await screen.findByText("尚未連結球員，請聯絡聯盟管理員")).toBeInTheDocument();
  });
});
