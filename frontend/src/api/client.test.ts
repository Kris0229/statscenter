import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const API = "http://localhost:8000/api/v1";

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

function json(status: number, body: unknown = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

let fetchMock: ReturnType<typeof vi.fn>;

function routeFetch(handler: Handler) {
  fetchMock = vi.fn((input: RequestInfo | URL, init: RequestInit = {}) =>
    Promise.resolve(handler(String(input), init)),
  );
  vi.stubGlobal("fetch", fetchMock);
}

function callsTo(path: string) {
  return fetchMock.mock.calls.filter(([url]) => String(url) === `${API}${path}`);
}

/** Fresh module per test: client.ts holds module state (single-flight
 * refresh promise) and runs its legacy-key cleanup at import time. */
async function loadClient() {
  vi.resetModules();
  return import("./client");
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("cookie-based auth client (SPEC §4.4)", () => {
  it("removes a leftover sc_refresh_token at startup", async () => {
    localStorage.setItem("sc_refresh_token", "legacy-jwt");
    routeFetch(() => json(200));
    await loadClient();
    expect(localStorage.getItem("sc_refresh_token")).toBeNull();
  });

  it("login keeps only the access token and asks for the cookie", async () => {
    routeFetch(() => json(200, { access_token: "acc-1", token_type: "bearer" }));
    const client = await loadClient();

    await client.login("a@x.test", "pw");

    expect(localStorage.getItem("sc_access_token")).toBe("acc-1");
    expect(localStorage.getItem("sc_refresh_token")).toBeNull();
    const [, init] = callsTo("/auth/login")[0];
    expect(init.credentials).toBe("include");
  });

  it("on 401 refreshes via cookie + CSRF header, without a body token, then retries", async () => {
    localStorage.setItem("sc_access_token", "expired");
    routeFetch((url, init) => {
      if (url === `${API}/auth/refresh`) return json(200, { access_token: "fresh" });
      const auth = new Headers(init.headers).get("Authorization");
      return auth === "Bearer fresh" ? json(200, { id: 1 }) : json(401, { code: "invalid_token" });
    });
    const client = await loadClient();

    await expect(client.fetchMe()).resolves.toEqual({ id: 1 });

    const refreshCalls = callsTo("/auth/refresh");
    expect(refreshCalls).toHaveLength(1);
    const [, init] = refreshCalls[0];
    expect(init.credentials).toBe("include");
    expect(new Headers(init.headers).get("X-Requested-With")).toBe("statscenter");
    expect(init.body).toBeUndefined();
    expect(localStorage.getItem("sc_access_token")).toBe("fresh");
  });

  it("three concurrent 401s share a single refresh", async () => {
    localStorage.setItem("sc_access_token", "expired");
    let releaseRefresh!: () => void;
    const refreshGate = new Promise<void>((r) => (releaseRefresh = r));
    routeFetch(async (url, init) => {
      if (url === `${API}/auth/refresh`) {
        await refreshGate;
        return json(200, { access_token: "fresh" });
      }
      const auth = new Headers(init.headers).get("Authorization");
      return auth === "Bearer fresh" ? json(200, { ok: true }) : json(401);
    });
    const client = await loadClient();

    const all = Promise.all([client.fetchMe(), client.fetchMe(), client.fetchMe()]);
    await vi.waitFor(() => expect(callsTo("/auth/refresh")).toHaveLength(1));
    releaseRefresh();
    await expect(all).resolves.toHaveLength(3);
    expect(callsTo("/auth/refresh")).toHaveLength(1);
  });

  it("a failed refresh fires the auth-expired event and clears the access token", async () => {
    localStorage.setItem("sc_access_token", "expired");
    routeFetch(() => json(401, { code: "invalid_token" }));
    const client = await loadClient();
    const expired = vi.fn();
    client.onAuthExpired(expired);

    await expect(client.fetchMe()).rejects.toMatchObject({ status: 401 });
    expect(expired).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem("sc_access_token")).toBeNull();
  });

  it("a refresh answered with 403 also ends the session", async () => {
    localStorage.setItem("sc_access_token", "expired");
    routeFetch((url) => (url === `${API}/auth/refresh` ? json(403, { code: "forbidden" }) : json(401)));
    const client = await loadClient();
    const expired = vi.fn();
    client.onAuthExpired(expired);

    await expect(client.fetchMe()).rejects.toMatchObject({ status: 401 });
    expect(expired).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem("sc_access_token")).toBeNull();
  });

  // T32：refresh 撞到閘門 503、其他 5xx 或斷線是暫時性失敗，不可登出。
  describe.each([
    ["503 server_busy", () => json(503, { detail: "Server is busy, please retry shortly", code: "server_busy" }), 503],
    ["500", () => json(500, { detail: "boom" }), 500],
    ["network error", () => Promise.reject(new TypeError("Failed to fetch")), 0],
  ] as const)("a refresh that fails with %s", (_label, failRefresh, status) => {
    it("keeps the session, ends the request with a recognizable temporary error, and lets a later request refresh again", async () => {
      localStorage.setItem("sc_access_token", "expired");
      let refreshOk = false;
      routeFetch((url, init) => {
        if (url === `${API}/auth/refresh`) {
          return refreshOk ? json(200, { access_token: "fresh" }) : failRefresh();
        }
        const auth = new Headers(init.headers).get("Authorization");
        return auth === "Bearer fresh" ? json(200, { id: 1 }) : json(401, { code: "invalid_token" });
      });
      const client = await loadClient();
      const expired = vi.fn();
      client.onAuthExpired(expired);

      const err = await client.fetchMe().catch((e: unknown) => e);
      expect(err).toBeInstanceOf(client.TemporaryAuthError);
      expect(err).toMatchObject({
        status,
        code: client.AUTH_REFRESH_UNAVAILABLE_CODE,
        message: "暫時無法確認登入狀態，請稍後再試。",
      });
      expect(expired).not.toHaveBeenCalled();
      expect(localStorage.getItem("sc_access_token")).toBe("expired");

      refreshOk = true;
      await expect(client.fetchMe()).resolves.toEqual({ id: 1 });
      expect(callsTo("/auth/refresh")).toHaveLength(2);
      expect(localStorage.getItem("sc_access_token")).toBe("fresh");
      expect(expired).not.toHaveBeenCalled();
    });
  });

  it("concurrent 401s share one refresh even when it fails temporarily", async () => {
    localStorage.setItem("sc_access_token", "expired");
    let releaseRefresh!: () => void;
    const refreshGate = new Promise<void>((r) => (releaseRefresh = r));
    routeFetch(async (url) => {
      if (url === `${API}/auth/refresh`) {
        await refreshGate;
        return json(503, { code: "server_busy" });
      }
      return json(401);
    });
    const client = await loadClient();
    const expired = vi.fn();
    client.onAuthExpired(expired);

    const all = Promise.allSettled([client.fetchMe(), client.fetchMe(), client.fetchMe()]);
    await vi.waitFor(() => expect(callsTo("/auth/refresh")).toHaveLength(1));
    releaseRefresh();
    const results = await all;
    expect(results.map((r) => r.status)).toEqual(["rejected", "rejected", "rejected"]);
    for (const r of results) {
      expect((r as PromiseRejectedResult).reason).toMatchObject({ code: "auth_refresh_unavailable", status: 503 });
    }
    expect(callsTo("/auth/refresh")).toHaveLength(1);
    expect(expired).not.toHaveBeenCalled();
  });

  it("shows server_busy in Chinese, reads a visible Retry-After, and leaves other errors alone", async () => {
    localStorage.setItem("sc_access_token", "acc");
    routeFetch((url) => {
      if (url === `${API}/games`) {
        return new Response(JSON.stringify({ detail: "Server is busy, please retry shortly", code: "server_busy" }), {
          status: 503,
          headers: { "Content-Type": "application/json", "Retry-After": "3" },
        });
      }
      if (url === `${API}/teams`) return json(503, { detail: "maintenance", code: "other" });
      return json(404, { detail: "game not found", code: "not_found" });
    });
    const client = await loadClient();

    const busy = await client.fetchGames().catch((e: unknown) => e);
    expect(busy).toMatchObject({ status: 503, code: "server_busy", message: "伺服器忙碌中，請稍後再試。", retryAfterSeconds: 3 });
    expect(client.isServerBusy(busy)).toBe(true);
    await expect(client.fetchTeams()).rejects.toMatchObject({ status: 503, message: "maintenance" });
    await expect(client.fetchGame(9)).rejects.toMatchObject({ status: 404, message: "game not found" });
  });

  it("a 401 from invitation accept is a credential error, not a session expiry", async () => {
    routeFetch(() => json(401, { detail: "invalid email or password", code: "invalid_credentials" }));
    const client = await loadClient();
    const expired = vi.fn();
    client.onAuthExpired(expired);

    await expect(
      client.acceptInvitation("tok", { email: "a@x.test", password: "bad" }),
    ).rejects.toMatchObject({ status: 401, code: "invalid_credentials" });
    expect(callsTo("/auth/refresh")).toHaveLength(0);
    expect(expired).not.toHaveBeenCalled();
  });

  it("accepting an invitation keeps only the access token and asks for the cookie", async () => {
    routeFetch(() => json(200, { access_token: "acc-inv", token_type: "bearer" }));
    const client = await loadClient();
    await client.acceptInvitation("tok", { email: "a@x.test", password: "pw" });
    expect(localStorage.getItem("sc_access_token")).toBe("acc-inv");
    expect(callsTo("/invitations/tok/accept")[0][1].credentials).toBe("include");
  });

  it("logout calls /auth/logout with cookie + CSRF header and clears local state", async () => {
    localStorage.setItem("sc_access_token", "acc");
    routeFetch(() => new Response(null, { status: 204 }));
    const client = await loadClient();

    await client.logout();

    const [, init] = callsTo("/auth/logout")[0];
    expect(init.method).toBe("POST");
    expect(init.credentials).toBe("include");
    expect(new Headers(init.headers).get("X-Requested-With")).toBe("statscenter");
    expect(localStorage.getItem("sc_access_token")).toBeNull();
  });

  it("logout still clears local state when the API call fails", async () => {
    localStorage.setItem("sc_access_token", "acc");
    fetchMock = vi.fn(() => Promise.reject(new TypeError("network down")));
    vi.stubGlobal("fetch", fetchMock);
    const client = await loadClient();

    await expect(client.logout()).resolves.toBeUndefined();
    expect(localStorage.getItem("sc_access_token")).toBeNull();
  });

  it("login and logout tell the service worker to drop cached API reads", async () => {
    const postMessage = vi.fn();
    Object.defineProperty(navigator, "serviceWorker", {
      configurable: true,
      value: { controller: { postMessage } },
    });
    try {
      routeFetch((url) =>
        url.endsWith("/auth/login") ? json(200, { access_token: "a" }) : new Response(null, { status: 204 }),
      );
      const client = await loadClient();
      await client.login("a@x.test", "pw");
      await client.logout();
      expect(postMessage.mock.calls).toEqual([["CLEAR_API_CACHE"], ["CLEAR_API_CACHE"]]);
    } finally {
      // jsdom has no serviceWorker by default; remove the stub again
      delete (navigator as unknown as Record<string, unknown>).serviceWorker;
    }
  });
});

describe("public/sw.js messages", () => {
  /** Runs sw.js against a fake ServiceWorkerGlobalScope and returns its
   * message handler plus the spies it talks to. */
  function loadServiceWorker() {
    const listeners: Record<string, (event: unknown) => void> = {};
    const self = {
      addEventListener: (type: string, fn: (event: unknown) => void) => (listeners[type] = fn),
      skipWaiting: vi.fn(),
      clients: { claim: vi.fn() },
      location: { origin: "http://localhost:5173" },
    };
    const caches = { delete: vi.fn(() => Promise.resolve(true)) };
    const source = readFileSync(resolve(__dirname, "../../public/sw.js"), "utf8");
    new Function("self", "caches", source)(self, caches);
    const send = (data: unknown) => {
      const waitUntil = vi.fn();
      listeners.message({ data, waitUntil });
      return waitUntil;
    };
    return { source, self, caches, send };
  }

  it("bumped CACHE_VERSION", () => {
    expect(loadServiceWorker().source).toContain('const CACHE_VERSION = "sc-v2";');
  });

  it("CLEAR_API_CACHE deletes the runtime cache only", () => {
    const { caches, self, send } = loadServiceWorker();
    const waitUntil = send("CLEAR_API_CACHE");
    expect(caches.delete).toHaveBeenCalledWith("sc-v2-runtime");
    expect(caches.delete).toHaveBeenCalledTimes(1);
    expect(waitUntil).toHaveBeenCalledTimes(1);
    expect(self.skipWaiting).not.toHaveBeenCalled();
  });

  it("SKIP_WAITING still activates the waiting worker and clears nothing", () => {
    const { caches, self, send } = loadServiceWorker();
    send("SKIP_WAITING");
    expect(self.skipWaiting).toHaveBeenCalledTimes(1);
    expect(caches.delete).not.toHaveBeenCalled();
  });
});
