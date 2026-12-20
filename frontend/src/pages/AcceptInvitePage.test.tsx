import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/auth/AuthContext";
import { AcceptInvitePage } from "@/pages/AcceptInvitePage";

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function LocationProbe() {
  return <span data-testid="location">{useLocation().pathname}</span>;
}

describe("AcceptInvitePage — 單一表單與密碼規則（T37）", () => {
  let acceptCalls: unknown[];
  let acceptAnswer: () => Response;

  beforeEach(() => {
    localStorage.clear();
    acceptCalls = [];
    acceptAnswer = () => json({ access_token: "acc-tok", token_type: "bearer" }, 200);

    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const rawUrl = typeof input === "string" ? input : input instanceof URL ? input.href : input.url;
        const path = new URL(rawUrl, window.location.origin).pathname.replace(/^\/api\/v1/, "");
        const method = (init?.method ?? "GET").toUpperCase();

        if (path === "/invitations/tok-1/preview" && method === "GET") {
          return json({
            valid: true,
            league_name: "台北聯盟",
            team_name: "老虎隊",
            role: "user",
            player_name: "王小明",
          });
        }
        if (path === "/invitations/tok-1/accept" && method === "POST") {
          acceptCalls.push(JSON.parse(String(init?.body ?? "{}")));
          return acceptAnswer();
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
          <MemoryRouter initialEntries={["/invite/tok-1"]}>
            <Routes>
              <Route path="/invite/:token" element={<AcceptInvitePage />} />
              <Route path="/games" element={<div>賽程頁</div>} />
            </Routes>
            <LocationProbe />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );
  }

  it("為單一表單（無分頁）且密碼說明同時照顧新舊帳號", async () => {
    renderPage();
    expect(
      await screen.findByText(
        "第一次使用請設定密碼：至少 8 個字元、最多 72 個英數字（中文字約 24 個）。已經有帳號請輸入原本的密碼。",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole("tablist")).not.toBeInTheDocument();
  });

  it("身分與綁定球員分開說明，同句不重複「球員」（T40）", async () => {
    renderPage();
    const intro = (await screen.findByText(/的身分加入/)).closest("p")!;
    expect(intro).toHaveTextContent("你正在以「球員」的身分加入 台北聯盟 老虎隊，綁定球員：王小明。");
  });

  it("既有 3 碼密碼帳號照預設操作會送出請求並成功加入", async () => {
    renderPage();
    await screen.findByLabelText(/^Email/);

    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "legacy3@example.test" } });
    fireEvent.change(screen.getByLabelText(/^設定密碼/), { target: { value: "abc" } });
    fireEvent.click(screen.getByRole("button", { name: "加入" }));

    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/games"));
    expect(acceptCalls).toEqual([
      { email: "legacy3@example.test", password: "abc", display_name: "王小明" },
    ]);
  });

  it("既有超過 72 位元組密碼帳號照預設操作也會送出請求並成功加入", async () => {
    renderPage();
    await screen.findByLabelText(/^Email/);

    const overlong = "a".repeat(80);
    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "legacy80@example.test" } });
    fireEvent.change(screen.getByLabelText(/^設定密碼/), { target: { value: overlong } });
    fireEvent.click(screen.getByRole("button", { name: "加入" }));

    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/games"));
    expect(acceptCalls).toEqual([
      { email: "legacy80@example.test", password: overlong, display_name: "王小明" },
    ]);
  });

  it("新帳號含前後空白的密碼原樣送出", async () => {
    renderPage();
    await screen.findByLabelText(/^Email/);

    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "new@example.test" } });
    fireEvent.change(screen.getByLabelText(/^設定密碼/), { target: { value: "  abcde " } });
    fireEvent.click(screen.getByRole("button", { name: "加入" }));

    await waitFor(() => expect(screen.getByTestId("location").textContent).toBe("/games"));
    expect(acceptCalls).toEqual([
      { email: "new@example.test", password: "  abcde ", display_name: "王小明" },
    ]);
  });

  it.each([
    [
      "password_too_short",
      "password must be at least 8 characters",
      "1234567",
      "密碼至少需要 8 個字元。如果你已經有帳號，請確認 Email 是否輸入正確。",
    ],
    [
      "password_too_long",
      "password must be at most 72 bytes",
      "a".repeat(73),
      "密碼太長，請縮短（最多 72 個英數字，中文字約 24 個）。如果你已經有帳號，請確認 Email 是否輸入正確。",
    ],
    [
      "password_blank",
      "password cannot be blank",
      "        ",
      "密碼不可全為空白。如果你已經有帳號，請確認 Email 是否輸入正確。",
    ],
    [
      "password_invalid_char",
      "password cannot contain NUL characters",
      "abcd\u0000efgh",
      "密碼不能包含無效字元。如果你已經有帳號，請確認 Email 是否輸入正確。",
    ],
  ])(
    "新帳號密碼不合規（%s）時顯示後端中文訊息並提示確認 Email",
    async (code, detail, pw, expectedMessage) => {
      acceptAnswer = () => json({ detail, code }, 422);
      renderPage();
      await screen.findByLabelText(/^Email/);

      fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "new@example.test" } });
      fireEvent.change(screen.getByLabelText(/^設定密碼/), { target: { value: pw } });
      fireEvent.click(screen.getByRole("button", { name: "加入" }));

      expect(await screen.findByRole("alert")).toHaveTextContent(expectedMessage);
      expect(acceptCalls).toHaveLength(1);
    },
  );

  it("既有帳號密碼錯誤（401）只顯示帳密錯誤，不附帶確認 Email 提示", async () => {
    acceptAnswer = () => json({ detail: "invalid email or password", code: "invalid_credentials" }, 401);
    renderPage();
    await screen.findByLabelText(/^Email/);

    fireEvent.change(screen.getByLabelText(/^Email/), { target: { value: "legacy@example.test" } });
    fireEvent.change(screen.getByLabelText(/^設定密碼/), { target: { value: "wrong" } });
    fireEvent.click(screen.getByRole("button", { name: "加入" }));

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Email 或密碼不正確。");
    expect(alert.textContent).not.toContain("如果你已經有帳號");
  });
});
