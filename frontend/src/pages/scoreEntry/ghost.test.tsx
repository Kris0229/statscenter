import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type {
  BattingLineOut,
  Game,
  LineupRowIn,
  LineupRowOut,
  PitchingLineIn,
  PitchingLineOut,
  Player,
  Position,
  Season,
  Team,
} from "@/api/types";
import { ScoreEntryPage } from "../ScoreEntryPage";
import { PitchingGrid, blankPitchingRow } from "./PitchingGrid";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchGame: vi.fn(),
    fetchSeasons: vi.fn(),
    fetchPositions: vi.fn(),
    fetchTeam: vi.fn(),
    fetchTeamPlayers: vi.fn(),
    fetchLineup: vi.fn(),
    fetchBattingLines: vi.fn(),
    fetchPitchingLines: vi.fn(),
    fetchInnings: vi.fn(),
    fetchTeamTotals: vi.fn(),
    putLineup: vi.fn(),
    putBattingLines: vi.fn(),
    putPitchingLines: vi.fn(),
    putInnings: vi.fn(),
    putTeamTotals: vi.fn(),
  };
});

const HOME_TEAM: Team = { id: 10, name: "主隊猛虎", logo_url: null, captain_user_id: null, status: "active" };
const AWAY_TEAM: Team = { id: 20, name: "客隊飛鷹", logo_url: null, captain_user_id: null, status: "active" };
const SEASON: Season = {
  id: 1,
  year: 2026,
  name: "2026 春季",
  innings_per_game: 7,
  pa_qualifier_factor: "1.6",
  ip_qualifier_factor: "1.0",
  is_current: true,
};
const POSITIONS: Position[] = [
  { id: 1, code: "P", name_zh: "投手", sort_order: 1, is_custom: false, status: "active" },
  { id: 2, code: "C", name_zh: "捕手", sort_order: 2, is_custom: false, status: "active" },
];
const PLAYERS: Player[] = [
  {
    id: 101,
    team_id: 20,
    user_id: null,
    name: "王大明",
    number: 7,
    positions: "SS",
    bats: "R",
    throws: "R",
    photo_url: null,
    title: "member",
    email: null,
    phone: null,
    status: "active",
  },
];
const GAME: Game = {
  id: 99,
  season_id: 1,
  game_date: "2026-12-08",
  start_time: null,
  venue: "河濱球場",
  game_type: "regular",
  home_team_id: 10,
  away_team_id: 20,
  status: "scheduled",
  data_version: 1,
  ended_early: false,
  end_reason: null,
  mvp_roster_id: null,
  reopen_reason: null,
  code: null,
  finalized_at: null,
};

function setupDefaultApiMocks(overrides?: {
  awayLineup?: LineupRowOut[];
  battingLines?: BattingLineOut[];
  awayPitching?: PitchingLineOut[];
}) {
  vi.mocked(apiClient.fetchGame).mockResolvedValue(GAME);
  vi.mocked(apiClient.fetchSeasons).mockResolvedValue([SEASON]);
  vi.mocked(apiClient.fetchPositions).mockResolvedValue(POSITIONS);
  vi.mocked(apiClient.fetchTeam).mockImplementation(async (id) => (id === 10 ? HOME_TEAM : AWAY_TEAM));
  vi.mocked(apiClient.fetchTeamPlayers).mockImplementation(async (id) => (id === 20 ? PLAYERS : []));
  vi.mocked(apiClient.fetchLineup).mockImplementation(async (_gid, tid) =>
    tid === 20 ? (overrides?.awayLineup ?? []) : [],
  );
  vi.mocked(apiClient.fetchBattingLines).mockResolvedValue(overrides?.battingLines ?? []);
  vi.mocked(apiClient.fetchPitchingLines).mockImplementation(async (_gid, tid) =>
    tid === 20 ? (overrides?.awayPitching ?? []) : [],
  );
  vi.mocked(apiClient.fetchInnings).mockResolvedValue([]);
  vi.mocked(apiClient.fetchTeamTotals).mockResolvedValue({
    home: { errors: 0, lob: null },
    away: { errors: 0, lob: null },
  });

  vi.mocked(apiClient.putLineup).mockImplementation(async (_gid, _tid, rows) =>
    rows.map((r, idx) => ({
      id: 500 + idx,
      roster_id: r.ghost_no != null ? null : 1000 + idx,
      player_id: r.ghost_no != null ? null : 101,
      name: r.ghost_no != null ? `Ghost #${r.ghost_no}` : "王大明",
      number: r.number ?? null,
      is_ghost: r.ghost_no != null,
      ghost_no: r.ghost_no ?? null,
      bat_order: r.bat_order,
      sub_index: r.sub_index,
      is_pinch: r.is_pinch,
      position_id: r.position_id,
      position_code: null,
      position_name_zh: null,
    })),
  );
  vi.mocked(apiClient.putBattingLines).mockResolvedValue([]);
  vi.mocked(apiClient.putPitchingLines).mockResolvedValue([]);
  vi.mocked(apiClient.putInnings).mockResolvedValue([]);
  vi.mocked(apiClient.putTeamTotals).mockResolvedValue({
    home: { team_id: 10, errors: 0, lob: null },
    away: { team_id: 20, errors: 0, lob: null },
  });
}

function renderScoreEntry() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter
        initialEntries={["/games/99/score-entry"]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <Routes>
          <Route path="/games/:gameId/score-entry" element={<ScoreEntryPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("Ghost player score entry (T05)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("toggles Ghost with 'g' key, assigns smallest unused n across batting+pitching, and sends {ghost_no} without number", async () => {
    setupDefaultApiMocks();
    renderScoreEntry();

    const awayBattingHeading = await screen.findByRole("heading", { name: "客隊飛鷹（客隊）打擊" });
    const awayBattingTable = awayBattingHeading.nextElementSibling!.querySelector("table")!;
    const awayPitchingHeading = screen.getByRole("heading", { name: "客隊飛鷹 投手" });
    const awayPitchingTable = awayPitchingHeading.nextElementSibling!.querySelector("table")!;

    const battingNumberInputs = within(awayBattingTable).getAllByLabelText("背號") as HTMLInputElement[];

    // Press 'g' on row 0 -> becomes readonly Ghost #1
    fireEvent.keyDown(battingNumberInputs[0], { key: "g" });
    expect(battingNumberInputs[0].value).toBe("Ghost #1");
    expect(battingNumberInputs[0].readOnly).toBe(true);
    expect(within(awayBattingTable).getByText("Ghost #1")).toBeInTheDocument();

    // Press 'g' on row 1 -> becomes Ghost #2
    fireEvent.keyDown(battingNumberInputs[1], { key: "g" });
    expect(battingNumberInputs[1].value).toBe("Ghost #2");

    // Press 'g' again on row 0 -> reverts back to normal number input
    fireEvent.keyDown(battingNumberInputs[0], { key: "g" });
    expect(battingNumberInputs[0].value).toBe("");
    expect(battingNumberInputs[0].readOnly).toBe(false);

    // Press 'g' on row 2 -> reuses smallest unused positive integer (1)
    fireEvent.keyDown(battingNumberInputs[2], { key: "g" });
    expect(battingNumberInputs[2].value).toBe("Ghost #1");

    // Now toggle away pitcher row 0 with 'g' -> batting uses {1, 2}, so default n = 3
    const pitchingNumberInput = within(awayPitchingTable).getByLabelText("背號") as HTMLInputElement;
    fireEvent.keyDown(pitchingNumberInput, { key: "g" });
    expect(pitchingNumberInput.value).toBe("Ghost #3");
    expect(pitchingNumberInput.readOnly).toBe(true);

    // Pitcher can also switch to reusing a Ghost from lineup (Ghost #1) or back to new Ghost
    const ghostSelect = within(awayPitchingTable).getByLabelText("選擇 Ghost 編號") as HTMLSelectElement;
    expect(ghostSelect.value).toBe("3");
    fireEvent.change(ghostSelect, { target: { value: "1" } });
    expect(pitchingNumberInput.value).toBe("Ghost #1");
    fireEvent.change(ghostSelect, { target: { value: "new" } });
    expect(pitchingNumberInput.value).toBe("Ghost #3");

    // Enter a rostered player (#7) in batting row 0 as well
    fireEvent.change(battingNumberInputs[0], { target: { value: "7" } });

    // Save and inspect exact payloads
    fireEvent.click(screen.getByRole("button", { name: "儲存" }));
    await waitFor(() => expect(apiClient.putTeamTotals).toHaveBeenCalled());

    const awayLineupCall = vi
      .mocked(apiClient.putLineup)
      .mock.calls.find((call) => call[1] === AWAY_TEAM.id);
    expect(awayLineupCall).toBeDefined();
    const sentLineupRows = awayLineupCall![2] as LineupRowIn[];
    expect(sentLineupRows).toHaveLength(3);
    expect(sentLineupRows[0]).toMatchObject({ number: 7, bat_order: 1 });
    expect("ghost_no" in sentLineupRows[0]).toBe(false);
    expect(sentLineupRows[1]).toMatchObject({ ghost_no: 2, bat_order: 2 });
    expect("number" in sentLineupRows[1]).toBe(false);
    expect(sentLineupRows[2]).toMatchObject({ ghost_no: 1, bat_order: 3 });
    expect("number" in sentLineupRows[2]).toBe(false);

    const awayPitchingCall = vi
      .mocked(apiClient.putPitchingLines)
      .mock.calls.find((call) => call[1] === AWAY_TEAM.id);
    expect(awayPitchingCall).toBeDefined();
    const sentPitchingLines = awayPitchingCall![2] as PitchingLineIn[];
    expect(sentPitchingLines).toHaveLength(1);
    expect(sentPitchingLines[0].ghost_no).toBe(3);
    expect("number" in sentPitchingLines[0]).toBe(false);
  });

  it("disables all six decision checkboxes on Ghost pitching rows while keeping GS/CG/SHO enabled", () => {
    const ghostRow = { ...blankPitchingRow(), ghostNo: 1 };
    const normalRow = { ...blankPitchingRow(), numberText: "18", line: { ...blankPitchingRow().line, seq: 2 } };

    render(
      <PitchingGrid
        players={PLAYERS}
        rows={[ghostRow, normalRow]}
        savedRows={[ghostRow, normalRow]}
        lineupGhostNos={[1]}
        nextNewGhostNo={2}
        readOnly={false}
        onChange={vi.fn()}
        onNumberChange={vi.fn()}
        onNumberBlur={vi.fn()}
        onToggleGhost={vi.fn()}
        onSelectGhostNo={vi.fn()}
        onAddPitcher={vi.fn()}
        onRemovePitcher={vi.fn()}
      />,
    );

    const rows = screen.getAllByRole("row").slice(1); // skip header
    const ghostTr = rows[0];
    const normalTr = rows[1];

    const forbiddenLabels = ["勝", "敗", "救援成功", "中繼成功", "救援失敗", "救援機會"];
    for (const label of forbiddenLabels) {
      expect(within(ghostTr).getByLabelText(label)).toBeDisabled();
      expect(within(normalTr).getByLabelText(label)).not.toBeDisabled();
    }

    for (const allowedLabel of ["先發", "完投", "完封"]) {
      expect(within(ghostTr).getByLabelText(allowedLabel)).not.toBeDisabled();
    }
  });

  it("restores saved Ghost batters and Ghost pitcher on reload with saved cell states", async () => {
    setupDefaultApiMocks({
      awayLineup: [
        {
          id: 701,
          roster_id: null,
          player_id: null,
          name: "Ghost #1",
          number: null,
          is_ghost: true,
          ghost_no: 1,
          bat_order: 1,
          sub_index: 0,
          is_pinch: false,
          position_id: 2,
          position_code: "C",
          position_name_zh: "捕手",
        },
        {
          id: 702,
          roster_id: null,
          player_id: null,
          name: "Ghost #2",
          number: null,
          is_ghost: true,
          ghost_no: 2,
          bat_order: 2,
          sub_index: 0,
          is_pinch: false,
          position_id: null,
          position_code: null,
          position_name_zh: null,
        },
      ],
      battingLines: [
        {
          id: 801,
          lineup_id: 701,
          pa: 3,
          roster_id: null,
          player_id: null,
          name: "Ghost #1",
          number: null,
          is_ghost: true,
          ghost_no: 1,
          bat_order: 1,
          sub_index: 0,
          is_pinch: false,
          position_id: 2,
          position_code: "C",
          position_name_zh: "捕手",
          ab: 3,
          bb: 0,
          hp: 0,
          sh: 0,
          sf: 0,
          r: 1,
          h: 2,
          b2: 0,
          b3: 0,
          hr: 0,
          rbi: 1,
          so: 0,
          sb: 0,
          cs: 0,
          gidp: 0,
          e: 0,
        },
        {
          id: 802,
          lineup_id: 702,
          pa: 2,
          roster_id: null,
          player_id: null,
          name: "Ghost #2",
          number: null,
          is_ghost: true,
          ghost_no: 2,
          bat_order: 2,
          sub_index: 0,
          is_pinch: false,
          position_id: null,
          position_code: null,
          position_name_zh: null,
          ab: 2,
          bb: 0,
          hp: 0,
          sh: 0,
          sf: 0,
          r: 0,
          h: 1,
          b2: 0,
          b3: 0,
          hr: 0,
          rbi: 0,
          so: 1,
          sb: 0,
          cs: 0,
          gidp: 0,
          e: 0,
        },
      ],
      awayPitching: [
        {
          id: 901,
          roster_id: null,
          player_id: null,
          name: "Ghost #3",
          number: null,
          is_ghost: true,
          ghost_no: 3,
          seq: 1,
          outs: 6,
          np: 25,
          bf: 8,
          ab: 7,
          h: 1,
          hr: 0,
          bb: 1,
          hp: 0,
          so: 2,
          r: 0,
          er: 0,
          wp: 0,
          gs: true,
          cg: false,
          sho: false,
          is_win: false,
          is_loss: false,
          is_save: false,
          is_hold: false,
          is_blown_save: false,
          is_save_opportunity: false,
        },
      ],
    });

    renderScoreEntry();

    const awayBattingHeading = await screen.findByRole("heading", { name: "客隊飛鷹（客隊）打擊" });
    const awayBattingTable = awayBattingHeading.nextElementSibling!.querySelector("table")!;
    const awayPitchingHeading = screen.getByRole("heading", { name: "客隊飛鷹 投手" });
    const awayPitchingTable = awayPitchingHeading.nextElementSibling!.querySelector("table")!;

    const battingRows = within(awayBattingTable).getAllByRole("row").slice(2);
    expect(within(battingRows[0]).getByLabelText("背號")).toHaveValue("Ghost #1");
    expect(within(battingRows[0]).getByLabelText("背號")).toHaveClass("cell-saved");
    expect(within(battingRows[0]).getByText("已儲存")).toBeInTheDocument();

    expect(within(battingRows[1]).getByLabelText("背號")).toHaveValue("Ghost #2");
    expect(within(battingRows[1]).getByLabelText("背號")).toHaveClass("cell-saved");

    const pitchingRows = within(awayPitchingTable).getAllByRole("row").slice(1);
    expect(within(pitchingRows[0]).getByLabelText("背號")).toHaveValue("Ghost #3");
    expect(within(pitchingRows[0]).getByLabelText("背號")).toHaveClass("cell-saved");
    expect(within(pitchingRows[0]).getByText("已儲存")).toBeInTheDocument();
  });
});
