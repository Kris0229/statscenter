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
});
