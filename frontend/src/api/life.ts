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
  attribute_changes: CardAttributeHighlight[];
  badges: string[];
  challenge: null;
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

export interface CardDetail extends Omit<CardSummary, "attribute_changes"> {
  stats: CardStats | null;
  attributes: CardAttributeChange[];
  params_version: string | null;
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
