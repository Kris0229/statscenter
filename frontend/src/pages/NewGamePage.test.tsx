import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { Season, Team } from "@/api/types";
import { NewGamePage } from "./NewGamePage";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchSeasons: vi.fn(),
    fetchTeams: vi.fn(),
    createGame: vi.fn(),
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

function renderAt(path: string) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/games/new" element={<NewGamePage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("NewGamePage season selection", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(apiClient.fetchSeasons).mockResolvedValue(SEASONS);
    vi.mocked(apiClient.fetchTeams).mockResolvedValue(TEAMS);
  });

  it("defaults to current season, respects ?season_id= query param, and lets admin switch target season", async () => {
    renderAt("/games/new?season_id=1");

    const seasonSelect = (await screen.findByLabelText("賽季")) as HTMLSelectElement;
    expect(seasonSelect.value).toBe("1");
    expect(screen.getByText(/賽季：2025 秋季聯賽（2025）/)).toBeInTheDocument();

    fireEvent.change(seasonSelect, { target: { value: "2" } });
    expect(seasonSelect.value).toBe("2");
    expect(screen.getByText(/賽季：2026 春季聯賽（2026）/)).toBeInTheDocument();
  });
});
