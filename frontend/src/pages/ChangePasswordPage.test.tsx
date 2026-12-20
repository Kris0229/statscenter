import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { App } from "@/App";
import { fetchMe } from "@/api/client";
import { AuthProvider } from "@/auth/AuthContext";

function fakeToken(role: string): string {
  const payload = btoa(JSON.stringify({ sub: "1", role, type: "access" })).replace(/=+$/, "");
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`;
}

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
}

let role = "user";
/** T38: the 200 response carries this device's new access token. */
const NEW_TOKEN = fakeToken("user").replace(".sig", ".new-sig");
/** Authorization header of every /me request, in order. */
const meAuth: (string | null)[] = [];
/** What POST /auth/change-password answers next. */
let changeAnswer: () => Response = () => json({ access_token: NEW_TOKEN });
const changeCalls: { body: unknown; headers: Headers; credentials?: RequestCredentials }[] = [];

function fakeApi(rawUrl: string, init: RequestInit = {}) {
  const path = new URL(rawUrl).pathname.replace(/^\/api\/v1/, "");
  if (path === "/auth/change-password") {
    changeCalls.push({
      body: JSON.parse(String(init.body)), headers: new Headers(init.headers), credentials: init.credentials,
    });
    return changeAnswer();
  }
  if (path === "/me") {
    meAuth.push(new Headers(init.headers).get("Authorization"));
    const leagueScoped = role !== "super_admin";
    return json({
      id: 1, email: "x@example.test", display_name: "Kris", role, status: "active",
      league_id: leagueScoped ? 1 : null, league_name: leagueScoped ? "甲聯盟" : null,
      memberships: leagueScoped ? [{ league_id: 1, league_name: "甲聯盟", role }] : [],
    });
  }
  if (path === "/games" || path === "/admin/leagues") return json([]);
  return json({ detail: "not found", code: "not_found" }, 404);
}

function LocationProbe() {
  return <span data-testid="location">{useLocation().pathname}</span>;
}

function renderApp(path: string) {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthProvider>
        <MemoryRouter initialEntries={[path]}>
          <App />
          <LocationProbe />
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

function stubWidth(desktop: boolean) {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: desktop, media: query, onchange: null,
    addEventListener: vi.fn(), removeEventListener: vi.fn(),
    addListener: vi.fn(), removeListener: vi.fn(), dispatchEvent: vi.fn(),
  }));
}

beforeEach(() => {
  localStorage.clear();
  sessionStorage.clear();
  role = "user";
  changeAnswer = () => json({ access_token: NEW_TOKEN });
  changeCalls.length = 0;
  meAuth.length = 0;
  localStorage.setItem("sc_access_token", fakeToken(role));
  vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) => Promise.resolve(fakeApi(url, init))));
  stubWidth(true);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

const field = (label: string) => screen.getByLabelText(new RegExp(`^${label}`)) as HTMLInputElement;

function fill(current: string, next: string, confirm: string) {
  fireEvent.change(field("目前密碼"), { target: { value: current } });
  fireEvent.change(field("新密碼"), { target: { value: next } });
  fireEvent.change(field("確認新密碼"), { target: { value: confirm } });
  fireEvent.click(screen.getByRole("button", { name: "更新密碼" }));
}

async function openPage() {
  renderApp("/account/password");
  expect(await screen.findByRole("heading", { name: "修改密碼" })).toBeInTheDocument();
}

describe("ChangePasswordPage form (T36)", () => {
  it("has three native password inputs with the right autocomplete", async () => {
    await openPage();
    expect(field("目前密碼").tagName).toBe("INPUT");
    expect(field("目前密碼")).toHaveAttribute("type", "password");
    expect(field("目前密碼")).toHaveAttribute("autocomplete", "current-password");
    for (const label of ["新密碼", "確認新密碼"]) {
      expect(field(label)).toHaveAttribute("type", "password");
      expect(field(label)).toHaveAttribute("autocomplete", "new-password");
    }
  });

  it.each([
    ["", "NewPass12", "NewPass12", "請輸入目前密碼。"],
    ["Old1", "", "", "請輸入新密碼。"],
    ["Old1", "1234567", "1234567", "密碼至少需要 8 個字元。"],
    ["Old1", "        ", "        ", "密碼不可全為空白。"],
    ["Old1", "a".repeat(73), "a".repeat(73), "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。"],
    ["Old1", `${"中".repeat(24)}a`, `${"中".repeat(24)}a`, "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。"],
    ["Old1", "NewPass12", "NewPass99", "兩次輸入的新密碼不一致。"],
    ["OldPass1!", "OldPass1!", "OldPass1!", "新密碼不能與目前密碼相同。"],
  ])("checks the form first (%s / %s / %s) and sends nothing", async (current, next, confirm, message) => {
    await openPage();
    fill(current, next, confirm);
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    expect(changeCalls).toHaveLength(0);
  });

  it("shows password hint next to the new-password field", async () => {
    await openPage();
    expect(screen.getByText("至少 8 個字元、最多 72 個英數字（中文字約 24 個），不可全為空白。")).toBeInTheDocument();
  });

  it("allows legacy >72-byte current password to change to an exact 72-byte CJK new password", async () => {
    await openPage();
    const legacyLong = "x".repeat(80);
    const exact72Bytes = "中".repeat(24);
    fill(legacyLong, exact72Bytes, exact72Bytes);

    expect(await screen.findByText(/密碼已更新/)).toBeInTheDocument();
    expect(changeCalls).toHaveLength(1);
    expect(changeCalls[0].body).toEqual({ current_password: legacyLong, new_password: exact72Bytes });
  });

  it("success: legacy short current password can change to compliant 8-char password verbatim", async () => {
    await openPage();
    fill("Old1", "  abcde ", "  abcde ");

    expect(await screen.findByText(/密碼已更新/)).toBeInTheDocument();
    expect(changeCalls).toHaveLength(1);
    expect(changeCalls[0].body).toEqual({ current_password: "Old1", new_password: "  abcde " });
    expect(changeCalls[0].headers.get("X-Requested-With")).toBe("statscenter");
    expect(changeCalls[0].credentials).toBe("include");
    expect(field("目前密碼").value).toBe("");
    expect(field("新密碼").value).toBe("");
    expect(field("確認新密碼").value).toBe("");
    // Still signed in on this device.
    expect(localStorage.getItem("sc_access_token")).not.toBeNull();
    expect(screen.getByTestId("location").textContent).toBe("/account/password");
  });

  it("a server from before T38 (204, no body): still a success and the current token is kept", async () => {
    changeAnswer = () => new Response(null, { status: 204 });
    const before = localStorage.getItem("sc_access_token");
    await openPage();
    fill("OldPassword1!", "NewPassword2!", "NewPassword2!");
    expect(await screen.findByText(/密碼已更新/)).toBeInTheDocument();
    expect(localStorage.getItem("sc_access_token")).toBe(before);
  });

  it("stores the new access token from the response and uses it for the next request (T38)", async () => {
    const before = localStorage.getItem("sc_access_token");
    await openPage();
    fill("OldPassword1!", "NewPassword2!", "NewPassword2!");
    expect(await screen.findByText(/密碼已更新/)).toBeInTheDocument();

    expect(localStorage.getItem("sc_access_token")).toBe(NEW_TOKEN);
    expect(NEW_TOKEN).not.toBe(before);
    meAuth.length = 0;
    await fetchMe();
    expect(meAuth).toEqual([`Bearer ${NEW_TOKEN}`]);
    expect(screen.getByTestId("location").textContent).toBe("/account/password");
  });

  it.each([
    [() => json({ detail: "current password is incorrect", code: "invalid_current_password" }, 400), "目前密碼不正確。"],
    [() => json({ detail: "password must be at least 8 characters", code: "password_too_short" }, 422), "密碼至少需要 8 個字元。"],
    [() => json({ detail: "password must be at most 72 bytes", code: "password_too_long" }, 422), "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。"],
    [() => json({ detail: "password cannot be blank", code: "password_blank" }, 422), "密碼不可全為空白。"],
    [() => json({ detail: "password cannot contain NUL characters", code: "password_invalid_char" }, 422), "密碼不能包含無效字元。"],
    [() => json({ detail: "same", code: "password_unchanged" }, 422), "新密碼不能與目前密碼相同。"],
    [() => json({ detail: "new password is required", code: "invalid_input" }, 422), "請輸入新密碼。"],
    [
      () => json({ detail: "too many", code: "rate_limited" }, 429, { "Retry-After": "600" }),
      "密碼錯誤次數太多，請 10 分鐘後再試。",
    ],
    [() => json({ detail: "busy", code: "server_busy" }, 503, { "Retry-After": "2" }), "伺服器忙碌中，請稍後再試。"],
    [() => json({ detail: "boom", code: "internal" }, 500), "修改密碼失敗，請稍後再試。"],
  ])("server error %# shows a Chinese message", async (answer, message) => {
    changeAnswer = answer;
    await openPage();
    fill("Old1", "NewPass12", "NewPass12");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(message);
    expect(alert.textContent).not.toMatch(/[A-Za-z]{4,}/); // no English leaks through
    expect(screen.queryByText(/密碼已更新/)).not.toBeInTheDocument();
  });

  it("a wrong current password does not sign the user out", async () => {
    changeAnswer = () => json({ detail: "x", code: "invalid_current_password" }, 400);
    await openPage();
    fill("Old1", "NewPass12", "NewPass12");
    await screen.findByRole("alert");
    expect(localStorage.getItem("sc_access_token")).not.toBeNull();
    expect(screen.getByTestId("location").textContent).toBe("/account/password");
  });

  it("session check unavailable (token expired, refresh not answered): says so (T35, T36 細節 3)", async () => {
    // 401 on the change, then /auth/refresh fails with a non-auth status → TemporaryAuthError.
    changeAnswer = () => json({ detail: "invalid or expired token", code: "invalid_token" }, 401);
    await openPage();
    fill("Old1", "NewPass12", "NewPass12");
    expect(await screen.findByRole("alert")).toHaveTextContent("暫時無法確認登入狀態，請稍後再試。");
    expect(localStorage.getItem("sc_access_token")).not.toBeNull();
  });

  it("a network failure shows a Chinese message", async () => {
    await openPage();
    vi.stubGlobal("fetch", vi.fn((url: string, init?: RequestInit) =>
      String(url).endsWith("/auth/change-password")
        ? Promise.reject(new TypeError("Failed to fetch"))
        : Promise.resolve(fakeApi(url, init))));
    fill("Old1", "NewPass12", "NewPass12");
    expect(await screen.findByRole("alert")).toHaveTextContent("修改密碼失敗，請檢查網路連線後再試。");
  });
});

describe("修改密碼 in the user menu (T36)", () => {
  async function openUserMenu() {
    fireEvent.click(await screen.findByRole("button", { name: "Kris" }));
  }

  it.each([
    ["user", true], ["power", true], ["admin", true], ["super_admin", true], ["user", false], ["admin", false],
  ])("%s (desktop width: %s) finds it in the menu and it opens the page", async (r, desktop) => {
    role = r;
    localStorage.setItem("sc_access_token", fakeToken(r));
    stubWidth(desktop);
    renderApp(r === "super_admin" ? "/admin/leagues" : "/games");

    await openUserMenu();
    fireEvent.click(screen.getByRole("menuitem", { name: "修改密碼" }));

    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/account/password"));
    expect(await screen.findByRole("heading", { name: "修改密碼" })).toBeInTheDocument();
  });
});
