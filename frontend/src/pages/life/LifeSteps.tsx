import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { CircleAlert, CircleCheck, Lock } from "lucide-react";

import type { AttributeCode, LineageCode, OriginCode } from "@/api/life";
import {
  ATTRIBUTE_LABELS,
  ATTRIBUTE_ORDER,
  CAPABILITY_STATE_LABELS,
  LINEAGES,
  ORIGINS,
  favoredAttributes,
  lineageInfo,
  missingSignals,
  originBaseline,
  sumAttributes,
} from "@/life/catalog";
import type { LineageInfo } from "@/life/catalog";

function bonusText(bonus: Partial<Record<AttributeCode, number>>): string {
  const parts = ATTRIBUTE_ORDER.filter((a) => bonus[a]).map((a) => `${ATTRIBUTE_LABELS[a]} +${bonus[a]}`);
  return parts.length === ATTRIBUTE_ORDER.length ? "八項各 +2" : parts.join("、");
}

export function LockedNote() {
  return (
    <p className="flex items-center gap-2">
      <Lock aria-hidden className="size-4 shrink-0" />
      <Text>已經擲骰，出身與流派已鎖定，不能再改。</Text>
    </p>
  );
}

/** 出身：五個並列比較，列出各項增量與總點數（規格 §13.1、§2.3）。 */
export function OriginStep({
  value,
  locked,
  onChange,
  onNext,
  onBack,
}: {
  value: OriginCode | null;
  locked: boolean;
  onChange: (code: OriginCode) => void;
  onNext: () => void;
  onBack: () => void;
}) {
  return (
    <Card padding={4}>
      <div className="grid gap-4">
        <Heading level={2}>選擇出身地</Heading>
        <Text as="p" type="supporting">
          出身決定基礎點數。每項基礎 30，再加上出身加成；擲骰之前都可以回來改。
        </Text>
        {locked && <LockedNote />}

        <table className="life-compare">
          <caption className="mb-2 text-left font-bold">五個出身的初始值比較（擲骰前）</caption>
          <thead>
            <tr>
              <th scope="col">屬性</th>
              {ORIGINS.map((o) => (
                <th scope="col" key={o.code} className={o.code === value ? "life-selected" : undefined}>
                  {o.name}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {ATTRIBUTE_ORDER.map((a) => (
              <tr key={a}>
                <th scope="row" className="font-normal">
                  {ATTRIBUTE_LABELS[a]}
                </th>
                {ORIGINS.map((o) => (
                  <td key={o.code} className={`stat-figure ${o.code === value ? "life-selected" : ""}`}>
                    {o.bonus[a] ? `+${o.bonus[a]}` : "—"}
                  </td>
                ))}
              </tr>
            ))}
            <tr>
              <th scope="row">總點數</th>
              {ORIGINS.map((o) => (
                <td key={o.code} className={`stat-figure ${o.code === value ? "life-selected" : ""}`}>
                  {sumAttributes(originBaseline(o.code))}
                </td>
              ))}
            </tr>
          </tbody>
        </table>

        <fieldset className="grid gap-2" disabled={locked}>
          <legend className="mb-2 font-bold">出身地</legend>
          {ORIGINS.map((o) => (
            <label key={o.code} className="life-choice">
              <span className="flex items-center gap-2">
                <input
                  type="radio"
                  name="life-origin"
                  value={o.code}
                  checked={value === o.code}
                  onChange={() => onChange(o.code)}
                />
                <span className="font-bold">{o.name}</span>
                <span>（{o.style}）</span>
              </span>
              <Text type="supporting">
                {bonusText(o.bonus)}；總點數 {sumAttributes(originBaseline(o.code))}
              </Text>
            </label>
          ))}
        </fieldset>
        <Text as="p" type="supporting" size="sm">
          均衡型總點數略高但沒有特別突出的項目；其他出身有突出項目。各出身的長期期望設計為相當。
        </Text>

        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="secondary" label="上一步" onClick={onBack} />
          <Button type="button" variant="primary" label="下一步：選流派" onClick={onNext} isDisabled={!value} />
        </div>
      </div>
    </Card>
  );
}

function weightText(lineage: LineageInfo): string {
  if (lineage.phaseWeights) {
    const [early, mid, late] = lineage.phaseWeights;
    return `賽季前 1/3 權重 ×${early.toFixed(1)}、中段 ×${mid.toFixed(1)}、後 1/3 ×${late.toFixed(1)}`;
  }
  const groups = new Map<number, AttributeCode[]>();
  for (const a of ATTRIBUTE_ORDER) {
    const w = lineage.weights![a];
    groups.set(w, [...(groups.get(w) ?? []), a]);
  }
  if (groups.size === 1) return `八項權重都是 ×${[...groups.keys()][0].toFixed(1)}`;
  return [...groups.entries()]
    .sort((x, y) => y[0] - x[0])
    .map(([w, attrs]) => `${attrs.map((a) => ATTRIBUTE_LABELS[a]).join("、")} ×${w.toFixed(1)}`)
    .join("；");
}

/** 流派：預覽上限、加權屬性、聯盟沒有記錄的訊號（規格 §13.1、§2.4）。 */
export function LineageStep({
  value,
  locked,
  capabilities,
  busy,
  offline,
  onChange,
  onNext,
  onBack,
}: {
  value: LineageCode | null;
  locked: boolean;
  capabilities: Record<string, string>;
  busy: boolean;
  offline: boolean;
  onChange: (code: LineageCode) => void;
  onNext: () => void;
  onBack: () => void;
}) {
  const selected = lineageInfo(value);
  const missing = selected ? missingSignals(selected, capabilities) : [];
  return (
    <Card padding={4}>
      <div className="grid gap-4">
        <Heading level={2}>選擇流派</Heading>
        <Text as="p" type="supporting">
          流派決定每項屬性的成長權重，在比賽結算時才加權，不會改變初始值。
        </Text>
        {locked && <LockedNote />}
        <fieldset className="grid gap-2" disabled={locked}>
          <legend className="mb-2 font-bold">流派</legend>
          {LINEAGES.map((l) => (
            <label key={l.code} className="life-choice">
              <span className="flex flex-wrap items-center gap-2">
                <input
                  type="radio"
                  name="life-lineage"
                  value={l.code}
                  checked={value === l.code}
                  onChange={() => onChange(l.code)}
                />
                <span className="font-bold">{l.name}</span>
                <span>（{l.imagery}）</span>
                <span>單項上限 {l.cap}</span>
              </span>
              <Text type="supporting">{l.summary}</Text>
              <Text type="supporting" size="sm">
                {weightText(l)}
              </Text>
            </label>
          ))}
        </fieldset>

        {selected && (
          <section aria-label="這個流派用到的紀錄" className="grid gap-2">
            <Heading level={3}>{selected.name}：聯盟紀錄檢查</Heading>
            {favoredAttributes(selected).length > 0 && (
              <Text as="p">加權屬性：{favoredAttributes(selected).map((a) => ATTRIBUTE_LABELS[a]).join("、")}</Text>
            )}
            {missing.length === 0 ? (
              <p className="flex items-center gap-2">
                <CircleCheck aria-hidden className="size-4 shrink-0" />
                <Text>這個流派用到的紀錄，聯盟都有完整記錄。</Text>
              </p>
            ) : (
              <>
                <p className="flex items-start gap-2">
                  <CircleAlert aria-hidden className="mt-1 size-4 shrink-0" />
                  <Text>
                    以下紀錄聯盟目前沒有完整提供，對應的成長來源會暫停，不會扣分，也不會因此判定失敗：
                  </Text>
                </p>
                <ul className="ml-6 list-disc">
                  {missing.map((m) => (
                    <li key={m.key}>
                      <Text>
                        {m.label}：{CAPABILITY_STATE_LABELS[m.state] ?? m.state}
                        {m.attributes.length > 0 && `（影響 ${m.attributes.map((a) => ATTRIBUTE_LABELS[a]).join("、")}）`}
                        {m.key === "season_frozen_dates" && "，素人出身全季權重改為 ×1"}
                      </Text>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        )}

        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="secondary" label="上一步：出身" onClick={onBack} isDisabled={busy} />
          <Button
            type="button"
            variant="primary"
            label={locked ? "下一步：配點" : "下一步：擲骰"}
            onClick={onNext}
            isDisabled={!value || busy || (offline && !locked)}
            isLoading={busy}
          />
        </div>
      </div>
    </Card>
  );
}
