// PWA service worker (DESIGN_SPEC §7 / BUILD_SPEC Phase 8).
// Caches the app shell + recently-viewed GET responses so cached view pages
// stay readable offline. Mutations (non-GET) always hit the network — never
// served from cache, never queued — offline write attempts fail naturally.
const CACHE_VERSION = "sc-v2";
const SHELL_CACHE = `${CACHE_VERSION}-shell`;
const RUNTIME_CACHE = `${CACHE_VERSION}-runtime`;
const SHELL_URLS = ["/", "/manifest.webmanifest", "/icons/icon-192.png", "/icons/icon-512.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(
    // No skipWaiting() here: an update must wait for the user's 「立即更新」
    // (SKIP_WAITING message below), or the page would reload mid-entry.
    // A first install has no controller to wait for and activates at once.
    caches.open(SHELL_CACHE).then((cache) => cache.addAll(SHELL_URLS)),
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => key.startsWith("sc-") && key !== SHELL_CACHE && key !== RUNTIME_CACHE)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

// Never force a reload mid-entry — the app decides when to activate a
// waiting worker (see registerServiceWorker's "有新版本" prompt).
self.addEventListener("message", (event) => {
  if (event.data === "SKIP_WAITING") self.skipWaiting();
  // Sent on login / logout / league switch: cached API reads belong to the
  // previous account or league and must not be served offline (SPEC §4.4).
  if (event.data === "CLEAR_API_CACHE") event.waitUntil(caches.delete(RUNTIME_CACHE));
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return; // mutations: network-only, never cached

  const url = new URL(request.url);

  // 野球人生是本人的私人資料（BL07，規格 §8、§13.2）：/api/v1/life 底下的請求一律直接走網路，
  // 不讀也不寫任何快取，離線時就失敗，不會拿到別人或舊帳號的資料。
  if (isLifeApi(url)) return;

  if (request.mode === "navigate") {
    event.respondWith(
      fetch(request).catch(() => caches.match("/").then((r) => r ?? caches.match(request))),
    );
    return;
  }

  // Same-origin static assets: cache-first.
  if (url.origin === self.location.origin) {
    event.respondWith(
      caches.match(request).then(
        (cached) =>
          cached ??
          fetch(request).then((res) => {
            const copy = res.clone();
            caches.open(SHELL_CACHE).then((cache) => cache.put(request, copy));
            return res;
          }),
      ),
    );
    return;
  }

  // Cross-origin GET (API reads): network-first, fall back to last-seen copy
  // so a recently-viewed page (leaderboard, boxscore, player record) still
  // renders offline — read-only, per DESIGN_SPEC §7.
  event.respondWith(
    fetch(request)
      .then((res) => {
        const copy = res.clone();
        caches.open(RUNTIME_CACHE).then((cache) => cache.put(request, copy));
        return res;
      })
      .catch(() => caches.match(request)),
  );
});

function isLifeApi(url) {
  return url.pathname === "/api/v1/life" || url.pathname.startsWith("/api/v1/life/");
}
