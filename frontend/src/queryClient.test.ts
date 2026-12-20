import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/api/client";

import { createQueryClient, queryRetry, queryRetryDelay } from "./queryClient";

const busy = (retryAfter?: number) =>
  new ApiError(503, "伺服器忙碌中，請稍後再試。", "server_busy", undefined, retryAfter);

describe("QueryClient retry defaults (T32)", () => {
  it("server_busy retries once; every other error keeps React Query's 3", () => {
    expect([0, 1].map((n) => queryRetry(n, busy()))).toEqual([true, false]);
    for (const err of [new ApiError(500, "x"), new ApiError(503, "x", "other"), new TypeError("net")]) {
      expect([0, 1, 2, 3].map((n) => queryRetry(n, err))).toEqual([true, true, true, false]);
    }
  });

  it("server_busy waits Retry-After, never under 1 s; others keep the default backoff", () => {
    expect(queryRetryDelay(0, busy())).toBe(1000);
    expect(queryRetryDelay(0, busy(0))).toBe(1000);
    expect(queryRetryDelay(0, busy(4))).toBe(4000);
    expect([0, 1, 2, 5].map((n) => queryRetryDelay(n, new ApiError(500, "x")))).toEqual([1000, 2000, 4000, 30000]);
  });

  describe("through a real QueryClient", () => {
    beforeEach(() => vi.useFakeTimers());
    afterEach(() => vi.useRealTimers());

    async function attempts(err: unknown, options: { retry?: false } = {}) {
      const client = createQueryClient();
      const queryFn = vi.fn(() => Promise.reject(err));
      const done = client.fetchQuery({ queryKey: ["k"], queryFn, ...options }).catch(() => undefined);
      await vi.advanceTimersByTimeAsync(60_000);
      await done;
      client.clear();
      return queryFn.mock.calls.length;
    }

    it("a 503 server_busy query is tried twice in total", async () => {
      expect(await attempts(busy())).toBe(2);
    });

    it("other failing queries are still tried 4 times (default unchanged)", async () => {
      expect(await attempts(new ApiError(500, "boom"))).toBe(4);
      expect(await attempts(new TypeError("Failed to fetch"))).toBe(4);
    });

    it("queries with retry: false (all of 野球人生) are not retried, even on server_busy", async () => {
      expect(await attempts(busy(), { retry: false })).toBe(1);
    });
  });
});
