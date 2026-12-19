import { Banner } from "@astryxdesign/core/Banner";
import { Text } from "@astryxdesign/core/Text";
import { Archive, BookOpen, FileText } from "lucide-react";

import type { CharacterHistoryItem } from "@/api/life";
import { RouterLink } from "@/components/RouterLink";
import { lineageInfo, originInfo } from "@/life/catalog";
import { lifeErrorMessage } from "@/life/errors";
import { lifeSeasonPath, lifeSeasonReportPath } from "@/life/paths";
import { characterStatusText, taipeiDate } from "@/life/seasonCodes";
import { useCharacterHistory } from "@/life/seasonQueries";

/** 歷季回顧的頁首說明：哪一季、是否已封存。 */
export function SeasonContextNote({ item }: { item: CharacterHistoryItem }) {
  const archived = item.status === "archived";
  return (
    <Banner
      status="info"
      icon={<Archive aria-hidden className="size-4" />}
      title={`${item.season_name}（${item.season_year}）・${characterStatusText(item.status, item.is_confirmed ?? Boolean(item.activated_at))}`}
      description={
        archived
          ? `${item.season_closed_at ? `這一季於 ${taipeiDate(item.season_closed_at)} 封季。` : ""}這裡是歷季回顧：可以看賽後卡、徽章與報告，置頂仍可調整；挑戰只能查看。`
          : "這是本季進行中的角色。"
      }
    />
  );
}

function reportText(item: CharacterHistoryItem): string {
  if (!item.season_closed) return "年度球探報告在封季後產生。";
  if (item.has_summary && item.summary_version !== null) {
    return item.summary_version > 1
      ? `年度球探報告：第 ${item.summary_version} 版，於 ${taipeiDate(item.summary_generated_at)} 更新。`
      : "年度球探報告已產生。";
  }
  return "年度球探報告產生中。";
}

/** 本人的歷代角色（GET /life/characters；新的賽季在前）。currentId：目前這一頁顯示的角色。 */
export function SeasonHistoryList({ currentId }: { currentId?: number }) {
  const query = useCharacterHistory();
  if (query.isPending) return <Text type="supporting">讀取中…</Text>;
  if (!query.data) return <Text>{lifeErrorMessage(query.error)}</Text>;
  const items = query.data.items;
  if (items.length === 0) return <Text type="supporting">還沒有角色。</Text>;
  return (
    <ul className="life-plain-list" aria-label="歷代角色（新的賽季在前）">
      {items.map((item) => {
        const confirmed = item.is_confirmed ?? Boolean(item.activated_at);
        const origin = originInfo(item.origin_code);
        const lineage = lineageInfo(item.lineage_code);
        return (
          <li key={item.character_id} className="life-history-item grid gap-1" data-character={item.character_id}>
            <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
              <span className="font-bold">
                {item.season_name}（{item.season_year}）
              </span>
              <span className="life-state">
                {item.status === "archived" && <Archive aria-hidden className="size-4" />}
                {characterStatusText(item.status, confirmed)}
              </span>
              {item.character_id === currentId && <span className="life-state">目前這一頁</span>}
            </span>
            {confirmed && (origin || lineage) && (
              <Text type="supporting">{[origin?.name, lineage?.name].filter(Boolean).join("・")}</Text>
            )}
            {confirmed ? (
              <>
                <Text type="supporting">{reportText(item)}</Text>
                <span className="flex flex-wrap gap-x-4 gap-y-1">
                  {item.character_id !== currentId && (
                    <RouterLink href={lifeSeasonPath(item.character_id)} className="life-inline-link">
                      <BookOpen aria-hidden className="size-4 shrink-0" />
                      回顧這一季
                      <span className="sr-only">（{item.season_name}）</span>
                    </RouterLink>
                  )}
                  {item.season_closed && (
                    <RouterLink href={lifeSeasonReportPath(item.character_id)} className="life-inline-link">
                      <FileText aria-hidden className="size-4 shrink-0" />
                      年度球探報告
                      <span className="sr-only">（{item.season_name}）</span>
                    </RouterLink>
                  )}
                </span>
              </>
            ) : (
              <Text type="supporting">
                {item.status === "archived"
                  ? "這一季沒有完成創角，所以沒有回顧與年度球探報告。"
                  : "創角還沒完成。"}
              </Text>
            )}
          </li>
        );
      })}
    </ul>
  );
}
