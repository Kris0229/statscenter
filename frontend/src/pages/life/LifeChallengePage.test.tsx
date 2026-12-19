import { QueryClient, QueryClientProvider, onlineManager } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LifeMe } from "@/api/life";
import { LIFE_ME_QUERY_KEY } from "@/life/lifeCache";
import { FakeLifeServer, reliableTargets } from "@/life/testing/fakeLifeServer";

import { LifeChallengePage } from "./LifeChallengePage";

// BL13b 驗收 3–5：挑戰頁。回應由 FakeLifeServer 控制（handoff/bl13a/README.md 的協定）。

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

function renderPage() {
  vi.stubGlobal("fetch", server.fetch);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const view = render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/life/challenge"]}>
        <Routes>
          <Route path="/life/challenge" element={<LifeChallengePage />} />
          <Route path="/life/games/:gameId" element={<p>賽後卡頁</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { queryClient, ...view };
}

const puts = () => server.calls.filter((c) => c.method === "PUT" && c.path === "/life/characters/12/challenge");
const challengeGets = () => server.calls.filter((c) => c.method === "GET" && c.path === "/life/characters/12/challenge");

async function pick(label: string) {
  const option = await screen.findByRole("radio", { name: new RegExp(label) });
  fireEvent.click(option);
}

function submitButton() {
  return screen.getByRole("button", { name: /選這個目標|改選這個目標|送出中/ });
}

beforeEach(() => {
  sessionStorage.clear();
  onlineManager.setOnline(true);
  Object.defineProperty(navigator, "onLine", { configurable: true, value: true });
  server = activeServer();
});
afterEach(() => {
  vi.unstubAllGlobals();
});

describe("挑戰頁：試辦預設（只顯示個人目標）", () => {
  it("說明不是故障；五個目標都有條件與「不自動判定」原因；不強迫選擇", async () => {
    renderPage();
    expect(await screen.findByText("目前只顯示個人目標")).toBeInTheDocument();
    expect(screen.getByText(/這不是故障，選擇照樣會保留/)).toBeInTheDocument();
    expect(screen.getByText(/目前沒有選目標。可以不選/)).toBeInTheDocument();
    const radios = screen.getAllByRole("radio");
    expect(radios).toHaveLength(5);
    for (const label of ["踏上打擊區", "敲出安打", "選到保送", "拿下三振", "一起上場"]) {
      expect(screen.getByRole("radio", { name: new RegExp(label) })).toBeInTheDocument();
    }
    expect(screen.getByText(/四壞球保送至少 1 次，觸身球不算/)).toBeInTheDocument();
    expect(screen.getAllByText("不自動判定（原因見上方說明）")).toHaveLength(5);
    // 還沒選目標時，送出按鈕停用（不會自動替玩家選）；沒有「略過」按鈕。
    expect(submitButton()).toHaveAttribute("aria-disabled", "true");
    expect(screen.queryByRole("button", { name: "略過這次挑戰" })).not.toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/失敗|懲罰|錯誤|待修/);
  });

  it("選擇：帶 Idempotency-Key；送出中按鈕停用、連點只送一次；挑戰頁與 /me 立刻反映；不提屬性變化", async () => {
    const { queryClient } = renderPage();
    await pick("敲出安打");
    fireEvent.click(submitButton());
    fireEvent.click(submitButton());
    await screen.findByText(/已選定「敲出安打」/);
    expect(puts()).toHaveLength(1);
    expect(puts()[0].headers["idempotency-key"]).toMatch(/.{8,}/);
    expect(puts()[0].body).toEqual({ target_code: "hit" });
    expect(screen.getByText(/選擇不會改變任何屬性/)).toBeInTheDocument();
    const current = screen.getByTestId("current-challenge");
    expect(within(current).getByText("敲出安打")).toBeInTheDocument();
    expect(within(current).getByText("只顯示個人目標")).toBeInTheDocument();
    expect(within(current).getByText(/開始適用/)).toBeInTheDocument();
    const me = queryClient.getQueryData<LifeMe>(LIFE_ME_QUERY_KEY);
    await waitFor(() => expect(me && "player" in me && me.active_challenge?.target_code).toBe("hit"));
    // 成功後丟掉鍵。
    expect(Object.keys(sessionStorage).filter((k) => k.startsWith("life.challengeKey."))).toHaveLength(0);
  });

  it("改選、略過：舊目標標成「已被取代」，略過後沒有進行中的目標", async () => {
    renderPage();
    await pick("敲出安打");
    fireEvent.click(submitButton());
    await screen.findByText(/已選定「敲出安打」/);
    await pick("一起上場");
    fireEvent.click(screen.getByRole("button", { name: "改選這個目標" }));
    await screen.findByText(/已選定「一起上場」/);
    await waitFor(() => expect(screen.getAllByText("已被取代").length).toBeGreaterThan(0));
    expect(screen.getAllByText("已改選其他目標。").length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: "略過這次挑戰" }));
    await screen.findByText(/已略過這次挑戰/);
    expect(puts().at(-1)!.body).toEqual({ target_code: null });
    await screen.findByText(/目前沒有選目標/);
    expect(screen.getAllByText("選擇略過這次挑戰。").length).toBeGreaterThan(0);
  });
});

describe("挑戰頁：送出失敗（BL07 的鍵生命週期）", () => {
  it("網路失敗：保留同一個鍵、先重新讀取原交易結果；重試同一目標送同一個鍵，成功後丟掉", async () => {
    renderPage();
    await pick("敲出安打");
    const getsBefore = challengeGets().length;
    server.failNext.push({ match: (c) => c.method === "PUT", kind: "network" });
    fireEvent.click(submitButton());
    await screen.findByText(/會沿用同一筆選擇，不會重複/);
    expect(challengeGets().length).toBeGreaterThan(getsBefore);
    const firstKey = puts()[0].headers["idempotency-key"];
    expect(sessionStorage.getItem("life.challengeKey.12")).toContain(firstKey);
    fireEvent.click(submitButton());
    await screen.findByText(/已選定「敲出安打」/);
    expect(puts()[1].headers["idempotency-key"]).toBe(firstKey);
    expect(sessionStorage.getItem("life.challengeKey.12")).toBeNull();
  });

  it("伺服器已經收下但回應遺失：重試同一個鍵，伺服器回原筆，不會多一筆選擇", async () => {
    renderPage();
    await pick("踏上打擊區");
    server.failNext.push({ match: (c) => c.method === "PUT", kind: "after-commit-network" });
    fireEvent.click(submitButton());
    await screen.findByText(/會沿用同一筆選擇/);
    // 重新讀取後，畫面已經是伺服器上的目前目標。
    await waitFor(() => expect(within(screen.getByTestId("current-challenge")).getByText("踏上打擊區")).toBeInTheDocument());
    const choiceId = server.challenge.current!.choice_id;
    await pick("踏上打擊區");
    // 目前目標就是它，按鈕停用；改成用同一個目標「略過再選」不在這裡測。直接用假伺服器確認同鍵重送回原筆：
    const key = puts()[0].headers["idempotency-key"];
    const res = await server.fetch("http://localhost/api/v1/life/characters/12/challenge", {
      method: "PUT", headers: { "Idempotency-Key": key }, body: JSON.stringify({ target_code: "plate_appearance" }),
    });
    expect((await res.json()).choice_id).toBe(choiceId);
    expect(server.challenge.recent_results).toHaveLength(0);
  });

  it("503 busy：保留鍵、說明稍後再試；409 idempotency_conflict：丟掉鍵並重新讀取", async () => {
    renderPage();
    await pick("敲出安打");
    server.failNext.push({
      match: (c) => c.method === "PUT",
      kind: new Response(JSON.stringify({ detail: "busy", code: "busy" }), {
        status: 503, headers: { "Content-Type": "application/json", "Retry-After": "5" },
      }),
    });
    fireEvent.click(submitButton());
    await screen.findByText(/伺服器正在處理其他更新，請稍後再試/);
    expect(sessionStorage.getItem("life.challengeKey.12")).not.toBeNull();

    server.failNext.push({
      match: (c) => c.method === "PUT",
      kind: new Response(JSON.stringify({ detail: "conflict", code: "idempotency_conflict" }), {
        status: 409, headers: { "Content-Type": "application/json" },
      }),
    });
    fireEvent.click(submitButton());
    await screen.findByText(/和先前送出、還沒有結果的那一筆內容不同/);
    expect(sessionStorage.getItem("life.challengeKey.12")).toBeNull();
    expect(screen.queryByText(/conflict/)).not.toBeInTheDocument();
  });

  it("422（缺鍵）：說明，不顯示原始錯誤", async () => {
    renderPage();
    await pick("敲出安打");
    server.failNext.push({
      match: (c) => c.method === "PUT",
      kind: new Response(JSON.stringify({ detail: "raw", code: "idempotency_key_required" }), {
        status: 422, headers: { "Content-Type": "application/json" },
      }),
    });
    fireEvent.click(submitButton());
    await screen.findByText(/選擇需要一個識別碼/);
    expect(screen.queryByText("raw")).not.toBeInTheDocument();
  });

  it("換目標時不沿用上一個沒有結論的鍵（避免同鍵不同內容）", async () => {
    renderPage();
    await pick("敲出安打");
    server.failNext.push({ match: (c) => c.method === "PUT", kind: "network" });
    fireEvent.click(submitButton());
    await screen.findByText(/會沿用同一筆選擇/);
    await pick("一起上場");
    fireEvent.click(submitButton());
    await screen.findByText(/已選定「一起上場」/);
    expect(puts()[1].headers["idempotency-key"]).not.toBe(puts()[0].headers["idempotency-key"]);
  });

  it("離線：選擇停用並說明需要連線", async () => {
    renderPage();
    await screen.findAllByRole("radio");
    onlineManager.setOnline(false);
    Object.defineProperty(navigator, "onLine", { configurable: true, value: false });
    fireEvent(window, new Event("offline"));
    expect(await screen.findByText(/目前離線：選擇目標需要連線/)).toBeInTheDocument();
    for (const radio of screen.getAllByRole("radio")) expect(radio).toBeDisabled();
    expect(puts()).toHaveLength(0);
  });
});

describe("挑戰頁：狀態與可判定性", () => {
  it("兩個時間開關都開：可判定的目標標示「可以自動判定」，保送沒分開記錄時說明原因", async () => {
    server.challenge.personal_goal_only = false;
    server.challenge.personal_goal_reason = null;
    server.challenge.available_targets = reliableTargets(false);
    renderPage();
    expect(await screen.findAllByText("本聯盟可以自動判定")).toHaveLength(4);
    expect(screen.getByText(/不自動判定：本聯盟未記錄這項數據/)).toBeInTheDocument();
    expect(screen.queryByText("目前只顯示個人目標")).not.toBeInTheDocument();
    await pick("敲出安打");
    fireEvent.click(submitButton());
    await screen.findByText(/已選定「敲出安打」/);
    expect(within(screen.getByTestId("current-challenge")).getByText("已選定，等待下一場")).toBeInTheDocument();
  });

  it("七種狀態都有中文與圖示", async () => {
    server.challenge.personal_goal_only = false;
    server.challenge.current = {
      choice_id: 9, target_code: "hit", status: "waiting_previous", reason_code: "previous_game_not_final",
      selected_at: "2026-04-10T01:00:00Z", effective_after: "2026-04-10T01:00:00Z", game_id: null,
    };
    const item = (id: number, status: string, reason: string | null, gameId: number | null = null) => ({
      choice_id: id, target_code: "walk", status, reason_code: reason, selected_at: "2026-04-01T01:00:00Z",
      game_id: gameId, game_date: gameId ? "2026-04-02" : null,
    });
    server.challenge.recent_results = [
      item(8, "achieved", null, 31),
      item(7, "not_achieved", "target_not_met", 30),
      item(6, "superseded", "replaced_by_new_choice"),
      item(5, "archived", "season_archived"),
      item(4, "personal_goal_only", "unreliable_game_order"),
      item(3, "selected", null),
    ];
    const { container } = renderPage();
    await screen.findByTestId("current-challenge");
    for (const label of ["等待前場結果", "挑戰達成", "這場未達成", "已被取代", "季末封存", "只顯示個人目標", "已選定，等待下一場"]) {
      const tags = screen.getAllByText(label);
      const tag = tags.find((t) => t.closest("[data-challenge-status]"));
      expect(tag, label).toBeTruthy();
      expect(tag!.closest("[data-challenge-status]")!.querySelector("svg")).not.toBeNull();
    }
    expect(screen.getAllByText(/不影響任何屬性/).length).toBeGreaterThan(0);
    expect(container.textContent).not.toMatch(/失敗|懲罰|season_archived|target_not_met/);
    // 等待前場：沒有 waiting_game 欄位時退回一般說明。
    expect(screen.getByTestId("waiting-for")).toHaveTextContent("正在等待球隊較早開賽、還沒有定稿的比賽");
  });

  it("等待前場：有 waiting_game 時說出在等哪一場", async () => {
    server.challenge.personal_goal_only = false;
    server.challenge.current = {
      choice_id: 9, target_code: "hit", status: "waiting_previous", reason_code: "previous_game_not_final",
      selected_at: "2026-04-10T01:00:00Z", effective_after: "2026-04-10T01:00:00Z", game_id: null,
    };
    server.waitingGame = { game_id: 40, game_date: "2026-04-12", opponent: "黃昏測試隊", game_code: "G-40" };
    renderPage();
    expect(await screen.findByTestId("waiting-for")).toHaveTextContent(/正在等待 2026\/4\/12 對 黃昏測試隊（場次 G-40） ?定稿/);
  });

  it("最近結果：有 last_result 用它；沒有這個欄位時從 recent_results 找最近一筆已結算的", async () => {
    server.challenge.recent_results = [
      { choice_id: 6, target_code: "hit", status: "superseded", reason_code: "skipped_by_player", selected_at: "2026-04-03T01:00:00Z", game_id: null, game_date: null },
      { choice_id: 5, target_code: "walk", status: "not_achieved", reason_code: "target_not_met", selected_at: "2026-04-01T01:00:00Z", game_id: 30, game_date: "2026-04-02" },
    ];
    const first = renderPage();
    const last = await screen.findByTestId("last-result");
    expect(within(last).getByText("選到保送")).toBeInTheDocument();
    expect(within(last).getByText(/這場未達成，不影響任何屬性/)).toBeInTheDocument();
    expect(within(last).getByRole("link", { name: "2026/4/2 的賽後卡" })).toHaveAttribute("href", "/life/games/30");
    first.unmount();

    server.challenge.last_result = {
      choice_id: 4, target_code: "appearance", status: "achieved", reason_code: null,
      selected_at: "2026-03-30T01:00:00Z", game_id: 29, game_date: "2026-03-31",
    };
    renderPage();
    const last2 = await screen.findByTestId("last-result");
    expect(within(last2).getByText("一起上場")).toBeInTheDocument();
    expect(within(last2).getByText("挑戰達成")).toBeInTheDocument();
  });

  it("聯盟已可自動判定、目前選擇仍是個人目標：過渡說明「下一場起自動判定，不需要重選」；試辦預設時不出現", async () => {
    server.challenge.current = {
      choice_id: 9, target_code: "hit", status: "personal_goal_only", reason_code: "unreliable_game_time",
      selected_at: "2026-04-10T01:00:00Z", effective_after: "2026-04-10T01:00:00Z", game_id: null,
    };
    const first = renderPage();
    await screen.findByTestId("current-challenge");
    expect(screen.queryByTestId("auto-judge-transition")).not.toBeInTheDocument();
    first.unmount();

    server.challenge.personal_goal_only = false;
    server.challenge.personal_goal_reason = null;
    server.challenge.available_targets = reliableTargets(true);
    renderPage();
    const note = await screen.findByTestId("auto-judge-transition");
    expect(note).toHaveTextContent("從下一場比賽起自動判定，不需要重選");
    // 過渡時不同時顯示「不會自動授章」的一般說明，避免互相矛盾。
    expect(screen.queryByText(/但不會自動授章/)).not.toBeInTheDocument();
    expect(screen.queryByText("目前只顯示個人目標")).not.toBeInTheDocument();
  });

  it("挑戰頁沒有「扣分」字眼；副標說沒達成也不影響任何屬性", async () => {
    server.challenge.recent_results = [
      { choice_id: 5, target_code: "walk", status: "not_achieved", reason_code: "target_not_met", selected_at: "2026-04-01T01:00:00Z", game_id: 30, game_date: "2026-04-02" },
      { choice_id: 4, target_code: "hit", status: "archived", reason_code: "season_archived", selected_at: "2026-03-01T01:00:00Z", game_id: null, game_date: null },
    ];
    const { container } = renderPage();
    expect(await screen.findByText(/沒達成也不影響任何屬性/)).toBeInTheDocument();
    await screen.findByTestId("last-result");
    expect(container.textContent).not.toMatch(/扣分|不扣/);
  });

  it("不認得的狀態、原因：通用說明，不顯示原始代碼", async () => {
    server.challenge.current = {
      choice_id: 9, target_code: "brand_new_target", status: "brand_new_status", reason_code: "brand_new_reason",
      selected_at: "2026-04-10T01:00:00Z", effective_after: "2026-04-10T01:00:00Z", game_id: null,
    };
    const { container } = renderPage();
    await screen.findByTestId("current-challenge");
    expect(container.textContent).not.toMatch(/brand_new/);
    expect(screen.getByText("處理中")).toBeInTheDocument();
  });

  it("封存的角色：唯讀，說明不能再選", async () => {
    server.state!.status = "archived";
    renderPage();
    expect(await screen.findByText(/本季角色已封存，不能再選目標/)).toBeInTheDocument();
    for (const radio of screen.getAllByRole("radio")) expect(radio).toBeDisabled();
  });

  it("挑戰端點回 404（例如聯盟關閉）：顯示找不到，不崩潰", async () => {
    server.failNext.push({
      match: (c) => c.path.endsWith("/challenge"),
      kind: new Response(JSON.stringify({ detail: "not found", code: "not_found" }), {
        status: 404, headers: { "Content-Type": "application/json" },
      }),
    });
    renderPage();
    expect(await screen.findByText(/找不到這個角色的挑戰/)).toBeInTheDocument();
  });
});
