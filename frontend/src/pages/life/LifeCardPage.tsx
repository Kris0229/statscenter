import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CircleAlert, Info, Pin, PinOff, RefreshCw, WifiOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useParams } from "react-router-dom";

import { ApiError } from "@/api/client";
import { isLifeBound, patchCard } from "@/api/life";
import type { CardDetail, CharacterHistoryItem, LifeMe, LifeMeBound } from "@/api/life";

type PinFlags = Pick<CardDetail, "game_id" | "pinned" | "seen" | "seen_at">;
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { gameDateText, isWaitingState, opponentText, scoreText, skipGrowthReason } from "@/life/cardCodes";
import { CARD_POLL_LIMIT, CARD_RETRY_DEFAULT_SECONDS, CARD_RETRY_MAX_SECONDS, applyCardFlags, lifeCardsKey, useCard } from "@/life/cardQueries";
import { lifeErrorMessage } from "@/life/errors";
import { LIFE_ME_QUERY_KEY } from "@/life/lifeCache";
import { LIFE_HOME_PATH, lifeCardPath, lifeSeasonPath } from "@/life/paths";
import { LifeViewScopeContext, useLifeViewScope } from "@/life/viewScope";
import { useOnline } from "@/life/useOnline";

import { AttributeChanges, CardStateTag, CardStatsBlock } from "./CardParts";
import { CardBadgesAndChallenge, NextMilestone, RevisionBlock, RulesetNote } from "./ChallengeParts";
import { LifeGate } from "./LifeGate";
import { SeasonContextNote } from "./SeasonParts";
import "./lifeCreate.css";


/** 單張賽後卡（BL11b；規格 §3.1.2、§13.3）。 */
export function LifeCardPage() {
  const { gameId: raw } = useParams();
  const gameId = Number(raw);
  return (
    <LifeGate title="賽後卡">
      {(me, character) =>
        Number.isInteger(gameId) && gameId > 0 ? (
          <LifeViewScopeContext.Provider value={{ cardPath: lifeCardPath, archived: character.status === "archived" }}>
            <CardView key={`${character.id}:${gameId}`} me={me} characterId={character.id} gameId={gameId} />
          </LifeViewScopeContext.Provider>
        ) : (
          <NotFound />
        )
      }
    </LifeGate>
  );
}

export function NotFound() {
  return (
    <div className="grid max-w-3xl gap-4">
      <PageHeader title="賽後卡" />
      <EmptyState
        message="找不到這張賽後卡。"
        action={<Button as={RouterLink} href={LIFE_HOME_PATH} variant="secondary" label="回到角色首頁" />}
      />
    </div>
  );
}

type Notice = { text: string; retry?: () => void };

/** history：從歷季回顧進來時（BL14b），標出是哪一季、已封存，並回到那一季的回顧；不顯示「目前的」里程碑進度。 */
export function CardView({
  me,
  characterId,
  gameId,
  history,
}: {
  me: LifeMeBound;
  characterId: number;
  gameId: number;
  history?: CharacterHistoryItem;
}) {
  const queryClient = useQueryClient();
  const online = useOnline();
  const query = useCard(characterId, gameId);
  const card = query.data;
  const { archived } = useLifeViewScope();
  const [polls, setPolls] = useState(0);
  const [pinBusy, setPinBusy] = useState(false);
  const pinBusyRef = useRef(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const seenSent = useRef(false);

  // 202（待結算、修訂中）：依 retry_after_seconds 自動重查，有次數上限；離開頁面時計時器清掉。
  const waiting = card ? isWaitingState(card.state) : false;
  const pollingStopped = waiting && polls >= CARD_POLL_LIMIT;
  useEffect(() => {
    if (!card || !isWaitingState(card.state) || polls >= CARD_POLL_LIMIT || !online) return;
    const seconds = Math.min(Math.max(card.retry_after_seconds ?? CARD_RETRY_DEFAULT_SECONDS, 1), CARD_RETRY_MAX_SECONDS);
    const timer = window.setTimeout(() => {
      setPolls((n) => n + 1);
      void query.refetch();
    }, seconds * 1000);
    return () => window.clearTimeout(timer);
    // query.refetch 是穩定的；只在卡片內容或次數改變時重排計時器。
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [card, polls, online]);

  // 開啟已完成的卡片時標為已讀：只送一次，已讀過不送，失敗也不自動重送。
  useEffect(() => {
    if (!card || card.state !== "ready" || card.seen || seenSent.current || !online) return;
    seenSent.current = true;
    patchCard(characterId, gameId, { seen: true })
      .then((result) => {
        applyCardFlags(queryClient, characterId, result);
        queryClient.setQueryData<LifeMe>(LIFE_ME_QUERY_KEY, (old) =>
          isLifeBound(old) ? { ...old, unread_count: Math.max(0, old.unread_count - 1) } : old,
        );
        void queryClient.invalidateQueries({ queryKey: LIFE_ME_QUERY_KEY });
      })
      .catch(() => {
        // 已讀只是提示，失敗不打擾使用者；下次開啟會再試一次。
      });
  }, [card, characterId, gameId, online, queryClient]);

  async function togglePin(current: PinFlags) {
    if (pinBusyRef.current) return;
    pinBusyRef.current = true;
    setPinBusy(true);
    setNotice(null);
    const before = { game_id: current.game_id, pinned: current.pinned, seen: current.seen, seen_at: current.seen_at };
    const next = !current.pinned;
    applyCardFlags(queryClient, characterId, { ...before, pinned: next });
    try {
      const result = await patchCard(characterId, gameId, { pinned: next });
      applyCardFlags(queryClient, characterId, result);
      void queryClient.invalidateQueries({ queryKey: lifeCardsKey(characterId, true) });
    } catch (err) {
      applyCardFlags(queryClient, characterId, before);
      if (!(err instanceof ApiError && err.status === 401)) {
        const busy = err instanceof ApiError && err.status === 503;
        setNotice({
          text: `${next ? "置頂" : "取消置頂"}沒有完成，已還原。${lifeErrorMessage(err)}`,
          retry: busy || !(err instanceof ApiError) ? () => void togglePin(before) : undefined,
        });
      }
    } finally {
      pinBusyRef.current = false;
      setPinBusy(false);
    }
  }

  function refreshNow() {
    setPolls(0);
    void query.refetch();
  }

  if (!card) {
    if (query.isError) {
      if (query.error instanceof ApiError && query.error.status === 404) return <NotFound />;
      return (
        <div className="grid max-w-3xl gap-4">
          <PageHeader title="賽後卡" />
          <EmptyState
            message={online ? lifeErrorMessage(query.error) : "目前離線：賽後卡需要連線，恢復連線後再試。"}
            icon={online ? undefined : WifiOff}
            action={<Button type="button" variant="secondary" label="重新整理" onClick={refreshNow} />}
          />
        </div>
      );
    }
    if (!online) {
      return (
        <div className="grid max-w-3xl gap-4">
          <PageHeader title="賽後卡" />
          <EmptyState message="目前離線：賽後卡需要連線，恢復連線後再試。" icon={WifiOff} />
        </div>
      );
    }
    return <LoadingBlock />;
  }

  const reason = card.state === "ready" && !card.counts_for_growth ? skipGrowthReason(card.skip_growth_reason) : null;
  const cancelled = card.state === "cancelled";

  return (
    <div className="grid max-w-3xl gap-4">
      <div>
        <Button
          as={RouterLink}
          href={history ? lifeSeasonPath(characterId) : LIFE_HOME_PATH}
          variant="ghost"
          size="sm"
          label={history ? "回到這一季的回顧" : "回到角色首頁"}
          icon={<ArrowLeft aria-hidden className="size-4" />}
        />
      </div>
      <PageHeader title={`賽後卡：${gameDateText(card.game_date)}`} description={opponentText(card.opponent)} />
      {history && <SeasonContextNote item={history} />}

      {!online && (
        <Banner
          status="warning"
          icon={<WifiOff aria-hidden className="size-4" />}
          title="目前離線：顯示的是先前讀取的內容，置頂與更新需要連線。"
        />
      )}

      <Card padding={4}>
        <section className="grid gap-4" aria-label="比賽與個人紀錄">
          <dl className="grid gap-1">
            <div className="flex flex-wrap gap-2">
              <dt className="font-bold">日期</dt>
              <dd>{gameDateText(card.game_date)}</dd>
            </div>
            <div className="flex flex-wrap gap-2">
              <dt className="font-bold">對手</dt>
              <dd>{card.opponent?.name ?? "未提供"}</dd>
            </div>
            <div className="flex flex-wrap gap-2">
              <dt className="font-bold">比分</dt>
              <dd className="stat-figure">
                {card.team ? `${card.team.name} ` : ""}
                {scoreText(card.score)}
              </dd>
            </div>
            <div className="flex flex-wrap gap-2">
              <dt className="font-bold">狀態</dt>
              <dd>
                <CardStateTag state={card.state} withDescription />
              </dd>
            </div>
            <RulesetNote card={card} />
          </dl>
          {cancelled ? (
            <Text as="p">比賽已取消：保留這張卡作為紀錄，不列入成果。</Text>
          ) : card.stats ? (
            <CardStatsBlock stats={card.stats} />
          ) : null}
        </section>
      </Card>

      <div role="status" aria-live="polite" className="grid gap-2">
        {waiting && (
          <Banner
            status="info"
            icon={<RefreshCw aria-hidden className="size-4" />}
            title={
              pollingStopped
                ? "已暫停自動更新。可以按「重新整理」再看一次。"
                : card.state === "pending"
                  ? "這一頁會自動更新，算完就會顯示八項屬性變化。"
                  : "重新定稿後，這一頁會自動更新。"
            }
            endContent={
              pollingStopped ? (
                <Button type="button" size="sm" label="重新整理" onClick={refreshNow} isDisabled={!online} />
              ) : undefined
            }
          />
        )}
        {notice && (
          <Banner
            status="error"
            icon={<CircleAlert aria-hidden className="size-4" />}
            title={notice.text}
            endContent={
              notice.retry ? (
                <Button type="button" size="sm" label="再試一次" onClick={notice.retry} isDisabled={pinBusy || !online} />
              ) : undefined
            }
          />
        )}
      </div>

      {reason && (
        <p className="flex items-start gap-2">
          <Info aria-hidden className="mt-1 size-4 shrink-0" />
          <Text>{reason}</Text>
        </p>
      )}

      {!waiting && (card.badges.length > 0 || card.challenge) && (
        <Card padding={4}>
          <CardBadgesAndChallenge card={card} />
        </Card>
      )}

      {card.attributes.length > 0 && (
        <Card padding={4}>
          <section className="grid gap-3" aria-labelledby="life-card-attrs">
            <Heading level={2} id="life-card-attrs">
              八項屬性變化
            </Heading>
            <Text as="p" type="supporting">
              每項可展開看來源；數值是這場實際計入的結果。
            </Text>
            <AttributeChanges attributes={card.attributes} />
          </section>
        </Card>
      )}

      {!waiting && card.revision && (
        <Card padding={4}>
          <RevisionBlock card={card} />
        </Card>
      )}

      {!cancelled && !waiting && !history && (
        <Card padding={4}>
          <NextMilestone me={me} characterId={characterId} />
          <Text as="p" type="supporting">
            這是目前的進度，不是這場當時的進度。
          </Text>
        </Card>
      )}

      {!cancelled && (
        <Card padding={4}>
          <div className="grid gap-2">
            <div>
              <Button
                type="button"
                variant="secondary"
                label={card.pinned ? "取消置頂" : "置頂這張卡"}
                aria-pressed={card.pinned}
                icon={card.pinned ? <PinOff aria-hidden className="size-4" /> : <Pin aria-hidden className="size-4" />}
                onClick={() => void togglePin(card)}
                isDisabled={pinBusy || !online || waiting}
              />
            </div>
            <Text as="p" type="supporting">
              {waiting
                ? "角色更新完成後才能置頂。"
                : archived
                  ? "這一季已封存，置頂仍然可以調整：只改變這張卡在這一季回顧裡的位置，不會改變任何屬性數值。"
                  : "置頂只會改變這張卡在你成長歷程裡的位置，不會改變任何屬性數值。"}
            </Text>
          </div>
        </Card>
      )}
    </div>
  );
}
