import { useSyncExternalStore } from "react";
import type { QueryClient } from "@tanstack/react-query";

import { clearServiceWorkerApiCache } from "@/pwa/registerServiceWorker";

/** super_admin read-only view of one league (SPEC §3.7). Kept in
 * sessionStorage so it survives reloads but not a new tab/session. The API
 * client reads the id to add `league_id` to GET requests. */
const ID_KEY = "viewLeagueId";
const NAME_KEY = "viewLeagueName";

export interface ViewLeague {
  id: number;
  name: string;
}

export function getViewLeagueId(): number | null {
  const raw = sessionStorage.getItem(ID_KEY);
  if (raw === null) return null;
  const id = Number(raw);
  return Number.isInteger(id) && id > 0 ? id : null;
}

const listeners = new Set<() => void>();
let snapshot: ViewLeague | null = null;

function readViewLeague(): ViewLeague | null {
  const id = getViewLeagueId();
  if (id === null) return null;
  const name = sessionStorage.getItem(NAME_KEY) ?? "";
  // useSyncExternalStore needs a stable object while nothing changed.
  if (snapshot?.id !== id || snapshot.name !== name) snapshot = { id, name };
  return snapshot;
}

function changed(queryClient: QueryClient): void {
  // Cached data belongs to the previous league (or to no league at all).
  queryClient.clear();
  clearServiceWorkerApiCache();
  listeners.forEach((listener) => listener());
}

export function startViewLeague(league: ViewLeague, queryClient: QueryClient): void {
  sessionStorage.setItem(ID_KEY, String(league.id));
  sessionStorage.setItem(NAME_KEY, league.name);
  changed(queryClient);
}

/** Drops stored viewLeague without clearing the full query cache (used during
 * auth state transitions where AuthContext already clears account caches). */
export function clearViewLeague(): void {
  if (sessionStorage.getItem(ID_KEY) === null && sessionStorage.getItem(NAME_KEY) === null) return;
  sessionStorage.removeItem(ID_KEY);
  sessionStorage.removeItem(NAME_KEY);
  listeners.forEach((listener) => listener());
}

export function endViewLeague(queryClient: QueryClient): void {
  sessionStorage.removeItem(ID_KEY);
  sessionStorage.removeItem(NAME_KEY);
  changed(queryClient);
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The league being viewed, or null. Only meaningful for super_admin. */
export function useViewLeague(): ViewLeague | null {
  return useSyncExternalStore(subscribe, readViewLeague);
}
