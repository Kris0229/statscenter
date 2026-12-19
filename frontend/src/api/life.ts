// 野球人生 /api/v1/life（BL05、BL06；handoff/bl06/README.md）。
// 這些回應都是本人的私人資料：伺服器回 Cache-Control: private, no-store，
// sw.js 也不快取 /api/v1/life/。前端記憶體裡的資料放在 react-query 的
// LIFE_QUERY_KEY 底下，登出、換帳號、切換聯盟時整批清掉（src/life/lifeCache.ts）。
import { ApiError, apiFetch } from "./client";

export type AttributeCode = "POW" | "CON" | "EYE" | "SPD" | "DEF" | "ARM" | "CTL" | "STA";
export type OriginCode = "harbor" | "mountain" | "city" | "campus" | "town";
export type LineageCode = "pitcher" | "batter" | "fielder" | "rookie" | "two_way";

export interface LifeDraftPlacement {
  die: number; // 目前這組骰子的第幾顆，1–5
  attribute: AttributeCode;
}

export interface LifeDraft {
  origin_code: OriginCode | null;
  lineage_code: LineageCode | null;
  locked: boolean;
  dice: number[] | null;
  rerolls_remaining: number;
  allocation: LifeDraftPlacement[];
  dice_totals: Record<AttributeCode, number>;
  preview: Record<AttributeCode, number>;
  total: number;
  can_confirm: boolean;
}

export interface LifeCharacter {
  id: number;
  status: string; // draft | active | archived
  version: number;
  origin_code: OriginCode | null;
  lineage_code: LineageCode | null;
  initial_attributes: Record<AttributeCode, number> | null;
  activated_at: string | null;
  hidden: boolean;
  paused: boolean;
  draft: LifeDraft | null;
  total: number | null;
  top_attributes: AttributeCode[] | null;
}

export interface LifeMeDisabled {
  enabled: false;
}

export interface LifeMeUnbound {
  enabled: true;
  binding: { state: "unbound"; message: string };
}

export interface LifeMeBound {
  enabled: true;
  binding: { state: "bound" };
  player: { id: number; name: string; team_name: string | null; can_create: boolean };
  season: { id: number; name: string; year: number } | null;
  character: LifeCharacter | null;
  capabilities: Record<string, string>;
  latest_card: CardSummary | null;
  unread_count: number;
  /** BL13a：目前進行中的挑戰；草稿、封存、沒有進行中挑戰或已略過時為 null。 */
  active_challenge?: MeChallengeSummary | null;
  /** BL13a：最接近達成、可觀測的未完成里程碑；全部完成、都不可觀測時也是 null。 */
  next_milestone?: MilestoneProgress | null;
}

export type LifeMe = LifeMeDisabled | LifeMeUnbound | LifeMeBound;

export interface LifeConfirmResult {
  character: LifeCharacter;
  initial_attributes: Record<AttributeCode, number>;
  total: number;
  top_attributes: AttributeCode[];
  activated_at: string;
  locked_for_season: boolean;
}

const CHARS = "/life/characters";

/** GET /life/me. 功能沒開（全域開關或路由不存在）時伺服器回 404：當成「未開啟」，不是錯誤。 */
export async function fetchLifeMe(): Promise<LifeMe> {
  try {
    return await apiFetch<LifeMe>("/life/me");
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) return { enabled: false };
    throw err;
  }
}

export function createLifeCharacter(origin_code: OriginCode, lineage_code: LineageCode): Promise<LifeCharacter> {
  return apiFetch<LifeCharacter>(CHARS, {
    method: "POST",
    body: JSON.stringify({ origin_code, lineage_code }),
  });
}

/** 第一擲（reroll=false）可以直接重送，伺服器不會再抽。重擲一定要帶 Idempotency-Key，
 * 網路失敗後重試要用同一個鍵（見 src/life/rerollKey.ts）。 */
export function rollLifeDice(
  characterId: number,
  version: number,
  reroll: false | { idempotencyKey: string },
): Promise<LifeCharacter> {
  return apiFetch<LifeCharacter>(`${CHARS}/${characterId}/rolls`, {
    method: "POST",
    headers: reroll ? { "Idempotency-Key": reroll.idempotencyKey } : undefined,
    body: JSON.stringify({ version, reroll: Boolean(reroll) }),
  });
}

export function putLifeAllocation(
  characterId: number,
  version: number,
  allocation: LifeDraftPlacement[],
): Promise<LifeCharacter> {
  return apiFetch<LifeCharacter>(`${CHARS}/${characterId}/allocation`, {
    method: "PUT",
    body: JSON.stringify({ version, allocation }),
  });
}

export function confirmLifeCharacter(characterId: number, version: number): Promise<LifeConfirmResult> {
  return apiFetch<LifeConfirmResult>(`${CHARS}/${characterId}/confirm`, {
    method: "POST",
    body: JSON.stringify({ version }),
  });
}

/** 409 的回應會附上目前的角色（version_conflict、origin_locked、reroll_used、character_locked）。 */
export function conflictCharacter(err: unknown): LifeCharacter | null {
  if (!(err instanceof ApiError) || err.status !== 409) return null;
  const body = err.body as { character?: LifeCharacter } | undefined;
  return body?.character ?? null;
}

export function isLifeBound(me: LifeMe | undefined): me is LifeMeBound {
  return me !== undefined && me.enabled && me.binding.state === "bound";
}

// ---------------------------------------------------------------------------
// BL11a：角色現值、賽後卡（handoff/bl11a/README.md）。數值一律是十進位字串，
// 直接顯示，不轉成浮點數加減。
// ---------------------------------------------------------------------------

export type CardState = "ready" | "pending" | "revising" | "cancelled" | "needs_review";

export interface CardTeam {
  id: number;
  name: string;
}

export interface CardScore {
  home_runs: number;
  away_runs: number;
  team_runs: number;
  opponent_runs: number;
  has_innings: boolean;
  is_tie: boolean;
  team_result: string; // win | loss | tie | unknown
}

export interface CardAttributeHighlight {
  code: AttributeCode;
  before: string;
  delta: string;
  after: string;
}

export interface CardSummary {
  game_id: number;
  game_code: string | null;
  game_date: string;
  team: CardTeam | null;
  opponent: CardTeam | null;
  score: CardScore | null;
  state: CardState;
  data_version: number;
  counts_for_growth: boolean;
  skip_growth_reason: string | null;
  pinned: boolean;
  seen: boolean;
  seen_at: string | null;
  ruleset: string | null;
  retry_after_seconds: number | null;
  /** BL12：這張卡用的規則版次；非 ready 時為 null。 */
  ruleset_version?: number | null;
  revised?: boolean;
  revised_at?: string | null;
  attribute_changes: CardAttributeHighlight[];
  /** BL13a：這場有效的徽章代碼；非 ready 時為空。 */
  badges: string[];
  /** BL13a：這場結算的挑戰；這場沒有結算挑戰或非 ready 時為 null。 */
  challenge: CardChallenge | null;
}

export interface CardList {
  items: CardSummary[];
  next_cursor: string | null;
  has_more: boolean;
}

export interface CardEventSource {
  code: string;
  count: number;
  base_value: string;
  contribution: string;
}

export interface CardSkippedEvent {
  code: string;
  reason: string;
}

export interface CardAttributeChange extends CardAttributeHighlight {
  season_peak: string;
  observable: boolean;
  events: CardEventSource[];
  skipped_events: CardSkippedEvent[];
  consistency_mult: string;
  lineage_weight: string;
  diminishing_mult: string;
  was_capped: boolean;
  was_floored: boolean;
  absence_adjustment_applied: boolean;
}

export type BattingStats = Record<
  "pa" | "ab" | "h" | "b2" | "b3" | "hr" | "r" | "rbi" | "bb" | "hp" | "so" | "sb" | "cs" | "sh" | "sf" | "e",
  number
> & {
  position_codes: string[];
  /** 保送＋觸身合計；batting_core 沒開時是 null（並列在 not_recorded）。 */
  bb_hp: number | null;
};

export type PitchingStats = Record<"outs" | "bf" | "h" | "hr" | "bb" | "hp" | "so" | "r" | "er", number>;

export interface CardStats {
  appearance_status: string; // appeared | unknown | absent_verified
  is_two_way: boolean;
  is_mvp: boolean;
  batting: BattingStats;
  pitching: PitchingStats;
  not_recorded: string[];
}

export type RevisionReason =
  | "game_revised"
  | "game_reopened"
  | "game_void"
  | "removed_from_game"
  | "upstream_replayed"
  | "ruleset_changed";

/** BL12／BL13a：最近一次修訂。pending 時一律是 null。 */
export interface CardRevision {
  revised_at: string;
  reason: string;
  previous_data_version: number;
  previous_after_attrs: Record<string, string>;
  /** 目前 − 上一版（字串，例如 "-1.04"）。 */
  after_diffs: Record<string, string>;
  /** 上一版結算時的個人成績（含當時的 not_recorded）；沒有時為 null。 */
  previous_stats?: CardStats | null;
}

export interface CardDetail extends Omit<CardSummary, "attribute_changes"> {
  stats: CardStats | null;
  attributes: CardAttributeChange[];
  params_version: string | null;
  revision?: CardRevision | null;
}

export interface CharacterState {
  character_id: number;
  status: string;
  initial_attributes: Record<AttributeCode, string> | null;
  current_attributes: Record<AttributeCode, string> | null;
  season_peaks: Record<AttributeCode, string> | null;
  settled_games_count: number;
  last_settled_at: string | null;
}

export interface CardPatchResult {
  game_id: number;
  pinned: boolean;
  seen: boolean;
  seen_at: string | null;
  state: CardState;
  data_version: number;
}

export const CARD_PAGE_SIZE = 20;

export function fetchCharacterState(characterId: number): Promise<CharacterState> {
  return apiFetch<CharacterState>(`${CHARS}/${characterId}/state`);
}

export function fetchCards(characterId: number, options: { cursor?: string | null; pinnedOnly?: boolean }): Promise<CardList> {
  const params = new URLSearchParams({ limit: String(CARD_PAGE_SIZE) });
  if (options.cursor) params.set("cursor", options.cursor);
  if (options.pinnedOnly) params.set("pinned", "true");
  return apiFetch<CardList>(`${CHARS}/${characterId}/games?${params.toString()}`);
}

/** 單張卡。待結算、修訂中時伺服器回 202，內容一樣是 CardDetail（state 為 pending／revising，
 * attributes 為空，retry_after_seconds 是建議的重查間隔）。 */
export function fetchCard(characterId: number, gameId: number): Promise<CardDetail> {
  return apiFetch<CardDetail>(`${CHARS}/${characterId}/games/${gameId}`);
}

export function patchCard(
  characterId: number,
  gameId: number,
  change: { pinned?: boolean; seen?: boolean },
): Promise<CardPatchResult> {
  return apiFetch<CardPatchResult>(`${CHARS}/${characterId}/games/${gameId}`, {
    method: "PATCH",
    body: JSON.stringify(change),
  });
}

// ---------------------------------------------------------------------------
// BL13a：下一場挑戰、徽章、里程碑（handoff/bl13a/README.md）。
// ---------------------------------------------------------------------------

export type ChallengeTarget = "plate_appearance" | "hit" | "walk" | "strikeout" | "appearance";
export type ChallengeStatus =
  | "selected"
  | "achieved"
  | "not_achieved"
  | "superseded"
  | "waiting_previous"
  | "personal_goal_only"
  | "archived";

export interface CardChallenge {
  choice_id: number;
  target_code: string;
  status: string;
  reason_code: string | null;
}

/** BL13a 補充：等待前場結果時，等的是哪一場（其他狀態為 null）。欄位還沒上線時不存在，前端退回一般說明。
 * 對手可能是隊名字串或 {name}；都讀不到時只顯示日期。 */
export interface WaitingGame {
  game_id?: number | null;
  game_date?: string | null;
  game_code?: string | null;
  opponent?: string | { name?: string | null } | null;
  opponent_name?: string | null;
}

export interface MeChallengeSummary {
  choice_id: number;
  target_code: string;
  status: string;
  reason_code: string | null;
  selected_at: string;
  waiting_game?: WaitingGame | null;
}

export interface MilestoneProgress {
  code: string;
  /** observable 為 false 時是 null：顯示「本聯盟未記錄」，不顯示 0。 */
  current: number | null;
  target: number;
  remaining: number | null;
  achieved: boolean;
  game_id: number | null;
  game_date: string | null;
  observable: boolean;
  reason_code: string | null;
}

export interface ChallengeCurrent {
  choice_id: number;
  target_code: string;
  status: string;
  reason_code: string | null;
  selected_at: string;
  effective_after: string;
  game_id: number | null;
  waiting_game?: WaitingGame | null;
}

export interface ChallengeHistoryItem {
  choice_id: number;
  target_code: string | null;
  status: string;
  reason_code: string | null;
  selected_at: string;
  game_id: number | null;
  game_date: string | null;
}

export interface TargetAvailability {
  target_code: string;
  can_auto_judge: boolean;
  reason_code: string | null;
}

export interface ChallengeState {
  character_id: number;
  character_status: string;
  personal_goal_only: boolean;
  personal_goal_reason: string | null;
  current: ChallengeCurrent | null;
  available_targets: TargetAvailability[];
  recent_results: ChallengeHistoryItem[];
  /** BL13a 補充：最近一筆已結算的結果；欄位還沒上線時前端從 recent_results 找。 */
  last_result?: ChallengeHistoryItem | null;
}

export interface PutChallengeResult {
  choice_id: number;
  target_code: string | null;
  status: string;
  reason_code: string | null;
  selected_at: string;
  effective_after: string;
}

export interface BadgeItem {
  badge_code: string;
  scope_key: string;
  kind: string; // milestone | challenge
  game_id: number;
  game_date: string | null;
  awarded_at: string;
}

export interface BadgesState {
  character_id: number;
  character_status: string;
  badges: BadgeItem[];
  milestones: MilestoneProgress[];
}

export function fetchChallenge(characterId: number): Promise<ChallengeState> {
  return apiFetch<ChallengeState>(`${CHARS}/${characterId}/challenge`);
}

/** 選擇、改選（target_code）或略過（null）。一定要帶 Idempotency-Key；
 * 網路失敗或 5xx 後重試要用同一個鍵（見 src/life/challengeKey.ts）。 */
export function putChallenge(
  characterId: number,
  targetCode: ChallengeTarget | null,
  idempotencyKey: string,
): Promise<PutChallengeResult> {
  return apiFetch<PutChallengeResult>(`${CHARS}/${characterId}/challenge`, {
    method: "PUT",
    headers: { "Idempotency-Key": idempotencyKey },
    body: JSON.stringify({ target_code: targetCode }),
  });
}

export function fetchBadges(characterId: number): Promise<BadgesState> {
  return apiFetch<BadgesState>(`${CHARS}/${characterId}/badges`);
}

// ---------------------------------------------------------------------------
// BL14a：歷代角色、年度球探報告（handoff/bl14a/README.md）。型別照後端
// backend/app/life/schemas_summaries.py（README 範例的欄位名稱有幾處和 schema 不同，以 schema 為準）。
// ---------------------------------------------------------------------------

export interface CharacterHistoryItem {
  character_id: number;
  season_id: number;
  season_name: string;
  season_year: number;
  is_current_season?: boolean;
  status: string; // active | archived | draft
  /** 有確認創角（activated_at 有值）。封存的草稿為 false，沒有年度報告。 */
  is_confirmed?: boolean;
  origin_code: OriginCode | null;
  lineage_code: LineageCode | null;
  activated_at: string | null;
  season_closed: boolean;
  season_closed_at: string | null;
  has_summary: boolean;
  summary_version: number | null;
  summary_generated_at?: string | null;
}

export interface CharacterHistory {
  items: CharacterHistoryItem[];
}

export interface SummaryAttributes {
  initial: Record<string, string>;
  final: Record<string, string>;
  season_peaks: Record<string, string>;
  deltas: Record<string, string>;
}

export interface SummaryCurvePoint {
  game_id: number;
  game_date: string;
  /** 本人有出賽的場次才有對手隊名，其餘為 null。 */
  opponent: string | null;
  data_version: number;
  counts_for_growth: boolean;
  after_attrs: Record<string, string>;
}

export interface SummaryBadgeHighlight {
  badge_code: string;
  game_id: number;
  game_date: string | null;
  opponent: string | null;
  /** 保留欄位，現在一律為 null；日期用比賽日 game_date。 */
  awarded_at: string | null;
}

export interface SummaryTopGame {
  game_id: number;
  game_date: string;
  opponent: string | null;
  total_delta: string;
  top_attr: string | null;
  top_attr_delta: string;
}

export interface SummaryHighlights {
  milestone_badges: SummaryBadgeHighlight[];
  challenge_badges: SummaryBadgeHighlight[];
  top_growth_games: SummaryTopGame[];
  mvp_games: { game_id: number; game_date: string; opponent: string | null }[];
  mvp_observable: boolean;
}

export interface SummaryRealityStats {
  games_appeared: number;
  games_settled: number;
  pitching_appearances: number;
  /** 列在 not_recorded 的欄位是 null：顯示「本聯盟未記錄」，不顯示 0。 */
  batting: Record<string, number | null>;
  pitching: Record<string, number | null>;
  not_recorded: string[];
}

export interface SummaryTemplateTrack {
  side: string; // batter | pitcher
  outcome: string; // matched | unique | insufficient_sample | original_style | season_facts_only
  sample_actual: number;
  sample_required: number;
  sample_unit: string; // pa | outs
  cohort_size: number;
  ref_pool_size: number;
  /** 只有 name_visible 為 true 時才顯示。 */
  display_name: string | null;
  name_visible: boolean;
  ref_source?: string | null;
  ref_data_season?: string | null;
  pool_tier?: string | null;
  /** 前端不顯示（規格 §15.2 第 4 點：不公開強弱排名）。 */
  similarity?: string | null;
  closest_dimensions: string[];
  style_code: string;
  top_growth_attributes: string[];
  evidence_stats: string[];
}

export interface SummaryStyle {
  algorithm_version: string;
  positioning_notice_code: string;
  tracks: SummaryTemplateTrack[];
}

export interface SeasonSummary {
  character_id: number;
  season_id: number;
  season_name: string;
  season_year: number;
  status: string; // ready | pending
  version: number | null;
  is_updated: boolean;
  generated_at: string | null;
  trigger_reason: string | null;
  algorithm_version?: string | null;
  sample_size?: number | null;
  retry_after_seconds: number | null;
  attributes: SummaryAttributes | null;
  curve: SummaryCurvePoint[];
  highlights: SummaryHighlights | null;
  reality_stats: SummaryRealityStats | null;
  style: SummaryStyle | null;
}

export function fetchCharacterHistory(): Promise<CharacterHistory> {
  return apiFetch<CharacterHistory>(CHARS);
}

/** 年度球探報告。尚未產生時伺服器回 202（status=pending、retry_after_seconds）；
 * 未封季回 409 season_not_closed；封存的草稿回 409 character_not_confirmed。 */
export function fetchSeasonSummary(characterId: number): Promise<SeasonSummary> {
  return apiFetch<SeasonSummary>(`${CHARS}/${characterId}/summary`);
}
