// 測試用、可控制回應的 /api/v1/life 假伺服器（BL07）。照 handoff/bl06/README.md 的協定實作：
// version、最多兩組骰子、重擲鍵、單項 +12、409 附角色。數值由共用的
// __fixtures__/creation-catalog.shared.json 計算，不依賴前端 catalog.ts，
// 所以畫面上的數字若與規格不符，測試會失敗。只給測試與截圖使用，不連任何真實伺服器。
// BL11b 加上 handoff/bl11a/README.md 的賽後卡端點：角色現值、列表（cursor、只看置頂）、
// 單張卡（待結算／修訂中回 202 與 Retry-After）、置頂與已讀（可指定 503 busy）。
// BL13b 加上 handoff/bl13a/README.md 的挑戰（GET／PUT，含 Idempotency-Key）、徽章與里程碑、/me 的
// active_challenge、next_milestone。挑戰狀態可以由測試直接改（模擬 worker 推導後的結果）。
import type {
  BadgeItem,
  CardDetail,
  CardSummary,
  ChallengeCurrent,
  ChallengeHistoryItem,
  CharacterHistoryItem,
  CharacterState,
  LineageCode,
  MilestoneProgress,
  OriginCode,
  SeasonSummary,
  PutChallengeResult,
  TargetAvailability,
  WaitingGame,
} from "@/api/life";

import shared from "../__fixtures__/creation-catalog.shared.json";

type Attr = "POW" | "CON" | "EYE" | "SPD" | "DEF" | "ARM" | "CTL" | "STA";
const ORDER = shared.attribute_order as Attr[];

export interface FakeCall {
  method: string;
  path: string;
  /** 查詢字串（例如 "?limit=20&cursor=c20"）。 */
  search: string;
  body: unknown;
  headers: Record<string, string>;
}

interface Placement {
  die: number;
  attribute: Attr;
}

interface RequestBody {
  target_code?: string | null;
  pinned?: boolean;
  seen?: boolean;
  origin_code?: string;
  lineage_code?: string;
  version?: number;
  reroll?: boolean;
  allocation?: Placement[];
}

interface State {
  id: number;
  status: "draft" | "active" | "archived";
  version: number;
  origin: string;
  lineage: string;
  rolls: number[][];
  rerollKey: string | null;
  allocation: Placement[];
  initial: Record<Attr, number> | null;
  activatedAt: string | null;
}

export interface FakeOptions {
  enabled?: boolean | "404";
  bound?: boolean;
  canCreate?: boolean;
  dice?: number[][];
  capabilities?: Record<string, string>;
  playerId?: number;
}

const DEFAULT_CAPS: Record<string, string> = {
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

function json(status: number, body: unknown, extraHeaders: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", "Cache-Control": "private, no-store", ...extraHeaders },
  });
}

const NOT_FOUND = { detail: "not found", code: "not_found" };

const TARGETS = ["plate_appearance", "hit", "walk", "strikeout", "appearance"];

/** 試辦預設：兩個時間開關沒開，五個目標都不自動判定。 */
export function pilotTargets(): TargetAvailability[] {
  return TARGETS.map((t) => ({ target_code: t, can_auto_judge: false, reason_code: "unreliable_game_time" }));
}

/** 時間開關都開、保送沒有分開記錄：保送不能判定，其餘可以。 */
export function reliableTargets(bbSeparate = false): TargetAvailability[] {
  return TARGETS.map((t) =>
    t === "walk" && !bbSeparate
      ? { target_code: t, can_auto_judge: false, reason_code: "league_not_recorded" }
      : { target_code: t, can_auto_judge: true, reason_code: null },
  );
}

export function milestone(code: string, partial: Partial<MilestoneProgress> = {}): MilestoneProgress {
  const target = code === "season_hits_20" ? 20 : code === "season_games_10" ? 10 : 1;
  return {
    code, current: 0, target, remaining: target, achieved: false, game_id: null, game_date: null,
    observable: true, reason_code: null, ...partial,
  };
}

/** 試辦預設下的四個里程碑：安打、出賽可觀測，三振（投手核心沒開時）未記錄。 */
export function defaultMilestones(): MilestoneProgress[] {
  return [
    milestone("season_first_hit"),
    milestone("season_hits_20"),
    milestone("season_first_so", { current: null, remaining: null, observable: false, reason_code: "league_not_recorded" }),
    milestone("season_games_10"),
  ];
}

export type FakeSummary =
  | { kind: "ready"; body: SeasonSummary }
  | { kind: "pending"; retry?: number }
  | { kind: "error"; status: number; code: string };

export interface FakeChallenge {
  personal_goal_only: boolean;
  personal_goal_reason: string | null;
  current: ChallengeCurrent | null;
  available_targets: TargetAvailability[];
  recent_results: ChallengeHistoryItem[];
  /** 不給（undefined）時回應不帶 last_result 欄位，模擬補充欄位上線前。 */
  last_result?: ChallengeHistoryItem | null;
}

/** 和後端一樣：比賽日期新的在前，同日比 game_id。 */
function byGameDesc(a: CardDetail, b: CardDetail): number {
  return b.game_date.localeCompare(a.game_date) || b.game_id - a.game_id;
}

function toSummary(card: CardDetail): CardSummary {
  // eslint-disable-next-line @typescript-eslint/no-unused-vars
  const { stats, attributes, params_version, ...rest } = card;
  return {
    ...rest,
    attribute_changes: attributes
      .filter((a) => /[1-9]/.test(a.delta))
      .map(({ code, before, delta, after }) => ({ code, before, delta, after })),
  };
}

export class FakeLifeServer {
  calls: FakeCall[] = [];
  state: State | null = null;
  options: Required<FakeOptions>;
  /** 下一個請求要怎麼失敗（測試用）：網路錯誤，或指定的回應。用一次就清掉。 */
  failNext: { match: (call: FakeCall) => boolean; kind: "network" | "after-commit-network" | Response }[] = [];
  /** 賽後卡（game_id → 完整內容）。待結算、修訂中的卡片 attributes 為空。 */
  cards = new Map<number, CardDetail>();
  /** 已定稿但還沒建卡的比賽：PATCH 回 409 card_not_ready。 */
  cardsNotBuilt = new Set<number>();
  /** 角色現值；沒給就用初始值加上已完成卡片的 after 推出來。 */
  stateOverride: CharacterState | null = null;
  /** 挑戰（GET 回這份；PUT 會改 current 並把舊的 current 移到 recent_results）。 */
  challenge: FakeChallenge = {
    personal_goal_only: true,
    personal_goal_reason: "unreliable_game_time",
    current: null,
    available_targets: pilotTargets(),
    recent_results: [],
  };
  /** 有沒有在回應帶 waiting_game（模擬補充欄位上線前後）。 */
  waitingGame: WaitingGame | null | undefined = undefined;
  badges: BadgeItem[] = [];
  milestones: MilestoneProgress[] = defaultMilestones();
  /** /me 的 next_milestone；undefined 時不帶這個欄位（模擬舊後端）。 */
  nextMilestone: MilestoneProgress | null | undefined = null;
  /** BL14b：GET /life/characters。null 時由目前的角色產生一筆（本季、未封季）。 */
  history: CharacterHistoryItem[] | null = null;
  /** BL14b：GET /life/characters/{id}/summary。沒有設定的角色回 409 season_not_closed。
   * 陣列時每次讀取取出第一個（最後一個保留），用來模擬「產生中 → 已產生」。 */
  summaries = new Map<number, FakeSummary | FakeSummary[]>();
  /** 收過的挑戰 Idempotency-Key → 當時的目標與回應。 */
  challengeKeys = new Map<string, { target: string | null; result: PutChallengeResult }>();
  private nextChoiceId = 100;
  private clock = Date.parse("2026-12-19T08:00:00Z");
  private diceQueue: number[][];

  constructor(options: FakeOptions = {}) {
    this.options = {
      enabled: options.enabled ?? true,
      bound: options.bound ?? true,
      canCreate: options.canCreate ?? true,
      dice: options.dice ?? [[6, 4, 3, 2, 1], [5, 5, 5, 5, 5]],
      capabilities: options.capabilities ?? DEFAULT_CAPS,
      playerId: options.playerId ?? 7,
    };
    this.diceQueue = [...this.options.dice];
  }

  /** 直接放一份草稿（模擬另一台裝置已經做到一半）。 */
  seed(partial: Partial<State>): void {
    this.state = {
      id: 12,
      status: "draft",
      version: 1,
      origin: "city",
      lineage: "batter",
      rolls: [],
      rerollKey: null,
      allocation: [],
      initial: null,
      activatedAt: null,
      ...partial,
    };
    // 已經擲過的組數，從待抽的骰子裡拿掉，下一次才會抽到下一組。
    this.diceQueue = this.options.dice.slice(this.state.rolls.length);
  }

  private preview(s: State): Record<Attr, number> {
    const bonus = (shared.origins as Record<string, Partial<Record<Attr, number>>>)[s.origin] ?? {};
    const dice = s.rolls[s.rolls.length - 1] ?? [];
    const out = {} as Record<Attr, number>;
    for (const a of ORDER) {
      const fromDice = s.allocation.filter((p) => p.attribute === a).reduce((t, p) => t + dice[p.die - 1], 0);
      out[a] = shared.base_value + (bonus[a] ?? 0) + fromDice;
    }
    return out;
  }

  private diceTotals(s: State): Record<Attr, number> {
    const dice = s.rolls[s.rolls.length - 1] ?? [];
    return Object.fromEntries(
      ORDER.map((a) => [a, s.allocation.filter((p) => p.attribute === a).reduce((t, p) => t + dice[p.die - 1], 0)]),
    ) as Record<Attr, number>;
  }

  character(): unknown {
    const s = this.state;
    if (!s) return null;
    const total = (v: Record<Attr, number>) => ORDER.reduce((t, a) => t + v[a], 0);
    const top = (v: Record<Attr, number>) =>
      [...ORDER].sort((a, b) => v[b] - v[a] || ORDER.indexOf(a) - ORDER.indexOf(b)).slice(0, 2);
    const preview = this.preview(s);
    const dice = s.rolls[s.rolls.length - 1] ?? null;
    return {
      id: s.id,
      status: s.status,
      version: s.version,
      origin_code: s.origin,
      lineage_code: s.lineage,
      initial_attributes: s.initial,
      activated_at: s.activatedAt,
      hidden: false,
      paused: false,
      draft:
        s.status === "draft"
          ? {
              origin_code: s.origin,
              lineage_code: s.lineage,
              locked: s.rolls.length > 0,
              dice,
              rerolls_remaining: shared.max_roll_sets - Math.max(s.rolls.length, 1),
              allocation: [...s.allocation].sort((a, b) => a.die - b.die),
              dice_totals: this.diceTotals(s),
              preview,
              total: total(preview),
              can_confirm: dice !== null && s.allocation.length === dice.length,
            }
          : null,
      total: s.initial ? total(s.initial) : null,
      top_attributes: s.initial ? top(s.initial) : null,
    };
  }

  private meChallenge(c: ChallengeCurrent) {
    const { choice_id, target_code, status, reason_code, selected_at } = c;
    return {
      choice_id, target_code, status, reason_code, selected_at,
      ...(this.waitingGame === undefined ? {} : { waiting_game: status === "waiting_previous" ? this.waitingGame : null }),
    };
  }

  private challengeOut(s: State): unknown {
    const draft = s.status === "draft";
    const current = draft || s.status === "archived" ? null : this.challenge.current;
    return {
      character_id: s.id,
      character_status: s.status,
      personal_goal_only: this.challenge.personal_goal_only,
      personal_goal_reason: this.challenge.personal_goal_reason,
      current: current
        ? {
            ...current,
            ...(this.waitingGame === undefined
              ? {}
              : { waiting_game: current.status === "waiting_previous" ? this.waitingGame : null }),
          }
        : null,
      available_targets: this.challenge.available_targets,
      recent_results: draft ? [] : this.challenge.recent_results,
      ...(this.challenge.last_result === undefined ? {} : { last_result: draft ? null : this.challenge.last_result }),
    };
  }

  private handleChallenge(method: string, s: State, body: RequestBody, headers: Record<string, string>): Response {
    if (method === "GET") return json(200, this.challengeOut(s));
    if (method !== "PUT") return json(405, { detail: "method not allowed" });
    const key = headers["idempotency-key"];
    if (!key) return json(422, { detail: "必須帶 Idempotency-Key", code: "idempotency_key_required" });
    if (key.length > 128) return json(422, { detail: "Idempotency-Key 太長", code: "invalid_idempotency_key" });
    const target = body.target_code ?? null;
    if (target !== null && !TARGETS.includes(target)) return json(422, { detail: "target_code 不正確" });
    const seen = this.challengeKeys.get(key);
    if (seen) {
      if (seen.target !== target) return json(409, { detail: "同一個 Idempotency-Key 送了不同內容", code: "idempotency_conflict" });
      return json(200, seen.result);
    }
    if (s.status === "draft") return json(409, { detail: "角色尚未確認", code: "character_not_active" });
    if (s.status === "archived") return json(409, { detail: "角色已封存", code: "character_archived" });
    this.clock += 60_000;
    const at = new Date(this.clock).toISOString().replace(".000Z", "Z");
    const choiceId = (this.nextChoiceId += 1);
    const old = this.challenge.current;
    if (old) {
      this.challenge.recent_results.unshift({
        choice_id: old.choice_id, target_code: old.target_code, status: "superseded",
        reason_code: target === null ? "skipped_by_player" : "replaced_by_new_choice",
        selected_at: old.selected_at, game_id: null, game_date: null,
      });
    }
    const status = target === null ? "superseded" : this.challenge.personal_goal_only ? "personal_goal_only" : "selected";
    const reason = target === null ? "skipped" : this.challenge.personal_goal_only ? this.challenge.personal_goal_reason : null;
    const result: PutChallengeResult = {
      choice_id: choiceId, target_code: target, status, reason_code: reason, selected_at: at, effective_after: at,
    };
    if (target === null) {
      this.challenge.current = null;
      this.challenge.recent_results.unshift({
        choice_id: choiceId, target_code: null, status, reason_code: reason, selected_at: at, game_id: null, game_date: null,
      });
    } else {
      this.challenge.current = {
        choice_id: choiceId, target_code: target, status, reason_code: reason, selected_at: at, effective_after: at, game_id: null,
      };
    }
    this.challengeKeys.set(key, { target, result });
    return json(200, result);
  }

  private me(): unknown {
    const s = this.state;
    if (!this.options.bound) {
      return { enabled: true, binding: { state: "unbound", message: "尚未連結球員，請聯絡聯盟管理員" } };
    }
    return {
      enabled: true,
      binding: { state: "bound" },
      player: { id: this.options.playerId, name: "測試球員甲", team_name: "晨光測試隊", can_create: this.options.canCreate },
      season: { id: 3, name: "2026 合成季", year: 2026 },
      character: this.character(),
      capabilities: this.options.capabilities,
      latest_card: this.latestCard(),
      unread_count: [...this.cards.values()].filter((c) => c.state === "ready" && !c.seen).length,
      active_challenge: s?.status === "active" && this.challenge.current ? this.meChallenge(this.challenge.current) : null,
      ...(this.nextMilestone === undefined ? {} : { next_milestone: s?.status === "active" ? this.nextMilestone : null }),
    };
  }

  putCard(card: CardDetail): void {
    this.cards.set(card.game_id, card);
  }

  private latestCard(): CardSummary | null {
    const ready = [...this.cards.values()].filter((c) => c.state === "ready").sort(byGameDesc);
    return ready.length ? toSummary(ready[0]) : null;
  }

  private characterState(s: State): CharacterState {
    if (this.stateOverride) return this.stateOverride;
    if (!s.initial) {
      return {
        character_id: s.id, status: s.status, initial_attributes: null, current_attributes: null,
        season_peaks: null, settled_games_count: 0, last_settled_at: null,
      };
    }
    const initial = Object.fromEntries(ORDER.map((a) => [a, s.initial![a].toFixed(2)])) as Record<Attr, string>;
    const current = { ...initial };
    const peaks = { ...initial };
    const settled = [...this.cards.values()]
      .filter((c) => c.state === "ready" && c.counts_for_growth)
      .sort((a, b) => -byGameDesc(a, b));
    for (const card of settled) {
      for (const a of card.attributes) {
        current[a.code] = a.after;
        if (Number(a.after) > Number(peaks[a.code])) peaks[a.code] = a.after;
      }
    }
    return {
      character_id: s.id, status: s.status, initial_attributes: initial, current_attributes: current,
      season_peaks: peaks, settled_games_count: settled.length,
      last_settled_at: settled.length ? "2026-12-19T06:00:00Z" : null,
    };
  }

  private handleCards(method: string, url: URL, rest: string, body: RequestBody): Response {
    const s = this.state!;
    if (rest === "/state" && method === "GET") return json(200, this.characterState(s));
    if (s.status === "draft") {
      if (rest === "/games" && method === "GET") return json(200, { items: [], next_cursor: null, has_more: false });
      return json(404, NOT_FOUND);
    }
    if (rest === "/games" && method === "GET") {
      const limit = Number(url.searchParams.get("limit") ?? 20);
      if (!(limit >= 1 && limit <= 50)) return json(422, { detail: "limit out of range" });
      const cursor = url.searchParams.get("cursor");
      let offset = 0;
      if (cursor !== null) {
        const m = cursor.match(/^c(\d+)$/);
        if (!m) return json(422, { detail: "cursor 無法解析", code: "invalid_cursor" });
        offset = Number(m[1]);
      }
      const pinned = url.searchParams.get("pinned");
      const all = [...this.cards.values()]
        .filter((c) => pinned === null || c.pinned === (pinned === "true"))
        .sort(byGameDesc);
      const items = all.slice(offset, offset + limit).map(toSummary);
      const hasMore = offset + limit < all.length;
      return json(200, { items, next_cursor: hasMore ? `c${offset + limit}` : null, has_more: hasMore });
    }
    const m = rest.match(/^\/games\/(\d+)$/);
    if (!m) return json(404, NOT_FOUND);
    const gameId = Number(m[1]);
    const card = this.cards.get(gameId);
    if (!card) return json(404, NOT_FOUND);
    if (method === "GET") {
      if (card.state === "pending" || card.state === "revising") {
        const retry = card.retry_after_seconds ?? (card.state === "revising" ? 10 : 5);
        return json(202, { ...card, attributes: [], retry_after_seconds: retry }, { "Retry-After": String(retry) });
      }
      return json(200, card);
    }
    if (method === "PATCH") {
      if (body.pinned === undefined && body.seen === undefined) return json(422, { detail: "must provide pinned or seen" });
      if (this.cardsNotBuilt.has(gameId)) return json(409, { detail: "卡片尚未建立", code: "card_not_ready" });
      if (body.pinned !== undefined) card.pinned = body.pinned;
      if (body.seen !== undefined) {
        card.seen = body.seen;
        card.seen_at = body.seen ? (card.seen_at ?? "2026-12-19T07:00:00Z") : null;
      }
      return json(200, {
        game_id: gameId, pinned: card.pinned, seen: card.seen, seen_at: card.seen_at,
        state: card.state, data_version: card.data_version,
      });
    }
    return json(405, { detail: "method not allowed" });
  }

  private historyItems(): CharacterHistoryItem[] {
    if (this.history) return this.history;
    const s = this.state;
    if (!s) return [];
    return [
      {
        character_id: s.id, season_id: 3, season_name: "2026 合成季", season_year: 2026, is_current_season: true,
        status: s.status, is_confirmed: s.activatedAt !== null, origin_code: s.origin as OriginCode,
        lineage_code: s.lineage as LineageCode, activated_at: s.activatedAt, season_closed: false,
        season_closed_at: null, has_summary: false, summary_version: null, summary_generated_at: null,
      },
    ];
  }

  private handleSummary(characterId: number): Response {
    const item = this.historyItems().find((i) => i.character_id === characterId);
    if (!item) return json(404, NOT_FOUND);
    const entry = this.summaries.get(characterId);
    const next = Array.isArray(entry) ? (entry.length > 1 ? entry.shift()! : entry[0]) : entry;
    if (!next) return json(409, { detail: "本賽季尚未封季", code: "season_not_closed" });
    if (next.kind === "error") return json(next.status, { detail: "error", code: next.code });
    if (next.kind === "pending") {
      return json(
        202,
        {
          character_id: characterId, season_id: item.season_id, season_name: item.season_name,
          season_year: item.season_year, status: "pending", retry_after_seconds: next.retry ?? 5,
        },
        { "Retry-After": String(next.retry ?? 5) },
      );
    }
    return json(200, next.body);
  }

  private conflict(code: string, detail: string): Response {
    return json(409, { detail, code, character: this.character() });
  }

  /** vi.stubGlobal("fetch", server.fetch) */
  fetch = async (input: RequestInfo | URL, init: RequestInit = {}): Promise<Response> => {
    const url = new URL(typeof input === "string" ? input : input instanceof URL ? input.href : input.url);
    const path = url.pathname.replace(/^\/api\/v1/, "");
    const method = (init.method ?? "GET").toUpperCase();
    const headers: Record<string, string> = {};
    new Headers(init.headers).forEach((v, k) => (headers[k.toLowerCase()] = v));
    const body = typeof init.body === "string" ? JSON.parse(init.body) : undefined;
    const call: FakeCall = { method, path, search: url.search, body, headers };
    this.calls.push(call);

    const failure = this.failNext.findIndex((f) => f.match(call));
    let dropResponse = false;
    if (failure >= 0) {
      const [f] = this.failNext.splice(failure, 1);
      if (f.kind === "network") throw new TypeError("Failed to fetch");
      if (f.kind === "after-commit-network") dropResponse = true;
      else return f.kind;
    }
    const response = this.handle(method, path, body, headers, url);
    if (dropResponse) throw new TypeError("Failed to fetch");
    return response;
  };

  private handle(
    method: string,
    path: string,
    rawBody: unknown,
    headers: Record<string, string>,
    url: URL,
  ): Response {
    const body = (rawBody ?? {}) as RequestBody;
    if (path === "/me") {
      return json(200, {
        id: 1, email: "player@life.test", display_name: "測試球員甲", role: "user",
        league_id: 1, league_name: "晨光測試聯盟", status: "active", memberships: [],
      });
    }
    if (!path.startsWith("/life")) return json(404, { detail: "not found" });
    if (this.options.enabled === "404") return json(404, { detail: "not found", code: "not_found" });
    if (path === "/life/me" && method === "GET") {
      return json(200, this.options.enabled ? this.me() : { enabled: false });
    }
    // 聯盟開關關閉：/me 以外的路由一律 404（和後端的 life_league_id 依賴相同）。
    if (!this.options.enabled) return json(404, NOT_FOUND);
    const s = this.state;
    if (path === "/life/characters" && method === "POST") {
      if (!this.options.canCreate) return json(403, { detail: "球員或所屬球隊不是在隊狀態，不能建立或繼續創角", code: "player_inactive" });
      if (!s) {
        this.seed({ origin: body.origin_code!, lineage: body.lineage_code! });
        return json(201, this.character());
      }
      if (s.status !== "draft") return this.conflict("character_locked", "角色已確認，本季不可再更改");
      if (s.origin === body.origin_code && s.lineage === body.lineage_code) return json(200, this.character());
      if (s.rolls.length > 0) return this.conflict("origin_locked", "已經擲骰，出身與流派已鎖定");
      s.origin = body.origin_code!;
      s.lineage = body.lineage_code!;
      s.version += 1;
      return json(200, this.character());
    }
    if (path === "/life/characters" && method === "GET") return json(200, { items: this.historyItems() });
    const summaryMatch = path.match(/^\/life\/characters\/(\d+)\/summary$/);
    if (summaryMatch && method === "GET") return this.handleSummary(Number(summaryMatch[1]));
    const owned = path.match(/^\/life\/characters\/(\d+)(\/.*)$/);
    if (!owned || !s || Number(owned[1]) !== s.id) return json(404, NOT_FOUND);
    if (owned[2] === "/state" || owned[2].startsWith("/games")) return this.handleCards(method, url, owned[2], body);
    if (owned[2] === "/challenge") return this.handleChallenge(method, s, body, headers);
    if (owned[2] === "/badges" && method === "GET") {
      const active = s.status !== "draft";
      return json(200, {
        character_id: s.id, character_status: s.status,
        badges: active ? this.badges : [], milestones: active ? this.milestones : [],
      });
    }
    const match = path.match(/^\/life\/characters\/(\d+)\/(rolls|allocation|confirm)$/);
    if (!match) return json(404, NOT_FOUND);
    const action = match[2];
    // 和後端一樣：擲骰、配點、確認也檢查球員與球隊是否在隊、有沒有目前賽季。
    if (s.status === "draft" && !this.options.canCreate) {
      return json(403, { detail: "球員或所屬球隊不是在隊狀態，不能建立或繼續創角", code: "player_inactive" });
    }

    if (action === "rolls") {
      const key = headers["idempotency-key"];
      if (body.reroll && !key) return json(422, { detail: "重擲必須帶 Idempotency-Key 標頭", code: "idempotency_key_required" });
      if (s.status !== "draft") return this.conflict("character_locked", "角色已確認，本季不可再更改");
      if (!body.reroll) {
        if (s.rolls.length > 0) return json(200, this.character());
      } else {
        if (s.rolls.length === 0) return json(422, { detail: "還沒有第一組骰子，不能重擲", code: "not_rolled" });
        if (s.rolls.length >= shared.max_roll_sets) {
          if (s.rerollKey === key) return json(200, this.character());
          return this.conflict("reroll_used", "重擲機會已經用完");
        }
      }
      if (body.version !== s.version) return this.conflict("version_conflict", "草稿已在其他地方更新，請重新讀取後再操作");
      s.rolls.push(this.diceQueue.shift() ?? [1, 1, 1, 1, 1]);
      if (body.reroll) {
        s.rerollKey = key;
        s.allocation = [];
      }
      s.version += 1;
      return json(200, this.character());
    }

    if (action === "allocation") {
      if (s.status !== "draft") return this.conflict("character_locked", "角色已確認，本季不可再更改");
      if (s.rolls.length === 0) return json(422, { detail: "還沒有擲骰，不能配點", code: "not_rolled" });
      const requested = [...(body.allocation ?? [])].sort((a, b) => a.die - b.die);
      const current = [...s.allocation].sort((a, b) => a.die - b.die);
      if (JSON.stringify(requested) === JSON.stringify(current)) return json(200, this.character());
      if (body.version !== s.version) return this.conflict("version_conflict", "草稿已在其他地方更新，請重新讀取後再操作");
      const dice = s.rolls[s.rolls.length - 1];
      const sums: Partial<Record<Attr, number>> = {};
      for (const p of requested) sums[p.attribute] = (sums[p.attribute] ?? 0) + dice[p.die - 1];
      for (const a of ORDER) {
        if ((sums[a] ?? 0) > shared.max_dice_per_attribute) {
          return json(422, {
            detail: `${a} 由骰子得到的點數合計 ${sums[a]}，超過單項上限 ${shared.max_dice_per_attribute}；請把骰子移到其他屬性`,
            code: "attribute_dice_cap",
          });
        }
      }
      s.allocation = requested;
      s.version += 1;
      return json(200, this.character());
    }

    // confirm
    const confirmOut = () => ({
      character: this.character(),
      initial_attributes: s.initial,
      total: ORDER.reduce((t, a) => t + s.initial![a], 0),
      top_attributes: (this.character() as { top_attributes: Attr[] }).top_attributes,
      activated_at: s.activatedAt,
      locked_for_season: true,
    });
    if (s.status === "active") return json(200, confirmOut());
    if (body.version !== s.version) return this.conflict("version_conflict", "草稿已在其他地方更新，請重新讀取後再操作");
    const dice = s.rolls[s.rolls.length - 1];
    if (!dice || s.allocation.length !== dice.length) {
      return json(422, { detail: "五顆骰子都配完才能確認", code: "allocation_incomplete" });
    }
    s.initial = this.preview(s);
    s.status = "active";
    s.activatedAt = "2026-12-19T04:30:00Z";
    s.version += 1;
    return json(200, confirmOut());
  }
}
