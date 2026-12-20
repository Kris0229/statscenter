import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as api from "@/api/client";
import type { CheckComparison, CheckStat, FinalizeResponse, Game, ValidateCheck } from "@/api/types";
import { ScoreEntryPage } from "./ScoreEntryPage";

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
    validateGame: vi.fn(),
    finalizeGame: vi.fn(),
    reopenGame: vi.fn(),
  };
});

const m = vi.mocked(api);
const GAME_ID = 7;
const HOME = { id: 1, name: "主場隊" };
const AWAY = { id: 2, name: "客場隊" };
const START_VERSION = 3;
const PUTS_PER_SAVE = 8;

// The spec's case: away batters 9 H, home pitchers allowed 8 H.
const HIT_MISMATCH: ValidateCheck[] = [
  { name: "batting_h_vs_opponent_pitching_h", ok: false, detail: "home batting H=5 vs away pitching H=5; away batting H=9 vs home pitching H=8" },
  { name: "batting_r_vs_opponent_pitching_r_and_innings", ok: true, detail: "ok" },
  { name: "batting_so_vs_opponent_pitching_so", ok: true, detail: "ok" },
];

/** A tiny stand-in for the server's data_version protocol: every write must
 * name the current version and bumps it by one; anything else is a 409. */
const server = {
  version: START_VERSION,
  status: "in_progress",
  checks: HIT_MISMATCH,
  finalizedKey: null as string | null,
};

function conflict(): never {
  throw new api.ApiError(409, "stale data_version", "conflict");
}

function write(version: number) {
  if (server.status !== "in_progress" && server.status !== "reopened") conflict();
  if (version !== server.version) conflict();
  server.version += 1;
}

function game(): Game {
  return {
    id: GAME_ID, season_id: 1, game_date: "2026-12-01", start_time: null, venue: null,
    game_type: "regular", home_team_id: HOME.id, away_team_id: AWAY.id, status: server.status,
    data_version: server.version, ended_early: false, end_reason: null, mvp_roster_id: null,
    reopen_reason: null, code: null, finalized_at: null,
  };
}

function finalizeImpl(_gameId: number, version: number, options: { force?: boolean; idempotencyKey: string }) {
  if (server.status === "final" && server.finalizedKey === options.idempotencyKey) {
    return Promise.resolve({ needs_confirmation: false, checks: [], game: game() } as FinalizeResponse);
  }
  if (version !== server.version || server.status !== "in_progress") conflict();
  const failing = server.checks.some((c) => !c.ok);
  if (failing && !options.force) {
    return Promise.resolve({ needs_confirmation: true, checks: server.checks, game: null } as FinalizeResponse);
  }
  server.status = "final";
  server.version += 1;
  server.finalizedKey = options.idempotencyKey;
  return Promise.resolve({ needs_confirmation: false, checks: server.checks, game: game() } as FinalizeResponse);
}

beforeEach(() => {
  vi.clearAllMocks();
  server.version = START_VERSION;
  server.status = "in_progress";
  server.checks = HIT_MISMATCH;
  server.finalizedKey = null;

  m.fetchGame.mockImplementation(async () => game());
  m.fetchSeasons.mockResolvedValue([{ id: 1, innings_per_game: 7 }] as never);
  m.fetchPositions.mockResolvedValue([]);
  m.fetchTeam.mockImplementation(async (id: number) => (id === HOME.id ? HOME : AWAY) as never);
  m.fetchTeamPlayers.mockResolvedValue([]);
  m.fetchLineup.mockResolvedValue([]);
  m.fetchBattingLines.mockResolvedValue([]);
  m.fetchPitchingLines.mockResolvedValue([]);
  m.fetchInnings.mockResolvedValue([]);
  m.fetchTeamTotals.mockResolvedValue({ home: { errors: 0, lob: null }, away: { errors: 0, lob: null } });

  m.putLineup.mockImplementation(async (_g, _t, _rows, v) => (write(v), []));
  m.putBattingLines.mockImplementation(async (_g, _t, _lines, v) => (write(v), []));
  m.putPitchingLines.mockImplementation(async (_g, _t, _lines, v) => (write(v), []));
  m.putInnings.mockImplementation(async (_g, _rows, v) => (write(v), []));
  m.putTeamTotals.mockImplementation(async (_g, _h, _a, v) => (write(v), {} as never));
  m.validateGame.mockImplementation(async () => ({ ok: !server.checks.some((c) => !c.ok), checks: server.checks }));
  m.finalizeGame.mockImplementation(finalizeImpl);
});

function putCallCount() {
  return (
    m.putLineup.mock.calls.length + m.putBattingLines.mock.calls.length +
    m.putPitchingLines.mock.calls.length + m.putInnings.mock.calls.length +
    m.putTeamTotals.mock.calls.length
  );
}

async function renderPage() {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[`/games/${GAME_ID}/score`]}>
        <Routes>
          <Route path="/games/:gameId/score" element={<ScoreEntryPage />} />
          <Route path="/games/:gameId/boxscore" element={<p>BOXSCORE PAGE</p>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
  await screen.findByText(/計分表/);
}

const finalizeButton = () => screen.getByRole("button", { name: "完賽" });
const prompt = () => screen.findByRole("alertdialog", { name: "完賽前確認" });

function editFirstInning(value: string) {
  fireEvent.change(screen.getByLabelText(`${AWAY.name} 第 1 局得分`), { target: { value } });
}

describe("ScoreEntryPage finalize flow (BL02)", () => {
  it("finalize is enabled without validating, even when totals disagree", async () => {
    await renderPage();
    // Astryx marks a disabled Button with aria-disabled, not the native attribute.
    expect(finalizeButton()).toBeEnabled();
    expect(finalizeButton()).not.toHaveAttribute("aria-disabled", "true");
    expect(m.validateGame).not.toHaveBeenCalled();
  });

  it("saves every section first, then finalizes with the server's latest data_version", async () => {
    server.checks = HIT_MISMATCH.map((c) => ({ ...c, ok: true, detail: "ok" }));
    await renderPage();
    fireEvent.click(finalizeButton());

    expect(await screen.findByText("BOXSCORE PAGE")).toBeInTheDocument();
    expect(putCallCount()).toBe(PUTS_PER_SAVE);
    expect(m.finalizeGame).toHaveBeenCalledTimes(1);
    const [, version, options] = m.finalizeGame.mock.calls[0];
    expect(version).toBe(START_VERSION + PUTS_PER_SAVE);
    expect(options.force).toBe(false);
    // Every PUT finished before the finalize went out.
    const lastPutOrder = Math.max(...m.putTeamTotals.mock.invocationCallOrder, ...m.putInnings.mock.invocationCallOrder);
    expect(m.finalizeGame.mock.invocationCallOrder[0]).toBeGreaterThan(lastPutOrder);
    expect(m.validateGame).not.toHaveBeenCalled();
  });

  it("9 H vs 8 H: lists the differences and can go back to editing without changing anything", async () => {
    await renderPage();
    fireEvent.click(finalizeButton());

    const dialog = await prompt();
    // T35: Chinese check name; no structured data here, so a neutral sentence instead of the English detail.
    expect(within(dialog).getByText(/安打（打者合計與對方投手被安打合計）：兩邊合計不一致/)).toBeInTheDocument();
    // Only the failing checks are listed.
    expect(within(dialog).queryByText(/得分（/)).not.toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "返回編輯" })).toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "保留現有紀錄並完賽" })).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "返回編輯" }));
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(m.finalizeGame).toHaveBeenCalledTimes(1);
    expect(server.status).toBe("in_progress");
    expect(putCallCount()).toBe(PUTS_PER_SAVE);
  });

  it("9 H vs 8 H: keeps the records and finalizes with the same data_version, force and key", async () => {
    await renderPage();
    fireEvent.click(finalizeButton());
    const dialog = await prompt();
    fireEvent.click(within(dialog).getByRole("button", { name: "保留現有紀錄並完賽" }));

    expect(await screen.findByText("BOXSCORE PAGE")).toBeInTheDocument();
    expect(m.finalizeGame).toHaveBeenCalledTimes(2);
    const [[, v1, o1], [, v2, o2]] = m.finalizeGame.mock.calls;
    expect(o1.force).toBe(false);
    expect(o2.force).toBe(true);
    expect(v2).toBe(v1);
    expect(o2.idempotencyKey).toBe(o1.idempotencyKey);
    // No re-save, no numbers rewritten between the prompt and the forced finalize.
    expect(putCallCount()).toBe(PUTS_PER_SAVE);
  });

  it("any edit after the prompt voids it; finalize must save and check again", async () => {
    await renderPage();
    fireEvent.click(finalizeButton());
    await prompt();

    editFirstInning("2");
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();

    fireEvent.click(finalizeButton());
    await prompt();
    expect(putCallCount()).toBe(PUTS_PER_SAVE * 2);
    expect(m.finalizeGame).toHaveBeenCalledTimes(2);
    const [[, v1, o1], [, v2, o2]] = m.finalizeGame.mock.calls;
    expect(o2.force).toBe(false);
    expect(v2).toBe(v1 + PUTS_PER_SAVE);
    expect(o2.idempotencyKey).not.toBe(o1.idempotencyKey);
  });

  it("partial save failure: stays in editing, names the failed section, never finalizes", async () => {
    m.putPitchingLines.mockImplementation(async (_g, teamId, _lines, v) => {
      if (teamId === AWAY.id) throw new api.ApiError(422, "outs must be >= 0", "invalid_input");
      write(v);
      return [];
    });
    await renderPage();
    fireEvent.click(finalizeButton());

    expect(
      await screen.findByText(/「客場隊（客隊）投手」儲存失敗：輸入的資料不正確，請檢查後再試。之前的段落已儲存/),
    ).toBeInTheDocument();
    expect(screen.queryByText(/outs must be/)).not.toBeInTheDocument();
    expect(m.finalizeGame).not.toHaveBeenCalled();
    expect(m.putInnings).not.toHaveBeenCalled();
    expect(screen.queryByText("BOXSCORE PAGE")).not.toBeInTheDocument();
  });

  it("permission denied on save is shown as before and never finalizes", async () => {
    m.putLineup.mockRejectedValue(new api.ApiError(403, "admin role required", "forbidden"));
    await renderPage();
    fireEvent.click(finalizeButton());

    expect(await screen.findByText(/你沒有權限進行這項操作/)).toBeInTheDocument();
    expect(screen.queryByText(/admin role required/)).not.toBeInTheDocument();
    expect(m.finalizeGame).not.toHaveBeenCalled();
  });

  it("409 while the prompt is open: reloads, shows the new differences, drops the old confirmation", async () => {
    await renderPage();
    fireEvent.click(finalizeButton());
    const dialog = await prompt();

    // Someone else edits: home batting now 6 H vs away pitching 5 H too.
    server.version += 1;
    server.checks = [
      {
        name: "batting_h_vs_opponent_pitching_h", ok: false,
        detail: "home batting H=6 vs away pitching H=5; away batting H=9 vs home pitching H=8",
        comparisons: [comparison("h", "home", 6, 5), comparison("h", "away", 9, 8)],
      },
    ];
    const loadsBefore = m.fetchGame.mock.calls.length;
    fireEvent.click(within(dialog).getByRole("button", { name: "保留現有紀錄並完賽" }));

    expect(await screen.findByText(/資料已被其他人更新，已重新載入最新資料/)).toBeInTheDocument();
    expect(await screen.findByText(/主場隊（主隊）打者安打合計 6，客場隊（客隊）投手被安打合計 5/)).toBeInTheDocument();
    expect(m.fetchGame.mock.calls.length).toBeGreaterThan(loadsBefore);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
    expect(server.status).toBe("in_progress");
    // The forced send was rejected; nothing else was sent with force.
    expect(m.finalizeGame.mock.calls.filter(([, , o]) => o.force)).toHaveLength(1);

    // Pressing 完賽 again starts over from the reloaded version and asks again.
    fireEvent.click(finalizeButton());
    await prompt();
    const last = m.finalizeGame.mock.calls.at(-1)!;
    expect(last[1]).toBe(server.version);
    expect(last[2].force).toBe(false);
  });

  it("someone writes between our last save and finalize: no finalize, reload instead", async () => {
    // fetchGame after our saves reports a version past our own last write.
    let saves = 0;
    m.putTeamTotals.mockImplementation(async (_g, _h, _a, v) => {
      write(v);
      saves += 1;
      if (saves === 1) server.version += 1; // the other scorer's write
      return {} as never;
    });
    await renderPage();
    fireEvent.click(finalizeButton());

    expect(await screen.findByText(/資料已被其他人更新，已重新載入最新資料/)).toBeInTheDocument();
    expect(m.finalizeGame).not.toHaveBeenCalled();
  });

  /** Two native clicks inside one act(): React cannot re-render (so neither
   * isLoading nor Astryx's busy state can engage) between them — only the
   * page's own synchronous busyRef guard can stop the second one. */
  async function nativeDoubleClick(first: HTMLElement, second: HTMLElement = first) {
    await act(async () => {
      first.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
      second.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    });
  }

  it("double-clicking 完賽 sends one save run and one finalize", async () => {
    await renderPage();
    await nativeDoubleClick(finalizeButton());
    await prompt();
    expect(putCallCount()).toBe(PUTS_PER_SAVE);
    expect(m.finalizeGame).toHaveBeenCalledTimes(1);
  });

  it("儲存 clicked in the same instant as 完賽 does not start a second save run", async () => {
    await renderPage();
    await nativeDoubleClick(finalizeButton(), screen.getByRole("button", { name: "儲存" }));
    await prompt();
    expect(putCallCount()).toBe(PUTS_PER_SAVE);
    expect(m.finalizeGame).toHaveBeenCalledTimes(1);
  });

  it("double-clicking the confirm button sends one forced finalize", async () => {
    let release: () => void = () => {};
    await renderPage();
    fireEvent.click(finalizeButton());
    const dialog = await prompt();

    m.finalizeGame.mockImplementationOnce(
      (g, v, o) => new Promise((resolve) => { release = () => resolve(finalizeImpl(g, v, o)); }),
    );
    await nativeDoubleClick(within(dialog).getByRole("button", { name: "保留現有紀錄並完賽" }));
    release();

    expect(await screen.findByText("BOXSCORE PAGE")).toBeInTheDocument();
    expect(m.finalizeGame.mock.calls.filter(([, , o]) => o.force)).toHaveLength(1);
  });

  it("a finalize with no server answer is re-sent with the same Idempotency-Key, without re-saving", async () => {
    server.checks = HIT_MISMATCH.map((c) => ({ ...c, ok: true, detail: "ok" }));
    // The request lands on the server but the response is lost.
    m.finalizeGame.mockImplementationOnce(async (g, v, o) => {
      await finalizeImpl(g, v, o);
      throw new TypeError("Failed to fetch");
    });
    await renderPage();
    fireEvent.click(finalizeButton());
    expect(await screen.findByText(/沒有收到伺服器回應/)).toBeInTheDocument();

    fireEvent.click(finalizeButton());
    expect(await screen.findByText("BOXSCORE PAGE")).toBeInTheDocument();
    expect(m.finalizeGame).toHaveBeenCalledTimes(2);
    const [[, v1, o1], [, v2, o2]] = m.finalizeGame.mock.calls;
    expect(o2.idempotencyKey).toBe(o1.idempotencyKey);
    expect(v2).toBe(v1);
    expect(putCallCount()).toBe(PUTS_PER_SAVE);
    expect(server.finalizedKey).toBe(o1.idempotencyKey);
  });
});

// --- BL03: live cross-team totals, locating, structured confirmation ---------

const ZERO_BAT = { ab: 0, bb: 0, hp: 0, sh: 0, sf: 0, r: 0, h: 0, b2: 0, b3: 0, hr: 0, rbi: 0, so: 0, sb: 0, cs: 0, gidp: 0, e: 0 };

function lineupRow(id: number, number: number) {
  return {
    id, roster_id: id, player_id: id, name: `球員${number}`, number, is_ghost: false, ghost_no: null,
    bat_order: 1, sub_index: 0, is_pinch: false, position_id: null, position_code: null, position_name_zh: null,
  };
}

function pitcherLine(number: number, stats: Partial<Record<"h" | "r" | "so" | "bb" | "hp", number>>) {
  return {
    id: number, roster_id: number, player_id: number, name: `投手${number}`, number, is_ghost: false, ghost_no: null,
    seq: 1, outs: 21, np: 90, bf: 27, ab: 27, h: 0, hr: 0, bb: 0, hp: 0, so: 0, r: 0, er: 0, wp: 0,
    gs: true, cg: true, sho: false, is_win: false, is_loss: false, is_save: false, is_hold: false,
    is_blown_save: false, is_save_opportunity: false, ...stats,
  };
}

/** Away: one batter with 1 H. Home: one batter, all zeros. Pitchers all zero. */
function seedOneHitGame() {
  m.fetchLineup.mockImplementation(async (_g, teamId) =>
    (teamId === AWAY.id ? [lineupRow(101, 1)] : [lineupRow(201, 1)]) as never);
  m.fetchBattingLines.mockResolvedValue([
    { lineup_id: 101, ...ZERO_BAT, ab: 3, h: 1 },
    { lineup_id: 201, ...ZERO_BAT, ab: 3 },
  ] as never);
  m.fetchPitchingLines.mockImplementation(async (_g, teamId) =>
    (teamId === HOME.id ? [pitcherLine(11, {})] : [pitcherLine(12, {})]) as never);
}

function totalButton(name: string) {
  return screen.getByRole("button", { name: `${name}，前往這一欄` });
}

function comparison(stat: CheckStat, side: "home" | "away", batting: number, pitching: number): CheckComparison {
  const team = { home: HOME, away: AWAY };
  const other = side === "home" ? "away" : "home";
  const fields = stat === "bb_hp" ? ["bb", "hp"] : [stat];
  return {
    stat, ok: batting === pitching, difference: batting - pitching, innings: null, innings_difference: null,
    batting: { side, team_id: team[side].id, team_name: team[side].name, role: "batting", fields, value: batting },
    pitching: { side: other, team_id: team[other].id, team_name: team[other].name, role: "pitching", fields, value: pitching },
  };
}

describe("ScoreEntryPage cross-team totals (BL03)", () => {
  it("shows both teams' totals and the gap live, and updates as you type (no server call)", async () => {
    seedOneHitGame();
    await renderPage();

    const awayHits = totalButton("客場隊（客隊）打者安打合計 1");
    const row = awayHits.closest("li")!;
    expect(row).toHaveTextContent("⚠ 不一致");
    expect(row).toHaveTextContent("主場隊（主隊）投手被安打合計 0");
    expect(row).toHaveTextContent("打者與投手合計相差 1");
    expect(screen.getByText(/目前有 1 組攻守合計不一致/)).toBeInTheDocument();
    // No wording that blames a player.
    expect(screen.getByText(/不代表哪一位球員記錯/)).toBeInTheDocument();

    const homePitcherHits = document.querySelector<HTMLInputElement>('[data-locate="home-pitching-h"]')!;
    fireEvent.change(homePitcherHits, { target: { value: "1" } });

    const updated = totalButton("客場隊（客隊）打者安打合計 1").closest("li")!;
    expect(updated).toHaveTextContent("✓ 相符");
    expect(updated).toHaveTextContent("主場隊（主隊）投手被安打合計 1");
    expect(screen.getByText(/目前輸入的攻守合計全部相符/)).toBeInTheDocument();
    expect(m.validateGame).not.toHaveBeenCalled();
    expect(putCallCount()).toBe(0);
  });

  it("clicking a total moves focus to that team's column (native buttons, keyboard reachable)", async () => {
    seedOneHitGame();
    await renderPage();

    const button = totalButton("主場隊（主隊）投手被安打合計 0");
    expect(button.tagName).toBe("BUTTON");
    fireEvent.click(button);
    expect(document.activeElement).toHaveAttribute("data-locate", "home-pitching-h");
    expect(document.activeElement?.tagName).toBe("INPUT");

    fireEvent.click(totalButton("客場隊（客隊）逐局得分合計 0"));
    expect(document.activeElement).toHaveAttribute("data-locate", "away-innings-runs");
    expect(document.activeElement).toHaveAccessibleName("客場隊 第 1 局得分");
  });

  it("the confirmation prompt lists both sides, values and gap from the structured data", async () => {
    server.checks = [
      {
        ...HIT_MISMATCH[0],
        comparisons: [comparison("h", "home", 5, 5), comparison("h", "away", 9, 8)],
      },
      { name: "batting_r_vs_opponent_pitching_r_and_innings", ok: true, detail: "ok", comparisons: [comparison("r", "home", 2, 2), comparison("r", "away", 3, 3)] },
    ];
    await renderPage();
    fireEvent.click(finalizeButton());
    const dialog = await prompt();

    const button = within(dialog).getByRole("button", { name: "客場隊（客隊）打者安打合計 9，前往這一欄" });
    const row = button.closest("li")!;
    expect(row).toHaveTextContent("⚠ 不一致");
    expect(row).toHaveTextContent("主場隊（主隊）投手被安打合計 8");
    expect(row).toHaveTextContent("打者與投手合計相差 1");
    // Only the differing pair is listed; the matching home pair and runs are not.
    expect(within(dialog).queryByText(/主場隊（主隊）打者安打合計/)).not.toBeInTheDocument();
    expect(within(dialog).queryByText(/得分合計/)).not.toBeInTheDocument();
    // The raw detail text is no longer needed when structured data is present.
    expect(within(dialog).queryByText(/away batting H=9/)).not.toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "主場隊（主隊）投手被安打合計 8，前往這一欄" }));
    expect(document.activeElement).toHaveAttribute("data-locate", "home-pitching-h");
    // Locating does not edit anything, so the prompt stays valid.
    expect(screen.getByRole("alertdialog", { name: "完賽前確認" })).toBeInTheDocument();
  });

  it("checks without structured data (advisory errors, older server) still show their detail", async () => {
    server.checks = [
      {
        name: "per_player_errors_vs_team_errors", ok: false,
        detail: "home: per-player E sum=1 vs team E=0; away: per-player E sum=0 vs team E=0",
      },
    ];
    await renderPage();
    fireEvent.click(finalizeButton());
    const dialog = await prompt();
    expect(within(dialog).getByText(/⚠ 失誤（球員個人合計與球隊失誤）：主隊球員失誤合計 1，球隊失誤 0；客隊球員失誤合計 0，球隊失誤 0/))
      .toBeInTheDocument();
  });
});


describe("ScoreEntryPage save conflicts and reopening (T33)", () => {
  const saveButton = () => screen.getByRole("button", { name: "儲存" });

  it("a finalized game is read-only: 儲存 is disabled and sends nothing", async () => {
    server.status = "final";
    await renderPage();
    expect(saveButton()).toHaveAttribute("aria-disabled", "true");
    fireEvent.click(saveButton());
    expect(putCallCount()).toBe(0);
    expect(m.reopenGame).not.toHaveBeenCalled();
  });

  it("409 from a stale data_version: says someone else updated the data", async () => {
    await renderPage();
    server.version += 1; // someone else saved meanwhile
    fireEvent.click(saveButton());

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("資料已被其他人更新，無法直接儲存。");
    expect(within(alert).queryByRole("button", { name: "重新開放修訂" })).not.toBeInTheDocument();
  });

  it("409 because the game was finalized meanwhile: says it is final, not a version conflict", async () => {
    await renderPage();
    server.status = "final"; // someone else pressed 完賽
    server.version += 1;
    fireEvent.click(saveButton());

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("這場比賽已完賽，無法直接儲存。");
    expect(alert).not.toHaveTextContent("資料已被其他人更新");
    expect(within(alert).getByRole("button", { name: "重新開放修訂" })).toBeInTheDocument();
    expect(m.reopenGame).not.toHaveBeenCalled();
  });

  it("version conflict: 重新載入最新資料 only reloads, it never reopens the game", async () => {
    await renderPage();
    server.version += 1;
    fireEvent.click(saveButton());
    const alert = await screen.findByRole("alert");
    const loadsBefore = m.fetchGame.mock.calls.length;

    fireEvent.click(within(alert).getByRole("button", { name: "重新載入最新資料" }));

    await screen.findByText(/計分表/);
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    expect(m.fetchGame.mock.calls.length).toBeGreaterThan(loadsBefore);
    expect(m.reopenGame).not.toHaveBeenCalled();
    expect(server.status).toBe("in_progress");

    // The reloaded page saves against the latest version.
    const putsBefore = putCallCount();
    fireEvent.click(saveButton());
    await waitFor(() => expect(putCallCount()).toBe(putsBefore + PUTS_PER_SAVE));
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("finalized meanwhile: 重新開放修訂 asks first; 取消 does nothing", async () => {
    await renderPage();
    server.status = "final";
    fireEvent.click(saveButton());
    const alert = await screen.findByRole("alert");

    fireEvent.click(within(alert).getByRole("button", { name: "重新開放修訂" }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("確定要重新開放修訂這場比賽？");
    expect(dialog).toHaveTextContent("比賽會改為「修訂中」");
    expect(dialog).toHaveTextContent("暫時從排行榜與戰績移除");
    expect(dialog).toHaveTextContent("需要重新按「完賽」");

    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(m.reopenGame).not.toHaveBeenCalled();
    expect(server.status).toBe("final");
  });

  it("finalized meanwhile: requires reason in shared dialog, then reopens with latest version and reloads as editable", async () => {
    m.reopenGame.mockImplementation(async (_id, _reason, version) => {
      if (server.status !== "final" || version !== server.version) conflict();
      server.status = "reopened";
      return game();
    });
    await renderPage();
    server.status = "final";
    server.version += 1;
    fireEvent.click(saveButton());
    const alert = await screen.findByRole("alert");

    fireEvent.click(within(alert).getByRole("button", { name: "重新開放修訂" }));
    const dialog = await screen.findByRole("dialog");

    // 空白原因會被阻擋，不會直接用固定文字送出
    fireEvent.click(within(dialog).getByRole("button", { name: "重新開放修訂" }));
    expect(within(dialog).getByText("請填寫重開修訂原因。")).toBeInTheDocument();
    expect(m.reopenGame).not.toHaveBeenCalled();

    // 填寫原因後送出並以使用者輸入的原因呼叫 API
    const reasonInput = within(dialog).getByLabelText(/重開修訂原因/);
    fireEvent.change(reasonInput, { target: { value: "  補登第七局紀錄  " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "重新開放修訂" }));

    await waitFor(() => expect(m.reopenGame).toHaveBeenCalledTimes(1));
    const [id, reason, version] = m.reopenGame.mock.calls[0];
    expect(id).toBe(GAME_ID);
    expect(reason).toBe("補登第七局紀錄");
    expect(version).toBe(server.version);
    expect(server.status).toBe("reopened");
    await waitFor(() => expect(screen.queryByRole("alert")).not.toBeInTheDocument());
    await waitFor(() => expect(saveButton()).not.toHaveAttribute("aria-disabled", "true"));
  });

  it("finalized meanwhile: keeps shared reopen dialog open and shows error on version conflict", async () => {
    m.reopenGame.mockImplementation(async () => {
      conflict();
    });
    await renderPage();
    server.status = "final";
    server.version += 1;
    fireEvent.click(saveButton());
    const alert = await screen.findByRole("alert");

    fireEvent.click(within(alert).getByRole("button", { name: "重新開放修訂" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText(/重開修訂原因/), { target: { value: "重算安打" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "重新開放修訂" }));

    expect(await within(dialog).findByText(/資料已被其他人更新/)).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});
