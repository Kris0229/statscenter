import type {
  BattingLeaderboardRow,
  BattingLineIn,
  BattingLineOut,
  Boxscore,
  FinalizeResponse,
  Game,
  GameCreateInput,
  ImportResult,
  InningRow,
  Invitation,
  InvitationRecord,
  InvitationPreview,
  League,
  LeagueAdmin,
  LeagueUser,
  LeaderboardQuery,
  LineupRowIn,
  LineupRowOut,
  Media,
  Membership,
  PitchingLeaderboardRow,
  PitchingLineIn,
  PitchingLineOut,
  Player,
  PlayerStats,
  PlayerTransferInput,
  Position,
  Report,
  ReportHighlights,
  ReportImage,
  Season,
  Standings,
  Team,
  TeamTotalsSide,
  ValidateResult,
} from "./types";
import { getViewLeagueId } from "@/auth/viewLeague";
import { clearServiceWorkerApiCache } from "@/pwa/registerServiceWorker";

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1";
const API_ORIGIN = API_BASE_URL.replace(/\/api\/v1\/?$/, "");
// The access token stays in localStorage (15 min TTL — a deliberate trade-off,
// SPEC §4.4). The refresh token is an httpOnly cookie the browser sends to
// /auth/* by itself; this module never sees it.
const TOKEN_KEY = "sc_access_token";
/** Endpoints that read the refresh cookie require this CSRF header (SPEC §4.3). */
const CSRF_HEADERS = { "X-Requested-With": "statscenter" };

// Drop the refresh token older versions kept in localStorage.
localStorage.removeItem("sc_refresh_token");

/** Local-storage media URLs come back origin-relative (e.g. "/media/x.jpg");
 * Supabase/S3-backed ones are already absolute. */
export function resolveMediaUrl(url: string): string {
  return /^https?:\/\//.test(url) ? url : `${API_ORIGIN}${url}`;
}

export class ApiError extends Error {
  status: number;
  code: string | undefined;
  /** The parsed JSON error body, when there was one (e.g. a /life 409 carries the current character). */
  body: unknown;
  /** Seconds from a readable Retry-After header (T32 server_busy 503), else undefined. */
  retryAfterSeconds: number | undefined;

  constructor(status: number, message: string, code?: string, body?: unknown, retryAfterSeconds?: number) {
    super(message);
    this.status = status;
    this.code = code;
    this.body = body;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

/** T32: the DB gate's 503 when every slot stayed busy past the queue limit. */
export const SERVER_BUSY_CODE = "server_busy";
export const SERVER_BUSY_MESSAGE = "伺服器忙碌中，請稍後再試。";

/** The session couldn't be renewed for a temporary reason (refresh hit a
 * 5xx/503 or the network failed). The user stays logged in; the request ends
 * with this error and a later request tries the refresh again. `status` is
 * the refresh response's status, or 0 for a network failure. */
export const AUTH_REFRESH_UNAVAILABLE_CODE = "auth_refresh_unavailable";
export const AUTH_REFRESH_UNAVAILABLE_MESSAGE = "暫時無法確認登入狀態，請稍後再試。";

export class TemporaryAuthError extends ApiError {
  constructor(status: number) {
    super(status, AUTH_REFRESH_UNAVAILABLE_MESSAGE, AUTH_REFRESH_UNAVAILABLE_CODE);
  }
}

export function isServerBusy(err: unknown): err is ApiError {
  return err instanceof ApiError && err.status === 503 && err.code === SERVER_BUSY_CODE;
}

/** Retry-After as seconds (delta form only). Cross-origin it is readable only
 * if the API lists it in Access-Control-Expose-Headers; otherwise null. */
function parseRetryAfter(res: Response): number | undefined {
  const raw = res.headers.get("Retry-After");
  if (raw === null || !/^\d+$/.test(raw.trim())) return undefined;
  return Number(raw.trim());
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string): void {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken(): void {
  localStorage.removeItem(TOKEN_KEY);
}

type AuthExpiredListener = () => void;
const authExpiredListeners = new Set<AuthExpiredListener>();

/** Lets the auth layer react (e.g. redirect to /login) once a refresh
 * ultimately fails and the session is truly over — this module has no
 * router access of its own. */
export function onAuthExpired(listener: AuthExpiredListener): () => void {
  authExpiredListeners.add(listener);
  return () => authExpiredListeners.delete(listener);
}

function notifyAuthExpired(): void {
  clearToken();
  authExpiredListeners.forEach((listener) => listener());
}

interface RefreshResponse {
  access_token: string;
}

/** ok: new access token. expired: the server said 401/403 — the session is
 * over. temporary: anything else (5xx, 503 server_busy, network error, bad
 * body) — keep the session and let a later request try again. */
type RefreshResult =
  | { kind: "ok"; token: string }
  | { kind: "expired" }
  | { kind: "temporary"; status: number };

// The access token is short-lived (15 min) and a single save action can
// fire many sequential requests, so concurrent 401s must share one refresh
// call rather than each racing the endpoint with the same (rotating) cookie.
let refreshPromise: Promise<RefreshResult> | null = null;

function refreshAccessToken(): Promise<RefreshResult> {
  if (!refreshPromise) {
    refreshPromise = (async (): Promise<RefreshResult> => {
      let status = 0;
      try {
        const res = await fetch(`${API_BASE_URL}/auth/refresh`, {
          method: "POST",
          credentials: "include",
          headers: CSRF_HEADERS,
        });
        status = res.status;
        if (res.status === 401 || res.status === 403) return { kind: "expired" };
        if (!res.ok) return { kind: "temporary", status };
        const body = (await res.json()) as RefreshResponse;
        if (typeof body.access_token !== "string") return { kind: "temporary", status };
        setToken(body.access_token);
        return { kind: "ok", token: body.access_token };
      } catch {
        return { kind: "temporary", status };
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

function buildHeaders(options: RequestInit, token: string | null): Headers {
  const headers = new Headers(options.headers);
  // FormData sets its own multipart boundary in the Content-Type header —
  // overriding it here would break the upload.
  if (!(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return headers;
}

/** A 401 from these means wrong email/password, not an expired session. */
function isCredentialCheck(path: string): boolean {
  return path === "/auth/login" || /^\/invitations\/[^/]+\/accept$/.test(path);
}

/** The `role` claim of the access token (a JWT), or null if unreadable. The
 * server still enforces everything; this only decides what the client sends. */
export function tokenRole(token: string | null): string | null {
  if (!token) return null;
  try {
    const raw = token.split(".")[1];
    if (!raw) return null;
    const b64 = raw.replace(/-/g, "+").replace(/_/g, "/");
    const padded = b64 + "=".repeat((4 - (b64.length % 4)) % 4);
    const claims = JSON.parse(atob(padded)) as { role?: unknown };
    return typeof claims.role === "string" ? claims.role : null;
  } catch {
    return null;
  }
}

/** SPEC §3.7 super_admin view: every GET gets `league_id=<viewed league>`
 * (replacing any league_id already in the path). Other methods, and every
 * other role, are left untouched even if sessionStorage has a value. */
function withViewLeague(path: string, options: RequestInit, token: string | null): string {
  if ((options.method ?? "GET").toUpperCase() !== "GET") return path;
  const viewLeagueId = getViewLeagueId();
  if (viewLeagueId === null || tokenRole(token) !== "super_admin") return path;
  const url = new URL(path, "http://placeholder");
  url.searchParams.set("league_id", String(viewLeagueId));
  return `${url.pathname}${url.search}`;
}

/** Fetches with the current access token attached, transparently refreshing
 * and retrying once on a 401 before giving up. Login and invitation accept
 * are exempt (see isCredentialCheck). Only a refresh that the server answers
 * with 401/403 logs the user out; a temporary refresh failure throws
 * TemporaryAuthError and keeps the session. */
async function fetchWithAuth(path: string, options: RequestInit = {}, isRetry = false): Promise<Response> {
  const token = getToken();
  const headers = buildHeaders(options, token);
  const res = await fetch(`${API_BASE_URL}${withViewLeague(path, options, token)}`, { ...options, headers });

  if (res.status === 401 && !isCredentialCheck(path)) {
    if (!isRetry) {
      const result = await refreshAccessToken();
      if (result.kind === "ok") {
        return fetchWithAuth(path, options, true);
      }
      if (result.kind === "temporary") {
        throw new TemporaryAuthError(result.status);
      }
    }
    notifyAuthExpired();
  }
  return res;
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const res = await fetchWithAuth(path, options);

  if (!res.ok) {
    let detail = `request failed: ${res.status}`;
    let code: string | undefined;
    let parsed: unknown;
    try {
      parsed = await res.json();
      const body = parsed as { detail?: string; code?: string };
      detail = body.detail ?? detail;
      code = body.code;
    } catch {
      // response body wasn't JSON — keep the generic message
    }
    // Every page shows err.message: give the gate's 503 a Chinese message here, once.
    if (res.status === 503 && code === SERVER_BUSY_CODE) detail = SERVER_BUSY_MESSAGE;
    throw new ApiError(res.status, detail, code, parsed, parseRetryAfter(res));
  }
  if (res.status === 204) {
    return undefined as T;
  }
  return res.json() as Promise<T>;
}

/** Downloads a binary response (e.g. a generated .xlsx template) that needs
 * the Authorization header — a plain <a href> can't carry it, so fetch as a
 * blob and trigger the save client-side. */
export async function downloadFile(path: string, filename: string): Promise<void> {
  const res = await fetchWithAuth(path);
  if (!res.ok) {
    throw new ApiError(res.status, `download failed: ${res.status}`);
  }
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export interface HealthResponse {
  status: string;
}

export function fetchHealth(): Promise<HealthResponse> {
  return apiFetch<HealthResponse>("/health");
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
}

export async function login(email: string, password: string): Promise<void> {
  const body = await apiFetch<LoginResponse>("/auth/login", {
    method: "POST",
    credentials: "include", // receive the sc_refresh cookie
    body: JSON.stringify({ email, password }),
  });
  setToken(body.access_token);
  clearServiceWorkerApiCache();
}

export interface SwitchLeagueResponse {
  access_token: string;
  token_type: string;
  active_league_id: number | null;
  memberships: Membership[];
}

/** SPEC §3.7: swaps the session to another league the user belongs to. The
 * server rotates the refresh cookie, so this must send it (credentials) and
 * the CSRF header; the old league's cached API responses are dropped. */
export async function switchLeague(leagueId: number): Promise<SwitchLeagueResponse> {
  const body = await apiFetch<SwitchLeagueResponse>("/auth/switch-league", {
    method: "POST",
    credentials: "include",
    headers: CSRF_HEADERS,
    body: JSON.stringify({ league_id: leagueId }),
  });
  setToken(body.access_token);
  clearServiceWorkerApiCache();
  return body;
}

/** Revokes the refresh cookie server-side, then clears local state — the
 * local part happens even if the API call fails (offline, server down). */
/** T36: change your own password. Other devices' sessions are signed out;
 * this one stays (the server keeps this sc_refresh cookie's session). */
/** T38: a password change ends every access token handed out so far (the
 * server bumps the account's token version), so the response carries a new
 * one for this device; store it before anything else is requested. */
export async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  // A server from before T38 answers 204 (no body); then the old token stays valid.
  const body = await apiFetch<{ access_token: string } | undefined>("/auth/change-password", {
    method: "POST",
    credentials: "include",
    headers: CSRF_HEADERS,
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
  if (body?.access_token) setToken(body.access_token);
}

export async function logout(): Promise<void> {
  try {
    await fetch(`${API_BASE_URL}/auth/logout`, {
      method: "POST",
      credentials: "include",
      headers: CSRF_HEADERS,
    });
  } catch {
    // ignore: being logged out locally is what matters to the user
  } finally {
    clearToken();
    clearServiceWorkerApiCache();
  }
}

export interface CurrentUser {
  id: number;
  email: string;
  display_name: string;
  role: string;
  league_id: number | null;
  league_name: string | null;
  status: string;
  memberships: Membership[];
}

export function fetchMe(): Promise<CurrentUser> {
  return apiFetch<CurrentUser>("/me");
}

export interface GamesListParams {
  season_id?: number;
  team_id?: number;
  status?: string;
}

export function fetchGames(params?: GamesListParams): Promise<Game[]> {
  const qs = new URLSearchParams();
  if (params?.season_id !== undefined) qs.set("season_id", String(params.season_id));
  if (params?.team_id !== undefined) qs.set("team_id", String(params.team_id));
  if (params?.status !== undefined) qs.set("status", params.status);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiFetch<Game[]>(`/games${suffix}`);
}

export function fetchBoxscore(gameId: number): Promise<Boxscore> {
  return apiFetch<Boxscore>(`/games/${gameId}/boxscore`);
}

export function fetchGame(gameId: number): Promise<Game> {
  return apiFetch<Game>(`/games/${gameId}`);
}

export interface GameUpdateInput {
  venue?: string;
  start_time?: string;
  game_type?: string;
  code?: string;
  mvp_roster_id?: number | null;
}

export function patchGame(gameId: number, updates: GameUpdateInput): Promise<Game> {
  return apiFetch<Game>(`/games/${gameId}`, { method: "PATCH", body: JSON.stringify(updates) });
}

export function fetchSeasons(): Promise<Season[]> {
  return apiFetch<Season[]>("/seasons");
}

export function fetchPositions(): Promise<Position[]> {
  return apiFetch<Position[]>("/positions");
}

export function fetchTeams(): Promise<Team[]> {
  return apiFetch<Team[]>("/teams");
}

export function fetchTeam(teamId: number): Promise<Team> {
  return apiFetch<Team>(`/teams/${teamId}`);
}

export function fetchTeamPlayers(teamId: number): Promise<Player[]> {
  return apiFetch<Player[]>(`/teams/${teamId}/players`);
}

export function createGame(input: GameCreateInput): Promise<Game> {
  return apiFetch<Game>("/games", { method: "POST", body: JSON.stringify(input) });
}

export function fetchLineup(gameId: number, teamId: number): Promise<LineupRowOut[]> {
  return apiFetch<LineupRowOut[]>(`/games/${gameId}/lineups/${teamId}`);
}

export function putLineup(
  gameId: number,
  teamId: number,
  rows: LineupRowIn[],
  dataVersion: number,
): Promise<LineupRowOut[]> {
  return apiFetch<LineupRowOut[]>(`/games/${gameId}/lineups/${teamId}`, {
    method: "PUT",
    body: JSON.stringify({ rows, data_version: dataVersion }),
  });
}

export function fetchInnings(gameId: number): Promise<InningRow[]> {
  return apiFetch<InningRow[]>(`/games/${gameId}/innings`);
}

export function putInnings(
  gameId: number,
  innings: InningRow[],
  dataVersion: number,
): Promise<InningRow[]> {
  return apiFetch<InningRow[]>(`/games/${gameId}/innings`, {
    method: "PUT",
    body: JSON.stringify({ innings, data_version: dataVersion }),
  });
}

export function fetchTeamTotals(gameId: number): Promise<{ home: TeamTotalsSide; away: TeamTotalsSide }> {
  return apiFetch(`/games/${gameId}/team-totals`);
}

export function putTeamTotals(
  gameId: number,
  home: TeamTotalsSide,
  away: TeamTotalsSide,
  dataVersion: number,
): Promise<{ home: { team_id: number } & TeamTotalsSide; away: { team_id: number } & TeamTotalsSide }> {
  return apiFetch(`/games/${gameId}/team-totals`, {
    method: "PUT",
    body: JSON.stringify({ home, away, data_version: dataVersion }),
  });
}

export function fetchBattingLines(gameId: number, teamId?: number): Promise<BattingLineOut[]> {
  const qs = teamId != null ? `?team_id=${teamId}` : "";
  return apiFetch<BattingLineOut[]>(`/games/${gameId}/batting${qs}`);
}

export function fetchPitchingLines(gameId: number, teamId?: number): Promise<PitchingLineOut[]> {
  const qs = teamId != null ? `?team_id=${teamId}` : "";
  return apiFetch<PitchingLineOut[]>(`/games/${gameId}/pitching${qs}`);
}

export function putBattingLines(
  gameId: number,
  teamId: number,
  lines: BattingLineIn[],
  dataVersion: number,
): Promise<BattingLineOut[]> {
  return apiFetch<BattingLineOut[]>(`/games/${gameId}/batting/${teamId}`, {
    method: "PUT",
    body: JSON.stringify({ lines, data_version: dataVersion }),
  });
}

export function putPitchingLines(
  gameId: number,
  teamId: number,
  lines: PitchingLineIn[],
  dataVersion: number,
): Promise<PitchingLineOut[]> {
  return apiFetch<PitchingLineOut[]>(`/games/${gameId}/pitching/${teamId}`, {
    method: "PUT",
    body: JSON.stringify({ lines, data_version: dataVersion }),
  });
}

export function validateGame(gameId: number): Promise<ValidateResult> {
  return apiFetch<ValidateResult>(`/games/${gameId}/validate`, { method: "POST" });
}

export function finalizeGame(
  gameId: number,
  dataVersion: number,
  options: { force?: boolean; idempotencyKey: string },
): Promise<FinalizeResponse> {
  return apiFetch<FinalizeResponse>(`/games/${gameId}/finalize`, {
    method: "POST",
    headers: { "Idempotency-Key": options.idempotencyKey },
    body: JSON.stringify({ data_version: dataVersion, force: options.force ?? false }),
  });
}

export function reopenGame(gameId: number, reason: string, dataVersion: number): Promise<Game> {
  return apiFetch<Game>(`/games/${gameId}/reopen`, {
    method: "POST",
    body: JSON.stringify({ reason, data_version: dataVersion }),
  });
}

export function voidGame(gameId: number, reason: string, dataVersion: number): Promise<Game> {
  return apiFetch<Game>(`/games/${gameId}/void`, {
    method: "POST",
    body: JSON.stringify({ reason, data_version: dataVersion }),
  });
}

export function fetchGameMedia(gameId: number): Promise<Media[]> {
  return apiFetch<Media[]>(`/media?game_id=${gameId}`);
}

export function uploadPhoto(gameId: number, file: File): Promise<Media> {
  const form = new FormData();
  form.set("type", "photo");
  form.set("game_id", String(gameId));
  form.set("file", file);
  return apiFetch<Media>("/media", { method: "POST", body: form });
}

export function uploadMediaLink(
  gameId: number,
  type: "video" | "link",
  url: string,
): Promise<Media> {
  const form = new FormData();
  form.set("type", type);
  form.set("game_id", String(gameId));
  form.set("url", url);
  return apiFetch<Media>("/media", { method: "POST", body: form });
}

export function updateMediaStatus(mediaId: number, status: "active" | "inactive"): Promise<Media> {
  return apiFetch<Media>(`/media/${mediaId}`, {
    method: "PATCH",
    body: JSON.stringify({ status }),
  });
}

export function deleteMedia(mediaId: number): Promise<void> {
  return apiFetch<void>(`/media/${mediaId}`, { method: "DELETE" });
}

export function fetchReportHighlights(gameId: number): Promise<ReportHighlights> {
  return apiFetch<ReportHighlights>(`/games/${gameId}/report-highlights`);
}

export function fetchReportImage(gameId: number): Promise<ReportImage> {
  return apiFetch<ReportImage>(`/games/${gameId}/report/image`);
}

export function fetchReportsForGame(gameId: number): Promise<Report[]> {
  return apiFetch<Report[]>(`/reports?game_id=${gameId}`);
}

export function fetchReport(reportId: number): Promise<Report> {
  return apiFetch<Report>(`/reports/${reportId}`);
}

export interface ReportCreateInput {
  game_id: number;
  title?: string;
  content?: string;
  cover_media_id?: number;
}

export function createReport(input: ReportCreateInput): Promise<Report> {
  return apiFetch<Report>("/reports", { method: "POST", body: JSON.stringify(input) });
}

export interface ReportUpdateInput {
  title?: string;
  content?: string;
  cover_media_id?: number | null;
}

export function updateReport(reportId: number, input: ReportUpdateInput): Promise<Report> {
  return apiFetch<Report>(`/reports/${reportId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export function publishReport(reportId: number): Promise<Report> {
  return apiFetch<Report>(`/reports/${reportId}/publish`, { method: "POST" });
}

// --- Leagues (super_admin) ---

export function fetchLeagues(): Promise<League[]> {
  return apiFetch<League[]>("/admin/leagues");
}

export interface LeagueCreateInput {
  name: string;
  slug: string;
  sport: "baseball" | "softball";
  logo_url?: string;
}

export function createLeague(input: LeagueCreateInput): Promise<League> {
  return apiFetch<League>("/admin/leagues", { method: "POST", body: JSON.stringify(input) });
}

export interface LeagueUpdateInput {
  name?: string;
  logo_url?: string | null;
  status?: "active" | "inactive";
  public_enabled?: boolean;
}

export function updateLeague(leagueId: number, input: LeagueUpdateInput): Promise<League> {
  return apiFetch<League>(`/admin/leagues/${leagueId}`, {
    method: "PATCH",
    body: JSON.stringify(input),
  });
}

export function publicLeagueUrl(slug: string): string {
  return `${window.location.origin}/p/${slug}`;
}

export interface LeagueAdminCreateInput {
  email: string;
  display_name: string;
  password: string;
}

export function bootstrapLeagueAdmin(
  leagueId: number,
  input: LeagueAdminCreateInput,
): Promise<LeagueAdmin> {
  return apiFetch<LeagueAdmin>(`/admin/leagues/${leagueId}/admins`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function fetchLeagueAdmins(leagueId: number): Promise<LeagueAdmin[]> {
  return apiFetch<LeagueAdmin[]>(`/admin/leagues/${leagueId}/admins`);
}

/** Team-captain and player logins already in the league — candidates for
 * promoting to admin instead of minting a brand-new account. */
export function fetchLeagueUsers(leagueId: number): Promise<LeagueUser[]> {
  return apiFetch<LeagueUser[]>(`/admin/leagues/${leagueId}/users`);
}

export function promoteLeagueAdmin(leagueId: number, userId: number): Promise<LeagueAdmin> {
  return apiFetch<LeagueAdmin>(`/admin/leagues/${leagueId}/admins/promote`, {
    method: "POST",
    body: JSON.stringify({ user_id: userId }),
  });
}

// --- Teams & roster ---

export interface TeamCreateInput {
  name: string;
  logo_url?: string;
}

export function createTeam(input: TeamCreateInput): Promise<Team> {
  return apiFetch<Team>("/teams", { method: "POST", body: JSON.stringify(input) });
}

export interface PlayerCreateInput {
  name: string;
  number: number;
  positions?: string;
  bats?: string;
  throws?: string;
  title?: string;
  email?: string;
  phone?: string;
}

/** SPEC §5.3: move a player to another team in the same league. 409
 * (`conflict`) means the jersey number is taken on the target team. */
export function transferPlayer(playerId: number, input: PlayerTransferInput): Promise<Player> {
  return apiFetch<Player>(`/players/${playerId}/transfer`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function addPlayer(teamId: number, input: PlayerCreateInput): Promise<Player> {
  return apiFetch<Player>(`/teams/${teamId}/players`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export function fetchPlayerDetail(playerId: number): Promise<Player> {
  return apiFetch<Player>(`/players/${playerId}`);
}

export function fetchPlayerStats(playerId: number, seasonId?: number): Promise<PlayerStats> {
  const qs = seasonId ? `?season_id=${seasonId}` : "";
  return apiFetch<PlayerStats>(`/players/${playerId}/stats${qs}`);
}

function leaderboardQueryString(query: LeaderboardQuery): string {
  const params = new URLSearchParams();
  if (query.season_id != null) params.set("season_id", String(query.season_id));
  if (query.team_id != null) params.set("team_id", String(query.team_id));
  if (query.sort) params.set("sort", query.sort);
  if (query.order) params.set("order", query.order);
  if (query.qualified != null) params.set("qualified", String(query.qualified));
  params.set("limit", String(query.limit ?? 50));
  params.set("offset", String(query.offset ?? 0));
  return params.toString();
}

export function fetchBattingLeaderboard(
  query: LeaderboardQuery,
): Promise<BattingLeaderboardRow[]> {
  return apiFetch<BattingLeaderboardRow[]>(`/leaderboards/batting?${leaderboardQueryString(query)}`);
}

export function fetchPitchingLeaderboard(
  query: LeaderboardQuery,
): Promise<PitchingLeaderboardRow[]> {
  return apiFetch<PitchingLeaderboardRow[]>(`/leaderboards/pitching?${leaderboardQueryString(query)}`);
}

export function fetchStandings(seasonId?: number): Promise<Standings> {
  const qs = seasonId ? `?season_id=${seasonId}` : "";
  return apiFetch<Standings>(`/standings${qs}`);
}

export function setTeamDivision(
  teamId: number,
  seasonId: number,
  division: string | null,
): Promise<{ team_id: number; season_id: number; division: string | null }> {
  return apiFetch(`/teams/${teamId}/season-division`, {
    method: "PUT",
    body: JSON.stringify({ season_id: seasonId, division }),
  });
}

export function downloadRosterTemplate(teamId: number): Promise<void> {
  return downloadFile(`/teams/${teamId}/roster/template.xlsx`, "roster_template.xlsx");
}

export function downloadLeaderboardsExport(query: { season_id?: number; team_id?: number }): Promise<void> {
  const params = new URLSearchParams();
  if (query.season_id != null) params.set("season_id", String(query.season_id));
  if (query.team_id != null) params.set("team_id", String(query.team_id));
  return downloadFile(`/exports/leaderboards.xlsx?${params.toString()}`, "leaderboards.xlsx");
}

export function downloadBoxscoreExport(gameId: number): Promise<void> {
  return downloadFile(`/games/${gameId}/boxscore.xlsx`, `boxscore-${gameId}.xlsx`);
}

export function importRoster(
  teamId: number,
  file: File,
  options: { mode?: "append" | "replace"; confirm?: boolean } = {},
): Promise<ImportResult> {
  const form = new FormData();
  form.set("file", file);
  const params = new URLSearchParams();
  if (options.mode) params.set("mode", options.mode);
  if (options.confirm) params.set("confirm", "true");
  const qs = params.toString();
  return apiFetch<ImportResult>(`/teams/${teamId}/roster/import${qs ? `?${qs}` : ""}`, {
    method: "POST",
    body: form,
  });
}

// --- Accounts (power/user) ---

export interface TeamCaptainCreateInput {
  email: string;
  password: string;
  display_name: string;
}

export function createTeamCaptainAccount(
  teamId: number,
  input: TeamCaptainCreateInput,
): Promise<{ id: number; email: string; display_name: string; role: string }> {
  return apiFetch(`/teams/${teamId}/captain-account`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

export interface PlayerAccountCreateInput {
  email: string;
  password: string;
}

export function createPlayerAccount(
  playerId: number,
  input: PlayerAccountCreateInput,
): Promise<{ id: number; email: string; display_name: string; role: string }> {
  return apiFetch(`/players/${playerId}/account`, {
    method: "POST",
    body: JSON.stringify(input),
  });
}

// --- Invitations (link-based onboarding) ---

export function createCaptainInvitation(teamId: number): Promise<Invitation> {
  return apiFetch<Invitation>(`/teams/${teamId}/invitations/captain`, { method: "POST" });
}

export function createPlayerInvitation(playerId: number): Promise<Invitation> {
  return apiFetch<Invitation>(`/players/${playerId}/invitations`, { method: "POST" });
}

export function fetchTeamInvitations(teamId: number): Promise<InvitationRecord[]> {
  return apiFetch<InvitationRecord[]>(`/teams/${teamId}/invitations`);
}

export function revokeInvitation(invitationId: number): Promise<void> {
  return apiFetch<void>(`/invitations/${invitationId}`, { method: "DELETE" });
}

export function fetchInvitationPreview(token: string): Promise<InvitationPreview> {
  return apiFetch<InvitationPreview>(`/invitations/${token}/preview`);
}

export interface InvitationAcceptInput {
  email: string;
  password: string;
  display_name?: string;
}

export async function acceptInvitation(token: string, input: InvitationAcceptInput): Promise<void> {
  const body = await apiFetch<LoginResponse>(`/invitations/${token}/accept`, {
    method: "POST",
    credentials: "include", // accepting signs in: receive the sc_refresh cookie
    body: JSON.stringify(input),
  });
  setToken(body.access_token);
  clearServiceWorkerApiCache();
}

export function invitationLinkUrl(token: string): string {
  return `${window.location.origin}/invite/${token}`;
}

// --- Seasons & schedule ---

export interface SeasonCreateInput {
  year: number;
  name: string;
  innings_per_game?: number;
  pa_qualifier_factor?: number;
  ip_qualifier_factor?: number;
  is_current?: boolean;
}

export function createSeason(input: SeasonCreateInput): Promise<Season> {
  return apiFetch<Season>("/seasons", { method: "POST", body: JSON.stringify(input) });
}

export interface SeasonUpdateInput {
  innings_per_game?: number;
  pa_qualifier_factor?: number;
  ip_qualifier_factor?: number;
}

export function updateSeason(seasonId: number, input: SeasonUpdateInput): Promise<Season> {
  return apiFetch<Season>(`/seasons/${seasonId}`, { method: "PATCH", body: JSON.stringify(input) });
}

export function setCurrentSeason(seasonId: number): Promise<Season> {
  return apiFetch<Season>(`/seasons/${seasonId}/set-current`, { method: "POST" });
}

export function downloadScheduleTemplate(seasonId: number): Promise<void> {
  return downloadFile(`/seasons/${seasonId}/games/template.xlsx`, "schedule_template.xlsx");
}

export function importSchedule(
  seasonId: number,
  file: File,
  confirm = false,
): Promise<ImportResult> {
  const form = new FormData();
  form.set("file", file);
  const qs = confirm ? "?confirm=true" : "";
  return apiFetch<ImportResult>(`/seasons/${seasonId}/games/import${qs}`, {
    method: "POST",
    body: form,
  });
}
