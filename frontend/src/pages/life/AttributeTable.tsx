import type { AttributeCode } from "@/api/life";
import { ATTRIBUTE_ORDER, attributeName } from "@/life/catalog";

/** 八項數值表（雷達圖的數字清單），可另外列出組成：基礎、出身、骰子，或本季高點。
 * 數值可以是整數或十進位字串（例如 "45.51"）；字串照原樣顯示，不在前端加總（只有整數時才列合計）。 */
export function AttributeTable({
  caption,
  values,
  breakdown,
  highlight = [],
  valueHeader = "數值",
  peaks,
}: {
  caption: string;
  values: Record<AttributeCode, number | string>;
  breakdown?: { origin: Partial<Record<AttributeCode, number>>; dice: Record<AttributeCode, number> };
  highlight?: AttributeCode[];
  valueHeader?: string;
  /** 另一欄「本季高點」。 */
  peaks?: Record<AttributeCode, string> | null;
}) {
  const allNumbers = ATTRIBUTE_ORDER.every((a) => typeof values[a] === "number");
  const total = allNumbers ? ATTRIBUTE_ORDER.reduce((sum, a) => sum + Number(values[a]), 0) : null;
  return (
    <table className="life-compare">
      <caption className="mb-2 text-left font-bold">{caption}</caption>
      <thead>
        <tr>
          <th scope="col">屬性</th>
          {breakdown && (
            <>
              <th scope="col">基礎</th>
              <th scope="col">出身</th>
              <th scope="col">骰子</th>
            </>
          )}
          <th scope="col">{valueHeader}</th>
          {peaks && <th scope="col">本季高點</th>}
        </tr>
      </thead>
      <tbody>
        {ATTRIBUTE_ORDER.map((a) => (
          <tr key={a} className={highlight.includes(a) ? "life-selected" : undefined}>
            <th scope="row" className="font-normal">
              {attributeName(a)}
              {highlight.includes(a) && <span>（優勢）</span>}
            </th>
            {breakdown && (
              <>
                <td className="stat-figure">30</td>
                <td className="stat-figure">+{breakdown.origin[a] ?? 0}</td>
                <td className="stat-figure">+{breakdown.dice[a]}</td>
              </>
            )}
            <td className="stat-figure">{values[a]}</td>
            {peaks && <td className="stat-figure">{peaks[a]}</td>}
          </tr>
        ))}
        {total !== null && (
          <tr>
            <th scope="row">合計</th>
            {breakdown && <td colSpan={3}></td>}
            <td className="stat-figure">{total}</td>
          </tr>
        )}
      </tbody>
    </table>
  );
}
