import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import { AuthProvider } from "@/auth/AuthContext";
import { TeamRosterPage } from "@/pages/TeamRosterPage";

function fakeToken(role: string): string {
  const payload = btoa(JSON.stringify({ sub: "1", role, type: "access" })).replace(/=+$/, "");
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.sig`;
}

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

const TEAMS = [
  { id: 1, name: "老虎隊", logo_url: null, captain_user_id: null, status: "active" },
  { id: 2, name: "獅子隊", logo_url: null, captain_user_id: null, status: "active" },
  { id: 3, name: "熊隊", logo_url: null, captain_user_id: null, status: "active" },
  { id: 4, name: "解散隊", logo_url: null, captain_user_id: null, status: "inactive" },
];

const MOVER = {
  id: 10, team_id: 1, user_id: 99, name: "林轉隊", number: 15, positions: null, bats: null, throws: null,
  photo_url: null, title: "member", email: null, phone: null, status: "active",
};

let role = "admin";
let transferStatus = 200;
let transferred = false;
let fetchMock: ReturnType<typeof vi.fn>;

function fakeApi(rawUrl: string, init: RequestInit = {}) {
  const path = new URL(rawUrl).pathname.replace(/^\/api\/v1/, "");
  const method = init.method ?? "GET";
  if (path === "/me") {
    return json({
      id: 1, email: "a@example.test", display_name: "Kris", role, league_id: 1, league_name: "甲聯盟",
      status: "active", memberships: [{ league_id: 1, league_name: "甲聯盟", role }],
    });
  }
  if (path === "/teams") return json(TEAMS);
  if (path === "/teams/1" && method === "GET") return json(TEAMS[0]);
  if (path === "/teams/1/players") return json(transferred ? [] : [MOVER]);
  if (path === "/players/10/transfer" && method === "POST") {
    if (transferStatus === 409) {
      return json({ detail: "number 15 is already used on the target team", code: "conflict" }, 409);
    }
    transferred = true;
    return json({ ...MOVER, team_id: 2 });
  }
  return json({ detail: "not found", code: "not_found" }, 404);
}

function renderRoster() {
  render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <AuthProvider>
        <MemoryRouter initialEntries={["/teams/1"]}>
          <Routes>
            <Route path="/teams/:teamId" element={<TeamRosterPage />} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

async function openTransferDialog() {
  fireEvent.click(await screen.findByRole("button", { name: "轉隊" }));
  return screen.findByRole("dialog");
}

async function pickTeam(dialog: HTMLElement, name: string) {
  // The accessible name also carries the field's "required" marker.
  const trigger = within(dialog).getByRole("combobox", { name: /^目標球隊/ });
  await waitFor(() => expect(within(dialog).queryByText("沒有其他可轉入的球隊")).not.toBeInTheDocument());
  fireEvent.click(trigger);
  const listbox = await within(dialog).findByRole("listbox");
  return { listbox, choose: () => fireEvent.click(within(listbox).getByRole("option", { name })) };
}

function transferCalls() {
  return fetchMock.mock.calls.filter(([url]) => String(url).endsWith("/players/10/transfer"));
}

beforeAll(() => {
  window.HTMLElement.prototype.hasPointerCapture = vi.fn();
  window.HTMLElement.prototype.releasePointerCapture = vi.fn();
  window.HTMLElement.prototype.scrollIntoView = vi.fn();
});

beforeEach(() => {
  role = "admin";
  transferStatus = 200;
  transferred = false;
  localStorage.clear();
  sessionStorage.clear();
  // Roster administration is desktop-only (useIsDesktopWidth).
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: true, media: query, addEventListener: vi.fn(), removeEventListener: vi.fn(),
  }));
  fetchMock = vi.fn((url: string, init?: RequestInit) => Promise.resolve(fakeApi(url, init)));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("TeamRosterPage transfer", () => {
  it.each(["power", "user"])("%s does not see 轉隊", async (r) => {
    role = r;
    localStorage.setItem("sc_access_token", fakeToken(r));
    renderRoster();

    expect(await screen.findByText("林轉隊")).toBeInTheDocument();
    // Let the /me response land so the role is known, then 轉隊 must still be absent.
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(expect.stringMatching(/\/me$/), expect.anything()));
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(screen.queryByRole("button", { name: "轉隊" })).not.toBeInTheDocument();
  });

  it("admin's target-team list excludes the current team (and inactive teams)", async () => {
    localStorage.setItem("sc_access_token", fakeToken("admin"));
    renderRoster();

    const dialog = await openTransferDialog();
    expect(within(dialog).getByLabelText(/背號/)).toHaveValue("15");
    const { listbox } = await pickTeam(dialog, "獅子隊");
    const options = within(listbox).getAllByRole("option").map((o) => o.textContent);
    expect(options).toEqual(["獅子隊", "熊隊"]);
  });

  it("submitting calls POST /players/{id}/transfer, closes and refreshes the roster", async () => {
    localStorage.setItem("sc_access_token", fakeToken("admin"));
    renderRoster();

    const dialog = await openTransferDialog();
    (await pickTeam(dialog, "獅子隊")).choose();
    const numberInput = within(dialog).getByLabelText(/背號/);
    fireEvent.change(numberInput, { target: { value: "25" } });
    fireEvent.blur(numberInput); // the number commits on blur (or Enter)
    fireEvent.click(within(dialog).getByRole("button", { name: "確認轉隊" }));

    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(transferCalls()).toHaveLength(1);
    const [, init] = transferCalls()[0] as [string, RequestInit];
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body as string)).toEqual({ to_team_id: 2, number: 25 });
    // The source roster was refetched and the player is gone from it.
    expect(await screen.findByText("尚無球員。")).toBeInTheDocument();
  });

  it("409 shows the error on the number field and keeps the dialog open", async () => {
    transferStatus = 409;
    localStorage.setItem("sc_access_token", fakeToken("admin"));
    renderRoster();

    const dialog = await openTransferDialog();
    (await pickTeam(dialog, "熊隊")).choose();
    fireEvent.click(within(dialog).getByRole("button", { name: "確認轉隊" }));

    const message = await within(dialog).findByText(/背號 15 在目標球隊已有人使用/);
    const numberInput = within(dialog).getByLabelText(/背號/);
    expect(numberInput).toHaveAttribute("aria-invalid", "true");
    // The message is the field's description, so screen readers read it with the input.
    const describedBy = (numberInput.getAttribute("aria-describedby") ?? "").split(" ");
    expect(describedBy.some((id) => document.getElementById(id)?.contains(message))).toBe(true);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    expect(transferCalls()).toHaveLength(1);
    expect(screen.getByText("林轉隊")).toBeInTheDocument();
  });

  it.each(["abc", "12.5"])("a rejected number (%s) is never submitted as the prefilled one", async (typed) => {
    localStorage.setItem("sc_access_token", fakeToken("admin"));
    renderRoster();
    const dialog = await openTransferDialog();
    (await pickTeam(dialog, "獅子隊")).choose();
    const numberInput = within(dialog).getByLabelText(/背號/);
    fireEvent.change(numberInput, { target: { value: typed } });
    fireEvent.blur(numberInput);

    const submit = within(dialog).getByRole("button", { name: "確認轉隊" });
    await waitFor(() => expect(submit).toHaveAttribute("aria-disabled", "true"));
    fireEvent.click(submit);
    // Even a submit that beats the field's own error report is refused.
    fireEvent.submit(submit.closest("form")!);

    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 20));
    });
    expect(transferCalls()).toHaveLength(0);
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });

  it("a submit before the typed text commits still checks what the field shows", async () => {
    localStorage.setItem("sc_access_token", fakeToken("admin"));
    renderRoster();
    const dialog = await openTransferDialog();
    (await pickTeam(dialog, "獅子隊")).choose();
    const numberInput = within(dialog).getByLabelText(/背號/);
    fireEvent.change(numberInput, { target: { value: "1x" } }); // no blur / Enter yet
    fireEvent.submit(numberInput.closest("form")!);

    expect(await within(dialog).findByText("背號請輸入 0–99 的整數")).toBeInTheDocument();
    expect(transferCalls()).toHaveLength(0);
  });
});
