import { Text } from "@astryxdesign/core/Text";
import {
  Ban,
  ChevronDown,
  ChevronRight,
  CircleCheck,
  Hourglass,
  PencilLine,
  RefreshCcw,
  ShieldQuestion,
  TrendingUp,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { useId, useState } from "react";

import type { CardAttributeChange, CardState, CardStats } from "@/api/life";
import { ATTRIBUTE_LABELS, ATTRIBUTE_ORDER, attributeName } from "@/life/catalog";
import {
  BATTING_FIELDS,
  BB_HP_LABEL,
  PITCHING_FIELDS,
  appearanceStatus,
  cardState,
  eventLabel,
  inningsText,
  isNegative,
  isZero,
  signed,
  skippedReason,
} from "@/life/cardCodes";

const NOT_RECORDED_TEXT = "本聯盟未記錄";

const STATE_ICONS: Record<CardState, LucideIcon> = {
  ready: CircleCheck,
  pending: Hourglass,
  revising: PencilLine,
  cancelled: Ban,
  needs_review: ShieldQuestion,
};

/** 卡片狀態：圖示＋文字（不只靠顏色）。 */
export function CardStateTag({ state, withDescription = false }: { state: string; withDescription?: boolean }) {
  const Icon = STATE_ICONS[state as CardState] ?? Hourglass;
  const info = cardState(state);
  return (
    <span className="life-state" data-state={state}>
      <Icon aria-hidden className="size-4 shrink-0" />
      <span>
        {info.label}
        {withDescription && `：${info.description}`}
      </span>
    </span>
  );
}

function StatGrid({
  title,
  rows,
}: {
  title: string;
  rows: { key: string; label: string; value: string; missing: boolean }[];
}) {
  return (
    <section className="grid gap-2" aria-label={title}>
      <h3 className="font-bold">{title}</h3>
      <dl className="life-stat-grid">
        {rows.map((row) => (
          <div key={row.key} data-missing={row.missing || undefined}>
            <dt>{row.label}</dt>
            <dd className={row.missing ? undefined : "stat-figure"}>{row.value}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

/** 個人打擊與投球紀錄。stats.not_recorded 裡的欄位顯示「本聯盟未記錄」而不是 0。
 * 投打兼任時兩者都列在同一張卡。 */
export function CardStatsBlock({ stats }: { stats: CardStats }) {
  const missing = new Set(stats.not_recorded);
  const pitched = stats.pitching.outs > 0 || stats.pitching.bf > 0;
  const showPitching = stats.is_two_way || pitched;
  const batted = stats.batting.pa > 0;
  const showBatting = stats.is_two_way || batted || !showPitching;
  // 保送與觸身沒有分開記錄時（試辦預設），兩格改成一格合計，值直接用後端的 bb_hp。
  const combineBbHp = missing.has("batting.bb") || missing.has("batting.hp");
  const battingRows = BATTING_FIELDS.flatMap(([key, label]) => {
    if (combineBbHp && key === "hp") return [];
    if (combineBbHp && key === "bb") {
      const bbHp = stats.batting.bb_hp;
      const isMissing = missing.has("batting.bb_hp") || bbHp === null || bbHp === undefined;
      return [{ key: "bb_hp", label: BB_HP_LABEL, missing: isMissing, value: isMissing ? NOT_RECORDED_TEXT : String(bbHp) }];
    }
    const isMissing = missing.has(`batting.${key}`);
    const value = stats.batting[key as keyof typeof stats.batting];
    return [{ key, label, missing: isMissing, value: isMissing ? NOT_RECORDED_TEXT : String(value) }];
  });
  const pitchingRows = PITCHING_FIELDS.map(([key, label]) => {
    const isMissing = missing.has(`pitching.${key}`);
    const value = stats.pitching[key as keyof typeof stats.pitching];
    const text = key === "outs" ? inningsText(value) : String(value);
    return { key, label, missing: isMissing, value: isMissing ? NOT_RECORDED_TEXT : text };
  });
  const positions = missing.has("batting.position_codes")
    ? NOT_RECORDED_TEXT
    : stats.batting.position_codes.length > 0
      ? stats.batting.position_codes.join("、")
      : null;
  const mvp = missing.has("is_mvp") ? NOT_RECORDED_TEXT : stats.is_mvp ? "本場 MVP" : null;

  return (
    <div className="grid gap-4">
      <dl className="grid gap-1">
        <div className="flex flex-wrap gap-2">
          <dt className="font-bold">出賽</dt>
          <dd>
            {appearanceStatus(stats.appearance_status)}
            {stats.is_two_way && "（投打兼任，合併在這張卡）"}
          </dd>
        </div>
        {positions && (
          <div className="flex flex-wrap gap-2">
            <dt className="font-bold">守備位置</dt>
            <dd>{positions}</dd>
          </div>
        )}
        {mvp && (
          <div className="flex flex-wrap gap-2">
            <dt className="font-bold">單場 MVP</dt>
            <dd>{mvp}</dd>
          </div>
        )}
      </dl>
      {showBatting && <StatGrid title="打擊" rows={battingRows} />}
      {showPitching && <StatGrid title="投球" rows={pitchingRows} />}
    </div>
  );
}

/** 增量：正數「+3.51」，負數（只會是缺賽調整）加上「狀態調整期」的圖示與文字。 */
export function DeltaText({ delta }: { delta: string }) {
  if (isNegative(delta)) {
    return (
      <span className="life-delta" data-trend="adjusting">
        <RefreshCcw aria-hidden className="size-4 shrink-0" />
        <span className="stat-figure">{delta}</span>
        <span>狀態調整期</span>
      </span>
    );
  }
  if (isZero(delta)) {
    return <span className="life-delta stat-figure">±0</span>;
  }
  return (
    <span className="life-delta" data-trend="up">
      <TrendingUp aria-hidden className="size-4 shrink-0" />
      <span className="stat-figure">{signed(delta)}</span>
    </span>
  );
}

function AttributeRow({ change }: { change: CardAttributeChange }) {
  const [open, setOpen] = useState(false);
  const panelId = useId();
  const hasDetail = change.events.length > 0 || change.skipped_events.length > 0;
  return (
    <li className="life-change-row">
      <div className="life-attr-head">
        <span className="font-bold">{attributeName(change.code)}</span>
        <span className="stat-figure">
          {change.before} → {change.after}
        </span>
        <DeltaText delta={change.delta} />
        {hasDetail && (
          <button
            type="button"
            className="life-disclosure"
            aria-expanded={open}
            aria-controls={panelId}
            onClick={() => setOpen((v) => !v)}
          >
            {open ? <ChevronDown aria-hidden className="size-4" /> : <ChevronRight aria-hidden className="size-4" />}
            <span>{open ? "收起來源" : "查看來源"}</span>
            <span className="sr-only">：{ATTRIBUTE_LABELS[change.code]}</span>
          </button>
        )}
      </div>
      {hasDetail && (
        <div id={panelId} hidden={!open} className="life-attr-detail">
          <ul aria-label={`${ATTRIBUTE_LABELS[change.code]}的來源`}>
            {change.events.map((ev, i) => (
              <li key={`${ev.code}-${i}`} data-testid={`source-${change.code}`}>
                {eventLabel(ev.code)} {ev.count} 次 → {change.code}{" "}
                <span className="stat-figure" data-contribution={ev.contribution}>
                  {signed(ev.contribution)}
                </span>
                {ev.code === "absence_adjustment" && "（下次出賽即回穩）"}
              </li>
            ))}
            {change.skipped_events.map((ev, i) => (
              <li key={`skip-${ev.code}-${i}`} className="life-skipped">
                {eventLabel(ev.code)}：{skippedReason(ev.reason)}，這項不計入
              </li>
            ))}
          </ul>
          {change.was_capped && <Text type="supporting">已達到流派的單項上限。</Text>}
          {change.was_floored && <Text type="supporting">已到保底線，數值不會再往下調整。</Text>}
        </div>
      )}
    </li>
  );
}

/** 八項屬性的前後值與增量，每項可展開看來源（數值直接用後端的 contribution，前端不換算）。 */
export function AttributeChanges({ attributes }: { attributes: CardAttributeChange[] }) {
  const sorted = [...attributes].sort((a, b) => ATTRIBUTE_ORDER.indexOf(a.code) - ATTRIBUTE_ORDER.indexOf(b.code));
  return <ul className="life-attr-list">{sorted.map((change) => <AttributeRow key={change.code} change={change} />)}</ul>;
}
