// 測試用的 /life/admin 假伺服器（BL15）：照 handoff/bl15/README.md 的契約回應。
import type {
  AuditEntry,
  CapabilityValue,
  Change,
  JobState,
  LifeAdminOverview,
  LifeJob,
  LifeRulesetVersion,
  SeasonCloseCheck,
  SeasonCloseResult,
  TrialInput,
} from "@/api/lifeAdmin";
import type { Season } from "@/api/types";

const DEFAULT_CAPS: Record<string, CapabilityValue> = {
  batting_core: "complete",
  pitching_core: "complete",
  official_score_innings: "complete",
  batting_extra_base: "undetermined",
  batting_rbi: "undetermined",
  batting_steals: "undetermined",
  batting_sacrifices: "undetermined",
  batting_bb_separate: "undetermined",
  player_fielding_errors: "undetermined",
  outfield_appearance: "undetermined",
  pitching_bf_control: "undetermined",
  game_mvp: "undetermined",
  reliable_start_time: "not_recorded",
  reliable_doubleheader_order: "not_recorded",
  game_available_roster: "not_recorded",
  season_frozen_dates: "not_recorded",
  accept_indirect_pinch_run: "undetermined",
};

export interface AdminCall {
  method: string;
  path: string;
  search: string;
  body: unknown;
  idempotencyKey: string | null;
}

function json(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "private, no-store", ...headers },
  });
}

const NOT_FOUND = () => json(404, { detail: "not found", code: "not_found" });

function diff(before: Record<string, string>, after: Record<string, string>, prefix: string): Change[] {
  return Object.keys({ ...before, ...after })
    .sort()
    .filter((k) => before[k] !== after[k])
    .map((k) => ({ key: `${prefix}${k}`, before: before[k] ?? null, after: after[k] ?? null }));
}

export class FakeLifeAdminServer {
  calls: AdminCall[] = [];
  /** false：聯盟不在試辦名單或全域關閉，全部 404。 */
  available = true;
  enabled = true;
  capabilities: Record<string, CapabilityValue> = { ...DEFAULT_CAPS };
  versions: { version: number; capabilities: Record<string, CapabilityValue>; effective_at: string }[] = [
    { version: 1, capabilities: { ...DEFAULT_CAPS }, effective_at: "2026-04-01T00:00:00+00:00" },
  ];
  jobs: LifeJob[] = [];
  audit: AuditEntry[] = [];
  /** 已定稿超過 10 分鐘仍未被掃描的比賽數（只在聯盟生效時回報）。 */
  unscannedFinalGames = 0;
  /** 下一次寫入回 503 busy（建立版本、重排）。 */
  busyNext = false;
  /** 下一次重排先回網路錯誤（伺服器其實有收到）。 */
  dropNextRetryResponse = false;
  private retryKeys = new Map<string, { jobId: number; reason: string; result: unknown }>();
  /** BL14b：GET /seasons 與封季。 */
  seasons: Season[] = [
    { id: 3, year: 2026, name: "2026 合成季", innings_per_game: 7, pa_qualifier_factor: "3.1", ip_qualifier_factor: "1.0", is_current: true },
    { id: 2, year: 2025, name: "2025 合成季", innings_per_game: 7, pa_qualifier_factor: "3.1", ip_qualifier_factor: "1.0", is_current: false },
  ];
  closeChecks = new Map<number, SeasonCloseCheck>();
  /** 下一次封季前，檢查結果被改成這樣（模擬管理員確認後又有比賽重開或延賽）。 */
  changeBeforeNextClose: ((check: SeasonCloseCheck) => void) | null = null;
  /** 下一次封季先回網路錯誤（伺服器其實已封季）。 */
  dropNextCloseResponse = false;
  private closeKeys = new Map<string, { fp: string; result: SeasonCloseResult }>();

  closeCheck(seasonId: number, partial: Partial<SeasonCloseCheck> = {}): SeasonCloseCheck {
    const season = this.seasons.find((x) => x.id === seasonId)!;
    const check: SeasonCloseCheck = {
      season_id: seasonId, season_name: season.name, season_year: season.year, already_closed: false, closed_at: null,
      closed_reason: null, can_close: true, character_counts: { active: 12, draft: 1, archived: 0 }, blockers: [],
      exceptions: [], unfinished_games: [],
      ...partial,
    };
    check.can_close = !check.already_closed && check.blockers.length === 0;
    this.closeChecks.set(seasonId, check);
    return check;
  }
  private nextAuditId = 1;

  addJob(state: JobState, fields: Partial<LifeJob> = {}): LifeJob {
    const id = (this.jobs.at(-1)?.id ?? 0) + 1;
    const job: LifeJob = {
      id, event_type: "game_changed", season_id: 1, game_id: 100 + id, game_date: "2026-04-05",
      character_id: null, data_version: 1, state, attempts: state === "failed" ? 4 : 0,
      last_error_code: state === "failed" ? "transient_error" : state === "needs_review" ? "data_incomplete" : null,
      next_run_at: "2026-04-05T10:00:00+00:00", created_at: "2026-04-05T09:00:00+00:00",
      updated_at: "2026-04-05T10:00:00+00:00", retryable: state === "failed" || state === "needs_review", ...fields,
    };
    this.jobs.push(job);
    return job;
  }

  private current() {
    return this.versions.at(-1)!;
  }

  private pending(): Change[] {
    return diff(this.current().capabilities, this.capabilities, "capabilities.");
  }

  private writeAudit(entry: Omit<AuditEntry, "id" | "occurred_at" | "actor_id" | "actor_is_you">) {
    this.audit.unshift({
      id: this.nextAuditId++, occurred_at: new Date(Date.UTC(2026, 11, 19, 1, this.nextAuditId)).toISOString(),
      actor_id: 9, actor_is_you: true, ...entry,
    });
  }

  overview(): LifeAdminOverview {
    const counts = { pending: 0, running: 0, done: 0, failed: 0, needs_review: 0 } as Record<JobState, number>;
    for (const j of this.jobs) counts[j.state] += 1;
    const pending = this.pending();
    const warnings: string[] = [];
    if (counts.failed) warnings.push("jobs_failed");
    if (counts.needs_review) warnings.push("jobs_needs_review");
    if (pending.length) warnings.push("settings_pending");
    const unscanned = this.enabled ? this.unscannedFinalGames : 0;
    if (unscanned) warnings.unshift("scan_possibly_stopped");
    return {
      league_id: 1, enabled: this.enabled, pilot_allowed: true, active: this.enabled,
      ruleset: { id: this.current().version, code: "R1", version: this.current().version, effective_at: this.current().effective_at },
      settings_pending: pending.length > 0, pending_changes: pending, active_characters: 3,
      queue: { jobs_by_state: counts, oldest_pending_wait_seconds: counts.pending ? 30 : null, last_job_finished_at: "2026-04-05T10:00:00+00:00" },
      warnings, oldest_pending_threshold_seconds: 600, unscanned_final_games: unscanned,
      timezone: "Asia/Taipei", timezone_locked: this.versions.length > 0,
    };
  }

  private versionOut(i: number): LifeRulesetVersion {
    const v = this.versions[i];
    const prev = this.versions[i - 1];
    return {
      id: v.version, code: "R1", version: v.version, effective_at: v.effective_at, created_at: v.effective_at,
      created_by: 9, created_by_you: true, is_current: i === this.versions.length - 1,
      capability_changes: prev ? diff(prev.capabilities, v.capabilities, "capabilities.") : [], param_changes: [],
    };
  }

  private handleClose(
    seasonId: number,
    action: string,
    method: string,
    body: { reason?: string; accepted_exceptions?: { code: string; count: number }[] } | undefined,
    key: string | null,
  ): Response {
    const check = this.closeChecks.get(seasonId) ?? (this.seasons.some((x) => x.id === seasonId) ? this.closeCheck(seasonId) : null);
    if (!check) return NOT_FOUND();
    if (action === "close-check" && method === "GET") return json(200, check);
    if (action !== "close" || method !== "POST") return json(405, { detail: "method not allowed" });
    if (!key) return json(422, { detail: "key", code: "idempotency_key_required" });
    if (!body?.reason?.trim()) return json(422, { detail: [{ msg: "Value error, 請填寫原因" }] });
    if (this.busyNext) {
      this.busyNext = false;
      return json(503, { detail: "系統忙碌中，請稍後再試", code: "busy" }, { "Retry-After": "5" });
    }
    const accepted = [...(body.accepted_exceptions ?? [])];
    const fp = JSON.stringify([seasonId, body.reason.trim(), accepted.map((e) => `${e.code}:${e.count}`).sort()]);
    const earlier = this.closeKeys.get(key);
    if (earlier) {
      if (earlier.fp === fp) return json(200, earlier.result);
      return json(409, { detail: "conflict", code: "idempotency_conflict" });
    }
    if (check.already_closed) return json(409, { detail: "closed", code: "season_already_closed" });
    if (this.changeBeforeNextClose) {
      this.changeBeforeNextClose(check);
      this.changeBeforeNextClose = null;
      check.can_close = check.blockers.length === 0;
    }
    if (check.blockers.length > 0) return json(409, { detail: "blocked", code: "season_close_blocked", check });
    const want = check.exceptions.map((e) => `${e.code}:${e.count}`).sort();
    const got = accepted.map((e) => `${e.code}:${e.count}`).sort();
    if (JSON.stringify(want) !== JSON.stringify(got)) {
      return json(409, { detail: "stale", code: "close_check_stale", check });
    }
    const counts = check.character_counts;
    const result: SeasonCloseResult = {
      closure_id: 1, season_id: seasonId, closed_at: "2026-12-19T02:00:00Z", character_count: counts.active,
      archived_draft_count: counts.draft, accepted_exceptions: accepted,
    };
    Object.assign(check, {
      already_closed: true, closed_at: result.closed_at, closed_reason: body.reason.trim(), can_close: false,
      character_counts: { active: 0, draft: 0, archived: counts.archived + counts.active + counts.draft },
    });
    this.closeKeys.set(key, { fp, result });
    if (this.dropNextCloseResponse) {
      this.dropNextCloseResponse = false;
      throw new TypeError("Failed to fetch");
    }
    return json(200, result);
  }

  fetch = async (input: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const url = new URL(typeof input === "string" ? input : input.toString(), "http://test");
    const path = url.pathname.replace(/^.*\/api\/v1/, "");
    const method = (init?.method ?? "GET").toUpperCase();
    const body = init?.body ? JSON.parse(String(init.body)) : undefined;
    const headers = new Headers(init?.headers);
    const call: AdminCall = { method, path, search: url.search, body, idempotencyKey: headers.get("Idempotency-Key") };
    this.calls.push(call);
    if (path === "/seasons" && method === "GET") return json(200, this.seasons);
    if (!path.startsWith("/life/admin")) return NOT_FOUND();
    if (!this.available) return NOT_FOUND();

    if (path === "/life/admin/overview" && method === "GET") return json(200, this.overview());
    if (path === "/life/admin/settings") {
      if (method === "PUT") {
        const before = { enabled: String(this.enabled) };
        const capsBefore = { ...this.capabilities };
        if (typeof body.enabled === "boolean") this.enabled = body.enabled;
        if (body.capabilities) this.capabilities = { ...this.capabilities, ...body.capabilities };
        this.writeAudit({
          action: "update_settings", entity: "life_league_settings", entity_id: 1, reason: null,
          changes: [...diff(before, { enabled: String(this.enabled) }, ""), ...diff(capsBefore, this.capabilities, "capabilities.")],
        });
      }
      const settings = {
        league_id: 1, enabled: this.enabled, timezone: "Asia/Taipei", capabilities: this.capabilities,
        capability_overrides: {}, pilot_allowed: true, updated_at: null, updated_by: null,
      };
      if (method !== "PUT") return json(200, settings);
      const pending = this.pending();
      return json(200, { ...settings, settings_pending: pending.length > 0, pending_changes: pending });
    }
    if (path === "/life/admin/rulesets" && method === "GET") {
      return json(200, {
        items: this.versions.map((_, i) => this.versionOut(i)).reverse(),
        settings_pending: this.pending().length > 0, pending_changes: this.pending(),
      });
    }
    if (path === "/life/admin/rulesets" && method === "POST") {
      if (!body?.reason?.trim()) return json(422, { detail: [{ msg: "Value error, 請填寫原因" }] });
      if (this.busyNext) {
        this.busyNext = false;
        return json(503, { detail: "系統忙碌中，請稍後再試", code: "busy" }, { "Retry-After": "5" });
      }
      if (this.pending().length === 0) return json(409, { detail: "same", code: "ruleset_unchanged" });
      const changes = this.pending();
      this.versions.push({ version: this.current().version + 1, capabilities: { ...this.capabilities }, effective_at: "2026-12-19T01:00:00+00:00" });
      this.writeAudit({ action: "create_ruleset_version", entity: "life_ruleset", entity_id: this.current().version, reason: body.reason, changes });
      return json(201, this.versionOut(this.versions.length - 1));
    }
    if (path === "/life/admin/jobs" && method === "GET") {
      const state = url.searchParams.get("state");
      const cursor = url.searchParams.get("cursor");
      let items = [...this.jobs].sort((a, b) => b.id - a.id);
      if (state) items = items.filter((j) => j.state === state);
      if (cursor) items = items.filter((j) => j.id < Number(cursor));
      const page = items.slice(0, 20);
      return json(200, { items: page, next_cursor: items.length > 20 ? String(page.at(-1)!.id) : null });
    }
    const closeMatch = path.match(/^\/life\/admin\/seasons\/(\d+)\/(close-check|close)$/);
    if (closeMatch) return this.handleClose(Number(closeMatch[1]), closeMatch[2], method, body, call.idempotencyKey);
    const retry = path.match(/^\/life\/admin\/jobs\/(\d+)\/retry$/);
    if (retry && method === "POST") {
      const key = call.idempotencyKey;
      if (!key) return json(422, { detail: "key", code: "idempotency_key_required" });
      if (!body?.reason?.trim()) return json(422, { detail: [{ msg: "Value error, 請填寫原因" }] });
      if (this.busyNext) {
        this.busyNext = false;
        return json(503, { detail: "系統忙碌中，請稍後再試", code: "busy" }, { "Retry-After": "5" });
      }
      const jobId = Number(retry[1]);
      const earlier = this.retryKeys.get(key);
      if (earlier) {
        if (earlier.jobId === jobId && earlier.reason === body.reason) return json(202, earlier.result);
        return json(409, { detail: "conflict", code: "idempotency_conflict" });
      }
      const job = this.jobs.find((j) => j.id === jobId);
      if (!job) return NOT_FOUND();
      if (!job.retryable) return json(409, { detail: "x", code: "job_not_retryable", state: job.state });
      const before = job.state;
      Object.assign(job, { state: "pending", attempts: 0, last_error_code: null, retryable: false });
      const result = { job_id: job.id, state: "pending", attempts: 0, next_run_at: "2026-12-19T01:00:00+00:00" };
      this.retryKeys.set(key, { jobId, reason: body.reason, result });
      this.writeAudit({
        action: "retry_job", entity: "life_job", entity_id: job.id, reason: body.reason,
        changes: [{ key: "state", before, after: "pending" }],
      });
      if (this.dropNextRetryResponse) {
        this.dropNextRetryResponse = false;
        throw new TypeError("Failed to fetch");
      }
      return json(202, result);
    }
    if (path === "/life/admin/trial" && method === "POST") {
      const input = body as TrialInput;
      const sacrifice = (input.batting.sh as number) > 0;
      const side = (source: "effective" | "draft", caps: Record<string, CapabilityValue>) => {
        const counted = sacrifice && caps.batting_sacrifices === "complete";
        return {
          source, ruleset_version: source === "effective" ? this.current().version : null, capabilities: caps,
          attributes: ["POW", "CON", "EYE", "SPD", "DEF", "ARM", "CTL", "STA"].map((code) => ({
            code, before: "40.00", delta: code === "CON" && counted ? "1.43" : "0.39", after: "40.39",
            events: [{ code: "appearance", count: 1, base_value: "0.30" }],
            skipped_events: code === "CON" && sacrifice && !counted ? ["sacrifice"] : [],
          })),
        };
      };
      const effective = side("effective", this.current().capabilities);
      const draft = side("draft", this.capabilities);
      const differs = draft.attributes.filter((a, i) => a.delta !== effective.attributes[i].delta).map((a) => a.code);
      return json(200, { initial_attributes: {}, effective, draft, differs });
    }
    if (path === "/life/admin/audit" && method === "GET") {
      const cursor = url.searchParams.get("cursor");
      const items = cursor ? this.audit.filter((a) => a.id < Number(cursor)) : this.audit;
      const page = items.slice(0, 20);
      return json(200, { items: page, next_cursor: items.length > 20 ? String(page.at(-1)!.id) : null });
    }
    return NOT_FOUND();
  };
}
