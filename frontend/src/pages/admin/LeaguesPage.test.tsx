import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { League } from "@/api/types";
import { LeaguesPage } from "@/pages/admin/LeaguesPage";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderLeaguesPage() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={["/admin/leagues"]}>
        <LeaguesPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("LeaguesPage — 公開頁面開關", () => {
  let leagues: League[];
  let fetchSpy: ReturnType<typeof vi.fn>;
  let writeTextSpy: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    leagues = [
      {
        id: 1,
        name: "台北聯盟",
        slug: "taipei",
        sport: "baseball",
        logo_url: null,
        status: "active",
        public_enabled: false,
        created_at: "2026-01-01T00:00:00Z",
      },
      {
        id: 2,
        name: "台中聯盟",
        slug: "taichung",
        sport: "softball",
        logo_url: null,
        status: "active",
        public_enabled: true,
        created_at: "2026-01-02T00:00:00Z",
      },
    ];

    fetchSpy = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const url = new URL(rawUrl, window.location.origin);
      const path = url.pathname.replace(/^\/api\/v1/, "");
      const method = (init?.method ?? "GET").toUpperCase();

      if (path === "/admin/leagues" && method === "GET") {
        return json(leagues);
      }
      if (/^\/admin\/leagues\/\d+\/admins$/.test(path) && method === "GET") {
        return json([]);
      }
      const patchMatch = path.match(/^\/admin\/leagues\/(\d+)$/);
      if (patchMatch && method === "PATCH") {
        const leagueId = Number(patchMatch[1]);
        const body = JSON.parse(String(init?.body ?? "{}")) as { public_enabled?: boolean };
        leagues = leagues.map((l) =>
          l.id === leagueId && body.public_enabled !== undefined
            ? { ...l, public_enabled: body.public_enabled }
            : l,
        );
        const updated = leagues.find((l) => l.id === leagueId);
        return updated ? json(updated) : json({ detail: "not found" }, 404);
      }
      return json({ detail: `unhandled ${method} ${path}` }, 404);
    });
    vi.stubGlobal("fetch", fetchSpy);

    writeTextSpy = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      value: { writeText: writeTextSpy },
      configurable: true,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("關閉時不顯示公開網址；切換開啟會呼叫 PATCH /admin/leagues/{id} 並顯示可複製網址", async () => {
    renderLeaguesPage();

    const taipeiSwitch = await screen.findByRole("switch", { name: "公開頁面 — 台北聯盟" });
    expect(taipeiSwitch).not.toBeChecked();

    const taipeiUrl = `${window.location.origin}/p/taipei`;
    expect(screen.queryByText(taipeiUrl)).toBeNull();

    // 已開啟的聯盟預設就顯示公開網址與複製按鈕
    const taichungUrl = `${window.location.origin}/p/taichung`;
    expect(screen.getByText(taichungUrl)).toBeInTheDocument();

    fireEvent.click(taipeiSwitch);

    await waitFor(() => {
      expect(screen.getByRole("switch", { name: "公開頁面 — 台北聯盟" })).toBeChecked();
    });

    const patchCall = fetchSpy.mock.calls.find(([reqUrl, init]) => {
      const u = typeof reqUrl === "string" ? reqUrl : String(reqUrl);
      return u.endsWith("/admin/leagues/1") && init?.method === "PATCH";
    });
    expect(patchCall).toBeDefined();
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ public_enabled: true });

    expect(screen.getByText(taipeiUrl)).toBeInTheDocument();

    const taipeiRow = taipeiSwitch.closest("tr");
    expect(taipeiRow).not.toBeNull();
    const copyBtn = within(taipeiRow as HTMLElement).getByRole("button", { name: "複製" });
    fireEvent.click(copyBtn);

    await waitFor(() => {
      expect(writeTextSpy).toHaveBeenCalledWith(taipeiUrl);
      expect(within(taipeiRow as HTMLElement).getByRole("button", { name: "已複製" })).toBeInTheDocument();
    });
  });

  it("切換關閉會呼叫 PATCH 帶 public_enabled: false 並隱藏網址與複製按鈕", async () => {
    renderLeaguesPage();

    const taichungSwitch = await screen.findByRole("switch", { name: "公開頁面 — 台中聯盟" });
    expect(taichungSwitch).toBeChecked();

    const taichungUrl = `${window.location.origin}/p/taichung`;
    expect(screen.getByText(taichungUrl)).toBeInTheDocument();

    fireEvent.click(taichungSwitch);

    await waitFor(() => {
      expect(screen.getByRole("switch", { name: "公開頁面 — 台中聯盟" })).not.toBeChecked();
    });

    const patchCall = fetchSpy.mock.calls.find(([reqUrl, init]) => {
      const u = typeof reqUrl === "string" ? reqUrl : String(reqUrl);
      return u.endsWith("/admin/leagues/2") && init?.method === "PATCH";
    });
    expect(patchCall).toBeDefined();
    expect(JSON.parse(String(patchCall?.[1]?.body))).toEqual({ public_enabled: false });

    expect(screen.queryByText(taichungUrl)).toBeNull();
    const taichungRow = taichungSwitch.closest("tr") as HTMLElement;
    expect(within(taichungRow).queryByRole("button", { name: "複製" })).toBeNull();
  });

  it("PATCH 失敗時顯示錯誤並維持原開關狀態", async () => {
    fetchSpy.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const url = new URL(rawUrl, window.location.origin);
      const path = url.pathname.replace(/^\/api\/v1/, "");
      const method = (init?.method ?? "GET").toUpperCase();

      if (path === "/admin/leagues" && method === "GET") return json(leagues);
      if (/^\/admin\/leagues\/\d+\/admins$/.test(path) && method === "GET") return json([]);
      if (path === "/admin/leagues/1" && method === "PATCH") {
        return json({ detail: "權限不足" }, 403);
      }
      return json({ detail: "not found" }, 404);
    });

    renderLeaguesPage();

    const taipeiSwitch = await screen.findByRole("switch", { name: "公開頁面 — 台北聯盟" });
    fireEvent.click(taipeiSwitch);

    expect(await screen.findByText("權限不足")).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "公開頁面 — 台北聯盟" })).not.toBeChecked();
  });

  it("建立聯盟管理員表單：顯示說明、7 碼與全空白被拒、8 碼含空白原樣送出（T37）", async () => {
    const adminCalls: unknown[] = [];
    fetchSpy.mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
      const url = new URL(rawUrl, window.location.origin);
      const path = url.pathname.replace(/^\/api\/v1/, "");
      const method = (init?.method ?? "GET").toUpperCase();

      if (path === "/admin/leagues" && method === "GET") return json(leagues);
      if (/^\/admin\/leagues\/\d+\/admins$/.test(path) && method === "GET") return json([]);
      if (/^\/admin\/leagues\/\d+\/users$/.test(path) && method === "GET") return json([]);
      if (path === "/admin/leagues/1/admins" && method === "POST") {
        adminCalls.push(JSON.parse(String(init?.body ?? "{}")));
        return json({ id: 9, email: "adm@x.test", display_name: "王管理", role: "admin", league_id: 1 }, 201);
      }
      return json({ detail: "not found" }, 404);
    });

    renderLeaguesPage();
    const assignButtons = await screen.findAllByRole("button", { name: "指派聯盟管理員" });
    fireEvent.click(assignButtons[0]);

    expect(
      await screen.findByText("至少 8 個字元、最多 72 個英數字（中文字約 24 個），不可全為空白。"),
    ).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "adm@x.test" } });
    fireEvent.change(screen.getByLabelText(/^姓名/), { target: { value: "王管理" } });
    fireEvent.change(screen.getByLabelText(/^初始密碼/), { target: { value: "1234567" } });
    fireEvent.click(screen.getByRole("button", { name: "建立聯盟管理員帳號" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("密碼至少需要 8 個字元。");
    expect(adminCalls).toHaveLength(0);

    fireEvent.change(screen.getByLabelText(/^初始密碼/), { target: { value: "        " } });
    fireEvent.click(screen.getByRole("button", { name: "建立聯盟管理員帳號" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("密碼不可全為空白。");
    expect(adminCalls).toHaveLength(0);

    fireEvent.change(screen.getByLabelText(/^初始密碼/), { target: { value: "a".repeat(73) } });
    fireEvent.click(screen.getByRole("button", { name: "建立聯盟管理員帳號" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。",
    );
    expect(adminCalls).toHaveLength(0);

    fireEvent.change(screen.getByLabelText(/^初始密碼/), { target: { value: `${"中".repeat(24)}a` } });
    fireEvent.click(screen.getByRole("button", { name: "建立聯盟管理員帳號" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。",
    );
    expect(adminCalls).toHaveLength(0);

    fireEvent.change(screen.getByLabelText(/^初始密碼/), { target: { value: "  adm123" } });
    fireEvent.click(screen.getByRole("button", { name: "建立聯盟管理員帳號" }));

    expect(await screen.findByText("已建立聯盟管理員：adm@x.test")).toBeInTheDocument();
    expect(adminCalls).toEqual([
      { email: "adm@x.test", display_name: "王管理", password: "  adm123" },
    ]);
  });
});
