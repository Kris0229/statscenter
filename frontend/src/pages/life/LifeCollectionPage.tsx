import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CircleAlert, FileText, PinOff, WifiOff } from "lucide-react";
import { useRef, useState } from "react";

import { ApiError } from "@/api/client";
import { patchCard } from "@/api/life";
import type { BadgeItem, CardSummary, CharacterHistoryItem } from "@/api/life";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { gameDateText } from "@/life/cardCodes";
import { applyCardFlags, lifeCardsKey, useCardList } from "@/life/cardQueries";
import { badgeInfo } from "@/life/challengeCodes";
import { useBadges } from "@/life/challengeQueries";
import { lifeErrorMessage } from "@/life/errors";
import { LIFE_HOME_PATH, LIFE_SEASONS_PATH, lifeCardPath, lifeSeasonReportPath } from "@/life/paths";
import { LifeViewScopeContext, useLifeViewScope } from "@/life/viewScope";
import { useOnline } from "@/life/useOnline";

import { BadgeTag, MilestoneList } from "./ChallengeParts";
import { CardSummaryItem, GrowthList } from "./GrowthList";
import { LifeGate } from "./LifeGate";
import { SeasonContextNote, SeasonHistoryList } from "./SeasonParts";
import "./lifeCreate.css";

/** 收藏室（BL13b；規格 §13.2）：本季置頂、徽章、四個里程碑、全部比賽、歷代角色（BL14b）。 */
export function LifeCollectionPage() {
  return (
    <LifeGate title="收藏室">
      {(_, character) => (
        <LifeViewScopeContext.Provider value={{ cardPath: lifeCardPath, archived: character.status === "archived" }}>
          <CollectionView key={character.id} characterId={character.id} />
        </LifeViewScopeContext.Provider>
      )}
    </LifeGate>
  );
}

/** history：歷季回顧（BL14b）時傳入那一季的角色，頁首標出賽季與封存狀態。 */
export function CollectionView({ characterId, history }: { characterId: number; history?: CharacterHistoryItem }) {
  const online = useOnline();
  const { archived } = useLifeViewScope();
  return (
    <div className="grid max-w-3xl gap-4">
      <div>
        <Button
          as={RouterLink}
          href={history ? LIFE_SEASONS_PATH : LIFE_HOME_PATH}
          variant="ghost"
          size="sm"
          label={history ? "回到歷代角色" : "回到角色首頁"}
          icon={<ArrowLeft aria-hidden className="size-4" />}
        />
      </div>
      <PageHeader
        title={history ? `歷季回顧：${history.season_name}` : "收藏室"}
        description="置頂、徽章與里程碑都只是紀錄，不會改變任何屬性。"
      />
      {history && <SeasonContextNote item={history} />}
      {history?.season_closed && (history.is_confirmed ?? Boolean(history.activated_at)) && (
        <div>
          <Button
            as={RouterLink}
            href={lifeSeasonReportPath(characterId)}
            variant="secondary"
            label="看這一季的年度球探報告"
            icon={<FileText aria-hidden className="size-4" />}
          />
        </div>
      )}
      {!online && (
        <Banner
          status="warning"
          icon={<WifiOff aria-hidden className="size-4" />}
          title="目前離線：顯示的是先前讀取的內容，取消置頂需要連線。"
        />
      )}
      <PinnedSection characterId={characterId} archived={archived} />
      <BadgesSection characterId={characterId} />
      <GrowthList characterId={characterId} />
      <Card padding={4}>
        <section className="grid gap-2" aria-labelledby="life-past-seasons">
          <Heading level={2} id="life-past-seasons">
            歷季回顧
          </Heading>
          <Text type="supporting">你在本聯盟各季的角色。封季後可以看那一季的回顧與年度球探報告。</Text>
          <SeasonHistoryList currentId={characterId} />
        </section>
      </Card>
    </div>
  );
}

function PinnedSection({ characterId, archived }: { characterId: number; archived: boolean }) {
  const queryClient = useQueryClient();
  const online = useOnline();
  const query = useCardList(characterId, true);
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];
  const [busyId, setBusyId] = useState<number | null>(null);
  const busyRef = useRef(false);
  const [notice, setNotice] = useState<string | null>(null);

  async function unpin(card: CardSummary) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusyId(card.game_id);
    setNotice(null);
    try {
      const result = await patchCard(characterId, card.game_id, { pinned: false });
      applyCardFlags(queryClient, characterId, result);
      void queryClient.invalidateQueries({ queryKey: lifeCardsKey(characterId, true) });
    } catch (err) {
      if (!(err instanceof ApiError && err.status === 401)) setNotice(`取消置頂沒有完成。${lifeErrorMessage(err)}`);
    } finally {
      busyRef.current = false;
      setBusyId(null);
    }
  }

  return (
    <Card padding={4}>
      <section className="grid gap-3" aria-labelledby="life-pinned-heading">
        <Heading level={2} id="life-pinned-heading">
          {archived ? "這一季的置頂" : "本季置頂"}
        </Heading>
        <div role="status" aria-live="polite">
          {notice && <Banner status="error" icon={<CircleAlert aria-hidden className="size-4" />} title={notice} />}
        </div>
        {query.isPending ? (
          <Text type="supporting">讀取中…</Text>
        ) : query.isError && items.length === 0 ? (
          <Text>{lifeErrorMessage(query.error)}</Text>
        ) : items.length === 0 ? (
          <Text type="supporting">還沒有置頂的賽後卡。打開一張賽後卡就可以置頂。</Text>
        ) : (
          <ol className="life-card-list" aria-label="本季置頂的賽後卡">
            {items.map((card) => (
              <li key={card.game_id} className="grid gap-1">
                <CardSummaryItem card={card} />
                <div>
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    label="取消置頂"
                    aria-label={`取消置頂：${gameDateText(card.game_date)}`}
                    icon={<PinOff aria-hidden className="size-4" />}
                    isDisabled={busyId !== null || !online}
                    isLoading={busyId === card.game_id}
                    onClick={() => void unpin(card)}
                  />
                </div>
              </li>
            ))}
          </ol>
        )}
        {query.hasNextPage && (
          <div>
            <Button
              type="button"
              variant="secondary"
              label="載入更多"
              onClick={() => void query.fetchNextPage()}
              isDisabled={query.isFetchingNextPage}
            />
          </div>
        )}
        <Text as="p" type="supporting">
          {archived
            ? "這一季已封存，置頂仍然可以調整（在賽後卡上置頂或取消）。只改變卡片在回顧裡的位置，不會改變任何屬性數值。"
            : "取消置頂只會改變卡片在收藏室的位置，不會改變任何屬性數值。"}
        </Text>
      </section>
    </Card>
  );
}

function BadgesSection({ characterId }: { characterId: number }) {
  const query = useBadges(characterId);
  const data = query.data;
  return (
    <Card padding={4}>
      <section className="grid gap-4" aria-labelledby="life-badges-heading">
        <Heading level={2} id="life-badges-heading">
          徽章與里程碑
        </Heading>
        {!data ? (
          <Text type="supporting">{query.isError ? lifeErrorMessage(query.error) : "讀取中…"}</Text>
        ) : (
          <>
            <div className="grid gap-2">
              <h3 className="font-bold">本季徽章</h3>
              {data.badges.length === 0 ? (
                <Text type="supporting">還沒有徽章。里程碑達成或挑戰達成時，會在那場比賽蓋章。</Text>
              ) : (
                <ul className="life-plain-list" aria-label="本季的有效徽章">
                  {data.badges.map((badge) => (
                    <BadgeRow key={`${badge.badge_code}:${badge.scope_key}`} badge={badge} />
                  ))}
                </ul>
              )}
              <Text type="supporting">
                徽章依正式紀錄計算；比賽改判或作廢後會自動移到正確的場次或移除，已取消的比賽不列入有效成果。
              </Text>
            </div>
            <div className="grid gap-2">
              <h3 className="font-bold">四個里程碑</h3>
              {data.milestones.length === 0 ? (
                <Text type="supporting">還沒有里程碑進度。</Text>
              ) : (
                <MilestoneList milestones={data.milestones} linkGame />
              )}
            </div>
          </>
        )}
      </section>
    </Card>
  );
}

function BadgeRow({ badge }: { badge: BadgeItem }) {
  const { cardPath } = useLifeViewScope();
  return (
    <li className="flex flex-wrap items-center gap-x-3 gap-y-1">
      <BadgeTag code={badge.badge_code} />
      <RouterLink href={cardPath(badge.game_id)} className="life-inline-link">
        {badge.game_date ? `${gameDateText(badge.game_date)} 的賽後卡` : "看那場賽後卡"}
        <span className="sr-only">（{badgeInfo(badge.badge_code).label}）</span>
      </RouterLink>
    </li>
  );
}
