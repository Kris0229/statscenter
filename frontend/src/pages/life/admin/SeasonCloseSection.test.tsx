import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FakeLifeAdminServer } from "@/life/testing/fakeLifeAdminServer";

import { LifeAdminPage } from "./LifeAdminPage";

// BL14b 驗收 1：管理頁的封季流程（handoff/bl14a/README.md §2.1、§2.2、§4）。

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 9, email: "admin@life.test", display_name: "合成管理員", role: "admin",
      league_id: 1, league_name: "合成聯盟", status: "active", memberships: [],
    },
    isLoading: false,
  }),
}));

let server: FakeLifeAdminServer;

function renderPage() {
  vi.stubGlobal("fetch", server.fetch);
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={["/admin/life"]}>
        <LifeAdminPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function closeSection() {
  const region = await screen.findByRole("region", { name: "封季" });
  await within(region).findByRole("combobox", { name: "賽季" });
  return region;
}

const closes = () => server.calls.filter((c) => c.method === "POST" && c.path.endsWith("/close"));

function fillReason(region: HTMLElement, text = "賽程全部結束，正式封季") {
  fireEvent.change(within(region).getByRole("textbox", { name: /封季原因/ }), { target: { value: text } });
}

async function confirmClose(region: HTMLElement) {
  fireEvent.click(within(region).getByRole("button", { name: "封季" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "確定封季" }));
}

beforeEach(() => {
  server = new FakeLifeAdminServer();
});
afterEach(() => vi.unstubAllGlobals());

describe("封季", () => {
  it("頁首的頁內連結：每個區塊都連到該區塊的標題，封季在其中", async () => {
    renderPage();
    const nav = await screen.findByRole("navigation", { name: "管理頁區塊" });
    const links = within(nav).getAllByRole("link");
    expect(links.map((l) => l.textContent)).toEqual(["總覽", "聯盟開關", "能力開關", "規則試算", "封季", "結算工作", "稽核紀錄"]);
    await closeSection();
    await screen.findByRole("heading", { name: "結算工作" });
    for (const link of links) {
      const target = link.getAttribute("href")!.slice(1);
      expect(document.getElementById(target), target).not.toBeNull();
    }
    expect(within(nav).getByRole("link", { name: "封季" })).toHaveAttribute("href", "#life-admin-close-title");
  });

  it("預設選目前賽季；擋住時列出項目與識別碼，不能封季並說明原因", async () => {
    server.closeCheck(3, {
      blockers: [
        { code: "reopened_games", count: 1, ids: [41] },
        { code: "lagging_characters", count: 2, ids: [7, 8] },
      ],
      exceptions: [{ code: "unfinished_games", count: 2, ids: [50, 51] }],
    });
    renderPage();
    const region = await closeSection();
    expect(within(region).getByRole("combobox", { name: "賽季" })).toHaveValue("3");
    expect(await within(region).findByText("有 2 項擋住封季，處理完才可以封季。")).toBeInTheDocument();
    const blockers = within(region).getByRole("list", { name: "擋住封季的項目" });
    expect(blockers).toHaveTextContent("仍有已重開、還沒重新定稿的比賽：1 項（比賽 #41）");
    expect(blockers).toHaveTextContent("仍有已確認的角色還沒跟上最新的結算進度：2 項（角色 #7、#8）");
    expect(within(region).getByLabelText("這一季的角色數")).toHaveTextContent("已確認的角色12 個");
    fillReason(region);
    fireEvent.click(within(region).getByRole("checkbox", { name: /未開打、進行中或延賽/ }));
    const button = within(region).getByRole("button", { name: "封季" });
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(within(region).getByTestId("close-why")).toHaveTextContent("還有擋住封季的項目");
    fireEvent.click(button);
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(closes()).toHaveLength(0);
    // 不出現任何代碼原文
    expect(region.textContent).not.toMatch(/reopened_games|lagging_characters|unfinished_games/);
  });

  it("例外要逐項勾選、原因必填；再次確認的對話框說明影響；送出帶例外清單與 Idempotency-Key；封季後顯示時間與結果", async () => {
    server.closeCheck(3, {
      exceptions: [
        { code: "unfinished_games", count: 2, ids: [50, 51] },
        { code: "draft_characters", count: 1, ids: [77] },
      ],
      unfinished_games: [
        { game_id: 50, game_date: "2026-11-20", home_team_name: "合成紅隊", away_team_name: "合成藍隊", status: "scheduled" },
        { game_id: 51, game_date: "2026-11-27", home_team_name: "合成藍隊", away_team_name: "合成紅隊", status: "postponed" },
      ],
    });
    renderPage();
    const region = await closeSection();
    const button = await within(region).findByRole("button", { name: "封季" });
    // 未完成的比賽列出日期、對戰與狀態，讓管理員知道是哪幾場
    const games = within(region).getByRole("list", { name: "未完成的比賽" });
    const rows = within(games).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("2026-11-20 合成藍隊（客）對 合成紅隊（主）・未開賽（比賽 #50）");
    expect(rows[1]).toHaveTextContent("2026-11-27 合成紅隊（客）對 合成藍隊（主）・延賽（比賽 #51）");
    expect(region.textContent).not.toMatch(/scheduled|postponed/);
    // 每場連到既有的計分頁（比賽列表給 admin 的同一個入口）
    expect(within(rows[0]).getByRole("link", { name: "前往計分頁" })).toHaveAttribute("href", "/games/50/score-entry");
    expect(within(rows[1]).getByRole("link", { name: "前往計分頁" })).toHaveAttribute("href", "/games/51/score-entry");
    // 草稿角色只有計數與識別碼，沒有姓名
    expect(within(region).getByRole("checkbox", { name: /草稿角色/ })).toHaveAccessibleName(/1 項\s*（角色 #77）/);
    expect(within(region).getByTestId("close-why")).toHaveTextContent("請逐項勾選確認下列例外。");
    fireEvent.click(within(region).getByRole("checkbox", { name: /未開打、進行中或延賽/ }));
    expect(button).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(within(region).getByRole("checkbox", { name: /草稿角色/ }));
    expect(within(region).getByTestId("close-why")).toHaveTextContent("請填寫封季原因。");
    fillReason(region, "   ");
    expect(button).toHaveAttribute("aria-disabled", "true");
    fillReason(region);
    expect(within(region).queryByTestId("close-why")).toBeNull();

    fireEvent.click(button);
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("確定封季：2026 合成季？");
    expect(dialog).toHaveTextContent("封季後不能取消。");
    expect(dialog).toHaveTextContent("這一季 12 個已確認的角色會封存，1 個草稿角色也會一併封存。");
    expect(dialog).toHaveTextContent("這一季不能再建立角色");
    expect(dialog).toHaveTextContent("年度報告由背景結算程序產生，通常在下次排程執行後出現。");
    fireEvent.click(within(dialog).getByRole("button", { name: "確定封季" }));

    const result = await screen.findByTestId("close-result");
    expect(result).toHaveTextContent("封存的已確認角色12 個");
    expect(result).toHaveTextContent("一併封存的草稿1 個");
    expect(result).toHaveTextContent("仍有未開打、進行中或延賽的場次（2 項）");
    expect(screen.getByTestId("close-worker-note")).toHaveTextContent("年度報告由背景結算程序產生，通常在下次排程執行後出現。");
    expect(screen.getByTestId("season-closed")).toHaveTextContent("2026 合成季 已封季");
    expect(screen.getByTestId("season-closed")).toHaveTextContent("封季時間：");
    expect(screen.getByTestId("closed-reason")).toHaveTextContent("賽程全部結束，正式封季");
    const post = closes()[0];
    expect(post.idempotencyKey).toBeTruthy();
    expect(post.body).toEqual({
      reason: "賽程全部結束，正式封季",
      accepted_exceptions: [
        { code: "unfinished_games", count: 2 },
        { code: "draft_characters", count: 1 },
      ],
    });
  });

  it("檢查結果過期（409）：用伺服器的最新結果重畫、清掉勾選，請管理員重新確認；再送用新的識別碼", async () => {
    server.closeCheck(3, { exceptions: [{ code: "unfinished_games", count: 2, ids: [50, 51] }] });
    server.changeBeforeNextClose = (check) => {
      check.exceptions = [{ code: "unfinished_games", count: 3, ids: [50, 51, 52] }];
    };
    renderPage();
    const region = await closeSection();
    fireEvent.click(await within(region).findByRole("checkbox", { name: /未開打/ }));
    fillReason(region);
    await confirmClose(region);
    expect(await within(region).findByText(/檢查結果在你確認後有變動/)).toBeInTheDocument();
    const box = within(region).getByRole("checkbox", { name: /未開打/ });
    expect(box).toHaveAccessibleName(/3 項/);
    expect(box).not.toBeChecked();
    expect(within(region).getByRole("button", { name: "封季" })).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(box);
    await confirmClose(region);
    await screen.findByTestId("close-result");
    expect(closes()).toHaveLength(2);
    expect(closes()[1].idempotencyKey).not.toBe(closes()[0].idempotencyKey);
    expect(closes()[1].body).toMatchObject({ accepted_exceptions: [{ code: "unfinished_games", count: 3 }] });
  });

  it("送出時變成擋住（409 season_close_blocked）：顯示最新的擋住項目", async () => {
    server.closeCheck(3);
    server.changeBeforeNextClose = (check) => {
      check.blockers = [{ code: "open_jobs", count: 1, ids: [900] }];
    };
    renderPage();
    const region = await closeSection();
    await within(region).findByRole("button", { name: "封季" });
    fillReason(region);
    await confirmClose(region);
    expect(await within(region).findByText(/這一季還有擋住封季的項目/)).toBeInTheDocument();
    expect(within(region).getByRole("list", { name: "擋住封季的項目" })).toHaveTextContent("工作 #900");
  });

  it("503 busy：說明稍後再試；再按沿用同一個識別碼", async () => {
    server.closeCheck(3);
    server.busyNext = true;
    renderPage();
    const region = await closeSection();
    await within(region).findByRole("button", { name: "封季" });
    fillReason(region);
    await confirmClose(region);
    expect(await within(region).findByText("伺服器正在處理其他更新，請稍後再試。")).toBeInTheDocument();
    await confirmClose(region);
    await screen.findByTestId("close-result");
    expect(closes()).toHaveLength(2);
    expect(closes()[1].idempotencyKey).toBe(closes()[0].idempotencyKey);
  });

  it("網路中斷但伺服器已封季：重新讀取狀態，顯示已封季，不會再送一次", async () => {
    server.closeCheck(3);
    server.dropNextCloseResponse = true;
    renderPage();
    const region = await closeSection();
    await within(region).findByRole("button", { name: "封季" });
    fillReason(region);
    await confirmClose(region);
    expect(await screen.findByTestId("season-closed")).toHaveTextContent("2026 合成季 已封季");
    expect(screen.getByTestId("season-closed")).toHaveTextContent(/連線中斷，無法確定封季是否完成/);
    expect(closes()).toHaveLength(1);
  });

  it("選已封季的賽季：顯示封季時間，不顯示封季按鈕", async () => {
    server.closeCheck(2, {
      already_closed: true, closed_at: "2025-12-01T02:00:00Z", closed_reason: "2025 合成季例行賽結束",
      character_counts: { active: 0, draft: 0, archived: 9 },
    });
    renderPage();
    const region = await closeSection();
    fireEvent.change(within(region).getByRole("combobox", { name: "賽季" }), { target: { value: "2" } });
    const closed = await screen.findByTestId("season-closed");
    expect(closed).toHaveTextContent("2025 合成季 已封季");
    expect(closed).toHaveTextContent("2025-12-01");
    expect(within(closed).getByTestId("closed-reason")).toHaveTextContent("2025 合成季例行賽結束");
    expect(closed).toHaveTextContent("已封存的角色9 個");
    expect(within(region).queryByRole("button", { name: "封季" })).toBeNull();
    await waitFor(() => expect(server.calls.some((c) => c.path === "/life/admin/seasons/2/close-check")).toBe(true));
  });

  it("未完成比賽清單與列表共用「進行中」判斷：scheduled 且 data_version > 0 顯示進行中（T42 修正 1）", async () => {
    server.closeCheck(3, {
      exceptions: [{ code: "unfinished_games", count: 2, ids: [60, 61] }],
      unfinished_games: [
        {
          game_id: 60,
          game_date: "2026-11-20",
          home_team_name: "合成紅隊",
          away_team_name: "合成藍隊",
          status: "scheduled",
          data_version: 0,
        },
        {
          game_id: 61,
          game_date: "2026-11-21",
          home_team_name: "合成藍隊",
          away_team_name: "合成紅隊",
          status: "scheduled",
          data_version: 2,
        },
      ],
    });
    renderPage();
    const region = await closeSection();
    const games = await within(region).findByRole("list", { name: "未完成的比賽" });
    const rows = within(games).getAllByRole("listitem");
    expect(rows[0]).toHaveTextContent("2026-11-20 合成藍隊（客）對 合成紅隊（主）・未開賽（比賽 #60）");
    expect(rows[1]).toHaveTextContent("2026-11-21 合成紅隊（客）對 合成藍隊（主）・進行中（比賽 #61）");
  });
});
