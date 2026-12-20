import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";
import { AuthProvider } from "@/auth/AuthContext";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const DEMO_LEAGUE = {
  name: "示範公開聯盟",
  sport: "baseball",
  seasons: [{ id: 1, name: "2026 春季", year: 2026, is_current: true }],
};

const DEMO_STANDINGS = {
  grouped: false,
  groups: [
    {
      division: null,
      teams: [
        {
          rank: 1,
          team_name: "猛虎隊",
          division: null,
          wins: 3,
          losses: 1,
          ties: 0,
          win_pct: 0.75,
          games_back: null,
          runs_for: 20,
          runs_against: 10,
        },
      ],
    },
  ],
};

const DEMO_BATTING = [
  {
    rank: 1,
    player_name: "陳大明",
    team_name: "猛虎隊",
    qualified: true,
    g: 4,
    pa: 16,
    ab: 14,
    r: 5,
    h: 7,
    b2: 2,
    b3: 0,
    hr: 2,
    rbi: 6,
    bb: 2,
    hp: 0,
    sf: 0,
    sh: 0,
    so: 2,
    sb: 1,
    cs: 0,
    avg: 0.5,
    obp: 0.563,
    slg: 1.071,
    ops: 1.634,
  },
];

const DEMO_REPORTS = [
  {
    id: 42,
    title: "猛虎開幕戰勝出",
    published_at: "2026-05-02T10:00:00Z",
    game_date: "2026-05-01",
    home_team_name: "猛虎隊",
    away_team_name: "飛鷹隊",
    home_score: 4,
    away_score: 2,
  },
];

const DEMO_REPORT_DETAIL = {
  id: 42,
  title: "猛虎開幕戰勝出",
  content: "猛虎隊靠 Ghost #1 全壘打逆轉勝。",
  published_at: "2026-05-02T10:00:00Z",
  game_date: "2026-05-01",
  venue: "河濱球場",
  line_score: {
    home: [1, 3],
    away: [2, 0],
    home_totals: { r: 4, h: 5, e: 0 },
    away_totals: { r: 2, h: 3, e: 1 },
  },
  home: {
    team_name: "猛虎隊",
    batting: [
      {
        order: 1,
        sub: 0,
        name: "陳大明",
        is_ghost: false,
        pos: "SS",
        ab: 3,
        r: 1,
        h: 2,
        rbi: 1,
        bb: 0,
        so: 0,
        avg: ".500",
      },
      {
        order: 2,
        sub: 0,
        name: "Ghost #1",
        is_ghost: true,
        pos: "1B",
        ab: 3,
        r: 2,
        h: 2,
        rbi: 2,
        bb: 0,
        so: 1,
        avg: null,
      },
    ],
    batting_notes: { "2B": [], "3B": [], HR: ["Ghost #1"], SB: [], LOB: 2 },
    pitching: [
      {
        name: "王牌投",
        is_ghost: false,
        ip: "5.0",
        h: 3,
        r: 2,
        er: 2,
        bb: 1,
        so: 5,
        hr: 0,
        era: "2.80",
        decision: "W",
      },
    ],
  },
  away: {
    team_name: "飛鷹隊",
    batting: [
      {
        order: 1,
        sub: 0,
        name: "林小華",
        is_ghost: false,
        pos: "CF",
        ab: 3,
        r: 1,
        h: 1,
        rbi: 1,
        bb: 0,
        so: 1,
        avg: ".333",
      },
    ],
    batting_notes: { "2B": [], "3B": [], HR: [], SB: [], LOB: 1 },
    pitching: [],
  },
  image_url: "/media/report-42.png",
};

function renderPublicRoute(initialPath: string) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter
        initialEntries={[initialPath]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <AuthProvider>
          <App />
        </AuthProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  localStorage.clear();
  vi.restoreAllMocks();
});

describe("Public pages (T22)", () => {
  it("loads /p/demo without token, omits Authorization header, renders non-link player names, and manages robots noindex meta", async () => {
    localStorage.clear();
    const fetchMock = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/public/leagues/demo")) return jsonResponse(DEMO_LEAGUE);
      if (url.includes("/public/leagues/demo/standings")) return jsonResponse(DEMO_STANDINGS);
      if (url.includes("/public/leagues/demo/leaderboards/batting")) return jsonResponse(DEMO_BATTING);
      return jsonResponse({ detail: "not found", code: "not_found" }, 404);
    });

    const { unmount } = renderPublicRoute("/p/demo");

    // Must not redirect to /login and must render league + standings + leaderboard.
    expect(await screen.findByText("示範公開聯盟")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "登入" })).not.toBeInTheDocument();
    const playerCell = await screen.findByText("陳大明");
    expect(playerCell.closest("a")).toBeNull();

    // Verify robots noindex meta tag is mounted in document.head.
    const metaBefore = document.head.querySelector('meta[name="robots"]');
    expect(metaBefore).not.toBeNull();
    expect(metaBefore?.getAttribute("content")).toBe("noindex");

    // Verify every public fetch omitted Authorization header.
    expect(fetchMock).toHaveBeenCalled();
    for (const [, init] of fetchMock.mock.calls) {
      const headers = new Headers(init?.headers);
      expect(headers.get("Authorization")).toBeNull();
    }

    // Unmounting removes robots noindex meta tag.
    unmount();
    expect(document.head.querySelector('meta[name="robots"]')).toBeNull();
  });

  it("shows '此聯盟未開放公開頁面' on 404", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({ detail: "league not found", code: "not_found" }, 404),
    );

    renderPublicRoute("/p/closed-league");

    expect(await screen.findByText("此聯盟未開放公開頁面")).toBeInTheDocument();
    // T40: public pages are switched on by the system admin (admin_leagues.py), not the league admin.
    expect(screen.getByText("連結可能有誤，或系統管理員尚未開放這個聯盟的公開檢視。")).toBeInTheDocument();
  });

  it("navigates public reports list and detail with Ghost row, non-link player names, and cached image", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/public/leagues/demo")) return jsonResponse(DEMO_LEAGUE);
      if (url.includes("/public/leagues/demo/reports/42")) return jsonResponse(DEMO_REPORT_DETAIL);
      if (url.includes("/public/leagues/demo/reports")) return jsonResponse(DEMO_REPORTS);
      return jsonResponse({ detail: "not found", code: "not_found" }, 404);
    });

    renderPublicRoute("/p/demo/reports");

    const reportLink = await screen.findByRole("link", { name: /猛虎開幕戰勝出/ });
    fireEvent.click(reportLink);

    expect(await screen.findByText("猛虎隊靠 Ghost #1 全壘打逆轉勝。")).toBeInTheDocument();
    expect(screen.getByAltText("戰報計分板")).toBeInTheDocument();

    const batterCell = screen.getByText("陳大明");
    expect(batterCell.closest("a")).toBeNull();
    const ghostCell = screen.getByText("Ghost #1");
    expect(ghostCell.closest("a")).toBeNull();
    const ghostRow = ghostCell.closest("tr")!;
    expect(ghostRow).toHaveTextContent("—");

    const pitcherCell = screen.getByText("王牌投");
    expect(pitcherCell.closest("a")).toBeNull();

    await waitFor(() => {
      expect(document.head.querySelector('meta[name="robots"]')?.getAttribute("content")).toBe("noindex");
    });
  });
});
