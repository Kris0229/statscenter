import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { Season, Team } from "@/api/types";
import { SchedulePage } from "./SchedulePage";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchSeasons: vi.fn(),
    fetchTeams: vi.fn(),
    createSeason: vi.fn(),
    setCurrentSeason: vi.fn(),
    createGame: vi.fn(),
    importSchedule: vi.fn(),
    downloadScheduleTemplate: vi.fn(),
  };
});

const SEASONS: Season[] = [
  {
    id: 2,
    year: 2026,
    name: "2026 春季聯賽",
    innings_per_game: 7,
    pa_qualifier_factor: "2.00",
    ip_qualifier_factor: "1.00",
    is_current: true,
  },
  {
    id: 1,
    year: 2025,
    name: "2025 秋季聯賽",
    innings_per_game: 7,
    pa_qualifier_factor: "2.00",
    ip_qualifier_factor: "1.00",
    is_current: false,
  },
];

const TEAMS: Team[] = [
  { id: 10, name: "河岸野狼", logo_url: null, captain_user_id: null, status: "active" },
  { id: 20, name: "山城飛鷹", logo_url: null, captain_user_id: null, status: "active" },
];

beforeAll(() => {
  Element.prototype.hasPointerCapture ??= () => false;
  Element.prototype.setPointerCapture ??= () => {};
  Element.prototype.releasePointerCapture ??= () => {};
  Element.prototype.scrollIntoView ??= () => {};
});

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter>
        <SchedulePage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("SchedulePage multi-season management", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.fetchSeasons).mockResolvedValue(SEASONS);
    vi.mocked(apiClient.fetchTeams).mockResolvedValue(TEAMS);
  });

  it("defaults is_current to unchecked when seasons already exist and submits innings/qualifier fields", async () => {
    const created: Season = {
      id: 3,
      year: 2026,
      name: "2026 秋季聯賽",
      innings_per_game: 9,
      pa_qualifier_factor: "3.10",
      ip_qualifier_factor: "1.50",
      is_current: false,
    };
    vi.mocked(apiClient.createSeason).mockResolvedValue(created);

    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: /建立新賽季/ }));

    // 已有賽季時，設為目前賽季必須預設不勾選
    const currentCheckbox = screen.getByRole("checkbox", { name: /設為目前賽季/ }) as HTMLInputElement;
    expect(currentCheckbox.checked).toBe(false);

    fireEvent.change(screen.getByLabelText(/賽季名稱/), { target: { value: "2026 秋季聯賽" } });
    const inningsInput = screen.getByLabelText(/^每場局數/);
    fireEvent.change(inningsInput, { target: { value: "9" } });
    fireEvent.blur(inningsInput);
    const paInput = screen.getByLabelText(/^打擊門檻係數/);
    fireEvent.change(paInput, { target: { value: "3.1" } });
    fireEvent.blur(paInput);
    const ipInput = screen.getByLabelText(/^投手門檻係數/);
    fireEvent.change(ipInput, { target: { value: "1.5" } });
    fireEvent.blur(ipInput);

    fireEvent.click(screen.getByRole("button", { name: "建立賽季" }));

    await waitFor(() => {
      expect(apiClient.createSeason).toHaveBeenCalledWith({
        year: new Date().getFullYear(),
        name: "2026 秋季聯賽",
        innings_per_game: 9,
        pa_qualifier_factor: 3.1,
        ip_qualifier_factor: 1.5,
        is_current: false,
      });
    });
  });

  it("requires confirmation with full impact warning before creating a season with is_current=true", async () => {
    const created: Season = {
      id: 4,
      year: 2027,
      name: "2027 春季聯賽",
      innings_per_game: 7,
      pa_qualifier_factor: "2.00",
      ip_qualifier_factor: "1.00",
      is_current: true,
    };
    vi.mocked(apiClient.createSeason).mockResolvedValue(created);

    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: /建立新賽季/ }));
    fireEvent.change(screen.getByLabelText(/賽季名稱/), { target: { value: "2027 春季聯賽" } });
    fireEvent.click(screen.getByRole("checkbox", { name: /設為目前賽季/ }));
    fireEvent.click(screen.getByRole("button", { name: "建立賽季" }));

    // 應先跳確認視窗，尚未呼叫 createSeason
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("公開頁");
    expect(dialog).toHaveTextContent("排行榜");
    expect(dialog).toHaveTextContent("戰績");
    expect(dialog).toHaveTextContent("賽程列表");
    expect(dialog).toHaveTextContent("野球人生");
    expect(dialog).toHaveTextContent("歷代角色");
    expect(dialog).toHaveTextContent("不會遺失");
    expect(dialog).toHaveTextContent("切換回來");
    expect(apiClient.createSeason).not.toHaveBeenCalled();

    // 按取消不可送出
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(apiClient.createSeason).not.toHaveBeenCalled();

    // 再送出並按確認
    fireEvent.click(screen.getByRole("button", { name: "建立賽季" }));
    const dialog2 = await screen.findByRole("dialog");
    fireEvent.click(within(dialog2).getByRole("button", { name: /確認/ }));

    await waitFor(() => {
      expect(apiClient.createSeason).toHaveBeenCalledWith(
        expect.objectContaining({ name: "2027 春季聯賽", is_current: true }),
      );
    });
  });

  it("lists seasons with current badge and lets admin switch current season after confirmation", async () => {
    vi.mocked(apiClient.setCurrentSeason).mockResolvedValue({ ...SEASONS[1], is_current: true });

    renderPage();

    // 賽季清單應列出兩季，並對非目前賽季提供「設為目前賽季」按鈕
    const switchBtn = await screen.findByRole("button", { name: "設為目前賽季" });
    fireEvent.click(switchBtn);

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("2025 秋季聯賽");
    expect(dialog).toHaveTextContent("野球人生");
    expect(dialog).toHaveTextContent("切換回來");
    expect(apiClient.setCurrentSeason).not.toHaveBeenCalled();

    // 取消不送出
    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    expect(apiClient.setCurrentSeason).not.toHaveBeenCalled();

    // 確認後呼叫 setCurrentSeason(1)
    fireEvent.click(switchBtn);
    const dialog2 = await screen.findByRole("dialog");
    fireEvent.click(within(dialog2).getByRole("button", { name: /確認/ }));

    await waitFor(() => {
      expect(apiClient.setCurrentSeason).toHaveBeenCalledWith(1);
    });
  });

  it("blocks qualifier factor >= 100 on client before calling API", async () => {
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: /建立新賽季/ }));
    fireEvent.change(screen.getByLabelText(/賽季名稱/), { target: { value: "超標測試季" } });
    const paInput = screen.getByLabelText(/^打擊門檻係數/);
    fireEvent.change(paInput, { target: { value: "100" } });
    fireEvent.blur(paInput);
    fireEvent.click(screen.getByRole("button", { name: "建立賽季" }));

    expect(await screen.findByText(/99\.99/)).toBeInTheDocument();
    expect(apiClient.createSeason).not.toHaveBeenCalled();
  });

  it("lets admin switch target season on SchedulePage so old season templates remain accessible", async () => {
    renderPage();

    const seasonSelect = await screen.findByLabelText(/目標賽季/);
    fireEvent.change(seasonSelect, { target: { value: "1" } });

    fireEvent.click(screen.getByRole("button", { name: "下載範本" }));
    expect(apiClient.downloadScheduleTemplate).toHaveBeenCalledWith(1);
  });

  it("supports adding and removing manual schedule rows with all fields accessible (T42 修正 1)", async () => {
    renderPage();

    expect(await screen.findByTestId("manual-schedule-row-0")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /移除第/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));
    expect(screen.getByTestId("manual-schedule-row-1")).toBeInTheDocument();
    expect(screen.getByText("第 1 列")).toBeInTheDocument();
    expect(screen.getByText("第 2 列")).toBeInTheDocument();
    expect(screen.queryByText("第 1 場")).toBeNull();
    expect(screen.getByLabelText("第 2 列場次")).toBeInTheDocument();
    expect(screen.getByLabelText("第 2 列先攻（客隊）")).toBeInTheDocument();
    expect(screen.getByLabelText("第 2 列後攻（主隊）")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "移除第 2 列" }));
    expect(screen.queryByTestId("manual-schedule-row-1")).toBeNull();
  });

  async function selectOption(combobox: HTMLElement, optionName: string) {
    fireEvent.click(combobox);
    let listbox: HTMLElement | null = null;
    await waitFor(() => {
      const id = combobox.getAttribute("aria-controls");
      listbox = id ? document.getElementById(id) : null;
      expect(listbox).not.toBeNull();
    });
    fireEvent.click(within(listbox!).getByRole("option", { name: optionName }));
  }

  function fillDateInput(row: HTMLElement, label: string, dateStr: string) {
    const input = within(row).getByLabelText(label);
    fireEvent.change(input, { target: { value: dateStr } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.blur(input);
  }

  it("removes succeeded rows on partial failure, lists all failed row numbers, and never duplicates on retry (T48)", async () => {
    vi.mocked(apiClient.createGame).mockImplementation(async (input) => {
      if (input.code === "G-2" && input.away_team_id === input.home_team_id) {
        throw new apiClient.ApiError(422, "home_team_id and away_team_id must differ", "invalid_input");
      }
      if (input.code === "G-3" && input.venue === "壞場地") {
        throw new apiClient.ApiError(422, "invalid game data", "invalid_input");
      }
      return { id: 100 } as never;
    });

    renderPage();
    expect(await screen.findByTestId("manual-schedule-row-0")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));
    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));

    const row0 = screen.getByTestId("manual-schedule-row-0");
    fireEvent.change(within(row0).getByLabelText("第 1 列場次"), { target: { value: "G-1" } });
    fillDateInput(row0, "第 1 列日期", "2026-05-01");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列先攻（客隊）" }), "河岸野狼");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列後攻（主隊）" }), "山城飛鷹");

    const row1 = screen.getByTestId("manual-schedule-row-1");
    fireEvent.change(within(row1).getByLabelText("第 2 列場次"), { target: { value: "G-2" } });
    fillDateInput(row1, "第 2 列日期", "2026-05-02");
    await selectOption(within(row1).getByRole("combobox", { name: "第 2 列先攻（客隊）" }), "河岸野狼");
    await selectOption(within(row1).getByRole("combobox", { name: "第 2 列後攻（主隊）" }), "河岸野狼");

    const row2 = screen.getByTestId("manual-schedule-row-2");
    fireEvent.change(within(row2).getByLabelText("第 3 列場次"), { target: { value: "G-3" } });
    fireEvent.change(within(row2).getByLabelText("第 3 列場地"), { target: { value: "壞場地" } });
    fillDateInput(row2, "第 3 列日期", "2026-05-03");
    await selectOption(within(row2).getByRole("combobox", { name: "第 3 列先攻（客隊）" }), "山城飛鷹");
    await selectOption(within(row2).getByRole("combobox", { name: "第 3 列後攻（主隊）" }), "河岸野狼");

    fireEvent.click(screen.getByRole("button", { name: "全部建立" }));

    // 三列皆依序送出，不因第 2 列失敗而中斷第 3 列
    await waitFor(() => expect(apiClient.createGame).toHaveBeenCalledTimes(3));
    expect(screen.getByText("已建立 1 場比賽，已自表單移除。")).toBeInTheDocument();

    // 成功的第 1 列（G-1）已移除，剩下 G-2（新第 1 列）與 G-3（新第 2 列）
    expect(screen.queryByTestId("manual-schedule-row-2")).toBeNull();
    const remain0 = screen.getByTestId("manual-schedule-row-0");
    const remain1 = screen.getByTestId("manual-schedule-row-1");
    expect(within(remain0).getByLabelText("第 1 列場次")).toHaveValue("G-2");
    expect(within(remain1).getByLabelText("第 2 列場次")).toHaveValue("G-3");

    // 必修 1：錯誤直接顯示在對應列卡片內並與欄位有無障礙關聯；下方彙總使用移除後的新列號
    const rowErr0 = within(remain0).getByTestId("manual-row-error-0");
    const rowErr1 = within(remain1).getByTestId("manual-row-error-1");
    expect(rowErr0).toHaveTextContent("主隊與客隊不能是同一隊。");
    expect(rowErr1).toHaveTextContent("比賽資料不正確，請檢查後再試。");
    expect(remain0).toHaveAttribute("aria-describedby", rowErr0.id);
    expect(within(remain0).getByLabelText("第 1 列場次")).toHaveAttribute(
      "aria-describedby",
      expect.stringContaining(rowErr0.id),
    );
    const alert = screen.getByTestId("manual-schedule-errors");
    expect(alert).toHaveTextContent("第 1 列：主隊與客隊不能是同一隊。");
    expect(alert).toHaveTextContent("第 2 列：比賽資料不正確，請檢查後再試。");
    expect(alert).not.toHaveTextContent("第 3 列");

    // 細節 3：焦點移至第一個出錯的列卡片
    await waitFor(() => expect(document.activeElement).toBe(remain0));

    // 細節 2：修改第 1 列欄位即清除該列的舊錯誤，只剩第 2 列錯誤
    await selectOption(within(remain0).getByRole("combobox", { name: "第 1 列後攻（主隊）" }), "山城飛鷹");
    expect(within(remain0).queryByTestId("manual-row-error-0")).toBeNull();
    expect(screen.getByTestId("manual-schedule-errors")).toHaveTextContent("第 2 列：比賽資料不正確，請檢查後再試。");
    expect(screen.getByTestId("manual-schedule-errors")).not.toHaveTextContent("第 1 列");

    // 修改第 2 列場地後錯誤全部清除；再送出不會重複送出 G-1
    fireEvent.change(within(remain1).getByLabelText("第 2 列場地"), { target: { value: "河濱球場" } });
    expect(screen.queryByTestId("manual-schedule-errors")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "全部建立" }));

    await waitFor(() => expect(apiClient.createGame).toHaveBeenCalledTimes(5));
    const submittedCodes = vi.mocked(apiClient.createGame).mock.calls.map((c) => c[0].code);
    expect(submittedCodes).toEqual(["G-1", "G-2", "G-3", "G-2", "G-3"]);
    expect(await screen.findByText("已建立 2 場比賽。")).toBeInTheDocument();
  });

  it("reports partially filled rows with updated row number while ignoring completely blank rows (T48)", async () => {
    vi.mocked(apiClient.createGame).mockResolvedValue({ id: 200 } as never);
    renderPage();
    expect(await screen.findByTestId("manual-schedule-row-0")).toBeInTheDocument();

    // 全空白送出：不送請求並提示，焦點移至錯誤區塊
    fireEvent.click(screen.getByRole("button", { name: "全部建立" }));
    expect(await screen.findByText(/請至少填寫一列完整的賽程資料/)).toBeInTheDocument();
    await waitFor(() => expect(document.activeElement).toBe(screen.getByTestId("manual-schedule-errors")));
    expect(apiClient.createGame).not.toHaveBeenCalled();

    // 第 1 列完整、第 2 列只填場次、第 3 列完全空白
    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));
    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));

    const row0 = screen.getByTestId("manual-schedule-row-0");
    fireEvent.change(within(row0).getByLabelText("第 1 列場次"), { target: { value: "OK-1" } });
    fillDateInput(row0, "第 1 列日期", "2026-05-10");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列先攻（客隊）" }), "河岸野狼");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列後攻（主隊）" }), "山城飛鷹");

    const row1 = screen.getByTestId("manual-schedule-row-1");
    fireEvent.change(within(row1).getByLabelText("第 2 列場次"), { target: { value: "HALF-2" } });

    fireEvent.click(screen.getByRole("button", { name: "全部建立" }));

    await waitFor(() => expect(apiClient.createGame).toHaveBeenCalledTimes(1));
    expect(screen.getByText("已建立 1 場比賽，已自表單移除。")).toBeInTheDocument();
    // 成功的第 1 列已移除，未填完的 HALF-2 變成表單第 1 列；卡片內與彙總都標為第 1 列
    const rem0 = screen.getByTestId("manual-schedule-row-0");
    expect(within(rem0).getByLabelText("第 1 列場次")).toHaveValue("HALF-2");
    expect(within(rem0).getByTestId("manual-row-error-0")).toHaveTextContent(
      "尚未填完（缺少日期、先攻（客隊）、後攻（主隊）），未建立。",
    );
    const alert = screen.getByTestId("manual-schedule-errors");
    expect(alert).toHaveTextContent("第 1 列：尚未填完（缺少日期、先攻（客隊）、後攻（主隊）），未建立。");
    expect(alert).not.toHaveTextContent("第 2 列");
    expect(alert).not.toHaveTextContent("第 3 列");
  });

  it("disables the entire manual schedule form while submitting and restores it afterwards (T48 修正 1)", async () => {
    let releaseFirst!: () => void;
    vi.mocked(apiClient.createGame).mockImplementation(
      () =>
        new Promise((resolve) => {
          releaseFirst = () => resolve({ id: 300 } as never);
        }),
    );

    renderPage();
    expect(await screen.findByTestId("manual-schedule-row-0")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));

    const row0 = screen.getByTestId("manual-schedule-row-0");
    fireEvent.change(within(row0).getByLabelText("第 1 列場次"), { target: { value: "SLOW-1" } });
    fillDateInput(row0, "第 1 列日期", "2026-05-12");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列先攻（客隊）" }), "河岸野狼");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列後攻（主隊）" }), "山城飛鷹");

    fireEvent.click(screen.getByRole("button", { name: "全部建立" }));

    // 送出期間：整個表單欄位、移除鈕、新增一列與送出按鈕皆停用
    await waitFor(() => expect(screen.getByRole("button", { name: "建立中…" })).toBeDisabled());
    expect(within(row0).getByLabelText("第 1 列場次")).toBeDisabled();
    expect(within(row0).getByLabelText("第 1 列場地")).toBeDisabled();
    expect(screen.getByRole("button", { name: "+ 新增一列" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "移除第 2 列" })).toBeDisabled();

    // 嘗試操作不會改變列數或欄位
    fireEvent.click(screen.getByRole("button", { name: "移除第 2 列" }));
    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));
    expect(screen.getByTestId("manual-schedule-row-1")).toBeInTheDocument();
    expect(screen.queryByTestId("manual-schedule-row-2")).toBeNull();

    // 完成後恢復可操作
    releaseFirst();
    expect(await screen.findByText("已建立 1 場比賽。")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "+ 新增一列" })).not.toBeDisabled();
    expect(screen.getByRole("button", { name: "全部建立" })).not.toBeDisabled();
    expect(screen.getByLabelText("第 1 列場次")).not.toBeDisabled();
  });

  it("warns about possible duplicate creation on network error (T48 修正 1 細節 1)", async () => {
    vi.mocked(apiClient.createGame).mockImplementation(async (input) => {
      if (input.code === "NET-2") throw new TypeError("Failed to fetch");
      return { id: 400 } as never;
    });

    renderPage();
    expect(await screen.findByTestId("manual-schedule-row-0")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));

    const row0 = screen.getByTestId("manual-schedule-row-0");
    fireEvent.change(within(row0).getByLabelText("第 1 列場次"), { target: { value: "NET-1" } });
    fillDateInput(row0, "第 1 列日期", "2026-05-15");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列先攻（客隊）" }), "河岸野狼");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列後攻（主隊）" }), "山城飛鷹");

    const row1 = screen.getByTestId("manual-schedule-row-1");
    fireEvent.change(within(row1).getByLabelText("第 2 列場次"), { target: { value: "NET-2" } });
    fillDateInput(row1, "第 2 列日期", "2026-05-16");
    await selectOption(within(row1).getByRole("combobox", { name: "第 2 列先攻（客隊）" }), "山城飛鷹");
    await selectOption(within(row1).getByRole("combobox", { name: "第 2 列後攻（主隊）" }), "河岸野狼");

    fireEvent.click(screen.getByRole("button", { name: "全部建立" }));

    await waitFor(() => expect(apiClient.createGame).toHaveBeenCalledTimes(2));
    const expectedMsg = "連線中斷，這一場可能已經建立，請先到比賽列表確認後再重送。";
    const rem0 = screen.getByTestId("manual-schedule-row-0");
    expect(within(rem0).getByLabelText("第 1 列場次")).toHaveValue("NET-2");
    expect(within(rem0).getByTestId("manual-row-error-0")).toHaveTextContent(expectedMsg);
    expect(screen.getByTestId("manual-schedule-errors")).toHaveTextContent(`第 1 列：${expectedMsg}`);
  });

  it("warns about possible duplicate creation on 5xx server error and keeps single role=alert (T49)", async () => {
    vi.mocked(apiClient.createGame).mockImplementation(async (input) => {
      if (input.code === "ERR-502") {
        throw new apiClient.ApiError(502, "Bad Gateway", "bad_gateway");
      }
      if (input.code === "ERR-422") {
        throw new apiClient.ApiError(422, "home_team_id and away_team_id must differ", "invalid_input");
      }
      return { id: 500 } as never;
    });

    renderPage();
    expect(await screen.findByTestId("manual-schedule-row-0")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "+ 新增一列" }));

    const row0 = screen.getByTestId("manual-schedule-row-0");
    fireEvent.change(within(row0).getByLabelText("第 1 列場次"), { target: { value: "ERR-502" } });
    fillDateInput(row0, "第 1 列日期", "2026-05-20");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列先攻（客隊）" }), "河岸野狼");
    await selectOption(within(row0).getByRole("combobox", { name: "第 1 列後攻（主隊）" }), "山城飛鷹");

    const row1 = screen.getByTestId("manual-schedule-row-1");
    fireEvent.change(within(row1).getByLabelText("第 2 列場次"), { target: { value: "ERR-422" } });
    fillDateInput(row1, "第 2 列日期", "2026-05-21");
    await selectOption(within(row1).getByRole("combobox", { name: "第 2 列先攻（客隊）" }), "山城飛鷹");
    await selectOption(within(row1).getByRole("combobox", { name: "第 2 列後攻（主隊）" }), "山城飛鷹");

    fireEvent.click(screen.getByRole("button", { name: "全部建立" }));

    await waitFor(() => expect(apiClient.createGame).toHaveBeenCalledTimes(2));

    const expected5xx = "伺服器暫時發生錯誤，這一場可能已經建立，請先到比賽列表確認後再重送。";
    const rowErr0 = screen.getByTestId("manual-row-error-0");
    const rowErr1 = screen.getByTestId("manual-row-error-1");
    expect(rowErr0).toHaveTextContent(expected5xx);
    expect(rowErr1).toHaveTextContent("主隊與客隊不能是同一隊。");

    // 細節 2：列內錯誤不設 role="alert"，避免與下方彙總區塊重複報讀
    expect(rowErr0).not.toHaveAttribute("role", "alert");
    expect(rowErr1).not.toHaveAttribute("role", "alert");
    const summary = screen.getByTestId("manual-schedule-errors");
    expect(summary).toHaveAttribute("role", "alert");
    expect(summary).toHaveTextContent(`第 1 列：${expected5xx}`);
    const nonEmptyAlerts = screen.getAllByRole("alert").filter((el) => el.textContent?.trim());
    expect(nonEmptyAlerts).toEqual([summary]);
  });
});
