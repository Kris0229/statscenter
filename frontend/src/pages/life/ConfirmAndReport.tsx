import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { CalendarClock, History, Lock } from "lucide-react";
import type { ReactNode } from "react";

import type { AttributeCode, LifeDraft, LineageCode, OriginCode } from "@/api/life";
import { RouterLink } from "@/components/RouterLink";
import { ATTRIBUTE_LABELS, attributeName, lineageInfo, originInfo } from "@/life/catalog";
import { LIFE_HOME_PATH } from "@/life/paths";

import { AttributeTable } from "./AttributeTable";
import { RadarChart } from "./RadarChart";

/** 確認：核對八項合計、流派、開通時間、季內鎖定說明（規格 §13.1）。 */
export function ConfirmStep({
  draft,
  busy,
  offline,
  onBack,
  onConfirm,
}: {
  draft: LifeDraft;
  busy: boolean;
  offline: boolean;
  onBack: () => void;
  onConfirm: () => void;
}) {
  const origin = originInfo(draft.origin_code);
  const lineage = lineageInfo(draft.lineage_code);
  return (
    <Card padding={4}>
      <div className="grid gap-4">
        <Heading level={2}>確認角色</Heading>
        <dl className="grid gap-1">
          <div className="flex flex-wrap gap-2">
            <dt className="font-bold">出身</dt>
            <dd>{origin ? `${origin.name}（${origin.style}）` : "—"}</dd>
          </div>
          <div className="flex flex-wrap gap-2">
            <dt className="font-bold">流派</dt>
            <dd>{lineage ? `${lineage.name}（${lineage.imagery}，單項上限 ${lineage.cap}）` : "—"}</dd>
          </div>
        </dl>
        <AttributeTable
          caption="八項初始值"
          values={draft.preview}
          breakdown={{ origin: origin?.bonus ?? {}, dice: draft.dice_totals }}
        />
        <p className="flex items-start gap-2">
          <CalendarClock aria-hidden className="mt-1 size-4 shrink-0" />
          <Text>
            開通時間：按下確認的那一刻（以伺服器時間為準）。之後開賽的正式比賽才會計入屬性成長。
          </Text>
        </p>
        <p className="flex items-start gap-2">
          <History aria-hidden className="mt-1 size-4 shrink-0" />
          <Text>
            季中創角：八項屬性只計入確認之後開賽的比賽。本季先前已定稿的場次仍會有賽後紀錄卡，但不回補屬性。
          </Text>
        </p>
        <p className="flex items-start gap-2">
          <Lock aria-hidden className="mt-1 size-4 shrink-0" />
          <Text>季內鎖定：確認後，本季的出身、流派與初始值都不能再改。下一季可以重新創角。</Text>
        </p>
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="secondary" label="返回調整配點" onClick={onBack} isDisabled={busy} />
          <Button
            type="button"
            variant="primary"
            label="確認建立角色"
            onClick={onConfirm}
            isDisabled={busy || offline || !draft.can_confirm}
            isLoading={busy}
          />
        </div>
      </div>
    </Card>
  );
}

const TAIPEI = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  year: "numeric",
  month: "long",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

export interface ReportData {
  attributes: Record<AttributeCode, number>;
  total: number;
  top: AttributeCode[];
  activatedAt: string | null;
  origin: OriginCode | null;
  lineage: LineageCode | null;
}

/** 新人球探報告：雷達圖加數值表、兩項優勢（規格 §13.1、§2.5）。
 * 預設的按鈕是「前往角色首頁」與「回到球員頁」；角色首頁內嵌時傳 actions={null}。 */
export function ScoutReport({
  data,
  playerName,
  playerId,
  actions,
}: {
  data: ReportData;
  playerName: string;
  playerId: number;
  actions?: ReactNode;
}) {
  const origin = originInfo(data.origin);
  const lineage = lineageInfo(data.lineage);
  const strengths = data.top.map((a) => `${attributeName(a)} ${data.attributes[a]}`).join("、");
  return (
    <Card padding={4}>
      <div className="grid gap-4">
        <Heading level={2}>新人球探報告</Heading>
        <Text as="p">
          {playerName}
          {origin && `｜${origin.name}`}
          {lineage && `｜${lineage.name}`}
        </Text>
        <div className="grid items-start gap-6 md:grid-cols-2">
          <div className="flex justify-center">
            <RadarChart values={data.attributes} title={`${playerName} 的八項初始值雷達圖`} />
          </div>
          <AttributeTable caption="八項初始值" values={data.attributes} highlight={data.top} />
        </div>
        <Text as="p">
          兩項優勢：<strong>{strengths}</strong>。總點數 <span className="stat-figure">{data.total}</span>。
        </Text>
        <Text as="p" type="supporting">
          球探筆記：{origin ? `${origin.style}出身，` : ""}
          {data.top.map((a) => ATTRIBUTE_LABELS[a]).join("與")}是目前最突出的兩項。之後的成長會依正式比賽的紀錄計算。
        </Text>
        {data.activatedAt && (
          <p className="flex items-center gap-2">
            <CalendarClock aria-hidden className="size-4 shrink-0" />
            <Text>開通時間：{TAIPEI.format(new Date(data.activatedAt))}（台北時間）</Text>
          </p>
        )}
        <p className="flex items-center gap-2">
          <Lock aria-hidden className="size-4 shrink-0" />
          <Text>本季的出身、流派與初始值已鎖定。</Text>
        </p>
        {actions === undefined ? (
          <div className="flex flex-wrap gap-2">
            <Button as={RouterLink} href={LIFE_HOME_PATH} variant="primary" label="前往角色首頁" />
            <Button as={RouterLink} href={`/players/${playerId}`} variant="secondary" label="回到球員頁" />
          </div>
        ) : (
          actions
        )}
      </div>
    </Card>
  );
}
