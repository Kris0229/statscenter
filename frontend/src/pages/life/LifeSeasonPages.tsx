import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { ArrowLeft } from "lucide-react";
import type { ReactNode } from "react";
import { useParams } from "react-router-dom";

import type { CharacterHistoryItem, LifeMeBound } from "@/api/life";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { lifeErrorMessage } from "@/life/errors";
import { LIFE_HOME_PATH, LIFE_SEASONS_PATH, lifeSeasonCardPath } from "@/life/paths";
import { useCharacterHistory } from "@/life/seasonQueries";
import { LifeViewScopeContext } from "@/life/viewScope";

import { CollectionView } from "./LifeCollectionPage";
import { CardView, NotFound as CardNotFound } from "./LifeCardPage";
import { LifeBoundGate } from "./LifeGate";
import { SeasonHistoryList } from "./SeasonParts";
import "./lifeCreate.css";

function positiveId(raw: string | undefined): number | null {
  const n = Number(raw);
  return Number.isInteger(n) && n > 0 ? n : null;
}

/** 歷代角色（/life/seasons）：本季沒有角色、或本季角色沒完成創角時，也能看到以前的賽季。 */
export function LifeSeasonsPage() {
  return (
    <LifeBoundGate title="歷代角色">
      {() => (
        <div className="grid max-w-3xl gap-4">
          <div>
            <Button
              as={RouterLink}
              href={LIFE_HOME_PATH}
              variant="ghost"
              size="sm"
              label="回到野球人生"
              icon={<ArrowLeft aria-hidden className="size-4" />}
            />
          </div>
          <PageHeader title="歷代角色" description="你在本聯盟各季的角色。封季後可以看那一季的回顧與年度球探報告。" />
          <Card padding={4}>
            <SeasonHistoryList />
          </Card>
        </div>
      )}
    </LifeBoundGate>
  );
}

/** 歷季回顧的路由共用：角色識別碼必須在本人的歷代角色裡（別人的或不存在的一律「找不到」），
 * 而且有完成創角。封存的角色挑戰只能看。 */
export function LifeSeasonGate({
  title,
  children,
}: {
  title: string;
  children: (me: LifeMeBound, item: CharacterHistoryItem) => ReactNode;
}) {
  const { characterId: raw } = useParams();
  const characterId = positiveId(raw);
  return (
    <LifeBoundGate title={title}>
      {(me) =>
        characterId === null ? (
          <SeasonNotFound title={title} />
        ) : (
          <SeasonGateBody title={title} me={me} characterId={characterId}>
            {children}
          </SeasonGateBody>
        )
      }
    </LifeBoundGate>
  );
}

/** 歷代角色只在通過 LifeBoundGate 之後才讀（super_admin、未綁定不會發出請求），
 * 而且放在子元件裡：登出、換帳號時跟著重畫，不會留著上一個帳號的清單。 */
function SeasonGateBody({
  title,
  me,
  characterId,
  children,
}: {
  title: string;
  me: LifeMeBound;
  characterId: number;
  children: (me: LifeMeBound, item: CharacterHistoryItem) => ReactNode;
}) {
  const history = useCharacterHistory();
  if (!history.data) {
    if (history.isError) {
      return (
        <div className="grid max-w-3xl gap-4">
          <PageHeader title={title} />
          <EmptyState message={lifeErrorMessage(history.error)} />
        </div>
      );
    }
    return <LoadingBlock />;
  }
  const item = history.data.items.find((i) => i.character_id === characterId);
  if (!item) return <SeasonNotFound title={title} />;
  if (!(item.is_confirmed ?? Boolean(item.activated_at))) {
    return <SeasonNotFound title={title} message={`${item.season_name}的角色沒有完成創角，所以沒有回顧與年度球探報告。`} />;
  }
  return (
    <LifeViewScopeContext.Provider
      value={{
        cardPath: (gameId) => lifeSeasonCardPath(item.character_id, gameId),
        archived: item.status !== "active",
      }}
    >
      {children(me, item)}
    </LifeViewScopeContext.Provider>
  );
}

function SeasonNotFound({ title, message = "找不到這個角色。" }: { title: string; message?: string }) {
  return (
    <div className="grid max-w-3xl gap-4">
      <PageHeader title={title} />
      <EmptyState
        message={message}
        action={<Button as={RouterLink} href={LIFE_SEASONS_PATH} variant="secondary" label="看歷代角色" />}
      />
    </div>
  );
}

/** 歷季回顧：那一季的收藏室（置頂、徽章與里程碑、成長歷程）。 */
export function LifeSeasonCollectionPage() {
  return (
    <LifeSeasonGate title="歷季回顧">
      {(_, item) => <CollectionView key={item.character_id} characterId={item.character_id} history={item} />}
    </LifeSeasonGate>
  );
}

/** 歷季回顧裡的單張賽後卡。 */
export function LifeSeasonCardPage() {
  const { gameId: raw } = useParams();
  const gameId = positiveId(raw);
  return (
    <LifeSeasonGate title="賽後卡">
      {(me, item) =>
        gameId === null ? (
          <CardNotFound />
        ) : (
          <CardView
            key={`${item.character_id}:${gameId}`}
            me={me}
            characterId={item.character_id}
            gameId={gameId}
            history={item}
          />
        )
      }
    </LifeSeasonGate>
  );
}
