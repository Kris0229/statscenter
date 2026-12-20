import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { Game, Season, Team } from "@/api/types";
import { GamesListPage } from "./GamesListPage";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchGames: vi.fn(),
    fetchTeams: vi.fn(),
    fetchSeasons: vi.fn(),
  };
});

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1,
      email: "admin@x.test",
      display_name: "Admin",
      role: "admin",
      league_id: 1,
      league_name: "示範聯盟",
      status: "active",
    },
  }),
}));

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
  {
    id: 3,
    year: 2027,
    name: "2027 春季預排",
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

const GAMES_S2: Game[] = [
  {
    id: 101,
    season_id: 2,
    game_date: "2026-04-12",
    start_time: "09:00:00",
    venue: "河濱球場",
    game_type: "regular",
    home_team_id: 20,
    away_team_id: 10,
    status: "final",
    data_version: 2,
    ended_early: false,
    end_reason: null,
    mvp_roster_id: null,
    reopen_reason: null,
    code: "G-01",
    finalized_at: "2026-04-12T04:00:00Z",
    home_score: 3,
    away_score: 5,
  },
  {
    id: 102,
    season_id: 2,
    game_date: "2026-04-19",
    start_time: "13:00:00",
    venue: "河濱球場",
    game_type: "regular",
    home_team_id: 10,
    away_team_id: 20,
    status: "scheduled",
    data_version: 0,
    ended_early: false,
    end_reason: null,
    mvp_roster_id: null,
    reopen_reason: null,
    code: "G-02",
    finalized_at: null,
    home_score: null,
    away_score: null,
  },
  {
    id: 103,
    season_id: 2,
    game_date: "2026-04-20",
    start_time: "15:00:00",
    venue: "河濱球場",
    game_type: "regular",
    home_team_id: 10,
    away_team_id: 20,
    status: "scheduled",
    data_version: 3,
    ended_early: false,
    end_reason: null,
    mvp_roster_id: null,
    reopen_reason: null,
    code: "G-03",
    finalized_at: null,
    home_score: null,
    away_score: null,
  },
];

const GAMES_S1: Game[] = [
  {
    id: 55,
    season_id: 1,
    game_date: "2025-10-05",
    start_time: "09:00:00",
    venue: "老球場",
    game_type: "regular",
    home_team_id: 10,
    away_team_id: 20,
    status: "final",
    data_version: 1,
    ended_early: false,
    end_reason: null,
    mvp_roster_id: null,
    reopen_reason: null,
    code: "OLD-1",
    finalized_at: "2025-10-05T04:00:00Z",
    home_score: 2,
    away_score: 1,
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
        <GamesListPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("GamesListPage matchups, scores, and season switch", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.fetchSeasons).mockResolvedValue(SEASONS);
    vi.mocked(apiClient.fetchTeams).mockResolvedValue(TEAMS);
    vi.mocked(apiClient.fetchGames).mockImplementation(async (params) => {
      if (params?.season_id === 1) return GAMES_S1;
      if (params?.season_id === 2) return GAMES_S2;
      if (params?.season_id === 3) return [];
      return [...GAMES_S2, ...GAMES_S1];
    });
  });

  it("waits for seasons before fetching games so it does not fetch all seasons first, and displays matchups/scores", async () => {
    renderPage();

    expect(await screen.findByText("G-01")).toBeInTheDocument();
    // 細節 4：不應該在賽季載入前先發一次無參數的 fetchGames()
    expect(apiClient.fetchGames).toHaveBeenCalledTimes(1);
    expect(apiClient.fetchGames).toHaveBeenCalledWith({ season_id: 2 });

    expect(screen.getAllByText(/河岸野狼/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText(/山城飛鷹/).length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("5：3")).toBeInTheDocument();
    expect(screen.getAllByText("vs").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText("未開賽")).toBeInTheDocument();
    expect(screen.getByText("進行中")).toBeInTheDocument();
  });

  it("shows selected season name in empty state, links new game with season_id, and switches between old/all seasons", async () => {
    renderPage();

    expect(await screen.findByText("G-01")).toBeInTheDocument();
    const seasonSelect = screen.getByLabelText("賽季");

    // 切到無比賽的 2027 賽季，空白狀態應帶出賽季名稱
    fireEvent.change(seasonSelect, { target: { value: "3" } });
    expect(await screen.findByText("「2027 春季預排」目前還沒有比賽。")).toBeInTheDocument();
    // + 新增比賽連結應帶入所選賽季
    const newGameLink = screen.getByRole("link", { name: "+ 新增比賽" });
    expect(newGameLink).toHaveAttribute("href", "/games/new?season_id=3");

    // 切到舊賽季 1
    fireEvent.change(seasonSelect, { target: { value: "1" } });
    await waitFor(() => {
      expect(apiClient.fetchGames).toHaveBeenCalledWith({ season_id: 1 });
    });
    expect(await screen.findByText("OLD-1")).toBeInTheDocument();
    expect(screen.getByText("1：2")).toBeInTheDocument();

    // 切換為「全部賽季」時不帶 season_id
    fireEvent.change(seasonSelect, { target: { value: "all" } });
    await waitFor(() => {
      expect(apiClient.fetchGames).toHaveBeenLastCalledWith();
    });
    expect(await screen.findByText("G-01")).toBeInTheDocument();
    expect(screen.getByText("OLD-1")).toBeInTheDocument();
  });
});
