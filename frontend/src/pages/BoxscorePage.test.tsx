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
  };
});

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1, email: "admin@x.test", display_name: "Admin", role: "admin",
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
