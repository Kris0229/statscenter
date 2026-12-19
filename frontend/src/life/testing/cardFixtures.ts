// 測試與截圖用的合成賽後卡（BL11b）。數值照 handoff/bl11a/README.md 的範例：
// 城市＋打者世家（初始 266），2 安 1 犧牲觸擊，CON 42.00 → 45.51（0.39 + 2.08 + 1.04）。
// 改判成 1 安後 CON 變 44.47（0.39 + 1.04 + 1.04）。全部是合成資料。
import type { AttributeCode, CardAttributeChange, CardDetail, CardEventSource } from "@/api/life";

export const SPEC_INITIAL: Record<AttributeCode, string> = {
  POW: "34.00", CON: "42.00", EYE: "37.00", SPD: "32.00", DEF: "30.00", ARM: "30.00", CTL: "30.00", STA: "31.00",
};

function ev(code: string, count: number, base: string, contribution: string): CardEventSource {
  return { code, count, base_value: base, contribution };
}

function attr(
  code: AttributeCode,
  before: string,
  delta: string,
  after: string,
  events: CardEventSource[],
  skipped: string[] = [],
  extra: Partial<CardAttributeChange> = {},
): CardAttributeChange {
  return {
    code, before, delta, after, season_peak: after, observable: true, events,
    skipped_events: skipped.map((c) => ({ code: c, reason: "league_not_recorded" })),
    consistency_mult: "1.0", lineage_weight: "1.0", diminishing_mult: "1.0",
    was_capped: false, was_floored: false, absence_adjustment_applied: false, ...extra,
  };
}

/** 試辦預設能力下後端列入 stats.not_recorded 的欄位（handoff/bl11a/README.md §3）。 */
export const PILOT_DEFAULT_NOT_RECORDED = [
  "batting.bb", "batting.hp", "batting.b2", "batting.b3", "batting.hr", "batting.rbi",
  "batting.sb", "batting.cs", "batting.sh", "batting.sf", "batting.e", "batting.position_codes",
  "pitching.bf", "pitching.h", "pitching.bb", "pitching.hp", "is_mvp",
  "batting.r", "pitching.hr", "pitching.r", "pitching.er",
];

/** 規格算例的聯盟另外把犧牲打設為 complete（算例用到犧牲觸擊），其餘維持試辦預設。 */
const NOT_RECORDED = PILOT_DEFAULT_NOT_RECORDED.filter((f) => f !== "batting.sh" && f !== "batting.sf");

const ZERO_BATTING = {
  pa: 0, ab: 0, h: 0, b2: 0, b3: 0, hr: 0, r: 0, rbi: 0, bb: 0, hp: 0, so: 0, sb: 0, cs: 0, sh: 0, sf: 0, e: 0,
  position_codes: [] as string[],
  bb_hp: 0 as number | null,
};
const ZERO_PITCHING = { outs: 0, bf: 0, h: 0, hr: 0, bb: 0, hp: 0, so: 0, r: 0, er: 0 };

function base(gameId: number, date: string, overrides: Partial<CardDetail> = {}): CardDetail {
  return {
    game_id: gameId,
    game_code: `SYN-${gameId}`,
    game_date: date,
    team: { id: 1, name: "晨光測試隊" },
    opponent: { id: 2, name: "黃昏測試隊" },
    score: { home_runs: 1, away_runs: 3, team_runs: 1, opponent_runs: 3, has_innings: true, is_tie: false, team_result: "loss" },
    state: "ready",
    data_version: 1,
    counts_for_growth: true,
    skip_growth_reason: null,
    stats: {
      appearance_status: "appeared", is_two_way: false, is_mvp: false,
      batting: { ...ZERO_BATTING }, pitching: { ...ZERO_PITCHING }, not_recorded: [...NOT_RECORDED],
    },
    attributes: [],
    pinned: false,
    seen: false,
    seen_at: null,
    ruleset: "R1",
    params_version: "r1.v1",
    retry_after_seconds: null,
    badges: [],
    challenge: null,
    ...overrides,
  };
}

/** README 的規格算例：CON 42.00 → 45.51（+3.51）。 */
export function specExampleCard(gameId = 24, date = "2026-04-05"): CardDetail {
  const card = base(gameId, date);
  card.stats!.batting = { ...ZERO_BATTING, pa: 4, ab: 3, h: 2, sh: 1, r: 1 };
  card.attributes = [
    attr("POW", "34.00", "0.39", "34.39", [ev("appearance", 1, "0.30", "0.39")], ["extra_base_hit"]),
    attr("CON", "42.00", "3.51", "45.51", [
      ev("appearance", 1, "0.30", "0.39"), ev("hit", 2, "1.60", "2.08"), ev("sacrifice", 1, "0.80", "1.04"),
    ], [], { lineage_weight: "1.3" }),
    attr("EYE", "37.00", "0.39", "37.39", [ev("appearance", 1, "0.30", "0.39")]),
    attr("SPD", "32.00", "0.30", "32.30", [ev("appearance", 1, "0.30", "0.30")], ["stolen_base"]),
    attr("DEF", "30.00", "0.30", "30.30", [ev("appearance", 1, "0.30", "0.30")], ["fielding_zero_error"]),
    attr("ARM", "30.00", "0.24", "30.24", [ev("appearance", 1, "0.30", "0.24")]),
    attr("CTL", "30.00", "0.24", "30.24", [ev("appearance", 1, "0.30", "0.24")]),
    attr("STA", "31.00", "1.52", "32.52", [ev("appearance", 1, "0.40", "0.48"), ev("sacrifice", 1, "0.80", "1.04")]),
  ];
  return card;
}

/** 同一場改判成 1 安：CON 變 44.47（0.39 + 1.04 + 1.04），資料版本 +1。置頂、已讀由伺服器保留。 */
export function rejudgedSpecCard(previous: CardDetail): CardDetail {
  const card = specExampleCard(previous.game_id, previous.game_date);
  card.data_version = previous.data_version + 1;
  card.stats!.batting = { ...card.stats!.batting, h: 1 };
  card.attributes = card.attributes.map((a) =>
    a.code === "CON"
      ? attr("CON", "42.00", "2.47", "44.47", [
          ev("appearance", 1, "0.30", "0.39"), ev("hit", 1, "0.80", "1.04"), ev("sacrifice", 1, "0.80", "1.04"),
        ], [], { lineage_weight: "1.3" })
      : a,
  );
  card.pinned = previous.pinned;
  card.seen = previous.seen;
  card.seen_at = previous.seen_at;
  return card;
}

/** 投打兼任：同一張卡上有打擊與投球。 */
export function twoWayCard(gameId: number, date: string): CardDetail {
  const card = base(gameId, date, {
    score: { home_runs: 5, away_runs: 2, team_runs: 5, opponent_runs: 2, has_innings: true, is_tie: false, team_result: "win" },
  });
  card.stats!.is_two_way = true;
  card.stats!.batting = { ...ZERO_BATTING, pa: 4, ab: 3, h: 1, r: 1, bb: 1, bb_hp: 1 };
  card.stats!.pitching = { ...ZERO_PITCHING, outs: 7, h: 2, so: 3, r: 1, er: 1 };
  card.attributes = [
    attr("CON", "45.51", "0.80", "46.31", [ev("appearance", 1, "0.30", "0.39"), ev("hit", 1, "0.80", "0.41")]),
    attr("ARM", "30.24", "0.90", "31.14", [ev("pitching_outs", 7, "0.70", "0.60"), ev("team_win", 1, "0.30", "0.30")]),
  ];
  return card;
}

/** 缺賽調整（狀態調整期）：唯一會出現負增量的情形。 */
export function absenceCard(gameId: number, date: string): CardDetail {
  const card = base(gameId, date, {
    score: { home_runs: 4, away_runs: 4, team_runs: 4, opponent_runs: 4, has_innings: true, is_tie: true, team_result: "tie" },
  });
  card.stats!.appearance_status = "absent_verified";
  card.attributes = [
    attr("SPD", "32.30", "-0.30", "32.00", [ev("absence_adjustment", 1, "-0.30", "-0.30")], [], {
      absence_adjustment_applied: true, season_peak: "32.30",
    }),
  ];
  return card;
}

export function beforeActivationCard(gameId: number, date: string): CardDetail {
  return base(gameId, date, { counts_for_growth: false, skip_growth_reason: "before_activation" });
}

export function cancelledCard(gameId: number, date: string): CardDetail {
  return base(gameId, date, { state: "cancelled", counts_for_growth: false, skip_growth_reason: "game_void" });
}

export function needsReviewCard(gameId: number, date: string): CardDetail {
  return base(gameId, date, { state: "needs_review" });
}

/** 待結算：成績已定稿，角色更新中（單張回 202）。 */
export function pendingCard(card: CardDetail, retryAfter = 5): CardDetail {
  return { ...card, state: "pending", attributes: [], retry_after_seconds: retryAfter };
}

export function revisingCard(card: CardDetail, retryAfter = 10): CardDetail {
  return {
    ...card, state: "revising", attributes: [], skip_growth_reason: "game_reopened", retry_after_seconds: retryAfter,
  };
}

/** BL13b：改判成 1 安後的卡片，帶上修訂說明（上一版 CON 45.51 → 目前 44.47，差額 -1.04；安打 2 → 1）。 */
export function revisedSpecCard(previous: CardDetail, revisedAt = "2026-04-06T02:15:00Z"): CardDetail {
  const card = rejudgedSpecCard(previous);
  const prevAfter = Object.fromEntries(previous.attributes.map((a) => [a.code, a.after]));
  const diffs = Object.fromEntries(previous.attributes.map((a) => [a.code, a.code === "CON" ? "-1.04" : "0.00"]));
  card.ruleset_version = 1;
  card.revised = true;
  card.revised_at = revisedAt;
  card.revision = {
    revised_at: revisedAt,
    reason: "game_revised",
    previous_data_version: previous.data_version,
    previous_after_attrs: prevAfter,
    after_diffs: diffs,
    previous_stats: previous.stats ? structuredClone(previous.stats) : null,
  };
  return card;
}

/** BL13b：作廢的卡片帶上修訂說明：上一版的成長全部移除（差額是負的）。 */
export function voidedCard(previous: CardDetail, revisedAt = "2026-04-07T01:00:00Z"): CardDetail {
  const card = cancelledCard(previous.game_id, previous.game_date);
  card.stats = null;
  card.pinned = previous.pinned;
  card.revised = true;
  card.revised_at = revisedAt;
  card.revision = {
    revised_at: revisedAt,
    reason: "game_void",
    previous_data_version: previous.data_version,
    previous_after_attrs: Object.fromEntries(previous.attributes.map((a) => [a.code, a.after])),
    after_diffs: Object.fromEntries(previous.attributes.map((a) => [a.code, `-${a.delta}`])),
    previous_stats: previous.stats ? structuredClone(previous.stats) : null,
  };
  return card;
}

/** 第 n 場的普通打擊卡（h 支安打）。 */
export function battingCard(gameId: number, date: string, hits: number, overrides: Partial<CardDetail> = {}): CardDetail {
  const card = base(gameId, date, overrides);
  card.stats!.batting = { ...ZERO_BATTING, pa: 4, ab: 4, h: hits };
  card.attributes = [
    attr("CON", "42.00", "0.39", "42.39", [ev("appearance", 1, "0.30", "0.39")]),
  ];
  return card;
}
