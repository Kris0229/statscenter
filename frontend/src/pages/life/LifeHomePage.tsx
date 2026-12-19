import { Banner } from "@astryxdesign/core/Banner";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { Archive, BellDot, CircleAlert, FileText, History, WifiOff } from "lucide-react";

import type { LifeCharacter, LifeMeBound } from "@/api/life";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { lineageInfo, originInfo, topTwo } from "@/life/catalog";
import { useCharacterState } from "@/life/cardQueries";
import { lifeErrorMessage } from "@/life/errors";
import { LIFE_SEASONS_PATH, lifeSeasonReportPath } from "@/life/paths";
import { useLifeMe } from "@/life/useLifeMe";
import { useOnline } from "@/life/useOnline";

import { AttributeTable } from "./AttributeTable";
import { ActiveChallengeSummary, LifeLinks, NextMilestone } from "./ChallengeParts";
import { ScoutReport } from "./ConfirmAndReport";
import { CardSummaryItem, GrowthList } from "./GrowthList";
import { LifeGate } from "./LifeGate";
import { RadarChart } from "./RadarChart";
import "./lifeCreate.css";

const TAIPEI = new Intl.DateTimeFormat("zh-TW", {
  timeZone: "Asia/Taipei",
  month: "numeric",
  day: "numeric",
  hour: "2-digit",
  minute: "2-digit",
});

/** 角色首頁（BL11b；規格 §13.2、§13.3）。 */
export function LifeHomePage() {
  return <LifeGate title="野球人生">{(me, character) => <LifeHome me={me} character={character} />}</LifeGate>;
}

function LifeHome({ me, character }: { me: LifeMeBound; character: LifeCharacter }) {
  const online = useOnline();
  const lifeQuery = useLifeMe();
  const stateQuery = useCharacterState(character.id);
  const state = stateQuery.data;
  const origin = originInfo(character.origin_code);
  const lineage = lineageInfo(character.lineage_code);
  const latest = me.latest_card;
  const rookie = state ? state.settled_games_count === 0 : false;

  return (
    <div className="grid max-w-3xl gap-4">
      <PageHeader title="野球人生" description={me.season ? me.season.name : undefined} />

      {!online && (
        <Banner
          status="warning"
          icon={<WifiOff aria-hidden className="size-4" />}
          title={`目前離線：顯示的是${
            lifeQuery.dataUpdatedAt ? ` ${TAIPEI.format(new Date(lifeQuery.dataUpdatedAt))} ` : "先前"
          }讀取的內容（上次同步時間）。置頂、已讀與新的賽後卡需要連線。`}
        />
      )}

      <Card padding={4}>
        <div className="grid gap-2">
          <Heading level={2}>{me.player.name}</Heading>
          <dl className="grid gap-1">
            <Row label="賽季" value={me.season ? `${me.season.name}（${me.season.year}）` : "—"} />
            <Row label="球隊" value={me.player.team_name ?? "—"} />
            <Row label="出身" value={origin ? `${origin.name}（${origin.style}）` : "—"} />
            <Row label="流派" value={lineage ? `${lineage.name}（${lineage.imagery}）` : "—"} />
          </dl>
          {character.status === "archived" && (
            <div className="grid gap-2" data-testid="season-archived">
              <p className="flex items-center gap-2">
                <Archive aria-hidden className="size-4 shrink-0" />
                <Text>本季已封季，角色已封存。賽後卡、徽章與置頂都還在，挑戰只能查看。</Text>
              </p>
              <span className="flex flex-wrap gap-x-4 gap-y-1">
                <RouterLink href={lifeSeasonReportPath(character.id)} className="life-inline-link">
                  <FileText aria-hidden className="size-4 shrink-0" />
                  看本季的年度球探報告
                </RouterLink>
                <RouterLink href={LIFE_SEASONS_PATH} className="life-inline-link">
                  <History aria-hidden className="size-4 shrink-0" />
                  歷代角色
                </RouterLink>
              </span>
            </div>
          )}
        </div>
      </Card>

      <Card padding={4}>
        <section className="grid gap-3" aria-label="下一場目標與里程碑">
          {character.status === "archived" ? (
            <div className="grid gap-1">
              <span className="font-bold">下一場目標</span>
              <Text type="supporting">本季已封季，不能再選挑戰；以前的挑戰結果可以在挑戰頁查看。</Text>
            </div>
          ) : (
            <ActiveChallengeSummary me={me} />
          )}
          {character.status === "active" && <NextMilestone me={me} characterId={character.id} />}
          <LifeLinks />
        </section>
      </Card>

      <div role="status" aria-live="polite">
        {me.unread_count > 0 && (
          <Banner
            status="info"
            icon={<BellDot aria-hidden className="size-4" />}
            title={`有 ${me.unread_count} 張新的賽後卡。打開就會標為已讀，不需要逐張點完。`}
          />
        )}
      </div>

      {latest && (
        <Card padding={4}>
          <section className="grid gap-2" aria-labelledby="life-latest-heading">
            <Heading level={2} id="life-latest-heading">
              最新一場
            </Heading>
            <CardSummaryItem card={latest} />
          </section>
        </Card>
      )}

      {stateQuery.isPending ? (
        <Text type="supporting">讀取八項屬性中…</Text>
      ) : stateQuery.isError || !state ? (
        <p className="flex items-start gap-2">
          <CircleAlert aria-hidden className="mt-1 size-4 shrink-0" />
          <Text>{lifeErrorMessage(stateQuery.error)}</Text>
        </p>
      ) : rookie && character.initial_attributes ? (
        <ScoutReport
          data={{
            attributes: character.initial_attributes,
            total: character.total ?? 0,
            top: character.top_attributes ?? topTwo(character.initial_attributes),
            activatedAt: character.activated_at,
            origin: character.origin_code,
            lineage: character.lineage_code,
          }}
          playerName={me.player.name}
          playerId={me.player.id}
          actions={
            <Text as="p" type="supporting">
              還沒有計入成長的比賽。正式比賽定稿後，這裡會改成目前的八項屬性。
            </Text>
          }
        />
      ) : state.current_attributes ? (
        <Card padding={4}>
          <section className="grid gap-4" aria-labelledby="life-current-heading">
            <Heading level={2} id="life-current-heading">
              目前八項屬性
            </Heading>
            <div className="grid items-start gap-6 md:grid-cols-2">
              <div className="flex justify-center">
                <RadarChart
                  values={state.current_attributes}
                  title={`${me.player.name} 的八項目前數值雷達圖`}
                  valuesLabel="八項目前數值"
                />
              </div>
              <AttributeTable
                caption="八項目前數值與本季高點"
                values={state.current_attributes}
                valueHeader="目前"
                peaks={state.season_peaks}
              />
            </div>
            <Text as="p" type="supporting">
              已結算 <span className="stat-figure">{state.settled_games_count}</span> 場（含不計成長的場次）
              {state.last_settled_at && `，最後更新 ${TAIPEI.format(new Date(state.last_settled_at))}（台北時間）`}。
              數值只依正式比賽的紀錄計算；重看、置頂不會改變數值。
            </Text>
          </section>
        </Card>
      ) : null}

      <GrowthList characterId={character.id} />
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-wrap gap-2">
      <dt className="font-bold">{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
