import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/auth/AuthContext";
import { TeamRosterPage } from "@/pages/TeamRosterPage";

function fakeToken(role: string): string {
  const payload = btoa(JSON.stringify({ sub: "1", role, type: "access" })).replace(/=+$/, "");
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`;
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("TeamRosterPage — 隊長與球員建帳號密碼規則（T37）", () => {
  let captainCalls: unknown[];
  let playerAcctCalls: unknown[];
  let captainAnswer: () => Response;
  let playerAcctAnswer: () => Response;

  beforeEach(() => {
    localStorage.clear();
    localStorage.setItem("sc_access_token", fakeToken("admin"));
    captainCalls = [];
    playerAcctCalls = [];
    captainAnswer = () =>
      json({ id: 10, email: "cap@x.test", display_name: "隊長", role: "power", league_id: 1, status: "active" }, 201);
    playerAcctAnswer = () =>
      json({ id: 11, email: "ply@x.test", display_name: "王小明", role: "user", league_id: 1, status: "active" }, 201);

    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: true,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const path = new URL(rawUrl, window.location.origin).pathname.replace(/^\/api\/v1/, "");
        const method = (init?.method ?? "GET").toUpperCase();

        if (path === "/me" && method === "GET") {
          return json({
            id: 1,
            email: "admin@x.test",
            display_name: "管理員",
            role: "admin",
            league_id: 1,
            league_name: "台北聯盟",
            status: "active",
            memberships: [{ league_id: 1, league_name: "台北聯盟", role: "admin" }],
          });
        }
        if (path === "/teams/5" && method === "GET") {
          return json({ id: 5, name: "老虎隊", logo_url: null, captain_user_id: null, status: "active" });
        }
        if (path === "/teams/5/players" && method === "GET") {
          return json([
            {
              id: 20,
              team_id: 5,
              user_id: null,
              name: "王小明",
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
          ]);
        }
        if (path === "/teams/5/captain-account" && method === "POST") {
          captainCalls.push(JSON.parse(String(init?.body ?? "{}")));
          return captainAnswer();
        }
        if (path === "/players/20/account" && method === "POST") {
          playerAcctCalls.push(JSON.parse(String(init?.body ?? "{}")));
          return playerAcctAnswer();
        }
        return json({ detail: `unhandled ${method} ${path}` }, 404);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function renderPage() {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    return render(
      <QueryClientProvider client={qc}>
        <AuthProvider>
          <MemoryRouter initialEntries={["/teams/5"]}>
            <Routes>
              <Route path="/teams/:teamId" element={<TeamRosterPage />} />
            </Routes>
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );
  }

  it("直接建立隊長帳號：7 碼、全空白與超過 72 位元組被拒，8 碼含空白原樣送出", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "直接建立球隊管理員帳號" }));

    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByText("至少 8 個字元、最多 72 個英數字（中文字約 24 個），不可全為空白。"),
    ).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText(/^球隊管理員 Email/), { target: { value: "cap@x.test" } });
    fireEvent.change(within(dialog).getByLabelText(/^姓名/), { target: { value: "張隊長" } });
    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: "1234567" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("密碼至少需要 8 個字元。");
    expect(captainCalls).toHaveLength(0);

    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: "        " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("密碼不可全為空白。");
    expect(captainCalls).toHaveLength(0);

    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: `${"中".repeat(24)}a` } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。",
    );
    expect(captainCalls).toHaveLength(0);

    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: "  cap123" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    await waitFor(() => expect(captainCalls).toHaveLength(1));
    expect(captainCalls[0]).toEqual({
      email: "cap@x.test",
      password: "  cap123",
      display_name: "張隊長",
    });
  });

  it("為球員建立登入帳號：7 碼、全空白與超過 72 位元組被拒，72 位元組通過，後端 422 顯示中文", async () => {
    renderPage();
    fireEvent.click(await screen.findByRole("button", { name: "直接建立帳號" }));

    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getByText("至少 8 個字元、最多 72 個英數字（中文字約 24 個），不可全為空白。"),
    ).toBeInTheDocument();

    fireEvent.change(within(dialog).getByLabelText(/^Email/), { target: { value: "ply@x.test" } });
    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: "1234567" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("密碼至少需要 8 個字元。");
    expect(playerAcctCalls).toHaveLength(0);

    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: "        " } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent("密碼不可全為空白。");
    expect(playerAcctCalls).toHaveLength(0);

    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: "a".repeat(73) } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。",
    );
    expect(playerAcctCalls).toHaveLength(0);

    playerAcctAnswer = () =>
      json({ detail: "password must be at most 72 bytes", code: "password_too_long" }, 422);
    const exact72 = "中".repeat(24);
    fireEvent.change(within(dialog).getByLabelText(/^初始密碼/), { target: { value: exact72 } });
    fireEvent.click(within(dialog).getByRole("button", { name: "建立" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。",
    );
    expect(playerAcctCalls).toHaveLength(1);
    expect(playerAcctCalls[0]).toEqual({ email: "ply@x.test", password: exact72 });
  });
});
