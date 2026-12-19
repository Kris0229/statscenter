import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Hourglass, Info, RefreshCw, WifiOff } from "lucide-react";
import { useEffect, useId, useState } from "react";
import type { ReactNode } from "react";

import { ApiError } from "@/api/client";
import type {
  AttributeCode,
  CharacterHistoryItem,
  SeasonSummary,
  SummaryBadgeHighlight,
  SummaryTemplateTrack,
} from "@/api/life";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { ATTRIBUTE_LABELS, ATTRIBUTE_ORDER, attributeName } from "@/life/catalog";
import { NOT_RECORDED_TEXT, badgeInfo } from "@/life/challengeCodes";
import { lifeErrorMessage } from "@/life/errors";
import { lifeSeasonPath } from "@/life/paths";
import { battingCells, gameDateText, pitchingCells, signed } from "@/life/cardCodes";
import {
  curvePoints,
  defaultCurveAttribute,
  gameLabel,
  evidenceTexts,
  sampleUnitText,
  valueScale,
} from "@/life/reportView";
import {
  SEASON_ERROR_MESSAGES,
  positioningNotice,
  styleDescription,
  styleDimension,
  taipeiDate,
  trackSide,
  triggerReason,
} from "@/life/seasonCodes";
import {
  SUMMARY_POLL_LIMIT,
  SUMMARY_RETRY_DEFAULT_SECONDS,
  SUMMARY_RETRY_MAX_SECONDS,
  lifeSummaryKey,
  useSeasonSummary,
} from "@/life/seasonQueries";
import { useOnline } from "@/life/useOnline";
import { useLifeViewScope } from "@/life/viewScope";

import { StatGrid } from "./CardParts";
import { LifeSeasonGate } from "./LifeSeasonPages";
import { RadarChart } from "./RadarChart";
import { SeasonContextNote } from "./SeasonParts";
import "./lifeCreate.css";

/** 年度球探報告（BL14b；規格 §5.2、§5.4、§13.2；設計 §12.3、§12.4）。M1 沒有分享圖與匯出。 */
export function LifeReportPage() {
  return (
    <LifeSeasonGate title="年度球探報告">
      {(_, item) => <ReportView key={item.character_id} item={item} />}
    </LifeSeasonGate>
  );
}

function ReportView({ item }: { item: CharacterHistoryItem }) {
  const queryClient = useQueryClient();
  const online = useOnline();
  const query = useSeasonSummary(item.character_id);
  const summary = query.data;
  const [polls, setPolls] = useState(0);

  // 202（產生中）：依 retry_after_seconds 自動重查，有次數上限；離開頁面時計時器清掉。
  const pending = summary?.status === "pending";
  const retryAfter = summary?.retry_after_seconds ?? null;
  useEffect(() => {
    if (!pending || polls >= SUMMARY_POLL_LIMIT || !online) return;
    const seconds = Math.min(Math.max(retryAfter ?? SUMMARY_RETRY_DEFAULT_SECONDS, 1), SUMMARY_RETRY_MAX_SECONDS);
    const timer = window.setTimeout(() => {
      setPolls((n) => n + 1);
      void queryClient.invalidateQueries({ queryKey: lifeSummaryKey(item.character_id) });
    }, seconds * 1000);
    return () => window.clearTimeout(timer);
  }, [pending, polls, online, retryAfter, queryClient, item.character_id]);

  function refreshNow() {
    setPolls(0);
    void queryClient.invalidateQueries({ queryKey: lifeSummaryKey(item.character_id) });
  }

  const header = (
    <>
      <div>
        <Button
          as={RouterLink}
          href={lifeSeasonPath(item.character_id)}
          variant="ghost"
          size="sm"
          label="回到這一季的回顧"
          icon={<ArrowLeft aria-hidden className="size-4" />}
        />
      </div>
      <PageHeader title={`年度球探報告：${item.season_name}`} />
      <SeasonContextNote item={item} />
      {!online && (
        <Banner
          status="warning"
          icon={<WifiOff aria-hidden className="size-4" />}
          title="目前離線：顯示的是先前讀取的內容，恢復連線後才會更新。"
        />
      )}
    </>
  );

  if (!summary) {
    let body;
    if (query.isError) {
      const err = query.error;
      const code = err instanceof ApiError ? err.code : undefined;
      if (err instanceof ApiError && err.status === 409 && (code === "season_not_closed" || code === "character_not_confirmed")) {
        body = <EmptyState message={SEASON_ERROR_MESSAGES[code]} />;
      } else if (err instanceof ApiError && err.status === 404) {
        body = <EmptyState message="找不到這份報告。" />;
      } else {
        body = (
          <EmptyState
            message={online ? lifeErrorMessage(err) : "目前離線：年度球探報告需要連線，恢復連線後再試。"}
            action={<Button type="button" variant="secondary" label="重新整理" onClick={refreshNow} />}
          />
        );
      }
    } else {
      body = <LoadingBlock />;
    }
    return (
      <div className="grid max-w-3xl gap-4">
        {header}
        {body}
      </div>
    );
  }

  if (summary.status !== "ready") {
    const stopped = polls >= SUMMARY_POLL_LIMIT;
    return (
      <div className="grid max-w-3xl gap-4">
        {header}
        <div role="status" aria-live="polite">
          <Banner
            status="info"
            icon={<Hourglass aria-hidden className="size-4" />}
            title="年度球探報告產生中"
            description={
              stopped
                ? "報告還在產生，這一頁先停止自動查看。稍後再回來，或按「重新整理」。"
                : "封季後由系統在背景產生，這一頁會自動重新查看。"
            }
            endContent={
              stopped ? (
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  label="重新整理"
                  icon={<RefreshCw aria-hidden className="size-4" />}
                  onClick={refreshNow}
                />
              ) : undefined
            }
          />
        </div>
      </div>
    );
  }

  return (
    <div className="grid max-w-3xl gap-4">
      {header}
      <VersionNote summary={summary} />
      <AttributesSection summary={summary} />
      <CurveSection summary={summary} />
      <HighlightsSection summary={summary} />
      <RealitySection summary={summary} />
      <StyleSection summary={summary} />
    </div>
  );
}

function VersionNote({ summary }: { summary: SeasonSummary }) {
  if (summary.is_updated && summary.version !== null) {
    return (
      <Banner
        status="info"
        icon={<RefreshCw aria-hidden className="size-4" />}
        title={`於 ${taipeiDate(summary.generated_at)} 更新（第 ${summary.version} 版）`}
        description={`${triggerReason(summary.trigger_reason)}。封季後比賽紀錄仍可修訂，報告會跟著產生新版本；新一季的角色不受影響。`}
      />
    );
  }
  return <Text type="supporting">於 {taipeiDate(summary.generated_at)} 產生。</Text>;
}

function Section({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <Card padding={4}>
      <section className="grid gap-3" aria-labelledby={id}>
        <Heading level={2} id={id}>
          {title}
        </Heading>
        {children}
      </section>
    </Card>
  );
}

function AttributesSection({ summary }: { summary: SeasonSummary }) {
  const a = summary.attributes;
  if (!a) return null;
  return (
    <Section id="life-report-attrs" title="新人與季末">
      <div className="grid justify-items-center gap-2">
        <RadarChart
          values={a.final}
          valuesLabel="季末"
          title="八項屬性雷達圖：新人時與季末對照"
          baseline={{ values: a.initial, label: "新人時" }}
        />
        <ul className="life-radar-legend" aria-hidden="true">
          <li>
            <svg width="20" height="8" viewBox="0 0 20 8">
              <line x1="0" y1="4" x2="20" y2="4" className="life-radar-shape" />
            </svg>
            季末
          </li>
          <li>
            <svg width="20" height="8" viewBox="0 0 20 8">
              <line x1="0" y1="4" x2="20" y2="4" className="life-radar-baseline" />
            </svg>
            新人時
          </li>
        </ul>
      </div>
      <div className="life-table-wrap">
        <table className="life-report-table">
          <caption className="sr-only">八項屬性：新人時、季末、本季變化與本季高點</caption>
          <thead>
            <tr>
              <th scope="col">屬性</th>
              <th scope="col">新人</th>
              <th scope="col">季末</th>
              <th scope="col">變化</th>
              <th scope="col">本季高點</th>
            </tr>
          </thead>
          <tbody>
            {ATTRIBUTE_ORDER.map((code) => (
              <tr key={code}>
                <th scope="row">{ATTRIBUTE_LABELS[code]}</th>
                <td className="stat-figure">{a.initial[code] ?? "—"}</td>
                <td className="stat-figure">{a.final[code] ?? "—"}</td>
                <td className="stat-figure">{a.deltas[code] !== undefined ? signed(a.deltas[code]) : "—"}</td>
                <td className="stat-figure">{a.season_peaks[code] ?? "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Text as="p" type="supporting">
        本季高點是這一季任何一場比賽後達到過的最高數值。
      </Text>
    </Section>
  );
}

const CHART_W = 320;
const CHART_H = 168;
const PAD = { left: 36, right: 12, top: 12, bottom: 28 };

function CurveSection({ summary }: { summary: SeasonSummary }) {
  const selectId = useId();
  const [attr, setAttr] = useState<AttributeCode>(() => defaultCurveAttribute(summary));
  const { cardPath } = useLifeViewScope();
  const points = curvePoints(summary, attr);
  const games = points.filter((p) => p.gameId !== null).length;

  return (
    <Section id="life-report-curve" title="成長曲線">
      <label htmlFor={selectId} className="flex flex-wrap items-center gap-2">
        <span className="font-bold">屬性</span>
        <select
          id={selectId}
          className="life-select"
          value={attr}
          onChange={(e) => setAttr(e.target.value as AttributeCode)}
        >
          {ATTRIBUTE_ORDER.map((code) => (
            <option key={code} value={code}>
              {attributeName(code)}
            </option>
          ))}
        </select>
      </label>
      {games === 0 ? (
        <Text type="supporting">這一季沒有比賽後的數值紀錄，只有創角時的數值。</Text>
      ) : (
        <>
          <CurveChart points={points} attrLabel={ATTRIBUTE_LABELS[attr]} />
          <details className="life-details">
            <summary>以表格檢視（{ATTRIBUTE_LABELS[attr]}逐場數值）</summary>
            <div className="life-table-wrap">
              <table className="life-report-table">
                <caption className="sr-only">{ATTRIBUTE_LABELS[attr]}逐場數值</caption>
                <thead>
                  <tr>
                    <th scope="col">比賽</th>
                    <th scope="col">數值</th>
                    <th scope="col">備註</th>
                  </tr>
                </thead>
                <tbody>
                  {points.map((p, i) => (
                    <tr key={`${p.gameId ?? "start"}:${i}`}>
                      <th scope="row">
                        {p.gameId === null ? (
                          p.label
                        ) : (
                          <RouterLink href={cardPath(p.gameId)} className="life-inline-link">
                            {gameLabel(p.label, p.opponent)}
                          </RouterLink>
                        )}
                      </th>
                      <td className="stat-figure">{p.value.toFixed(2)}</td>
                      <td>{p.gameId !== null && !p.countsForGrowth ? "不計入成長" : ""}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </>
      )}
    </Section>
  );
}

function CurveChart({ points, attrLabel }: { points: ReturnType<typeof curvePoints>; attrLabel: string }) {
  const values = points.map((p) => p.value);
  const { min, max, ticks } = valueScale(values);
  const plotW = CHART_W - PAD.left - PAD.right;
  const plotH = CHART_H - PAD.top - PAD.bottom;
  const x = (i: number) => PAD.left + (points.length === 1 ? plotW / 2 : (i / (points.length - 1)) * plotW);
  const y = (v: number) => PAD.top + plotH - ((v - min) / (max - min)) * plotH;
  const first = points[0];
  const last = points[points.length - 1];
  const description = `${attrLabel}從 ${first.value.toFixed(2)} 到 ${last.value.toFixed(2)}，共 ${points.length - 1} 場比賽。完整數值見下方表格。`;
  return (
    <figure className="life-curve">
      <svg viewBox={`0 0 ${CHART_W} ${CHART_H}`} role="img" aria-label={`${attrLabel}的成長曲線。${description}`}>
        {ticks.map((t) => (
          <g key={t}>
            <line x1={PAD.left} x2={CHART_W - PAD.right} y1={y(t)} y2={y(t)} className="life-curve-grid" />
            <text x={PAD.left - 6} y={y(t)} textAnchor="end" dominantBaseline="middle" className="life-curve-label">
              {t}
            </text>
          </g>
        ))}
        <polyline
          points={points.map((p, i) => `${x(i)},${y(p.value)}`).join(" ")}
          className="life-curve-line"
          fill="none"
        />
        {points.map((p, i) => (
          <circle
            key={i}
            cx={x(i)}
            cy={y(p.value)}
            r={4}
            className={p.countsForGrowth ? "life-curve-dot" : "life-curve-dot life-curve-dot-skip"}
          >
            <title>{`${p.gameId === null ? p.label : gameLabel(p.label, p.opponent)}：${p.value.toFixed(2)}`}</title>
          </circle>
        ))}
        <text x={PAD.left} y={CHART_H - 8} className="life-curve-label">
          創角時
        </text>
        <text x={CHART_W - PAD.right} y={CHART_H - 8} textAnchor="end" className="life-curve-label">
          {gameDateText(last.label)}
        </text>
      </svg>
      <figcaption className="life-card-note">{description}空心點是不計入成長的比賽。</figcaption>
    </figure>
  );
}

function BadgeLines({ items, label }: { items: SummaryBadgeHighlight[]; label: string }) {
  const { cardPath } = useLifeViewScope();
  if (items.length === 0) return null;
  return (
    <div className="grid gap-1">
      <h3 className="font-bold">{label}</h3>
      <ul className="life-plain-list" aria-label={label}>
        {items.map((b) => (
          <li key={`${b.badge_code}:${b.game_id}`} className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>{badgeInfo(b.badge_code).label}</span>
            <RouterLink href={cardPath(b.game_id)} className="life-inline-link">
              {b.game_date ? `${gameLabel(b.game_date, b.opponent)} 的賽後卡` : "看那場賽後卡"}
              <span className="sr-only">（{badgeInfo(b.badge_code).label}）</span>
            </RouterLink>
          </li>
        ))}
      </ul>
    </div>
  );
}

function HighlightsSection({ summary }: { summary: SeasonSummary }) {
  const { cardPath } = useLifeViewScope();
  const h = summary.highlights;
  if (!h) return null;
  const empty =
    h.milestone_badges.length + h.challenge_badges.length + h.top_growth_games.length + h.mvp_games.length === 0;
  return (
    <Section id="life-report-highlights" title="重要事件">
      {empty && <Text type="supporting">這一季沒有列出的重要事件。下面仍有這一季的個人紀錄。</Text>}
      <BadgeLines items={h.milestone_badges} label="里程碑" />
      <BadgeLines items={h.challenge_badges} label="挑戰紀念章" />
      {h.top_growth_games.length > 0 && (
        <div className="grid gap-1">
          <h3 className="font-bold">單場成長最多的比賽</h3>
          <ul className="life-plain-list" aria-label="單場成長最多的比賽">
            {h.top_growth_games.map((g) => (
              <li key={g.game_id} className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <RouterLink href={cardPath(g.game_id)} className="life-inline-link">
                  {gameLabel(g.game_date, g.opponent)} 的賽後卡
                </RouterLink>
                <span>
                  八項合計 <span className="stat-figure">{signed(g.total_delta)}</span>
                  {g.top_attr && g.top_attr in ATTRIBUTE_LABELS && (
                    <>
                      ，最多的是{ATTRIBUTE_LABELS[g.top_attr as AttributeCode]}
                      <span className="stat-figure">（{signed(g.top_attr_delta)}）</span>
                    </>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="grid gap-1">
        <h3 className="font-bold">單場 MVP</h3>
        {!h.mvp_observable ? (
          <Text type="supporting">{NOT_RECORDED_TEXT}</Text>
        ) : h.mvp_games.length === 0 ? (
          <Text type="supporting">這一季沒有獲選單場 MVP 的比賽。</Text>
        ) : (
          <ul className="life-plain-list" aria-label="單場 MVP 的比賽">
            {h.mvp_games.map((g) => (
              <li key={g.game_id}>
                <RouterLink href={cardPath(g.game_id)} className="life-inline-link">
                  {gameLabel(g.game_date, g.opponent)} 的賽後卡
                </RouterLink>
              </li>
            ))}
          </ul>
        )}
      </div>
    </Section>
  );
}

function RealitySection({ summary }: { summary: SeasonSummary }) {
  const s = summary.reality_stats;
  if (!s) return null;
  return (
    <Section id="life-report-reality" title="現實成績">
      <Text as="p">
        本季出賽 <span className="stat-figure">{s.games_appeared}</span> 場
        {s.pitching_appearances > 0 && (
          <>
            ，其中投球 <span className="stat-figure">{s.pitching_appearances}</span> 場
          </>
        )}
        。
      </Text>
      <StatGrid title="打擊" rows={battingCells(s.batting, s.not_recorded)} />
      {s.pitching_appearances > 0 ? (
        <StatGrid title="投球" rows={pitchingCells(s.pitching, s.not_recorded)} />
      ) : (
        <section className="grid gap-2" aria-label="投球">
          <h3 className="font-bold">投球</h3>
          <Text type="supporting">這一季沒有投球出賽。</Text>
        </section>
      )}
      <Text as="p" type="supporting">
        依聯盟的正式紀錄累計；聯盟沒有記錄的欄位統一列在「{NOT_RECORDED_TEXT}」那一行，不當成 0。
      </Text>
    </Section>
  );
}

function StyleSection({ summary }: { summary: SeasonSummary }) {
  const style = summary.style;
  if (!style || style.tracks.length === 0) return null;
  return (
    <Section id="life-report-style" title="風格">
      {style.tracks.map((track) => (
        <StyleTrack
          key={track.side}
          track={track}
          summary={summary}
          notice={positioningNotice(style.positioning_notice_code)}
          showSide={style.tracks.length > 1}
        />
      ))}
    </Section>
  );
}

/** 一份風格結果（二刀流有打者、投手兩份）。只有文字；不顯示相似度與任何排名。
 * 模板姓名只在 matched 且 name_visible 時顯示，並一定同時顯示定位說明（規格 §5.4）。 */
function StyleTrack({
  track,
  summary,
  notice,
  showSide,
}: {
  track: SummaryTemplateTrack;
  summary: SeasonSummary;
  notice: string;
  showSide: boolean;
}) {
  const named = track.outcome === "matched" && track.name_visible && Boolean(track.display_name);
  const description = styleDescription(track.style_code);
  const evidence = evidenceTexts(summary.reality_stats, track);
  const dims = track.closest_dimensions
    .slice(0, 2)
    .map(styleDimension)
    .filter((d): d is string => d !== null);
  return (
    <div className="grid gap-2" data-track={track.side} data-outcome={named ? "named" : "text"}>
      {showSide && <h3 className="font-bold">{trackSide(track.side)}</h3>}
      {named ? (
        <>
          <p>
            你這一季的模板是 <span className="font-bold">{track.display_name}</span>
          </p>
          {dims.length > 0 && <Text type="supporting">球風最接近的地方：{dims.join("、")}。</Text>}
          {track.ref_data_season && <Text type="supporting">參照的資料季：{track.ref_data_season}</Text>}
          <p className="flex items-start gap-2 life-card-note" data-testid="positioning-notice">
            <Info aria-hidden className="mt-1 size-4 shrink-0" />
            <span>{notice}</span>
          </p>
        </>
      ) : (
        <>
          {track.outcome === "unique" && <p>這一季是獨特型球風：沒有找到球風夠接近的模板。</p>}
          {track.outcome === "insufficient_sample" && (
            <Text type="supporting">
              本季累積 {track.sample_actual} {sampleUnitText(track.sample_unit)}，達 {track.sample_required}{" "}
              {sampleUnitText(track.sample_unit)}才會進行模板比對；這一季以原創風格與球季紀錄呈現。
            </Text>
          )}
          {description ? (
            <p>
              這一季的原創風格：<span className="font-bold">{description}</span>
              {track.top_growth_attributes.length > 1 ? "（本季成長最多的兩項）" : "（本季成長最多的一項）"}
            </p>
          ) : (
            <p>這一季以球季紀錄呈現。</p>
          )}
        </>
      )}
      {evidence.length > 0 && <Text type="supporting">對應的球季紀錄：{evidence.join("、")}</Text>}
    </div>
  );
}
