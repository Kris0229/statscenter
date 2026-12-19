import { useId } from "react";

import type { AttributeCode } from "@/api/life";
import { ATTRIBUTE_LABELS, ATTRIBUTE_ORDER } from "@/life/catalog";

/** 八項雷達圖，用 SVG 自己畫（不新增圖表套件）。對螢幕閱讀器是一張有替代文字的圖；
 * 數值另有 AttributeTable 可讀（規格 §13.2「雷達圖附數字清單」）。 */
export function RadarChart({
  values,
  title,
  valuesLabel = "八項初始值",
  baseline,
}: {
  /** 數字或十進位字串（例如 "45.51"）；字串只在畫圖時換成數字，替代文字照原樣顯示。 */
  values: Record<AttributeCode, number | string>;
  title: string;
  /** 替代文字的開頭，例如「八項初始值」「八項目前數值」。 */
  valuesLabel?: string;
  /** 對照用的第二組數值（例如年度報告的新人時），畫成虛線外框、不填色；兩組共用同一個刻度。 */
  baseline?: { values: Record<AttributeCode, number | string>; label: string };
}) {
  const id = useId();
  const size = 240;
  const center = size / 2;
  const radius = 84;
  const numeric = (a: AttributeCode) => Number(values[a]) || 0;
  const baseNumeric = (a: AttributeCode) => Number(baseline?.values[a]) || 0;
  const peak = Math.max(...ATTRIBUTE_ORDER.map(numeric), ...ATTRIBUTE_ORDER.map(baseNumeric));
  const scaleMax = Math.max(50, Math.ceil(peak / 10) * 10);
  const point = (i: number, r: number) => {
    const angle = (Math.PI * 2 * i) / ATTRIBUTE_ORDER.length - Math.PI / 2;
    return [center + r * Math.cos(angle), center + r * Math.sin(angle)] as const;
  };
  const rings = [0.25, 0.5, 0.75, 1];
  const shape = ATTRIBUTE_ORDER.map((a, i) => point(i, (numeric(a) / scaleMax) * radius).join(",")).join(" ");
  const description = ATTRIBUTE_ORDER.map((a) => `${ATTRIBUTE_LABELS[a]} ${values[a]}`).join("、");
  const baseShape = baseline
    ? ATTRIBUTE_ORDER.map((a, i) => point(i, (baseNumeric(a) / scaleMax) * radius).join(",")).join(" ")
    : null;
  const baseDescription = baseline
    ? `${baseline.label}：${ATTRIBUTE_ORDER.map((a) => `${ATTRIBUTE_LABELS[a]} ${baseline.values[a]}`).join("、")}。`
    : "";

  return (
    <svg
      className="life-radar"
      viewBox={`0 0 ${size} ${size}`}
      role="img"
      aria-labelledby={`${id}-title ${id}-desc`}
    >
      <title id={`${id}-title`}>{title}</title>
      <desc id={`${id}-desc`}>{`${valuesLabel}：${description}。${baseDescription}刻度最大 ${scaleMax}。`}</desc>
      {rings.map((r) => (
        <polygon
          key={r}
          className="life-radar-ring"
          points={ATTRIBUTE_ORDER.map((_, i) => point(i, radius * r).join(",")).join(" ")}
        />
      ))}
      {ATTRIBUTE_ORDER.map((a, i) => {
        const [x, y] = point(i, radius);
        const [lx, ly] = point(i, radius + 18);
        return (
          <g key={a}>
            <line className="life-radar-axis" x1={center} y1={center} x2={x} y2={y} />
            <text className="life-radar-label" x={lx} y={ly} textAnchor="middle" dominantBaseline="middle">
              {ATTRIBUTE_LABELS[a]}
            </text>
          </g>
        );
      })}
      {baseShape && <polygon className="life-radar-baseline" points={baseShape} />}
      <polygon className="life-radar-shape" points={shape} />
      {ATTRIBUTE_ORDER.map((a, i) => {
        const [x, y] = point(i, (numeric(a) / scaleMax) * radius);
        return <circle key={a} className="life-radar-dot" cx={x} cy={y} r={3} />;
      })}
    </svg>
  );
}
