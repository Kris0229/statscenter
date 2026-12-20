import { QueryClient } from "@tanstack/react-query";

import { isServerBusy } from "@/api/client";

/** React Query v5's own defaults for queries in the browser (retry: 3,
 * delay min(1s·2^n, 30s)); every error other than server_busy keeps them. */
const DEFAULT_QUERY_RETRIES = 3;

/** T32: a 503 server_busy means the API's DB gate is full. Retry it at most
 * once, after Retry-After (when readable) and never sooner than 1 s, so a
 * busy server isn't hit by 4× the traffic. */
export const SERVER_BUSY_QUERY_RETRIES = 1;
const SERVER_BUSY_MIN_DELAY_MS = 1000;

export function queryRetry(failureCount: number, error: unknown): boolean {
  if (isServerBusy(error)) return failureCount < SERVER_BUSY_QUERY_RETRIES;
  return failureCount < DEFAULT_QUERY_RETRIES;
}

export function queryRetryDelay(failureCount: number, error: unknown): number {
  if (isServerBusy(error)) {
    return Math.max(SERVER_BUSY_MIN_DELAY_MS, (error.retryAfterSeconds ?? 0) * 1000);
  }
  return Math.min(1000 * 2 ** failureCount, 30_000);
}

/** The app's QueryClient. Queries that set `retry` themselves (all of
 * 野球人生 uses retry: false) are unaffected by these defaults. */
export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: queryRetry, retryDelay: queryRetryDelay } },
  });
}
