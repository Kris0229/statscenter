import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { Season, Team } from "@/api/types";
import { SchedulePage } from "@/pages/SchedulePage";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchSeasons: vi.fn(),
    fetchTeams: vi.fn(),
    updateSeason: vi.fn(),
  };
});

const CURRENT: Season = {
  id: 2,
  year: 2026,
  name: "2026 春季聯賽",
  innings_per_game: 7,
  pa_qualifier_factor: "2.00",
  ip_qualifier_factor: "1.00",
  is_current: true,
};
const OLD: Season = { ...CURRENT, id: 1, year: 2025, name: "2025 秋季聯賽", is_current: false };
const TEAMS: Team[] = [{ id: 10, name: "河岸野狼", logo_url: null, captain_user_id: null, status: "active" }];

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

function setNumber(dialog: HTMLElement, label: RegExp, value: string) {
  const input = within(dialog).getByLabelText(label);
  fireEvent.change(input, { target: { value } });
  fireEvent.blur(input);
}

async function openEditor(seasonName: string) {
  fireEvent.click(await screen.findByRole("button", { name: `編輯賽季設定：${seasonName}` }));
  return screen.findByRole("dialog");
}

describe("T41 season settings editor", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.fetchSeasons).mockResolvedValue([CURRENT, OLD]);
    vi.mocked(apiClient.fetchTeams).mockResolvedValue(TEAMS);
  });

  it("offers 編輯 on every season, including non-current ones, prefilled with saved values", async () => {
    renderPage();
    expect(await screen.findByRole("button", { name: "編輯賽季設定：2025 秋季聯賽" })).toBeInTheDocument();
    const dialog = await openEditor("2026 春季聯賽");
    expect((within(dialog).getByLabelText(/^每場局數/) as HTMLInputElement).value).toBe("7");
    expect((within(dialog).getByLabelText(/^打擊門檻係數/) as HTMLInputElement).value).toBe("2");
    expect((within(dialog).getByLabelText(/^投手門檻係數/) as HTMLInputElement).value).toBe("1");
    // 畫面說明每場局數何時不能改
    expect(dialog).toHaveTextContent("還沒有任何比賽輸入比分或投手成績");
  });

  it("sends only the changed fields and shows a success message", async () => {
    vi.mocked(apiClient.updateSeason).mockResolvedValue({ ...CURRENT, pa_qualifier_factor: "3.10" });
    renderPage();
    const dialog = await openEditor("2026 春季聯賽");
    setNumber(dialog, /^打擊門檻係數/, "3.1");
    fireEvent.click(within(dialog).getByRole("button", { name: "儲存" }));

    await waitFor(() => {
      expect(apiClient.updateSeason).toHaveBeenCalledWith(2, { pa_qualifier_factor: 3.1 });
    });
    expect(await screen.findByText("已更新「2026 春季聯賽」的賽季設定。")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("shows the server's Chinese reason when innings can no longer be changed", async () => {
    vi.mocked(apiClient.updateSeason).mockRejectedValue(
      new apiClient.ApiError(
        409,
        "這個賽季已有比賽輸入過比分或投手成績，無法修改每場局數。門檻係數仍可修改。",
        "conflict",
      ),
    );
    renderPage();
    const dialog = await openEditor("2026 春季聯賽");
    setNumber(dialog, /^每場局數/, "9");
    fireEvent.click(within(dialog).getByRole("button", { name: "儲存" }));

    await waitFor(() => {
      expect(apiClient.updateSeason).toHaveBeenCalledWith(2, { innings_per_game: 9 });
    });
    expect(await within(dialog).findByText(/無法修改每場局數/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("rejects out-of-range values on screen without calling the API", async () => {
    renderPage();
    const dialog = await openEditor("2026 春季聯賽");
    setNumber(dialog, /^每場局數/, "21");
    fireEvent.click(within(dialog).getByRole("button", { name: "儲存" }));
    expect(await within(dialog).findByText("每場局數須介於 1 至 20 局之間。")).toBeInTheDocument();
    expect(apiClient.updateSeason).not.toHaveBeenCalled();
  });

  it("rejects qualifier factors with more than two decimals on screen", async () => {
    renderPage();
    const dialog = await openEditor("2026 春季聯賽");
    setNumber(dialog, /^打擊門檻係數/, "2.123");
    fireEvent.click(within(dialog).getByRole("button", { name: "儲存" }));
    expect(await within(dialog).findByText("打擊門檻係數最多兩位小數。")).toBeInTheDocument();

    setNumber(dialog, /^打擊門檻係數/, "2.15");
    setNumber(dialog, /^投手門檻係數/, "1.005");
    fireEvent.click(within(dialog).getByRole("button", { name: "儲存" }));
    expect(await within(dialog).findByText("投手門檻係數最多兩位小數。")).toBeInTheDocument();
    expect(apiClient.updateSeason).not.toHaveBeenCalled();

    vi.mocked(apiClient.updateSeason).mockResolvedValue(CURRENT);
    setNumber(dialog, /^投手門檻係數/, "1.15");
    fireEvent.click(within(dialog).getByRole("button", { name: "儲存" }));
    await waitFor(() =>
      expect(apiClient.updateSeason).toHaveBeenCalledWith(CURRENT.id, {
        pa_qualifier_factor: 2.15,
        ip_qualifier_factor: 1.15,
      }),
    );
  });

  it("closes without a request when nothing changed", async () => {
    renderPage();
    const dialog = await openEditor("2025 秋季聯賽");
    fireEvent.click(within(dialog).getByRole("button", { name: "儲存" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(apiClient.updateSeason).not.toHaveBeenCalled();
  });
});
