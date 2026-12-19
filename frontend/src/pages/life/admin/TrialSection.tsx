import { Button } from "@astryxdesign/core/Button";
import { Text } from "@astryxdesign/core/Text";
import { useMutation } from "@tanstack/react-query";
import { Equal, GitCompareArrows } from "lucide-react";
import { useId, useState } from "react";

import type { AttributeCode, LineageCode } from "@/api/life";
import { type TrialInput, type TrialResult, runLifeTrial } from "@/api/lifeAdmin";
import { TRIAL_LIMITS } from "@/life/admin/adminCodes";
import { adminErrorMessage } from "@/life/admin/adminQueries";
import { ATTRIBUTE_LABELS as ATTRIBUTE_NAMES, ATTRIBUTE_ORDER as ATTRIBUTE_CODES, LINEAGES } from "@/life/catalog";
import { eventLabel, signed } from "@/life/cardCodes";

import { AdminSection, ErrorNotice } from "./AdminParts";

const DEFAULT_ATTRIBUTE = 40;

const BATTING: [string, string][] = [
  ["pa", "打席"], ["ab", "打數"], ["h", "安打"], ["b2", "二壘打"], ["b3", "三壘打"], ["hr", "全壘打"],
  ["rbi", "打點"], ["bb", "四壞"], ["hp", "觸身"], ["sh", "犧牲觸擊"], ["sf", "高飛犧牲打"], ["so", "三振"],
  ["sb", "盜壘"], ["cs", "盜壘出局"], ["r", "得分"], ["e", "失誤"],
];
const PITCHING: [string, string][] = [
  ["outs", "出局數"], ["bf", "面對打者"], ["h", "被安打"], ["hr", "被全壘打"], ["bb", "四壞"], ["hp", "觸身"],
  ["so", "三振"], ["r", "失分"], ["er", "自責分"],
];
const POSITIONS = ["P", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "DH"];
const TEAM_RESULTS: [TrialInput["team_result"], string][] = [
  ["win", "勝"], ["loss", "敗"], ["tie", "和"], ["unknown", "未知"],
];

const zeros = (fields: [string, string][]) => Object.fromEntries(fields.map(([k]) => [k, 0]));

/** 規則試算（設計 §10.2）：假想的單場成績，比較生效版本與目前設定的增量。純計算，不影響任何角色。 */
export function TrialSection() {
  const formId = useId();
  const [lineage, setLineage] = useState<LineageCode>("batter");
  const [teamResult, setTeamResult] = useState<TrialInput["team_result"]>("win");
  const [isMvp, setIsMvp] = useState(false);
  const [customAttrs, setCustomAttrs] = useState(false);
  const [attrs, setAttrs] = useState<Record<AttributeCode, number>>(
    Object.fromEntries(ATTRIBUTE_CODES.map((c) => [c, DEFAULT_ATTRIBUTE])) as Record<AttributeCode, number>,
  );
  const [batting, setBatting] = useState<Record<string, number>>({ ...zeros(BATTING), pa: 4, ab: 4, h: 1 });
  const [pitching, setPitching] = useState<Record<string, number>>(zeros(PITCHING));
  const [positions, setPositions] = useState<string[]>([]);
  const trial = useMutation({
    mutationFn: () =>
      runLifeTrial({
        lineage,
        team_result: teamResult,
        is_mvp: isMvp,
        initial_attributes: customAttrs ? attrs : null,
        batting: { ...batting, position_codes: positions },
        pitching,
      }),
  });

  return (
    <AdminSection id="life-admin-trial" title="規則試算">
      <Text as="p" type="supporting">
        輸入一場假想的成績，比較「生效中的版本」與「目前的能力設定」各會帶來多少成長。只是計算，不會影響任何角色或記錄。
      </Text>
      <form
        id={formId}
        className="grid gap-4"
        onSubmit={(e) => {
          e.preventDefault();
          trial.mutate();
        }}
      >
        <div className="life-admin-fields">
          <label className="life-admin-field">
            <span>流派</span>
            <select className="life-admin-select" value={lineage} onChange={(e) => setLineage(e.target.value as LineageCode)}>
              {LINEAGES.map((l) => (
                <option key={l.code} value={l.code}>
                  {l.name}
                </option>
              ))}
            </select>
          </label>
          <label className="life-admin-field">
            <span>球隊結果</span>
            <select
              className="life-admin-select"
              value={teamResult}
              onChange={(e) => setTeamResult(e.target.value as TrialInput["team_result"])}
            >
              {TEAM_RESULTS.map(([v, label]) => (
                <option key={v} value={v}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className="life-toggle">
            <input type="checkbox" checked={isMvp} onChange={(e) => setIsMvp(e.target.checked)} />
            單場 MVP
          </label>
        </div>

        <fieldset className="life-admin-fieldset">
          <legend>起始屬性</legend>
          <label className="life-toggle">
            <input type="checkbox" checked={customAttrs} onChange={(e) => setCustomAttrs(e.target.checked)} />
            自訂起始屬性（不勾選時八項都用 {DEFAULT_ATTRIBUTE}）
          </label>
          {customAttrs && (
            <NumberGrid
              fields={ATTRIBUTE_CODES.map((c) => [c, ATTRIBUTE_NAMES[c]])}
              values={attrs}
              max={99}
              onChange={(k, v) => setAttrs((prev) => ({ ...prev, [k]: v }))}
            />
          )}
        </fieldset>

        <fieldset className="life-admin-fieldset">
          <legend>打擊</legend>
          <NumberGrid fields={BATTING} values={batting} max={TRIAL_LIMITS.count} onChange={(k, v) => setBatting((p) => ({ ...p, [k]: v }))} />
          <div className="life-admin-positions" role="group" aria-label="守備位置">
            {POSITIONS.map((code) => (
              <label key={code} className="life-toggle">
                <input
                  type="checkbox"
                  checked={positions.includes(code)}
                  onChange={(e) =>
                    setPositions((prev) => (e.target.checked ? [...prev, code] : prev.filter((p) => p !== code)))
                  }
                />
                {code}
              </label>
            ))}
          </div>
        </fieldset>

        <fieldset className="life-admin-fieldset">
          <legend>投球</legend>
          <NumberGrid
            fields={PITCHING}
            values={pitching}
            max={TRIAL_LIMITS.count}
            maxByKey={{ outs: TRIAL_LIMITS.outs }}
            onChange={(k, v) => setPitching((p) => ({ ...p, [k]: v }))} />
        </fieldset>

        <div>
          <Button type="submit" label="試算" icon={<GitCompareArrows aria-hidden className="size-4" />} isLoading={trial.isPending} />
        </div>
      </form>
      <ErrorNotice message={trial.error ? adminErrorMessage(trial.error) : null} />
      {trial.data && <TrialTable result={trial.data} />}
    </AdminSection>
  );
}

function NumberGrid({
  fields,
  values,
  max,
  maxByKey = {},
  onChange,
}: {
  fields: [string, string][];
  values: Record<string, number>;
  max: number;
  /** 個別欄位的上限（與後端 schemas_admin 一致，例如出局數 60）。 */
  maxByKey?: Record<string, number>;
  onChange: (key: string, value: number) => void;
}) {
  return (
    <div className="life-admin-numbers">
      {fields.map(([key, label]) => (
        <label key={key} className="life-admin-field">
          <span>{label}</span>
          <input
            type="number"
            inputMode="numeric"
            className="life-admin-input"
            min={0}
            max={maxByKey[key] ?? max}
            value={values[key]}
            onChange={(e) => onChange(key, e.target.value === "" ? 0 : Math.trunc(Number(e.target.value)))}
          />
        </label>
      ))}
    </div>
  );
}

function sources(attr: TrialResult["draft"]["attributes"][number]): string {
  const counted = attr.events.map((e) => `${eventLabel(e.code)} ${e.count} 次`);
  const skipped = attr.skipped_events.map((c) => `${eventLabel(c)}（未記錄，不計入）`);
  return [...counted, ...skipped].join("、") || "沒有成長來源";
}

function TrialTable({ result }: { result: TrialResult }) {
  const eff = new Map(result.effective?.attributes.map((a) => [a.code, a]) ?? []);
  return (
    <div className="grid gap-2" role="status">
      <Text as="p">
        {result.effective
          ? `比較：生效中的第 ${result.effective.ruleset_version} 版 與 目前的能力設定。`
          : "目前還沒有任何版本，只列出依目前能力設定的結果。"}
        {result.differs.length === 0 ? " 兩邊結果相同。" : ` 有 ${result.differs.length} 項不同。`}
      </Text>
      <div className="life-admin-table-wrap">
        <table className="life-admin-table">
          <caption className="sr-only">規則試算結果</caption>
          <thead>
            <tr>
              <th scope="col">屬性</th>
              {result.effective && <th scope="col">生效版本</th>}
              <th scope="col">目前設定</th>
            </tr>
          </thead>
          <tbody>
            {result.draft.attributes.map((d) => {
              const e = eff.get(d.code);
              const differs = result.differs.includes(d.code);
              return (
                <tr key={d.code} data-differs={differs || undefined}>
                  <th scope="row">
                    {ATTRIBUTE_NAMES[d.code]}
                    {differs ? (
                      <span className="life-chip">
                        <GitCompareArrows aria-hidden className="size-3" />
                        不同
                      </span>
                    ) : (
                      <span className="sr-only">（相同）</span>
                    )}
                    {!differs && result.effective && <Equal aria-hidden className="size-3 inline" />}
                  </th>
                  {result.effective && (
                    <td>
                      <span className="stat-figure">{e ? signed(e.delta) : "—"}</span>
                      <div className="life-admin-sources">{e ? sources(e) : ""}</div>
                    </td>
                  )}
                  <td>
                    <span className="stat-figure">{signed(d.delta)}</span>
                    <div className="life-admin-sources">{sources(d)}</div>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
