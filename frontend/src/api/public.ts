/** Unauthenticated public API client (SPEC §6.4).
 *
 * Uses bare `fetch()` without Authorization headers, cookies, refresh logic,
 * or login redirects — strictly isolated from `src/api/client.ts`.
 */

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000/api/v1";
const API_ORIGIN = API_BASE_URL.replace(/\/api\/v1\/?$/, "");

export function resolvePublicMediaUrl(url: string): string {
  return /^https?:\/\//.test(url) ? url : `${API_ORIGIN}${url}`;
}

export class PublicApiError extends Error {
  status: number;
  code: string | undefined;

  constructor(status: number, message: string, code?: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function publicFetch<T>(path: string): Promise<T> {
  const res = await fetch(`${API_BASE_URL}${path}`);
  if (!res.ok) {
    let detail = `request failed: ${res.status}`;
    let code: string | undefined;
    try {
      const body = (await res.json()) as { detail?: string; code?: string };
      detail = body.detail ?? detail;
      code = body.code;
    } catch {
      // non-JSON error body
    }
    throw new PublicApiError(res.status, detail, code);
  }
  return res.json() as Promise<T>;
}

export interface PublicSeason {
  id: number;
  name: string;
  year: number;
  is_current: boolean;
}

export interface PublicLeague {
  name: string;
  sport: "baseball" | "softball" | string;
  seasons: PublicSeason[];
}

export interface PublicStandingsTeam {
  rank: number;
  team_name: string;
  division: string | null;
  wins: number;
  losses: number;
  ties: number;
  win_pct: number | null;
  games_back: number | null;
  runs_for: number;
  runs_against: number;
}

export interface PublicStandingsGroup {
  division: string | null;
  teams: PublicStandingsTeam[];
}

export interface PublicStandings {
  grouped: boolean;
  groups: PublicStandingsGroup[];
}

export interface PublicBattingLeaderboardRow {
  rank: number;
  player_name: string;
  team_name: string;
  qualified: boolean;
  g: number;
  pa: number;
  ab: number;
  r: number;
  h: number;
  b2: number;
  b3: number;
  hr: number;
  rbi: number;
  bb: number;
  hp: number;
  sf: number;
  sh: number;
  so: number;
  sb: number;
  cs: number;
  avg: number | null;
  obp: number | null;
  slg: number | null;
  ops: number | null;
}

export interface PublicPitchingLeaderboardRow {
  rank: number;
  player_name: string;
  team_name: string;
  qualified: boolean;
  g: number;
  gs: number;
  w: number;
  l: number;
  sv: number;
  cg: number;
  sho: number;
  outs: number;
  np: number;
  bf: number;
  ab: number;
  h: number;
  hr: number;
  bb: number;
  hp: number;
  so: number;
  r: number;
  er: number;
  era: number | null;
  whip: number | null;
  oppavg: number | null;
}

export interface PublicLeaderboardQuery {
  season_id?: number;
  sort?: string;
  order?: "asc" | "desc";
  qualified?: boolean;
  limit?: number;
  offset?: number;
}

export interface PublicReportListItem {
  id: number;
  title: string;
  published_at: string;
  game_date: string;
  home_team_name: string;
  away_team_name: string;
  home_score: number;
  away_score: number;
}

export interface PublicLineScoreTotals {
  r: number;
  h: number;
  e: number;
}

export interface PublicLineScore {
  home: (number | null)[];
  away: number[];
  home_totals: PublicLineScoreTotals;
  away_totals: PublicLineScoreTotals;
}

export interface PublicBoxscoreBattingRow {
  order: number | null;
  sub: number;
  name: string;
  is_ghost: boolean;
  pos: string | null;
  ab: number;
  r: number;
  h: number;
  rbi: number;
  bb: number;
  so: number;
  avg: string | null;
}

export interface PublicBoxscoreBattingNotes {
  "2B": string[];
  "3B": string[];
  HR: string[];
  SB: string[];
  LOB: number | null;
}

export interface PublicBoxscorePitchingRow {
  name: string;
  is_ghost: boolean;
  ip: string;
  h: number;
  r: number;
  er: number;
  bb: number;
  so: number;
  hr: number;
  era: string;
  decision: string | null;
}

export interface PublicBoxscoreTeamSide {
  team_name: string;
  batting: PublicBoxscoreBattingRow[];
  batting_notes: PublicBoxscoreBattingNotes;
  pitching: PublicBoxscorePitchingRow[];
}

export interface PublicReportDetail {
  id: number;
  title: string;
  content: string | null;
  published_at: string;
  game_date: string;
  venue: string | null;
  line_score: PublicLineScore;
  home: PublicBoxscoreTeamSide;
  away: PublicBoxscoreTeamSide;
  image_url: string | null;
}

function leaderboardQs(query: PublicLeaderboardQuery): string {
  const params = new URLSearchParams();
  if (query.season_id != null) params.set("season_id", String(query.season_id));
  if (query.sort) params.set("sort", query.sort);
  if (query.order) params.set("order", query.order);
  if (query.qualified != null) params.set("qualified", String(query.qualified));
  params.set("limit", String(Math.min(query.limit ?? 50, 50)));
  params.set("offset", String(query.offset ?? 0));
  return params.toString();
}

export function fetchPublicLeague(slug: string): Promise<PublicLeague> {
  return publicFetch<PublicLeague>(`/public/leagues/${encodeURIComponent(slug)}`);
}

export function fetchPublicStandings(slug: string, seasonId?: number): Promise<PublicStandings> {
  const qs = seasonId != null ? `?season_id=${seasonId}` : "";
  return publicFetch<PublicStandings>(`/public/leagues/${encodeURIComponent(slug)}/standings${qs}`);
}

export function fetchPublicBattingLeaderboard(
  slug: string,
  query: PublicLeaderboardQuery,
): Promise<PublicBattingLeaderboardRow[]> {
  return publicFetch<PublicBattingLeaderboardRow[]>(
    `/public/leagues/${encodeURIComponent(slug)}/leaderboards/batting?${leaderboardQs(query)}`,
  );
}

export function fetchPublicPitchingLeaderboard(
  slug: string,
  query: PublicLeaderboardQuery,
): Promise<PublicPitchingLeaderboardRow[]> {
  return publicFetch<PublicPitchingLeaderboardRow[]>(
    `/public/leagues/${encodeURIComponent(slug)}/leaderboards/pitching?${leaderboardQs(query)}`,
  );
}

export function fetchPublicReports(slug: string, seasonId?: number): Promise<PublicReportListItem[]> {
  const qs = seasonId != null ? `?season_id=${seasonId}` : "";
  return publicFetch<PublicReportListItem[]>(`/public/leagues/${encodeURIComponent(slug)}/reports${qs}`);
}

export function fetchPublicReportDetail(slug: string, reportId: number): Promise<PublicReportDetail> {
  return publicFetch<PublicReportDetail>(`/public/leagues/${encodeURIComponent(slug)}/reports/${reportId}`);
}
