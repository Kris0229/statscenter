export interface Team {
  id: number;
  name: string;
  logo_url: string | null;
  captain_user_id: number | null;
  status: string;
}

export interface Game {
  id: number;
  season_id: number;
  game_date: string;
  start_time: string | null;
  venue: string | null;
  game_type: string;
  home_team_id: number;
  away_team_id: number;
  status: string;
  data_version: number;
  ended_early: boolean;
  end_reason: string | null;
  mvp_roster_id: number | null;
  reopen_reason: string | null;
  code: string | null;
  finalized_at: string | null;
  home_score?: number | null;
  away_score?: number | null;
}

export interface BoxscoreBattingRow {
  order: number | null;
  sub: number;
  player_id: number | null;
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

export interface BoxscoreBattingNotes {
  "2B": string[];
  "3B": string[];
  HR: string[];
  SB: string[];
  LOB: number | null;
}

export interface BoxscorePitchingRow {
  player_id: number | null;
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

export interface BoxscoreTeamSide {
  team: { id: number; name: string; logo_url: string | null };
  batting: BoxscoreBattingRow[];
  batting_notes: BoxscoreBattingNotes;
  pitching: BoxscorePitchingRow[];
}

export interface Boxscore {
  game: {
    id: number; date: string; venue: string | null; code: string | null; status: string;
    data_version: number; mvp_roster_id: number | null;
  };
  line_score: {
    home: number[];
    away: number[];
    home_totals: { r: number; h: number; e: number };
    away_totals: { r: number; h: number; e: number };
  };
  home: BoxscoreTeamSide;
  away: BoxscoreTeamSide;
}

export interface Season {
  id: number;
  year: number;
  name: string;
  innings_per_game: number;
  pa_qualifier_factor: string;
  ip_qualifier_factor: string;
  is_current: boolean;
}

export interface Player {
  id: number;
  team_id: number;
  user_id: number | null;
  name: string;
  number: number;
  positions: string | null;
  bats: string | null;
  throws: string | null;
  photo_url: string | null;
  title: "manager" | "coach" | "captain" | "member";
  email: string | null;
  phone: string | null;
  status: string;
}

export interface BattingLeaderboardRow {
  rank: number;
  player_id: number;
  player_name: string;
  team_id: number;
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

export interface PitchingLeaderboardRow {
  rank: number;
  player_id: number;
  player_name: string;
  team_id: number;
  qualified: boolean;
  g: number;
  gs: number;
  w: number;
  l: number;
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

export interface LeaderboardQuery {
  season_id?: number;
  team_id?: number;
  sort?: string;
  order?: "asc" | "desc";
  qualified?: boolean;
  limit?: number;
  offset?: number;
}

export interface StandingsTeamRow {
  rank: number;
  team_id: number;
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

export interface StandingsGroup {
  division: string | null;
  teams: StandingsTeamRow[];
}

export interface Standings {
  grouped: boolean;
  groups: StandingsGroup[];
}

export interface CareerStats {
  batting: Record<string, unknown>;
  pitching: Record<string, unknown>;
}

export interface SeasonStatLine {
  season_id: number;
  season_name: string;
  season_year: number;
  batting: Record<string, unknown> | null;
  pitching: Record<string, unknown> | null;
}

export interface GamelogBattingLine {
  ab: number;
  h: number;
  hr: number;
  rbi: number;
  bb: number;
  so: number;
  r: number;
  [key: string]: unknown;
}

export interface GamelogEntry {
  game_id: number;
  game_date: string;
  code: string | null;
  season_id: number;
  opponent_team_id: number;
  is_home: boolean;
  batting: GamelogBattingLine | null;
  pitching: Record<string, unknown>[] | null;
}

export interface PlayerStats {
  career: CareerStats;
  per_season: SeasonStatLine[];
  gamelog: GamelogEntry[];
}

export interface League {
  id: number;
  name: string;
  slug: string;
  sport: "baseball" | "softball";
  logo_url: string | null;
  status: string;
  public_enabled: boolean;
  created_at: string;
}

export interface LeagueAdmin {
  id: number;
  email: string;
  display_name: string;
  role: string;
  league_id: number;
}

export interface LeagueUser {
  id: number;
  email: string;
  display_name: string;
  role: string;
}

export interface Invitation {
  id: number;
  team_id: number;
  player_id: number | null;
  role: string;
  token: string;
  status: "pending" | "accepted" | "revoked";
  expires_at: string;
  created_at: string;
  accepted_at: string | null;
}

/** A row of a team's invitation history (T43). Never carries the token. */
export interface InvitationRecord {
  id: number;
  team_id: number;
  player_id: number | null;
  player_name: string | null;
  role: string;
  status: "pending" | "accepted" | "revoked";
  expires_at: string;
  created_at: string;
  accepted_at: string | null;
  created_by_name: string | null;
}

export interface InvitationPreview {
  valid: boolean;
  reason: "not_found" | "expired" | "used" | "revoked" | null;
  league_name: string | null;
  team_name: string | null;
  role: string | null;
  player_name: string | null;
}

export interface ImportRowError {
  row: number;
  field: string;
  msg: string;
}

export interface ImportResult {
  valid_rows: number;
  errors: ImportRowError[];
  committed: boolean;
}

export interface BattingStatFields {
  ab: number;
  bb: number;
  hp: number;
  sh: number;
  sf: number;
  r: number;
  h: number;
  b2: number;
  b3: number;
  hr: number;
  rbi: number;
  so: number;
  sb: number;
  cs: number;
  gidp: number;
  e: number;
}

/** Server payload for PUT .../batting/{team_id} — keyed by lineup_id, not player_id. */
export interface BattingLineIn extends BattingStatFields {
  lineup_id: number;
}

export interface BattingLineOut extends BattingLineIn {
  id: number;
  pa: number; // server-computed (ab+bb+hp+sh+sf), read-only
  roster_id: number | null;
  player_id: number | null;
  name: string;
  number: number | null;
  is_ghost: boolean;
  ghost_no: number | null;
  bat_order: number;
  sub_index: number;
  is_pinch: boolean;
  position_id: number | null;
  position_code: string | null;
  position_name_zh: string | null;
}

export interface PitchingStatFields {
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
  wp: number;
  gs: boolean;
  cg: boolean;
  sho: boolean;
  is_win: boolean;
  is_loss: boolean;
  is_save: boolean;
  is_hold: boolean;
  is_blown_save: boolean;
  is_save_opportunity: boolean;
}

/** Server payload for PUT .../pitching/{team_id} — resolved by jersey number or ghost_no. */
export interface PitchingLineIn extends PitchingStatFields {
  number?: number;
  ghost_no?: number;
  seq: number;
}

export interface PitchingLineOut extends PitchingStatFields {
  id: number;
  roster_id: number | null;
  player_id: number | null;
  name: string;
  number: number | null;
  is_ghost: boolean;
  ghost_no: number | null;
  seq: number;
}

export interface Position {
  id: number;
  code: string;
  name_zh: string;
  sort_order: number;
  is_custom: boolean;
  status: string;
}

export interface LineupRowIn {
  number?: number;
  ghost_no?: number;
  bat_order: number;
  sub_index: number;
  is_pinch: boolean;
  position_id: number | null; // §5.2: dropdown from /positions, never free text
}

export interface LineupRowOut {
  id: number; // game_lineups.id — this is the lineup_id batting lines key off
  roster_id: number | null;
  player_id: number | null;
  name: string;
  number: number | null;
  is_ghost: boolean;
  ghost_no: number | null;
  bat_order: number;
  sub_index: number;
  is_pinch: boolean;
  position_id: number | null;
  position_code: string | null;
  position_name_zh: string | null;
}

export interface InningRow {
  inning_no: number;
  away_runs: number;
  home_runs: number | null; // null = bottom half not played
}

export interface TeamTotalsSide {
  errors: number;
  lob: number | null;
}

/** One side of a cross-team comparison and where its cells live:
 * `side` + `role` (which grid) + `fields` (which columns). Mirrors backend
 * `schemas/validate.py` CheckTotal. */
export interface CheckTotal {
  side: "home" | "away";
  team_id: number;
  team_name: string;
  role: "batting" | "pitching" | "innings";
  fields: string[];
  value: number;
}

export type CheckStat = "h" | "r" | "so" | "bb_hp";

/** One team's batters vs the opposing pitchers (plus, for runs, that team's
 * line-score total). `difference` = batting - pitching. */
export interface CheckComparison {
  stat: CheckStat;
  ok: boolean;
  batting: CheckTotal;
  pitching: CheckTotal;
  difference: number;
  innings: CheckTotal | null;
  innings_difference: number | null;
}

export interface ValidateCheck {
  name: string;
  ok: boolean;
  detail: string;
  /** Present for the four cross-team checks (BL03); empty for the advisory
   * errors check. Optional so older responses still type-check. */
  comparisons?: CheckComparison[];
}

export interface ValidateResult {
  ok: boolean;
  checks: ValidateCheck[];
}

export interface FinalizeResponse {
  needs_confirmation: boolean;
  checks: ValidateCheck[];
  game: Game | null;
}

export interface GameCreateInput {
  season_id: number;
  game_date: string;
  start_time?: string;
  venue?: string;
  code?: string;
  home_team_id: number;
  away_team_id: number;
}

export interface Media {
  id: number;
  game_id: number | null;
  player_id: number | null;
  uploader_id: number;
  type: "photo" | "video" | "link";
  url: string;
  status: string;
  created_at: string;
}

export interface ReportHighlightEntry {
  player: string;
  count?: number;
  hits?: number;
  so?: number;
}

export interface ReportHighlights {
  home_team_name: string;
  away_team_name: string;
  home_score: number;
  away_score: number;
  winning_pitcher: string | null;
  losing_pitcher: string | null;
  save_pitcher: string | null;
  home_runs: ReportHighlightEntry[];
  multi_hit_batters: ReportHighlightEntry[];
  big_strikeout_pitchers: ReportHighlightEntry[];
}

export interface Report {
  id: number;
  game_id: number;
  title: string;
  content: string | null;
  cover_media_id: number | null;
  author_id: number;
  published_at: string | null;
}

export interface ReportImage {
  url: string;
  variant: string;
  template_version: string;
  data_version: number;
  generated_at: string;
  cached: boolean;
}

/** A league the current user belongs to (SPEC §3.7), from `/me` and
 * `/auth/switch-league`. */
export interface Membership {
  league_id: number;
  league_name: string;
  role: string;
}

/** `POST /players/{id}/transfer` (SPEC §5.3). `number: null` keeps the
 * player's current jersey number. */
export interface PlayerTransferInput {
  to_team_id: number;
  number: number | null;
}
