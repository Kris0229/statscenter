// 賽後卡、角色現值的查詢（BL11b）。所有鍵都在 LIFE_QUERY_KEY（["life"]）底下，
// 登入、登出、登入過期、切換聯盟時由 clearLifeData() 一起清掉。
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import type { InfiniteData, QueryClient } from "@tanstack/react-query";

import { fetchCard, fetchCards, fetchCharacterState, isLifeBound } from "@/api/life";
import type { CardDetail, CardList, CardPatchResult, LifeMe } from "@/api/life";

import { LIFE_ME_QUERY_KEY } from "./lifeCache";

/** 待結算、修訂中（單張回 202）自動重查的上限；超過就停，改成手動重新整理。 */
export const CARD_POLL_LIMIT = 12;
export const CARD_RETRY_DEFAULT_SECONDS = 5;
export const CARD_RETRY_MAX_SECONDS = 60;

export const lifeStateKey = (characterId: number) => ["life", "state", characterId] as const;
export const lifeCardsRootKey = (characterId: number) => ["life", "cards", characterId] as const;
export const lifeCardsKey = (characterId: number, pinnedOnly: boolean) =>
  ["life", "cards", characterId, pinnedOnly ? "pinned" : "all"] as const;
export const lifeCardKey = (characterId: number, gameId: number) => ["life", "card", characterId, gameId] as const;

export function useCharacterState(characterId: number) {
  return useQuery({
    queryKey: lifeStateKey(characterId),
    queryFn: () => fetchCharacterState(characterId),
    retry: false,
  });
}

export function useCardList(characterId: number, pinnedOnly: boolean) {
  return useInfiniteQuery({
    queryKey: lifeCardsKey(characterId, pinnedOnly),
    queryFn: ({ pageParam }) => fetchCards(characterId, { cursor: pageParam, pinnedOnly }),
    initialPageParam: null as string | null,
    getNextPageParam: (last: CardList) => (last.has_more ? last.next_cursor : undefined),
    retry: false,
  });
}

export function useCard(characterId: number, gameId: number) {
  return useQuery({
    queryKey: lifeCardKey(characterId, gameId),
    queryFn: () => fetchCard(characterId, gameId),
    retry: false,
    // 待結算時只由頁面的計時器重查（有次數上限）；回到分頁時不另外重抓（BL11b 審查細節 1）。
    refetchOnWindowFocus: false,
  });
}

/** 置頂、已讀的結果寫回單張卡、所有列表與 /me 的最新一張。不碰任何屬性數值。 */
export function applyCardFlags(
  queryClient: QueryClient,
  characterId: number,
  flags: Pick<CardPatchResult, "game_id" | "pinned" | "seen" | "seen_at">,
): void {
  const patch = <T extends { game_id: number; pinned: boolean; seen: boolean; seen_at: string | null }>(card: T): T =>
    card.game_id === flags.game_id
      ? { ...card, pinned: flags.pinned, seen: flags.seen, seen_at: flags.seen_at }
      : card;
  queryClient.setQueryData<CardDetail>(lifeCardKey(characterId, flags.game_id), (old) => (old ? patch(old) : old));
  queryClient.setQueriesData<InfiniteData<CardList>>({ queryKey: lifeCardsRootKey(characterId) }, (old) =>
    old ? { ...old, pages: old.pages.map((page) => ({ ...page, items: page.items.map(patch) })) } : old,
  );
  queryClient.setQueryData<LifeMe>(LIFE_ME_QUERY_KEY, (old) =>
    isLifeBound(old) && old.latest_card ? { ...old, latest_card: patch(old.latest_card) } : old,
  );
}
