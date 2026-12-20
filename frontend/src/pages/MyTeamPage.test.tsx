import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { MyTeamPage } from "./MyTeamPage";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    isLoading: false,
    data: {
      id: 7,
      email: "power@x.test",
      display_name: "球隊管理員",
      role: "power",
      league_id: 1,
      league_name: "台北聯盟",
      status: "active",
      memberships: [{ league_id: 1, league_name: "台北聯盟", role: "power" }],
    },
  }),
}));

vi.mock("@/life/LifeEntry", () => ({
  LifeEntry: () => null,
}));

describe("MyTeamPage — 統一日期格式與邀請紀錄表版面（T42）", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const path = new URL(rawUrl, window.location.origin).pathname.replace(/^\/api\/v1/, "");
        const method = (init?.method ?? "GET").toUpperCase();

        if (path === "/teams" && method === "GET") {
          return json([{ id: 3, name: "老虎隊", logo_url: null, captain_user_id: 7, status: "active" }]);
        }
        if (path === "/teams/3/players" && method === "GET") {
          return json([
            {
              id: 11,
              team_id: 3,
              user_id: null,
              name: "林一",
              number: 1,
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
        if (path === "/teams/3/invitations" && method === "GET") {
          return json([
            {
              id: 50,
              team_id: 3,
              player_id: null,
              role: "power",
              token: "tok-power",
              status: "pending",
              // UTC 2026-12-26 16:30Z = 台北時間 2026-12-27 00:30（驗證使用台北時區）
              expires_at: "2026-12-26T16:30:00Z",
              created_at: "2026-12-20T08:00:00Z",
              accepted_at: null,
            },
          ]);
        }
        if (path === "/players/11/invitations" && method === "POST") {
          return json(
            {
              id: 51,
              team_id: 3,
              player_id: 11,
              role: "user",
              token: "tok-user",
              status: "pending",
              // UTC 2026-03-06 16:05Z = 台北時間 2026-03-07 00:05
              expires_at: "2026-03-06T16:05:00Z",
              created_at: "2026-03-01T08:00:00Z",
              accepted_at: null,
            },
            201,
          );
        }
        return json({ detail: `unhandled ${method} ${path}` }, 404);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("邀請紀錄與邀請連結對話框均使用 YYYY-MM-DD 日期且球隊管理員不折行", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <MyTeamPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const roleCell = (await screen.findByText("球隊管理員")).closest("td");
    expect(roleCell).not.toBeNull();
    expect(roleCell).toHaveClass("whitespace-nowrap");
    expect(screen.getByText("2026-12-27")).toBeInTheDocument();
    expect(screen.queryByText(/2026\/12\/27/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "產生邀請連結" }));
    await waitFor(() => {
      expect(screen.getByText(/於 2026-03-07 前/)).toBeInTheDocument();
    });
  });
});

describe("MyTeamPage — 過期未撤銷的邀請顯示已過期（T43 修正 1）", () => {
  beforeEach(() => {
    const base = { team_id: 3, player_id: null, role: "power", created_by_name: "球隊管理員", accepted_at: null };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const path = new URL(rawUrl, window.location.origin).pathname.replace(/^\/api\/v1/, "");
        if (path === "/teams") {
          return json([{ id: 3, name: "老虎隊", logo_url: null, captain_user_id: 7, status: "active" }]);
        }
        if (path === "/teams/3/players") return json([]);
        if (path === "/teams/3/invitations") {
          return json([
            { ...base, id: 60, status: "pending", expires_at: "2099-01-01T08:00:00Z", created_at: "2026-01-01T08:00:00Z" },
            { ...base, id: 61, status: "pending", expires_at: "2020-01-01T08:00:00Z", created_at: "2019-12-25T08:00:00Z" },
          ]);
        }
        return json({ detail: `unhandled ${path}` }, 404);
      }),
    );
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("過期的待接受邀請顯示「已過期」且不提供撤銷，未過期的仍可撤銷", async () => {
    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <MyTeamPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const expiredRow = (await screen.findByText("2020-01-01")).closest("tr")!;
    const liveRow = screen.getByText("2099-01-01").closest("tr")!;
    expect(within(expiredRow).getByText("已過期")).toBeInTheDocument();
    expect(within(expiredRow).queryByRole("button", { name: "撤銷" })).not.toBeInTheDocument();
    expect(within(liveRow).getByText("待接受")).toBeInTheDocument();
    expect(within(liveRow).getByRole("button", { name: "撤銷" })).toBeInTheDocument();
  });
});

describe("MyTeamPage — 撤銷邀請確認視窗（T49）", () => {
  it("asks confirmation with shared wording before revoking; cancel does not delete, confirm deletes", async () => {
    const deleteCalls: string[] = [];
    let revokedIds = new Set<number>();

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const path = new URL(rawUrl, window.location.origin).pathname.replace(/^\/api\/v1/, "");
        const method = (init?.method ?? "GET").toUpperCase();

        if (path === "/teams" && method === "GET") {
          return json([{ id: 3, name: "老虎隊", logo_url: null, captain_user_id: 7, status: "active" }]);
        }
        if (path === "/teams/3/players" && method === "GET") return json([]);
        if (path === "/teams/3/invitations" && method === "GET") {
          return json([
            {
              id: 70,
              team_id: 3,
              player_id: 11,
              player_name: "林一",
              role: "user",
              status: revokedIds.has(70) ? "revoked" : "pending",
              expires_at: "2099-05-01T08:00:00Z",
              created_at: "2026-04-01T08:00:00Z",
              accepted_at: null,
              created_by_name: "球隊管理員",
            },
            {
              id: 71,
              team_id: 3,
              player_id: null,
              player_name: null,
              role: "power",
              status: revokedIds.has(71) ? "revoked" : "pending",
              expires_at: "2099-06-01T08:00:00Z",
              created_at: "2026-04-01T08:00:00Z",
              accepted_at: null,
              created_by_name: "聯盟管理員",
            },
          ]);
        }
        if (path === "/invitations/70" && method === "DELETE") {
          deleteCalls.push(path);
          revokedIds = new Set([...revokedIds, 70]);
          return new Response(null, { status: 204 });
        }
        return json({ detail: `unhandled ${method} ${path}` }, 404);
      }),
    );

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <MemoryRouter>
          <MyTeamPage />
        </MemoryRouter>
      </QueryClientProvider>,
    );

    const playerRow = (await screen.findByText("2099-05-01")).closest("tr")!;
    const managerRow = screen.getByText("2099-06-01").closest("tr")!;

    // 點擊球隊管理員列的「撤銷」：確認共用文字（無球員姓名括號）且不立即送出
    fireEvent.click(within(managerRow).getByRole("button", { name: "撤銷" }));
    const mgrDialog = await screen.findByRole("dialog");
    expect(within(mgrDialog).getByText("確定要撤銷這個邀請？")).toBeInTheDocument();
    expect(
      within(mgrDialog).getByText("撤銷後，這個球隊管理員邀請連結就不能再使用；需要時可以重新產生。"),
    ).toBeInTheDocument();
    expect(deleteCalls).toHaveLength(0);

    fireEvent.click(within(mgrDialog).getByRole("button", { name: "取消" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(deleteCalls).toHaveLength(0);

    // 點擊球員列的「撤銷」：含球員姓名括號，按「確認撤銷」後才呼叫 DELETE
    fireEvent.click(within(playerRow).getByRole("button", { name: "撤銷" }));
    const playerDialog = await screen.findByRole("dialog");
    expect(
      within(playerDialog).getByText("撤銷後，這個球員邀請連結（林一）就不能再使用；需要時可以重新產生。"),
    ).toBeInTheDocument();

    fireEvent.click(within(playerDialog).getByRole("button", { name: "確認撤銷" }));
    await waitFor(() => expect(deleteCalls).toEqual(["/invitations/70"]));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    await waitFor(() => expect(within(playerRow).getByText("已撤銷")).toBeInTheDocument());

    vi.unstubAllGlobals();
  });
});
