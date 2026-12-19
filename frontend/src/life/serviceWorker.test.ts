import { readFileSync } from "node:fs";
import path from "node:path";
import { runInNewContext } from "node:vm";

import { describe, expect, it, vi } from "vitest";

// frontend/public/sw.js 不可快取 /api/v1/life/ 底下的請求（BL07 驗收 8；設計 §5）。
// 在沙盒裡載入 sw.js，模擬 fetch 事件，看它有沒有接手（respondWith）。
function loadWorker() {
  const listeners: Record<string, (event: unknown) => void> = {};
  const self = {
    location: { origin: "https://app.example.test" },
    addEventListener: (type: string, fn: (event: unknown) => void) => (listeners[type] = fn),
    clients: { claim: vi.fn() },
    skipWaiting: vi.fn(),
  };
  const cachePut = vi.fn();
  const caches = {
    open: vi.fn(async () => ({ put: cachePut, addAll: vi.fn() })),
    match: vi.fn(async () => undefined),
    keys: vi.fn(async () => []),
    delete: vi.fn(),
  };
  const fetchMock = vi.fn(async () => ({ clone: () => ({}) }));
  const source = readFileSync(path.resolve(__dirname, "../../public/sw.js"), "utf8");
  runInNewContext(source, { self, caches, fetch: fetchMock, URL, Promise });
  return { listeners, caches, cachePut };
}

function dispatchFetch(listeners: Record<string, (event: unknown) => void>, url: string, method = "GET") {
  const respondWith = vi.fn();
  listeners.fetch({ request: { url, method, mode: "cors" }, respondWith });
  return respondWith;
}

describe("sw.js", () => {
  it.each([
    "https://api.example.test/api/v1/life/me",
    "https://api.example.test/api/v1/life/characters/12/rolls",
    "https://api.example.test/api/v1/life",
    "https://app.example.test/api/v1/life/me", // 同來源部署也一樣
  ])("不接手 %s（直接走網路，不讀不寫快取）", (url) => {
    const { listeners, caches } = loadWorker();
    expect(dispatchFetch(listeners, url)).not.toHaveBeenCalled();
    expect(caches.match).not.toHaveBeenCalled();
    expect(caches.open).not.toHaveBeenCalled();
  });

  it("其他 API 讀取仍照舊（網路優先、留一份給離線）", () => {
    const { listeners } = loadWorker();
    expect(dispatchFetch(listeners, "https://api.example.test/api/v1/games")).toHaveBeenCalledTimes(1);
    expect(dispatchFetch(listeners, "https://api.example.test/api/v1/lifestyle")).toHaveBeenCalledTimes(1);
  });

  it("寫入一律不接手（原本的規則）", () => {
    const { listeners } = loadWorker();
    expect(dispatchFetch(listeners, "https://api.example.test/api/v1/games", "POST")).not.toHaveBeenCalled();
  });
});
