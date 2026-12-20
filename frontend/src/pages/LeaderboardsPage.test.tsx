import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { BattingLeaderboardRow, PitchingLeaderboardRow, Season, Team } from "@/api/types";
import { LeaderboardsPage } from "./LeaderboardsPage";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchSeasons: vi.fn(),
    fetchTeams: vi.fn(),
    fetchBattingLeaderboard: vi.fn(),
    fetchPitchingLeaderboard: vi.fn(),
    downloadLeaderboardsExport: vi.fn(),
  };
});

const SEASONS: Season[] = [
  {
    id: 1,
    year: 2026,
    name: "2026 春季聯賽",
    innings_per_game: 7,
    pa_qualifier_factor: "2.00",
    ip_qualifier_factor: "1.00",
    is_current: true,
  },
];

const TEAMS: Team[] = [
  { id: 10, name: "河岸野狼", logo_url: null, captain_user_id: null, status: "active" },
];

const BATTING_ROWS: BattingLeaderboardRow[] = [
  {
    rank: 1,
    player_id: 101,
    player_name: "林測試",
    team_id: 10,
    qualified: true,
    g: 10,
    pa: 35,
    ab: 30,
    r: 8,
    h: 12,
    b2: 2,
    b3: 0,
    hr: 1,
    rbi: 7,
    bb: 5,
    hp: 0,
    sf: 0,
    sh: 0,
    so: 4,
    sb: 3,
    cs: 0,
    avg: 0.4,
    obp: 0.486,
    slg: 0.567,
    ops: 1.053,
  },
];

const PITCHING_ROWS: PitchingLeaderboardRow[] = [
  {
    rank: 1,
    player_id: 201,
    player_name: "陳投手",
    team_id: 10,
    qualified: true,
    g: 6,
    gs: 5,
    w: 4,
    l: 1,
    cg: 1,
    sho: 1,
    outs: 72,
    np: 320,
    bf: 90,
    ab: 83,
    h: 15,
    hr: 0,
    bb: 6,
    hp: 1,
    so: 28,
    r: 5,
    er: 4,
    era: 1.17,
    whip: 0.88,
    oppavg: 0.185,
  },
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
        <LeaderboardsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("LeaderboardsPage mobile sort selector", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.fetchSeasons).mockResolvedValue(SEASONS);
    vi.mocked(apiClient.fetchTeams).mockResolvedValue(TEAMS);
    vi.mocked(apiClient.fetchBattingLeaderboard).mockResolvedValue(BATTING_ROWS);
    vi.mocked(apiClient.fetchPitchingLeaderboard).mockResolvedValue(PITCHING_ROWS);
  });

  it("lets mobile users change the batting sort column via a native select and reveals that column", async () => {
    renderPage();

    expect(await screen.findByText("林測試")).toBeInTheDocument();

    const sortSelect = screen.getByLabelText("排序項目") as HTMLSelectElement;
    expect(sortSelect.tagName).toBe("SELECT");
    expect(sortSelect.value).toBe("hr");

    // 切換為打擊率（avg）
    fireEvent.change(sortSelect, { target: { value: "avg" } });

    await waitFor(() => {
      expect(apiClient.fetchBattingLeaderboard).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "avg", order: "desc" }),
      );
    });

    // 打擊率表頭應取消 hidden（手機上可見），原本的全壘打改為 hidden md:table-cell
    const avgBtn = await screen.findByRole("button", { name: "打擊率" });
    const avgHeader = avgBtn.closest("th");
    const hrHeader = screen.getByRole("button", { name: "全壘打" }).closest("th");
    expect(avgHeader?.className).not.toContain("hidden");
    expect(hrHeader?.className).toContain("hidden");
  });

  it("updates mobile sort options when switching to pitching mode and sorts lower-is-better stats ascending", async () => {
    renderPage();

    expect(await screen.findByText("林測試")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "投手排行" }));

    expect(await screen.findByText("陳投手")).toBeInTheDocument();
    const sortSelect = screen.getByLabelText("排序項目") as HTMLSelectElement;
    expect(sortSelect.value).toBe("era");

    // 選奪三振（越高越好 -> desc）
    fireEvent.change(sortSelect, { target: { value: "so" } });
    await waitFor(() => {
      expect(apiClient.fetchPitchingLeaderboard).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "so", order: "desc" }),
      );
    });

    // 選 WHIP（越低越好 -> asc）
    fireEvent.change(sortSelect, { target: { value: "whip" } });
    await waitFor(() => {
      expect(apiClient.fetchPitchingLeaderboard).toHaveBeenLastCalledWith(
        expect.objectContaining({ sort: "whip", order: "asc" }),
      );
    });
  });
});
