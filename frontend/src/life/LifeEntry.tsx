import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { BellDot, CircleAlert, Sparkles, UserRoundX } from "lucide-react";
import type { ReactNode } from "react";

import { isLifeBound } from "@/api/life";
import { RouterLink } from "@/components/RouterLink";

import { LIFE_HOME_PATH } from "./paths";
import { useLifeMe } from "./useLifeMe";

export const LIFE_CREATE_PATH = "/life/create";

/** 「野球人生」入口（規格 §9.1、§13.1）：只給本人看。
 * - 功能沒開、還在讀取、讀取失敗、super_admin：什麼都不顯示，也不顯示錯誤。
 * - `playerId` 有給（球員頁）：只有這位球員就是登入者綁定的球員時才顯示。
 * - 沒給（我的球隊）：未綁定時顯示「尚未連結球員，請聯絡聯盟管理員」。 */
export function LifeEntry({ playerId }: { playerId?: number }) {
  const { data, allowed } = useLifeMe();
  if (!allowed || !data || !data.enabled) return null;

  if (data.binding.state === "unbound") {
    if (playerId !== undefined) return null;
    return (
      <EntryCard>
        <p className="flex items-center gap-2">
          <UserRoundX aria-hidden className="size-4 shrink-0" />
          <Text>{data.binding.message}</Text>
        </p>
      </EntryCard>
    );
  }

  if (!isLifeBound(data)) return null;
  if (playerId !== undefined && data.player.id !== playerId) return null;

  const character = data.character;
  const canCreate = data.player.can_create;
  let status: string;
  let action: string | null;
  let href = LIFE_CREATE_PATH;
  if (character?.status === "active") {
    status = "本季角色已建立";
    action = "查看我的角色";
    href = LIFE_HOME_PATH;
  } else if (character?.status === "draft") {
    status = "創角進行中，可以從上次的步驟繼續";
    action = canCreate ? "繼續創角" : null;
  } else if (character) {
    status = "本季角色已封存";
    action = null;
  } else {
    status = "本季還沒有角色";
    action = canCreate ? "開始創角" : null;
  }

  return (
    <EntryCard>
      <p className="flex items-center gap-2">
        <Sparkles aria-hidden className="size-4 shrink-0" />
        <Text>{status}</Text>
      </p>
      {character?.status === "active" && data.unread_count > 0 && (
        <p className="flex items-center gap-2">
          <BellDot aria-hidden className="size-4 shrink-0" />
          <Text>有 {data.unread_count} 張新的賽後卡</Text>
        </p>
      )}
      {!canCreate && (!character || character.status === "draft") && (
        <p className="flex items-start gap-2">
          <CircleAlert aria-hidden className="mt-1 size-4 shrink-0" />
          <Text type="supporting">
            目前不能建立或繼續創角：球員或球隊不是在隊狀態，或聯盟沒有進行中的賽季。如有疑問請聯絡聯盟管理員。
          </Text>
        </p>
      )}
      {action && (
        <div>
          <Button as={RouterLink} href={href} label={action} variant="primary" size="sm" />
        </div>
      )}
    </EntryCard>
  );
}

function EntryCard({ children }: { children: ReactNode }) {
  return (
    <Card className="mb-6" padding={4}>
      <section aria-label="野球人生" className="grid gap-3">
        <Heading level={2}>野球人生</Heading>
        {children}
      </section>
    </Card>
  );
}
