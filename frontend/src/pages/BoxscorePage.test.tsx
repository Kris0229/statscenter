import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { Boxscore, BoxscoreTeamSide, LineupRowOut, PitchingLineOut } from "@/api/types";
import { BoxscorePage } from "./BoxscorePage";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchBoxscore: vi.fn(),
    fetchLineup: vi.fn(),
    fetchPitchingLines: vi.fn(),
    fetchReportImage: vi.fn(),
    fetchReportsForGame: vi.fn(),
    fetchGameMedia: vi.fn(),
    reopenGame: vi.fn(),
    voidGame: vi.fn(),
  };
});

let mockUserRole: "admin" | "player" = "admin";

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "admin@x.test", display_name: "Admin", role: mockUserRole,
      league_id: 1, league_name: "L", status: "active",
    },
  }),
}));

const NOTES = { "2B": [], "3B": [], HR: ["Ghost #1"], SB: [], LOB: null };

function side(teamId: number, teamName: string, withGhost: boolean): BoxscoreTeamSide {
  const batting: BoxscoreTeamSide["batting"] = [
    {
      order: 1, sub: 0, player_id: teamId * 10 + 1, name: `${teamName}一號`, is_ghost: false,
      pos: "P", ab: 4, r: 1, h: 1, rbi: 0, bb: 0, so: 1, avg: ".250",
    },
  ];
  const pitching: BoxscoreTeamSide["pitching"] = [
    {
      player_id: teamId * 10 + 1, name: `${teamName}一號`, is_ghost: false, ip: "6.0",
      h: 1, r: 1, er: 1, bb: 0, so: 1, hr: 0, era: "1.17", decision: "W",
    },
  ];
  if (withGhost) {
    batting.push(
      {
        order: 2, sub: 0, player_id: null, name: "Ghost #1", is_ghost: true,
        pos: null, ab: 3, r: 2, h: 2, rbi: 2, bb: 0, so: 0, avg: null,
      },
      {
        order: 3, sub: 0, player_id: null, name: "Ghost #2", is_ghost: true,
        pos: null, ab: 3, r: 0, h: 0, rbi: 0, bb: 0, so: 1, avg: null,
      },
    );
    pitching.push({
      player_id: null, name: "Ghost #1", is_ghost: true, ip: "1.0",
      h: 0, r: 0, er: 0, bb: 0, so: 1, hr: 0, era: "0.00", decision: null,
    });
  }
  return {
    team: { id: teamId, name: teamName, logo_url: null },
    batting,
    batting_notes: withGhost ? NOTES : { ...NOTES, HR: [] },
    pitching,
  };
}

const BOXSCORE: Boxscore = {
  game: {
    id: 7, date: "2026-05-01", venue: null, code: "GH1", status: "final",
    data_version: 9, mvp_roster_id: null,
  },
  line_score: {
    home: [0, 2, 0, 1, 0, 0],
    away: [0, 0, 1, 0, 0, 0, 0],
    home_totals: { r: 3, h: 3, e: 0 },
    away_totals: { r: 1, h: 1, e: 0 },
  },
  home: side(10, "主隊", true),
  away: side(20, "客隊", false),
} as Boxscore;

function lineupRow(over: Partial<LineupRowOut>): LineupRowOut {
  return {
    id: 1, roster_id: null, player_id: null, name: "", number: null, is_ghost: false, ghost_no: null,
    bat_order: 1, sub_index: 0, is_pinch: false, position_id: null, position_code: null,
    position_name_zh: null, ...over,
  } as LineupRowOut;
}

function pitchingRow(over: Partial<PitchingLineOut>): PitchingLineOut {
  return { id: 1, roster_id: null, player_id: null, name: "", number: null, is_ghost: false, ghost_no: null, ...over } as PitchingLineOut;
}

beforeAll(() => {
  // Radix Select needs these to open in jsdom.
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
});

beforeEach(() => {
  mockUserRole = "admin";
  vi.clearAllMocks();
  vi.mocked(apiClient.fetchBoxscore).mockResolvedValue(BOXSCORE);
  vi.mocked(apiClient.fetchLineup).mockImplementation(async (_gameId: number, teamId: number) =>
    teamId === 10
      ? [
          lineupRow({ id: 1, roster_id: 101, player_id: 101, name: "主隊一號", number: 1 }),
          lineupRow({ id: 2, name: "Ghost #1", is_ghost: true, ghost_no: 1, bat_order: 2 }),
          lineupRow({ id: 3, name: "Ghost #2", is_ghost: true, ghost_no: 2, bat_order: 3 }),
        ]
      : [lineupRow({ id: 4, roster_id: 201, player_id: 201, name: "客隊一號", number: 1 })],
  );
  vi.mocked(apiClient.fetchPitchingLines).mockImplementation(async (_gameId: number, teamId?: number) =>
    teamId === 10
      ? [
          pitchingRow({ id: 1, roster_id: 101, player_id: 101, name: "主隊一號", number: 1 }),
          pitchingRow({ id: 2, name: "Ghost #1", is_ghost: true, ghost_no: 1 }),
        ]
      : [pitchingRow({ id: 3, roster_id: 201, player_id: 201, name: "客隊一號", number: 1 })],
  );
  vi.mocked(apiClient.fetchReportImage).mockRejectedValue(new Error("no image in tests"));
  vi.mocked(apiClient.fetchReportsForGame).mockResolvedValue([]);
  vi.mocked(apiClient.fetchGameMedia).mockResolvedValue([]);
});

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter
        initialEntries={["/games/7/boxscore"]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <Routes>
          <Route path="/games/:gameId/boxscore" element={<BoxscorePage />} />
          <Route path="/games/:gameId/score-entry" element={<div>計分頁畫面</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("BoxscorePage — Ghost rows", () => {
  it("shows Ghost batters as plain text with — for AVG, real batters as links", async () => {
    renderPage();
    const ghostCell = await screen.findAllByText("Ghost #1");
    // batting row for Ghost #1 (first table occurrence in the home batting table)
    const ghostBattingRow = ghostCell
      .map((el) => el.closest("tr"))
      .find((tr) => tr && within(tr).queryByText("—"));
    expect(ghostBattingRow).toBeTruthy();
    expect(within(ghostBattingRow!).queryByRole("link")).toBeNull();
    const cells = within(ghostBattingRow!).getAllByRole("cell");
    expect(cells[cells.length - 1]).toHaveTextContent("—");

    const ghost2Row = screen.getByText("Ghost #2").closest("tr")!;
    expect(within(ghost2Row).queryByRole("link")).toBeNull();

    // a real player is still a link to their page, with their AVG
    const realLinks = screen.getAllByRole("link", { name: "主隊一號" });
    expect(realLinks[0]).toHaveAttribute("href", "/players/101");
    expect(within(realLinks[0].closest("tr")!).getByText(".250")).toBeInTheDocument();
  });

  it("shows a Ghost pitcher without a link or decision", async () => {
    renderPage();
    await screen.findAllByText("Ghost #1");
    const pitcherRows = screen
      .getAllByText("Ghost #1")
      .map((el) => el.closest("tr")!)
      .filter((tr) => within(tr).queryByText("1.0"));
    expect(pitcherRows).toHaveLength(1);
    expect(within(pitcherRows[0]).queryByRole("link")).toBeNull();
  });

  it("does not offer Ghosts in the MVP picker", async () => {
    renderPage();
    const mvpSection = (await screen.findByText("MVP")).parentElement!;
    const trigger = within(mvpSection).getByRole("combobox");
    await waitFor(() => expect(trigger).not.toBeDisabled());
    fireEvent.pointerDown(trigger, { button: 0, ctrlKey: false, pointerType: "mouse" });
    fireEvent.click(trigger);

    const listbox = await screen.findByRole("listbox");
    const options = within(listbox).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["未設定", "主隊一號", "客隊一號"]);
    expect(options.some((o) => o?.startsWith("Ghost"))).toBe(false);
  });
});

describe("BoxscorePage — T42 修正", () => {
  it("opens ConfirmDialog instead of window.prompt when reopening a finalized game", async () => {
    const promptSpy = vi.spyOn(window, "prompt").mockReturnValue("不應被呼叫");
    vi.mocked(apiClient.reopenGame).mockResolvedValue({
      id: 7,
      status: "reopened",
      data_version: 10,
    } as never);

    renderPage();
    const reopenBtn = await screen.findByRole("button", { name: "重新開放修訂" });
    fireEvent.click(reopenBtn);

    expect(promptSpy).not.toHaveBeenCalled();
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("確定要重新開放修訂這場比賽？")).toBeInTheDocument();

    // 空原因不送出並顯示提示
    fireEvent.click(within(dialog).getByRole("button", { name: "重新開放修訂" }));
    expect(within(dialog).getByText("請填寫重開修訂原因。")).toBeInTheDocument();
    expect(apiClient.reopenGame).not.toHaveBeenCalled();

    // 填寫原因後送出並導回計分頁
    const reasonInput = within(dialog).getByLabelText(/重開修訂原因/);
    fireEvent.change(reasonInput, { target: { value: "  修正安打數  " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "重新開放修訂" }));

    await waitFor(() => {
      expect(apiClient.reopenGame).toHaveBeenCalledWith(7, "修正安打數", 9);
    });
    expect(await screen.findByText("計分頁畫面")).toBeInTheDocument();
    promptSpy.mockRestore();
  });

  it("uses 四壞 in batting and pitching headers and 未設定 for non-admin MVP", async () => {
    mockUserRole = "player";
    renderPage();

    await screen.findAllByText("客隊一號");
    expect(screen.getAllByText("四壞").length).toBeGreaterThanOrEqual(4);
    expect(screen.queryByText("保送")).toBeNull();
    expect(await screen.findByText("未設定")).toBeInTheDocument();
    expect(screen.queryByText("尚未設定")).toBeNull();
  });

  it("shows 進行中 when scheduled game already has saved data, and 未開賽 when data_version is 0", async () => {
    vi.mocked(apiClient.fetchBoxscore).mockResolvedValueOnce({
      ...BOXSCORE,
      game: { ...BOXSCORE.game, status: "scheduled", data_version: 2 },
    });
    const { unmount } = renderPage();
    expect(await screen.findByText("進行中")).toBeInTheDocument();
    unmount();

    vi.mocked(apiClient.fetchBoxscore).mockResolvedValueOnce({
      ...BOXSCORE,
      game: { ...BOXSCORE.game, status: "scheduled", data_version: 0 },
    });
    renderPage();
    expect(await screen.findByText("未開賽")).toBeInTheDocument();
  });
});

describe("BoxscorePage — T49 作廢比賽站內確認視窗", () => {
  it("opens ConfirmDialog instead of window.prompt/confirm, blocks empty reason, preserves conflict error, and submits trimmed reason", async () => {
    const promptSpy = vi.spyOn(window, "prompt").mockReturnValue("不應被呼叫");
    const confirmSpy = vi.spyOn(window, "confirm").mockReturnValue(true);

    vi.mocked(apiClient.voidGame)
      .mockRejectedValueOnce(new apiClient.ApiError(409, "stale data_version: expected 10", "conflict"))
      .mockResolvedValueOnce({ id: 7, status: "void", data_version: 10 } as never);

    renderPage();
    const voidBtn = await screen.findByRole("button", { name: "作廢比賽" });
    fireEvent.click(voidBtn);

    expect(promptSpy).not.toHaveBeenCalled();
    expect(confirmSpy).not.toHaveBeenCalled();

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("確定要作廢這場比賽？")).toBeInTheDocument();
    expect(within(dialog).getByText(/資料仍會保留，但不會列入排行榜與戰績統計/)).toBeInTheDocument();

    // 空白原因阻擋送出
    fireEvent.click(within(dialog).getByRole("button", { name: "作廢比賽" }));
    expect(within(dialog).getByText("請填寫作廢原因。")).toBeInTheDocument();
    expect(apiClient.voidGame).not.toHaveBeenCalled();

    // 取消不會送出
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(apiClient.voidGame).not.toHaveBeenCalled();

    // 重開後欄位已清空，遇到版本衝突時保留對話框並顯示衝突訊息
    fireEvent.click(screen.getByRole("button", { name: "作廢比賽" }));
    const dialog2 = await screen.findByRole("dialog");
    const reasonInput = within(dialog2).getByLabelText(/作廢原因/);
    expect(reasonInput).toHaveValue("");

    fireEvent.change(reasonInput, { target: { value: "  大雨提前取消  " } });
    fireEvent.click(within(dialog2).getByRole("button", { name: "作廢比賽" }));

    await waitFor(() => {
      expect(apiClient.voidGame).toHaveBeenNthCalledWith(1, 7, "大雨提前取消", 9);
    });
    expect(await within(dialog2).findByText(/資料已被其他人更新/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();

    // 再次送出成功後關閉對話框
    fireEvent.click(within(dialog2).getByRole("button", { name: "作廢比賽" }));
    await waitFor(() => {
      expect(apiClient.voidGame).toHaveBeenNthCalledWith(2, 7, "大雨提前取消", 9);
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    promptSpy.mockRestore();
    confirmSpy.mockRestore();
  });
});
