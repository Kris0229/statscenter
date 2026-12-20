import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { InvitationRecord } from "@/api/types";
import { AuthProvider } from "@/auth/AuthContext";
import { TeamRosterPage } from "@/pages/TeamRosterPage";

function fakeToken(role: string): string {
  const payload = btoa(JSON.stringify({ sub: "1", role, type: "access" })).replace(/=+$/, "");
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`;
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const FUTURE = "2099-03-07T00:00:00Z";
const PAST = "2020-03-07T00:00:00Z";

function record(over: Partial<InvitationRecord>): InvitationRecord {
  return {
    id: 1, team_id: 5, player_id: 20, player_name: "王小明", role: "user", status: "pending",
    expires_at: FUTURE, created_at: "2026-03-01T00:00:00Z", accepted_at: null, created_by_name: "林管理",
    ...over,
  };
}

describe("TeamRosterPage — 聯盟管理員的邀請紀錄（T43）", () => {
  let role: string;
  let desktop: boolean;
  let invitations: InvitationRecord[];
  let revokeCalls: string[];
  let revokeAnswer: () => Response;

  beforeEach(() => {
    localStorage.clear();
    role = "admin";
    desktop = false;
    revokeCalls = [];
    revokeAnswer = () => new Response(null, { status: 204 });
    invitations = [
      record({ id: 4, role: "power", player_id: null, player_name: null, created_by_name: "林管理" }),
      record({ id: 3 }),
      record({ id: 2, status: "accepted", accepted_at: "2026-03-02T00:00:00Z" }),
      record({ id: 1, expires_at: PAST }),
      record({ id: 0, status: "revoked" }),
    ];

    vi.stubGlobal("matchMedia", (query: string) => ({
      matches: desktop, media: query, onchange: null,
      addEventListener: vi.fn(), removeEventListener: vi.fn(),
      addListener: vi.fn(), removeListener: vi.fn(), dispatchEvent: vi.fn(),
    }));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const path = new URL(rawUrl, window.location.origin).pathname.replace(/^\/api\/v1/, "");
        const method = (init?.method ?? "GET").toUpperCase();
        if (path === "/me") {
          return json({
            id: 1, email: "admin@x.test", display_name: "林管理", role, league_id: role === "super_admin" ? null : 1,
            league_name: "台北聯盟", status: "active",
            memberships: role === "super_admin" ? [] : [{ league_id: 1, league_name: "台北聯盟", role }],
          });
        }
        if (path === "/teams/5") {
          return json({ id: 5, name: "老虎隊", logo_url: null, captain_user_id: null, status: "active" });
        }
        if (path === "/teams/5/players") return json([]);
        if (path === "/teams/5/invitations" && method === "GET") return json(invitations);
        if (path.startsWith("/invitations/") && method === "DELETE") {
          revokeCalls.push(path);
          const resp = revokeAnswer();
          if (resp.status === 204) {
            invitations = invitations.map((i) => (`/invitations/${i.id}` === path ? { ...i, status: "revoked" } : i));
          }
          return resp;
        }
        return json({ detail: `unhandled ${method} ${path}` }, 404);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  function renderPage() {
    localStorage.setItem("sc_access_token", fakeToken(role));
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

  async function findCard() {
    const heading = await screen.findByRole("heading", { name: "邀請紀錄" });
    return heading.closest(".grid") as HTMLElement;
  }

  it("shows every invitation with role, bound player, status, YYYY-MM-DD expiry and creator — also on a phone", async () => {
    renderPage();
    const card = await findCard();
    await within(card).findByText("球隊管理員");

    const rows = within(card).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(5);
    expect(rows[0]).toHaveTextContent("球隊管理員");
    expect(rows[0]).toHaveTextContent("—");
    expect(rows[0]).toHaveTextContent("2099-03-07");
    expect(rows[0]).toHaveTextContent("林管理");
    expect(rows[1]).toHaveTextContent("王小明");
    expect(rows[1]).toHaveTextContent("待接受");
    expect(rows[2]).toHaveTextContent("已接受");
    expect(rows[3]).toHaveTextContent("已過期");
    expect(rows[4]).toHaveTextContent("已撤銷");

    // Only still-usable invitations can be revoked.
    expect(within(rows[0]).getByRole("button", { name: "撤銷" })).toBeInTheDocument();
    expect(within(rows[1]).getByRole("button", { name: "撤銷" })).toBeInTheDocument();
    for (const r of rows.slice(2)) expect(within(r).queryByRole("button", { name: "撤銷" })).toBeNull();
  });

  it("asks for confirmation, then revokes and refreshes the list", async () => {
    renderPage();
    const card = await findCard();
    await within(card).findAllByText("王小明");
    const row = within(card).getAllByRole("row")[2];
    fireEvent.click(within(row).getByRole("button", { name: "撤銷" }));

    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("確定要撤銷這個邀請？");
    expect(dialog).toHaveTextContent("王小明");
    expect(revokeCalls).toHaveLength(0);
    fireEvent.click(within(dialog).getByRole("button", { name: "確認撤銷" }));

    await waitFor(() => expect(revokeCalls).toEqual(["/invitations/3"]));
    expect(await within(card).findByText("已撤銷邀請，這個連結無法再使用。")).toBeInTheDocument();
    await waitFor(() => expect(within(card).getAllByText("已撤銷")).toHaveLength(2));
  });

  it("shows a Chinese message when the invitation was used in the meantime", async () => {
    revokeAnswer = () => json({ detail: "invitation has already been used", code: "conflict" }, 409);
    renderPage();
    const card = await findCard();
    await within(card).findAllByText("王小明");
    fireEvent.click(within(within(card).getAllByRole("row")[2]).getByRole("button", { name: "撤銷" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "確認撤銷" }));

    expect(await within(card).findByText("這個邀請已經被使用，無法撤銷。")).toBeInTheDocument();
  });

  it("is not shown to a system administrator's read-only view", async () => {
    role = "super_admin";
    desktop = true;
    renderPage();
    expect(await screen.findByText("老虎隊")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "邀請紀錄" })).toBeNull();
  });
});
