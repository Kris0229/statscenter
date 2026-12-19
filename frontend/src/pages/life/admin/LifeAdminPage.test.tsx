import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { LifeAdminNavItem } from "@/life/admin/LifeAdminNavItem";
import { clearLifeData } from "@/life/lifeCache";
import { FakeLifeAdminServer } from "@/life/testing/fakeLifeAdminServer";

import { LifeAdminPage } from "./LifeAdminPage";

// BL15 驗收 10：野球人生管理頁。

const meState = { role: "admin" };
vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 9, email: "admin@life.test", display_name: "合成管理員", role: meState.role,
      league_id: 1, league_name: "合成聯盟", status: "active", memberships: [],
    },
    isLoading: false,
  }),
}));

let server: FakeLifeAdminServer;
let queryClient: QueryClient;

function renderPage(node = <LifeAdminPage />) {
  vi.stubGlobal("fetch", server.fetch);
  queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/admin/life"]}>{node}</MemoryRouter>
    </QueryClientProvider>,
  );
}

function section(name: string) {
  return screen.getByRole("region", { name });
}

function dialog() {
  return screen.getByRole("dialog");
}

beforeEach(() => {
  meState.role = "admin";
  server = new FakeLifeAdminServer();
});
afterEach(() => vi.unstubAllGlobals());

describe("管理頁入口", () => {
  it("admin 且功能開放：顯示「野球人生管理」並連到 /admin/life；有提醒時名稱提示", async () => {
    server.addJob("failed");
    renderPage(<nav><LifeAdminNavItem /></nav>);
    expect(await screen.findByRole("link", { name: "野球人生管理（有提醒）" })).toHaveAttribute("href", "/admin/life");
  });

  it("功能未開放（404）：不顯示", async () => {
    server.available = false;
    renderPage(<nav><LifeAdminNavItem /></nav>);
    await waitFor(() => expect(server.calls.length).toBe(1));
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("link")).toBeNull();
  });

  it.each(["user", "power", "super_admin"])("%s：不顯示，也不查詢", async (role) => {
    meState.role = role;
    renderPage(<nav><LifeAdminNavItem /></nav>);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByRole("link")).toBeNull();
    expect(server.calls).toHaveLength(0);
  });

  it("功能未開放時直接開頁面：顯示說明，不顯示任何設定", async () => {
    server.available = false;
    renderPage();
    expect(await screen.findByText(/目前沒有開放野球人生管理/)).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "能力開關" })).toBeNull();
  });
});

describe("總覽與聯盟開關", () => {
  it("總覽顯示生效版本、各狀態工作數與提醒（文字＋圖示）", async () => {
    server.addJob("failed");
    server.addJob("pending");
    renderPage();
    const overview = await screen.findByRole("region", { name: "總覽" });
    expect(within(overview).getByText(/第 1 版/)).toBeInTheDocument();
    const warnings = within(overview).getByRole("list", { name: "提醒" });
    expect(within(warnings).getByText(/有失敗的工作/)).toBeInTheDocument();
    expect(warnings.querySelector("svg")).not.toBeNull();
    const counts = within(overview).getByLabelText("各狀態的工作數");
    expect(within(counts).getByText("失敗").nextSibling).toHaveTextContent("1");
    expect(within(counts).getByText("待處理").nextSibling).toHaveTextContent("1");
  });

  it("已定稿比賽超過 10 分鐘未被掃描：提醒結算程序可能沒有在執行，並列出場數", async () => {
    server.unscannedFinalGames = 2;
    renderPage();
    const overview = await screen.findByRole("region", { name: "總覽" });
    const warnings = within(overview).getByRole("list", { name: "提醒" });
    expect(within(warnings).getByText(/結算程序可能沒有在執行/)).toBeInTheDocument();
    expect(within(overview).getByText("超過 10 分鐘仍未掃描的比賽").nextSibling).toHaveTextContent("2 場");
  });

  it("沒有未掃描的比賽：不顯示該提醒與場數", async () => {
    renderPage();
    const overview = await screen.findByRole("region", { name: "總覽" });
    expect(within(overview).queryByText(/結算程序可能沒有在執行/)).toBeNull();
    expect(within(overview).queryByText("超過 10 分鐘仍未掃描的比賽")).toBeNull();
  });

  it("停用要二次確認並說明影響；確認後立即生效，可再恢復", async () => {
    renderPage();
    const sw = await screen.findByRole("region", { name: "聯盟開關" });
    fireEvent.click(within(sw).getByRole("button", { name: "停用野球人生" }));
    const d = dialog();
    expect(within(d).getByText(/球員看不到野球人生的入口與頁面/)).toBeInTheDocument();
    expect(within(d).getByText(/比賽記錄、定稿、戰報完全不受影響/)).toBeInTheDocument();
    expect(server.calls.filter((c) => c.method === "PUT")).toHaveLength(0);
    fireEvent.click(within(d).getByRole("button", { name: "停用" }));
    await waitFor(() => expect(server.enabled).toBe(false));
    expect(server.calls.find((c) => c.method === "PUT")?.body).toEqual({ enabled: false });
    fireEvent.click(await within(section("聯盟開關")).findByRole("button", { name: "恢復野球人生" }));
    fireEvent.click(within(dialog()).getByRole("button", { name: "恢復" }));
    await waitFor(() => expect(server.enabled).toBe(true));
  });
});

describe("能力開關與版本", () => {
  it("每個開關都有中文名稱與計入的成長來源；M1 尚未支援的兩項不可切換", async () => {
    renderPage();
    const caps = await screen.findByRole("region", { name: "能力開關" });
    const sac = await within(caps).findByLabelText("犧牲觸擊與高飛犧牲打");
    expect(sac).toHaveAccessibleDescription(/計入的成長來源：犧牲觸擊、高飛犧牲打（接觸、續航）/);
    for (const name of ["當場可出賽名單", "賽季起訖日"]) {
      const select = within(caps).getByLabelText(name);
      expect(select).toBeDisabled();
      expect(select).toHaveAccessibleDescription(/M1 尚未支援/);
    }
    expect(within(caps).getAllByText("M1 尚未支援")).toHaveLength(2);
  });

  it("儲存後顯示「已儲存、尚未生效」與差異；建立新版本要填原因，建立後列在版本歷史", async () => {
    renderPage();
    const caps = await screen.findByRole("region", { name: "能力開關" });
    fireEvent.change(await within(caps).findByLabelText("犧牲觸擊與高飛犧牲打"), { target: { value: "complete" } });
    fireEvent.click(within(caps).getByRole("button", { name: "儲存設定" }));
    expect(await within(caps).findByText("設定已儲存，尚未生效。確認無誤後請建立新版本。")).toBeInTheDocument();
    const pending = await within(caps).findByRole("list", { name: "尚未生效的變更" });
    expect(pending).toHaveTextContent("犧牲觸擊與高飛犧牲打：無法判定（不計入） → 有完整記錄（計入）");
    expect(server.versions).toHaveLength(1); // 儲存不會自動建立版本

    fireEvent.click(within(caps).getByRole("button", { name: "建立新版本" }));
    fireEvent.click(within(dialog()).getByRole("button", { name: "建立" }));
    expect(within(dialog()).getByText("請填寫原因。")).toBeInTheDocument();
    expect(server.calls.filter((c) => c.method === "POST")).toHaveLength(0);
    fireEvent.change(within(dialog()).getByLabelText(/原因/), { target: { value: "聯盟確認犧牲打完整記錄" } });
    fireEvent.click(within(dialog()).getByRole("button", { name: "建立" }));
    await waitFor(() => expect(server.versions).toHaveLength(2));
    const versions = section("版本歷史");
    const list = await within(versions).findByRole("list", { name: "規則版本（新的在前）" });
    await waitFor(() => expect(list.children[0]).toHaveTextContent("第 2 版目前生效"));
    expect(list.children[0]).toHaveTextContent("犧牲觸擊與高飛犧牲打");
    await waitFor(() => expect(within(caps).queryByRole("list", { name: "尚未生效的變更" })).toBeNull());
  });

  it("儲存後的提示依 PUT 的回應：改回與生效版本相同時，說明不需要建立新版本", async () => {
    server.capabilities.batting_rbi = "complete"; // 已儲存、尚未生效
    renderPage();
    const caps = await screen.findByRole("region", { name: "能力開關" });
    await within(caps).findByRole("list", { name: "尚未生效的變更" });
    fireEvent.change(await within(caps).findByLabelText("打點"), { target: { value: "undetermined" } });
    fireEvent.click(within(caps).getByRole("button", { name: "儲存設定" }));
    expect(await within(caps).findByText("設定已儲存，與生效中的版本相同，不需要建立新版本。")).toBeInTheDocument();
    expect(within(caps).queryByText("設定已儲存，尚未生效。確認無誤後請建立新版本。")).toBeNull();
    await waitFor(() => expect(within(caps).queryByRole("list", { name: "尚未生效的變更" })).toBeNull());
  });

  it("建立版本遇到 503 busy：說明稍後再試，不建立", async () => {
    server.capabilities.batting_rbi = "complete";
    server.busyNext = true;
    renderPage();
    const caps = await screen.findByRole("region", { name: "能力開關" });
    fireEvent.click(await within(caps).findByRole("button", { name: "建立新版本" }));
    fireEvent.change(within(dialog()).getByLabelText(/原因/), { target: { value: "打點" } });
    fireEvent.click(within(dialog()).getByRole("button", { name: "建立" }));
    expect(await within(dialog()).findByText("伺服器正在處理其他更新，請稍後再試。")).toBeInTheDocument();
    expect(server.versions).toHaveLength(1);
  });
});

describe("規則試算", () => {
  it("比較生效版本與目前設定，不同的屬性用文字＋圖示標出", async () => {
    server.capabilities.batting_sacrifices = "complete";
    renderPage();
    const trial = await screen.findByRole("region", { name: "規則試算" });
    fireEvent.change(within(trial).getByLabelText("犧牲觸擊"), { target: { value: "1" } });
    fireEvent.click(within(trial).getByRole("button", { name: "試算" }));
    const table = await within(trial).findByRole("table");
    const con = within(table).getByRole("rowheader", { name: /接觸/ }).closest("tr")!;
    expect(con).toHaveTextContent("不同");
    expect(con).toHaveTextContent("+1.43");
    expect(con).toHaveTextContent("（未記錄，不計入）"); // 生效版本這一側：犧牲打未記錄
    expect(within(trial).getByText(/有 1 項不同/)).toBeInTheDocument();
    const body = server.calls.find((c) => c.path === "/life/admin/trial")!.body as { batting: { sh: number }; initial_attributes: unknown };
    expect(body.batting.sh).toBe(1);
    expect(body.initial_attributes).toBeNull();
  });
});

describe("工作與重排", () => {
  it("依狀態篩選；只有失敗與待核實有重排按鈕", async () => {
    server.addJob("done");
    server.addJob("failed");
    server.addJob("needs_review");
    renderPage();
    const jobs = await screen.findByRole("region", { name: "結算工作" });
    await within(jobs).findByText("#3");
    expect(within(jobs).queryByRole("button", { name: "重排工作 #1" })).toBeNull();
    expect(within(jobs).getByRole("button", { name: "重排工作 #2" })).toBeInTheDocument();
    expect(within(jobs).getByRole("button", { name: "重排工作 #3" })).toBeInTheDocument();
    fireEvent.change(within(jobs).getByLabelText("狀態"), { target: { value: "failed" } });
    await waitFor(() => expect(within(jobs).queryByText("#3")).toBeNull());
    expect(server.calls.some((c) => c.path === "/life/admin/jobs" && c.search === "?state=failed")).toBe(true);
  });

  it("重排必須填原因；網路失敗後再按用同一個識別碼，不會重排兩次", async () => {
    const job = server.addJob("failed");
    server.dropNextRetryResponse = true;
    renderPage();
    const jobs = await screen.findByRole("region", { name: "結算工作" });
    fireEvent.click(await within(jobs).findByRole("button", { name: `重排工作 #${job.id}` }));
    fireEvent.click(within(dialog()).getByRole("button", { name: "重排" }));
    expect(within(dialog()).getByText("請填寫原因。")).toBeInTheDocument();
    fireEvent.change(within(dialog()).getByLabelText(/原因/), { target: { value: "已確認暫時性錯誤" } });
    fireEvent.click(within(dialog()).getByRole("button", { name: "重排" }));
    expect(await within(dialog()).findByText(/無法連線到伺服器/)).toBeInTheDocument();
    fireEvent.click(within(dialog()).getByRole("button", { name: "重排" }));
    expect(await within(jobs).findByText(`工作 #${job.id} 已重新排入，結算程序下一輪會處理。`)).toBeInTheDocument();
    const keys = server.calls.filter((c) => c.path.endsWith("/retry")).map((c) => c.idempotencyKey);
    expect(keys).toHaveLength(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
    expect(server.audit.filter((a) => a.action === "retry_job")).toHaveLength(1);
  });

  it("已不能重排（409）：說明並更新畫面", async () => {
    const job = server.addJob("failed");
    renderPage();
    const jobs = await screen.findByRole("region", { name: "結算工作" });
    fireEvent.click(await within(jobs).findByRole("button", { name: `重排工作 #${job.id}` }));
    Object.assign(job, { state: "done", retryable: false });
    fireEvent.change(within(dialog()).getByLabelText(/原因/), { target: { value: "r" } });
    fireEvent.click(within(dialog()).getByRole("button", { name: "重排" }));
    expect(await within(dialog()).findByText("這筆工作已不是失敗或待核實，畫面已更新。")).toBeInTheDocument();
  });
});

describe("規則試算的輸入上限", () => {
  it("投球只有出局數上限 60，其他欄位與打擊一樣 99", async () => {
    renderPage();
    const trial = await screen.findByRole("region", { name: "規則試算" });
    const pitching = within(trial).getByRole("group", { name: "投球" });
    expect(within(pitching).getByLabelText("出局數")).toHaveAttribute("max", "60");
    expect(within(pitching).getByLabelText("面對打者")).toHaveAttribute("max", "99");
    expect(within(within(trial).getByRole("group", { name: "打擊" })).getByLabelText("打席")).toHaveAttribute("max", "99");
  });
});

describe("稽核紀錄", () => {
  it("新的在前，列出動作、操作者、原因與差異", async () => {
    const job = server.addJob("failed");
    renderPage();
    const sw = await screen.findByRole("region", { name: "聯盟開關" });
    fireEvent.click(within(sw).getByRole("button", { name: "停用野球人生" }));
    fireEvent.click(within(dialog()).getByRole("button", { name: "停用" }));
    await waitFor(() => expect(server.enabled).toBe(false));
    const jobs = section("結算工作");
    fireEvent.click(await within(jobs).findByRole("button", { name: `重排工作 #${job.id}` }));
    fireEvent.change(within(dialog()).getByLabelText(/原因/), { target: { value: "重新排入" } });
    fireEvent.click(within(dialog()).getByRole("button", { name: "重排" }));
    const audit = section("稽核紀錄");
    const list = await within(audit).findByRole("list", { name: "稽核紀錄（新的在前）" });
    await waitFor(() => expect(list.children).toHaveLength(2));
    const [first, second] = Array.from(list.children);
    expect(first).toHaveTextContent("重排工作");
    expect(first).toHaveTextContent("原因：重新排入");
    expect(first).toHaveTextContent("狀態：失敗 → 待處理");
    expect(first).toHaveTextContent("操作者：你");
    expect(second).toHaveTextContent("變更聯盟設定");
    expect(second).toHaveTextContent("聯盟開關：開啟 → 停用");
  });
});

describe("快取", () => {
  it("管理頁的查詢都在 [\"life\"] 底下，登出與切換聯盟時一起清掉", async () => {
    renderPage();
    await screen.findByRole("region", { name: "能力開關" });
    await waitFor(() => expect(queryClient.getQueryCache().findAll({ queryKey: ["life", "admin"] }).length).toBeGreaterThan(3));
    expect(queryClient.getQueryCache().getAll().every((q) => q.queryKey[0] === "life")).toBe(true);
    clearLifeData(queryClient);
    expect(queryClient.getQueryCache().findAll({ queryKey: ["life", "admin"] })).toHaveLength(0);
  });
});
