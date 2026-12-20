import { QueryClient, QueryClientProvider, focusManager, onlineManager } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CARD_POLL_LIMIT } from "@/life/cardQueries";
import {
  absenceCard,
  beforeActivationCard,
  cancelledCard,
  needsReviewCard,
  pendingCard,
  rejudgedSpecCard,
  revisingCard,
  specExampleCard,
  twoWayCard,
} from "@/life/testing/cardFixtures";
import { FakeLifeServer } from "@/life/testing/fakeLifeServer";

import { LifeCardPage } from "./LifeCardPage";

// BL11b 驗收 3–7：單張賽後卡。回應由 FakeLifeServer 控制（handoff/bl11a/README.md 的協定）。

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "player@life.test", display_name: "測試球員甲", role: "user",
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

function renderCard(gameId: number) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/life/games/${gameId}`]}>
        <Routes>
          <Route path="/life/games/:gameId" element={<LifeCardPage />} />
          <Route path="/life" element={<p>角色首頁</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { queryClient, ...view };
}

function cardGets(gameId: number) {
  return server.calls.filter((c) => c.method === "GET" && c.path === `/life/characters/12/games/${gameId}`);
}

function patches() {
  return server.calls.filter((c) => c.method === "PATCH");
}

/** 「+2.08」這類字串轉成以分為單位的整數，只在測試裡核對合計用。 */
function cents(text: string): number {
  return Math.round(Number(text) * 100);
}

beforeEach(() => {
  onlineManager.setOnline(true);
  Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("單張賽後卡", () => {
  it("規格算例：首屏先是日期、對手、比分與個人紀錄；CON 42.00 → 45.51（+3.51），展開後三個來源合計 3.51", async () => {
    server = activeServer();
    server.putCard(specExampleCard());
    vi.stubGlobal("fetch", server.fetch);
    renderCard(24);

    const first = await screen.findByRole("region", { name: "比賽與個人紀錄" });
    expect(within(first).getByText("2026-04-05")).toBeInTheDocument();
    expect(within(first).getByText("黃昏測試隊")).toBeInTheDocument();
    expect(within(first).getByText(/1：3（敗）/)).toBeInTheDocument();
    const batting = within(first).getByRole("region", { name: "打擊" });
    expect(within(batting).getByText("安打").nextSibling).toHaveTextContent("2");
    // 首屏在八項屬性之前
    const attrs = screen.getByRole("heading", { name: "八項屬性變化" });
    expect(first.compareDocumentPosition(attrs) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();

    const con = screen.getByText("接觸（CON）").closest("li")!;
    expect(within(con).getByText("42.00 → 45.51")).toBeInTheDocument();
    expect(within(con).getByText("+3.51")).toBeInTheDocument();
    const toggle = within(con).getByRole("button", { name: /查看來源/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    const sources = within(con).getAllByTestId("source-CON");
    expect(sources.map((li) => li.textContent)).toEqual([
      "出賽 1 次 → CON +0.39",
      "安打 2 次 → CON +2.08",
      "犧牲觸擊或高飛 1 次 → CON +1.04",
    ]);
    const sum = sources.reduce((t, li) => t + cents(li.querySelector("[data-contribution]")!.getAttribute("data-contribution")!), 0);
    expect(sum).toBe(cents("3.51"));
    // 每一項屬性的來源合計都等於該項增量（數值直接用後端的 contribution）
    for (const attr of specExampleCard().attributes) {
      const total = attr.events.reduce((t, e) => t + cents(e.contribution), 0);
      expect(total).toBe(cents(attr.delta));
    }
  });

  it("改判後同一張卡變 44.47，置頂與已讀保留（待結算期間自動重查）", async () => {
    server = activeServer();
    const card = specExampleCard();
    server.putCard(card);
    vi.stubGlobal("fetch", server.fetch);
    const first = renderCard(24);
    await screen.findByText("42.00 → 45.51");
    await waitFor(() => expect(patches()).toHaveLength(1)); // 開啟即已讀
    fireEvent.click(screen.getByRole("button", { name: "置頂這張卡" }));
    await waitFor(() => expect(server.cards.get(24)!.pinned).toBe(true));
    first.unmount();

    // 記錄員改判並重新定稿：worker 還沒算完 → 202 待結算
    server.putCard(pendingCard(server.cards.get(24)!, 1));
    renderCard(24);
    expect(await screen.findByText(/成績已定稿，角色更新中/)).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "八項屬性變化" })).not.toBeInTheDocument();
    // 正式成績照樣顯示
    expect(screen.getByRole("region", { name: "打擊" })).toBeInTheDocument();

    // worker 算完：同一張卡更新為 44.47
    server.putCard(rejudgedSpecCard(card));
    const con = await screen.findByText("42.00 → 44.47", undefined, { timeout: 3000 });
    expect(within(con.closest("li")!).getByText("+2.47")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "取消置頂" })).toHaveAttribute("aria-pressed", "true");
    // 已讀保留：不會再送一次已讀
    await new Promise((r) => setTimeout(r, 50));
    expect(patches().filter((c) => (c.body as { seen?: boolean }).seen)).toHaveLength(1);
  });

  it("開啟已完成的卡片標為已讀：只送一次；已讀過的不送", async () => {
    server = activeServer();
    server.putCard(specExampleCard(24));
    server.putCard({ ...specExampleCard(25, "2026-04-12"), seen: true, seen_at: "2026-04-12T10:00:00Z" });
    vi.stubGlobal("fetch", server.fetch);
    const view = renderCard(24);
    await screen.findByText("42.00 → 45.51");
    await waitFor(() => expect(patches()).toHaveLength(1));
    expect(patches()[0].body).toEqual({ seen: true });
    await act(async () => {
      await view.queryClient.refetchQueries();
    });
    expect(patches()).toHaveLength(1);
    view.unmount();

    renderCard(25);
    await screen.findByText("42.00 → 45.51");
    await new Promise((r) => setTimeout(r, 50));
    expect(patches()).toHaveLength(1);
  });

  it("待結算時依 retry_after_seconds 重查，有上限，之後改成手動重新整理", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    server = activeServer();
    server.putCard(pendingCard(specExampleCard(), 2));
    vi.stubGlobal("fetch", server.fetch);
    renderCard(24);
    await screen.findByText(/成績已定稿，角色更新中/);
    expect(cardGets(24)).toHaveLength(1);
    for (let i = 0; i < CARD_POLL_LIMIT + 3; i++) {
      await act(async () => {
        await vi.advanceTimersByTimeAsync(2000);
      });
    }
    expect(cardGets(24)).toHaveLength(1 + CARD_POLL_LIMIT);
    expect(screen.getByText(/已暫停自動更新/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "重新整理" }));
    await waitFor(() => expect(cardGets(24)).toHaveLength(2 + CARD_POLL_LIMIT));
  });

  it("待結算時回到分頁不另外重抓，也不多算一次輪詢（審查細節 1）", async () => {
    server = activeServer();
    server.putCard(pendingCard(specExampleCard(), 60));
    vi.stubGlobal("fetch", server.fetch);
    renderCard(24);
    await screen.findByText(/成績已定稿，角色更新中/);
    expect(cardGets(24)).toHaveLength(1);
    act(() => focusManager.setFocused(false));
    act(() => focusManager.setFocused(true));
    await new Promise((r) => setTimeout(r, 100));
    expect(cardGets(24)).toHaveLength(1);
    act(() => focusManager.setFocused(undefined));
  });

  it("離開頁面就停止輪詢", async () => {
    server = activeServer();
    server.putCard(revisingCard(specExampleCard(), 1));
    vi.stubGlobal("fetch", server.fetch);
    const view = renderCard(24);
    expect(await screen.findByText(/修訂中：記錄員正在修訂這場比賽/)).toBeInTheDocument();
    view.unmount();
    const before = cardGets(24).length;
    await new Promise((r) => setTimeout(r, 1500));
    expect(cardGets(24)).toHaveLength(before);
  });

  it("置頂立即反映；503 busy 時還原並說明，可以重試", async () => {
    server = activeServer();
    server.putCard({ ...specExampleCard(), seen: true });
    vi.stubGlobal("fetch", server.fetch);
    renderCard(24);
    const pin = await screen.findByRole("button", { name: "置頂這張卡" });
    expect(pin).toHaveAttribute("aria-pressed", "false");
    server.failNext.push({
      match: (c) => c.method === "PATCH",
      kind: new Response(JSON.stringify({ detail: "busy", code: "busy" }), {
        status: 503,
        headers: { "Content-Type": "application/json", "Retry-After": "2" },
      }),
    });
    fireEvent.click(pin);
    expect(await screen.findByText(/置頂沒有完成，已還原。伺服器正在處理其他更新，請稍後再試/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "置頂這張卡" })).toHaveAttribute("aria-pressed", "false");
    expect(server.cards.get(24)!.pinned).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "再試一次" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "取消置頂" })).toHaveAttribute("aria-pressed", "true"));
    expect(server.cards.get(24)!.pinned).toBe(true);
    // 置頂不改變屬性：畫面數值不變、沒有重新讀取角色現值
    expect(screen.getByText("42.00 → 45.51")).toBeInTheDocument();
    expect(server.calls.some((c) => c.path.endsWith("/state"))).toBe(false);
    expect(screen.getByText(/不會改變任何屬性數值/)).toBeInTheDocument();
  });

  it("本聯盟未記錄：有記錄的欄位在前，未記錄的收成一行列出欄位名稱（不是 0）；被跳過的事件也標示", async () => {
    server = activeServer();
    server.putCard(specExampleCard());
    vi.stubGlobal("fetch", server.fetch);
    renderCard(24);
    const batting = await screen.findByRole("region", { name: "打擊" });
    const notRecorded = within(batting).getByTestId("stat-not-recorded");
    expect(notRecorded).toHaveTextContent(/^本聯盟未記錄：/);
    expect(notRecorded).toHaveTextContent(/失誤/);
    expect(notRecorded).toHaveTextContent(/全壘打/);
    expect(batting.querySelector('[data-stat="batting.e"]')).toBeNull();
    expect(within(batting).getByText("打數").nextSibling).toHaveTextContent("3");
    // 有記錄的格子不會出現「本聯盟未記錄」
    for (const dd of batting.querySelectorAll("[data-stat] dd")) expect(dd).not.toHaveTextContent("本聯盟未記錄");
    expect(screen.getByText("守備位置").nextSibling).toHaveTextContent("本聯盟未記錄");
    const def = screen.getByText("守備（DEF）").closest("li")!;
    fireEvent.click(within(def).getByRole("button", { name: /查看來源/ }));
    expect(within(def).getByText("守備零失誤：本聯盟未記錄，這項不計入")).toBeInTheDocument();
  });

  it("四壞、觸身沒有分開記錄（試辦預設）：顯示一格四死球合計，值用後端的 bb_hp；投手被安打顯示本聯盟未記錄", async () => {
    server = activeServer();
    server.putCard(twoWayCard(30, "2026-04-20"));
    vi.stubGlobal("fetch", server.fetch);
    renderCard(30);
    const batting = await screen.findByRole("region", { name: "打擊" });
    expect(within(batting).getByText("四死球（四壞＋觸身）").nextSibling).toHaveTextContent("1");
    expect(within(batting).queryByText("四壞")).not.toBeInTheDocument();
    expect(within(batting).queryByText("觸身")).not.toBeInTheDocument();
    expect(within(batting).getByTestId("stat-not-recorded")).toHaveTextContent("得分");
    const pitching = screen.getByRole("region", { name: "投球" });
    expect(within(pitching).getByTestId("stat-not-recorded")).toHaveTextContent("被安打");
    expect(pitching.querySelector('[data-stat="pitching.h"]')).toBeNull();
    expect(within(pitching).getByText("三振").nextSibling).toHaveTextContent("3");
  });

  it("四壞、觸身有分開記錄：照原本分開顯示；bb_hp 也未記錄時才顯示本聯盟未記錄", async () => {
    server = activeServer();
    const separate = specExampleCard(60, "2026-06-01");
    separate.stats!.not_recorded = separate.stats!.not_recorded.filter((f) => f !== "batting.bb" && f !== "batting.hp");
    separate.stats!.batting = { ...separate.stats!.batting, bb: 1, hp: 0, bb_hp: 1, pa: 5 };
    const unknown = specExampleCard(61, "2026-06-02");
    unknown.stats!.not_recorded = [...unknown.stats!.not_recorded, "batting.bb_hp"];
    unknown.stats!.batting = { ...unknown.stats!.batting, bb_hp: null };
    server.putCard(separate);
    server.putCard(unknown);
    vi.stubGlobal("fetch", server.fetch);
    const view = renderCard(60);
    const batting = await screen.findByRole("region", { name: "打擊" });
    expect(within(batting).getByText("四壞").nextSibling).toHaveTextContent("1");
    expect(within(batting).getByText("觸身").nextSibling).toHaveTextContent("0");
    expect(within(batting).queryByText("四死球（四壞＋觸身）")).not.toBeInTheDocument();
    view.unmount();

    renderCard(61);
    const batting2 = await screen.findByRole("region", { name: "打擊" });
    expect(within(batting2).getByTestId("stat-not-recorded")).toHaveTextContent("四死球（四壞＋觸身）");
    expect(batting2.querySelector('[data-stat="batting.bb_hp"]')).toBeNull();
  });

  it("投打兼任合併在一張卡；狀態調整期用圖示＋文字", async () => {
    server = activeServer();
    server.putCard(twoWayCard(30, "2026-04-20"));
    server.putCard(absenceCard(31, "2026-04-27"));
    vi.stubGlobal("fetch", server.fetch);
    const view = renderCard(30);
    expect(await screen.findByRole("region", { name: "打擊" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "投球" })).toBeInTheDocument();
    expect(screen.getByText(/投打兼任，合併在這張卡/)).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "投球" })).getByText("2 又 1/3 局")).toBeInTheDocument();
    view.unmount();

    renderCard(31);
    const spd = (await screen.findByText("速度（SPD）")).closest("li")!;
    expect(within(spd).getByText("狀態調整期")).toBeInTheDocument();
    expect(within(spd.querySelector(".life-attr-head") as HTMLElement).getByText("-0.30")).toBeInTheDocument();
    expect(spd.querySelector("[data-trend='adjusting'] svg")).not.toBeNull();
    expect(spd.textContent).not.toMatch(/下降|退步|懲罰|失敗|排名/);
    expect((document.body.textContent ?? "").replaceAll("盜壘失敗", "")).not.toMatch(/下降|退步|懲罰|失敗|排名/);
  });

  it("不計成長的場次依原因顯示中性說明；不認得的代碼顯示通用說明、不顯示原始代碼", async () => {
    server = activeServer();
    server.putCard(beforeActivationCard(40, "2026-03-29"));
    server.putCard({
      ...beforeActivationCard(41, "2026-03-30"),
      skip_growth_reason: "mystery_reason_x",
      score: { home_runs: 1, away_runs: 1, team_runs: 1, opponent_runs: 1, has_innings: true, is_tie: true, team_result: "mystery_result" },
      stats: { ...specExampleCard().stats!, appearance_status: "mystery_status" },
      attributes: [{ ...specExampleCard().attributes[1], events: [{ code: "mystery_event", count: 1, base_value: "0.10", contribution: "0.10" }], skipped_events: [{ code: "mystery_event2", reason: "mystery_skip" }], delta: "0.10", after: "42.10" }],
      counts_for_growth: true,
    });
    vi.stubGlobal("fetch", server.fetch);
    const view = renderCard(40);
    expect(await screen.findByText("這場在角色開通前開賽：保留賽後紀錄，不計入屬性成長。")).toBeInTheDocument();
    view.unmount();

    renderCard(41);
    const con = (await screen.findByText("接觸（CON）")).closest("li")!;
    fireEvent.click(within(con).getByRole("button", { name: /查看來源/ }));
    expect(within(con).getByTestId("source-CON").textContent).toBe("其他紀錄 1 次 → CON +0.10");
    expect(within(con).getByText(/這項紀錄這場沒有採用/)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/mystery/);
    expect(screen.getByText(/結果未定/)).toBeInTheDocument();
  });

  it("已取消保留占位、不列入成果；待核實有文字與圖示", async () => {
    server = activeServer();
    server.putCard(cancelledCard(50, "2026-05-01"));
    server.putCard(needsReviewCard(51, "2026-05-02"));
    vi.stubGlobal("fetch", server.fetch);
    const view = renderCard(50);
    expect(await screen.findByText(/比賽已取消：保留這張卡作為紀錄，不列入成果/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /置頂/ })).not.toBeInTheDocument();
    view.unmount();
    renderCard(51);
    const tag = await screen.findByText(/待核實：這場的計算需要聯盟管理員核實/);
    expect(tag.closest(".life-state")!.querySelector("svg")).not.toBeNull();
  });

  it("別人的卡片或不存在（404）：只顯示找不到，不洩漏任何內容", async () => {
    server = activeServer();
    vi.stubGlobal("fetch", server.fetch);
    renderCard(999);
    expect(await screen.findByText("找不到這張賽後卡。")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "比賽與個人紀錄" })).not.toBeInTheDocument();
  });

  it("離線又沒有資料：說明需要連線", async () => {
    server = activeServer();
    server.putCard(specExampleCard());
    vi.stubGlobal("fetch", server.fetch);
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    onlineManager.setOnline(false);
    renderCard(24);
    expect(await screen.findByText(/目前離線/)).toBeInTheDocument();
  });

  it("徽章與挑戰在後端回空時不顯示", async () => {
    server = activeServer();
    server.putCard(specExampleCard());
    vi.stubGlobal("fetch", server.fetch);
    renderCard(24);
    await screen.findByText("42.00 → 45.51");
    expect(screen.queryByText(/徽章|挑戰/)).not.toBeInTheDocument();
  });
});
