import { Button } from "@astryxdesign/core/Button";
import { Sparkles, WifiOff } from "lucide-react";
import type { ReactNode } from "react";

import { isLifeBound } from "@/api/life";
import type { LifeCharacter, LifeMeBound } from "@/api/life";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { useMe } from "@/hooks/useMe";
import { LIFE_CREATE_PATH } from "@/life/LifeEntry";
import { LIFE_SEASONS_PATH } from "@/life/paths";
import { useCharacterHistory } from "@/life/seasonQueries";
import { useLifeMe } from "@/life/useLifeMe";
import { useOnline } from "@/life/useOnline";

/** 野球人生頁面共用的前段：功能沒開、super_admin → 中性的空白頁；未綁定 → 請聯絡管理員；
 * 離線又沒有資料 → 說明需要連線。通過後交給 children（已綁定的 /me）。 */
export function LifeBoundGate({ title, children }: { title: string; children: (me: LifeMeBound) => ReactNode }) {
  const lifeQuery = useLifeMe();
  const meQuery = useMe();
  const online = useOnline();
  const data = lifeQuery.data;

  if (meQuery.data?.role === "super_admin" || (data && !data.enabled)) return <Empty title={title} />;
  if (!data) {
    if (!online) return <Empty title={title} message="目前離線：野球人生需要連線，恢復連線後會自動讀取。" offline />;
    if (lifeQuery.isError) return <Empty title={title} message="暫時無法讀取野球人生的資料，請稍後再試。" />;
    return <LoadingBlock />;
  }
  if (!isLifeBound(data)) {
    const message = data.enabled && data.binding.state === "unbound" ? data.binding.message : undefined;
    return <Empty title={title} message={message} />;
  }
  return <>{children(data)}</>;
}

/** 角色首頁、賽後卡、挑戰、收藏室共用：再加上「還沒有角色或還是草稿 → 導向創角」；
 * 本季已封季但角色沒有完成創角 → 說明並連到歷代角色。都通過才畫內容。 */
export function LifeGate({
  title,
  children,
}: {
  title: string;
  children: (me: LifeMeBound, character: LifeCharacter) => ReactNode;
}) {
  return (
    <LifeBoundGate title={title}>
      {(data) => {
        const character = data.character;
        if (character && character.status === "archived" && !character.activated_at) {
          return (
            <Empty
              title={title}
              message="本季已封季。這一季的角色沒有完成創角，所以沒有收藏與年度球探報告。"
              action={<Button as={RouterLink} href={LIFE_SEASONS_PATH} variant="secondary" label="看歷代角色" />}
            />
          );
        }
        if (!character || character.status === "draft") {
          const canCreate = data.player.can_create;
          const message = !character ? "本季還沒有角色。" : "創角進行中，可以從上次的步驟繼續。";
          const label = !character ? "開始創角" : "繼續創角";
          return (
            <Empty
              title={title}
              message={canCreate ? message : `${message}目前不能建立或繼續創角，如有疑問請聯絡聯盟管理員。`}
              action={
                <div className="flex flex-wrap justify-center gap-2">
                  {canCreate && <Button as={RouterLink} href={LIFE_CREATE_PATH} variant="primary" label={label} />}
                  <PastCharactersLink currentId={character?.id ?? null} />
                </div>
              }
              icon
            />
          );
        }
        return children(data, character);
      }}
    </LifeBoundGate>
  );
}

/** 新一季還沒創角或草稿未完成時的次要入口：本人有其他季的角色才顯示「看歷代角色」。
 * 在綁定檢查之後才讀歷代清單（super_admin、未綁定不會發出請求）。 */
function PastCharactersLink({ currentId }: { currentId: number | null }) {
  const history = useCharacterHistory();
  const hasPast = (history.data?.items ?? []).some((item) => item.character_id !== currentId);
  if (!hasPast) return null;
  return <Button as={RouterLink} href={LIFE_SEASONS_PATH} variant="secondary" label="看歷代角色" />;
}

export function Empty({
  title,
  message = "這個頁面目前沒有內容。",
  action,
  offline = false,
  icon = false,
}: {
  title: string;
  message?: string;
  action?: ReactNode;
  offline?: boolean;
  icon?: boolean;
}) {
  return (
    <div className="max-w-3xl">
      <PageHeader title={title} />
      <EmptyState message={message} action={action} icon={offline ? WifiOff : icon ? Sparkles : undefined} />
    </div>
  );
}
