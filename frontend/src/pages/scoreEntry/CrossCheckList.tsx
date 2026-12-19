import type { CheckComparison, CheckTotal } from "../../api/types";
import { STAT_LABEL, focusTotal, totalLabel } from "./crossChecks";

/** Rows of "batters' total vs opposing pitchers' total" with the gap.
 * Each total is a button that scrolls to and focuses the column it is summed
 * from. Status is text + symbol, never colour alone. The wording only says
 * the two totals differ — never which entry or player is wrong. */
export function CrossCheckList({ comparisons }: { comparisons: CheckComparison[] }) {
  return (
    <ul className="cross-check-list">
      {comparisons.map((c) => (
        <li
          key={`${c.stat}-${c.batting.side}`}
          className={c.ok ? "cross-check-row is-ok" : "cross-check-row is-mismatch"}
        >
          <span className="cross-check-status">
            <span aria-hidden="true">{c.ok ? "✓" : "⚠"}</span> {c.ok ? "相符" : "不一致"}
          </span>
          <span className="cross-check-stat">{STAT_LABEL[c.stat]}</span>
          <span className="cross-check-totals">
            <LocateButton total={c.batting} stat={c.stat} />
            <span className="cross-check-vs" aria-hidden="true">
              ／
            </span>
            <LocateButton total={c.pitching} stat={c.stat} />
            {c.innings && (
              <>
                <span className="cross-check-vs" aria-hidden="true">
                  ／
                </span>
                <LocateButton total={c.innings} stat={c.stat} />
              </>
            )}
          </span>
          {!c.ok && <span className="cross-check-gap">{gapText(c)}</span>}
        </li>
      ))}
    </ul>
  );
}

function gapText(c: CheckComparison): string {
  const parts: string[] = [];
  if (c.difference !== 0) parts.push(`打者與投手合計相差 ${Math.abs(c.difference)}`);
  if (c.innings_difference !== null && c.innings_difference !== 0) {
    parts.push(`打者與逐局合計相差 ${Math.abs(c.innings_difference)}`);
  }
  return parts.join("；");
}

function LocateButton({ total, stat }: { total: CheckTotal; stat: CheckComparison["stat"] }) {
  const label = totalLabel(total, stat);
  return (
    <button
      type="button"
      className="cross-check-locate"
      aria-label={`${label} ${total.value}，前往這一欄`}
      onClick={() => focusTotal(total)}
    >
      <span>{label}</span> <strong>{total.value}</strong>
    </button>
  );
}
