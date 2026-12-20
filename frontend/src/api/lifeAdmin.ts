// 野球人生聯盟管理 /api/v1/life/admin（BL15；handoff/bl15/README.md）。
// 只有該聯盟的 admin 能用；回應只有識別碼、狀態、原因碼、時間與計數，沒有任何玩家的私人內容。
// 前端的快取放在 ["life", "admin", …] 底下，登出、換帳號、切換聯盟時跟著 ["life"] 一起清掉。
import { apiFetch } from "./client";
import type { AttributeCode, LineageCode } from "./life";

export type CapabilityValue = "complete" | "not_recorded" | "undetermined";
export type JobState = "pending" | "running" | "done" | "failed" | "needs_review";

export interface Change {
  key: string;
  before: string | null;
  after: string | null;
}

export interface QueueMetrics {
  jobs_by_state: Record<JobState, number>;
  oldest_pending_wait_seconds: number | null;
  last_job_finished_at: string | null;
}

export interface LifeAdminOverview {
  league_id: number;
  enabled: boolean;
  pilot_allowed: boolean;
  active: boolean;
  ruleset: { id: number; code: string; version: number; effective_at: string } | null;
  settings_pending: boolean;
  pending_changes: Change[];
  active_characters: number;
  queue: QueueMetrics;
  warnings: string[];
  oldest_pending_threshold_seconds: number;
  /** 聯盟生效時，已定稿超過 10 分鐘仍未被掃描的比賽數（設計 §10.5）。 */
  unscanned_final_games: number;
  timezone: string;
  /** 已有規則集版本時，聯盟時區不可再改（設計 §11.7）。 */
  timezone_locked: boolean;
}

export interface LifeAdminSettings {
  league_id: number;
  enabled: boolean;
  timezone: string;
  capabilities: Record<string, CapabilityValue>;
  capability_overrides: Record<string, CapabilityValue>;
  pilot_allowed: boolean;
  updated_at: string | null;
  updated_by: number | null;
}

/** PUT 的回應另帶「已儲存但尚未生效」（設計 §10.5）。 */
export interface LifeAdminSettingsSaved extends LifeAdminSettings {
  settings_pending: boolean;
  pending_changes: Change[];
}

export interface LifeJob {
  id: number;
  event_type: string;
  season_id: number | null;
  game_id: number | null;
  game_date: string | null;
  character_id: number | null;
  data_version: number;
  state: JobState;
  attempts: number;
  last_error_code: string | null;
  next_run_at: string;
  created_at: string;
  updated_at: string;
  retryable: boolean;
}

export interface Page<T> {
  items: T[];
  next_cursor: string | null;
}

export interface JobRetryResult {
  job_id: number;
  state: JobState;
  attempts: number;
  next_run_at: string;
}

export interface LifeRulesetVersion {
  id: number;
  code: string;
  version: number;
  effective_at: string;
  created_at: string;
  created_by: number | null;
  created_by_you: boolean;
  is_current: boolean;
  capability_changes: Change[];
  param_changes: Change[];
}

export interface RulesetList {
  items: LifeRulesetVersion[];
  settings_pending: boolean;
  pending_changes: Change[];
}

export interface AuditEntry {
  id: number;
  occurred_at: string;
  actor_id: number | null;
  actor_is_you: boolean;
  action: string;
  entity: string;
  entity_id: number | null;
  reason: string | null;
  changes: Change[];
}

export interface TrialInput {
  lineage: LineageCode;
  initial_attributes: Record<AttributeCode, number> | null;
  team_result: "win" | "loss" | "tie" | "unknown";
  is_mvp: boolean;
  batting: Record<string, number | string[]>;
  pitching: Record<string, number>;
}

export interface TrialAttribute {
  code: AttributeCode;
  before: string;
  delta: string;
  after: string;
  events: { code: string; count: number; base_value: string }[];
  skipped_events: string[];
}

export interface TrialSide {
  source: "effective" | "draft";
  ruleset_version: number | null;
  capabilities: Record<string, CapabilityValue>;
  attributes: TrialAttribute[];
}

export interface TrialResult {
  initial_attributes: Record<AttributeCode, number>;
  effective: TrialSide | null;
  draft: TrialSide;
  differs: AttributeCode[];
}

const ADMIN = "/life/admin";

export function fetchLifeAdminOverview(): Promise<LifeAdminOverview> {
  return apiFetch<LifeAdminOverview>(`${ADMIN}/overview`);
}

export function fetchLifeAdminSettings(): Promise<LifeAdminSettings> {
  return apiFetch<LifeAdminSettings>(`${ADMIN}/settings`);
}

export function putLifeAdminSettings(
  body: Partial<{ enabled: boolean; capabilities: Record<string, CapabilityValue> }>,
): Promise<LifeAdminSettingsSaved> {
  return apiFetch<LifeAdminSettingsSaved>(`${ADMIN}/settings`, { method: "PUT", body: JSON.stringify(body) });
}

export function fetchLifeJobs(opts: { state?: JobState | null; cursor?: string | null }): Promise<Page<LifeJob>> {
  const params = new URLSearchParams();
  if (opts.state) params.set("state", opts.state);
  if (opts.cursor) params.set("cursor", opts.cursor);
  const qs = params.toString();
  return apiFetch<Page<LifeJob>>(`${ADMIN}/jobs${qs ? `?${qs}` : ""}`);
}

/** 網路失敗後重試要用同一個鍵：伺服器會回首次結果，不會重排兩次。 */
export function retryLifeJob(jobId: number, reason: string, idempotencyKey: string): Promise<JobRetryResult> {
  return apiFetch<JobRetryResult>(`${ADMIN}/jobs/${jobId}/retry`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ reason }),
  });
}

export function fetchLifeRulesets(): Promise<RulesetList> {
  return apiFetch<RulesetList>(`${ADMIN}/rulesets`);
}

export function createLifeRuleset(reason: string): Promise<LifeRulesetVersion> {
  return apiFetch<LifeRulesetVersion>(`${ADMIN}/rulesets`, { method: "POST", body: JSON.stringify({ reason }) });
}

export function runLifeTrial(input: TrialInput): Promise<TrialResult> {
  return apiFetch<TrialResult>(`${ADMIN}/trial`, { method: "POST", body: JSON.stringify(input) });
}

export function fetchLifeAudit(cursor: string | null): Promise<Page<AuditEntry>> {
  return apiFetch<Page<AuditEntry>>(`${ADMIN}/audit${cursor ? `?cursor=${encodeURIComponent(cursor)}` : ""}`);
}

// ---------------------------------------------------------------------------
// BL14a：封季（handoff/bl14a/README.md §2.1、§2.2、§4；型別照 backend/app/life/schemas_admin.py）。
// 只有識別碼與計數，沒有任何球員的私人內容。
// ---------------------------------------------------------------------------

export interface CloseCheckItem {
  code: string;
  count: number;
  /** 最多 50 筆的識別碼（比賽、工作或角色 id，依代碼而定）。 */
  ids: number[];
}

/** 未完成比賽的公開賽程摘要（最多 50 筆，依比賽日排序）。 */
export interface CloseUnfinishedGame {
  game_id: number;
  game_date: string;
  home_team_name: string;
  away_team_name: string;
  status: string;
  data_version?: number;
}

export interface SeasonCloseCheck {
  season_id: number;
  season_name: string;
  season_year: number;
  already_closed: boolean;
  closed_at: string | null;
  /** 已封季時的封季原因。 */
  closed_reason: string | null;
  can_close: boolean;
  character_counts: { active: number; draft: number; archived: number };
  blockers: CloseCheckItem[];
  exceptions: CloseCheckItem[];
  unfinished_games: CloseUnfinishedGame[];
}

export interface AcceptedException {
  code: string;
  count: number;
}

export interface SeasonCloseResult {
  closure_id: number;
  season_id: number;
  closed_at: string;
  character_count: number;
  archived_draft_count: number;
  accepted_exceptions: AcceptedException[];
}

export function fetchSeasonCloseCheck(seasonId: number): Promise<SeasonCloseCheck> {
  return apiFetch<SeasonCloseCheck>(`/life/admin/seasons/${seasonId}/close-check`);
}

/** 封季。409 season_close_blocked／close_check_stale 的回應帶最新的 check（見 closeCheckFromError）。 */
export function closeSeason(
  seasonId: number,
  body: { reason: string; accepted_exceptions: AcceptedException[] },
  idempotencyKey: string,
): Promise<SeasonCloseResult> {
  return apiFetch<SeasonCloseResult>(`/life/admin/seasons/${seasonId}/close`, {
    method: "POST",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify(body),
  });
}
