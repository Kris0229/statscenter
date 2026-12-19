import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { BellDot, CircleAlert, FilePenLine, Mail, Pin } from "lucide-react";
import { useState } from "react";

import type { CardSummary } from "@/api/life";
import { RouterLink } from "@/components/RouterLink";
import { ATTRIBUTE_LABELS } from "@/life/catalog";
import { cardState, gameDateText, opponentText, scoreText, skipGrowthReason } from "@/life/cardCodes";
import { isLater } from "@/life/challengeCodes";
import { useCardList } from "@/life/cardQueries";
import { lifeErrorMessage } from "@/life/errors";
import { useLifeViewScope } from "@/life/viewScope";

import { CardStateTag, DeltaText } from "./CardParts";
import { BadgeTag } from "./ChallengeParts";

/** 一張賽後卡的摘要：日期、對手、比分與勝敗和、有變化的屬性、狀態、置頂與未讀。 */
export function CardSummaryItem({ card }: { card: CardSummary }) {
  const placeholder = card.state === "cancelled";
  const waiting = card.state === "pending" || card.state === "revising" || card.state === "needs_review";
  const reason = !placeholder && !waiting && !card.counts_for_growth ? skipGrowthReason(card.skip_growth_reason) : null;
  // 修訂不會重設已讀：修訂時間晚於上次讀取時間，就提示「有新的修訂」（BL12 審查 1 判斷 b）。
  const revised = Boolean(card.revised) && !waiting;
  const newRevision = revised && card.seen && isLater(card.revised_at, card.seen_at);
  const badges = placeholder || waiting ? [] : (card.badges ?? []);
  const { cardPath } = useLifeViewScope();
  return (
    <RouterLink href={cardPath(card.game_id)} className="life-card-link">
      <span className="life-card-top">
        <span className="font-bold">{gameDateText(card.game_date)}</span>
        <span>{opponentText(card.opponent)}</span>
        <span className="stat-figure">{scoreText(card.score)}</span>
      </span>
      <span className="life-card-flags">
        <CardStateTag state={card.state} />
        {card.pinned && (
          <span className="life-state">
            <Pin aria-hidden className="size-4" />
            已置頂
          </span>
        )}
        {card.state === "ready" && !card.seen && (
          <span className="life-state" data-unread>
            <Mail aria-hidden className="size-4" />
            未讀
          </span>
        )}
        {revised && (
          <span className="life-state" data-revised>
            <FilePenLine aria-hidden className="size-4" />
            已修訂
          </span>
        )}
        {newRevision && (
          <span className="life-state" data-new-revision>
            <BellDot aria-hidden className="size-4" />
            有新的修訂，打開看看
          </span>
        )}
      </span>
      {badges.length > 0 && (
        <span className="life-card-changes" aria-label="這場的紀念章">
          {badges.map((code) => (
            <BadgeTag key={code} code={code} />
          ))}
        </span>
      )}
      {placeholder ? (
        <span className="life-card-note">比賽已取消，這場不列入成果。</span>
      ) : waiting ? (
        <span className="life-card-note">{cardState(card.state).description}</span>
      ) : reason ? (
        <span className="life-card-note">{reason}</span>
      ) : card.attribute_changes.length > 0 ? (
        <span className="life-card-changes">
          {card.attribute_changes.map((c) => (
            <span key={c.code} className="life-chip">
              {ATTRIBUTE_LABELS[c.code]}
              <DeltaText delta={c.delta} />
            </span>
          ))}
        </span>
      ) : (
        <span className="life-card-note">這場八項屬性沒有變化。</span>
      )}
    </RouterLink>
  );
}

/** 成長歷程：依比賽時間倒序、cursor 分頁（載入更多），可只看置頂。 */
export function GrowthList({ characterId }: { characterId: number }) {
  const [pinnedOnly, setPinnedOnly] = useState(false);
  const query = useCardList(characterId, pinnedOnly);
  const items = query.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <Card padding={4}>
      <section className="grid gap-3" aria-labelledby="life-growth-heading">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <Heading level={2} id="life-growth-heading">
            成長歷程
          </Heading>
          <label className="life-toggle">
            <input type="checkbox" checked={pinnedOnly} onChange={(e) => setPinnedOnly(e.target.checked)} />
            只看置頂
          </label>
        </div>
        {query.isPending ? (
          <Text type="supporting">讀取中…</Text>
        ) : query.isError && items.length === 0 ? (
          <p className="flex items-start gap-2">
            <CircleAlert aria-hidden className="mt-1 size-4 shrink-0" />
            <Text>{lifeErrorMessage(query.error)}</Text>
          </p>
        ) : items.length === 0 ? (
          <Text type="supporting">
            {pinnedOnly ? "還沒有置頂的賽後卡。" : "還沒有賽後卡。正式比賽定稿後，每場會自動產生一張。"}
          </Text>
        ) : (
          <ol className="life-card-list" aria-label={pinnedOnly ? "置頂的賽後卡" : "賽後卡（新的在前）"}>
            {items.map((card) => (
              <li key={card.game_id}>
                <CardSummaryItem card={card} />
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
              isLoading={query.isFetchingNextPage}
            />
          </div>
        )}
        {query.isFetchNextPageError && (
          <Text type="supporting">{lifeErrorMessage(query.error)}</Text>
        )}
      </section>
    </Card>
  );
}
