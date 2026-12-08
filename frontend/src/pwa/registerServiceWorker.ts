import { toast } from "sonner";

/** BUILD_SPEC Phase 8 / DESIGN_SPEC §7: prompt on a new version instead of
 * force-reloading mid-entry — the scorer decides when it's safe to update. */
export function registerServiceWorker(): void {
  if (!("serviceWorker" in navigator)) return;
  if (import.meta.env.DEV) return;

  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/sw.js").then((registration) => {
      registration.addEventListener("updatefound", () => {
        const installing = registration.installing;
        if (!installing) return;
        installing.addEventListener("statechange", () => {
          if (installing.state === "installed" && navigator.serviceWorker.controller) {
            toast("有新版本可更新", {
              duration: Infinity,
              action: {
                label: "立即更新",
                onClick: () => {
                  registration.waiting?.postMessage("SKIP_WAITING");
                },
              },
            });
          }
        });
      });
    });
  });

  let reloading = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    if (reloading) return;
    reloading = true;
    window.location.reload();
  });
}

/** Drop the SW's cached API GET responses (sw.js `CLEAR_API_CACHE`) so a
 * different account/league never sees the previous one's data offline.
 * Call on login, logout, and league switches (SPEC §4.4). No-op without an
 * active worker (dev, tests, unsupported browsers). */
export function clearServiceWorkerApiCache(): void {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  navigator.serviceWorker.controller?.postMessage("CLEAR_API_CACHE");
}
