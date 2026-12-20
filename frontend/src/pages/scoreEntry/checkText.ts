import type { ValidateCheck } from "../../api/types";
import { totalLabel } from "./crossChecks";

/** T35: the server names its checks and explains failures in English
 * (game_validation.py); the page shows these Chinese words instead. */
const CHECK_LABEL: Record<string, string> = {
  batting_h_vs_opponent_pitching_h: "安打（打者合計與對方投手被安打合計）",
  batting_r_vs_opponent_pitching_r_and_innings: "得分（打者合計、對方投手失分合計與逐局比分）",
  batting_so_vs_opponent_pitching_so: "三振（打者合計與對方投手三振合計）",
  batting_bbhp_vs_opponent_pitching_bbhp: "四壞＋觸身（打者合計與對方投手合計）",
  per_player_errors_vs_team_errors: "失誤（球員個人合計與球隊失誤）",
};

export function checkLabel(name: string): string {
  return CHECK_LABEL[name] ?? "其他檢查";
}

/** "相符", or which totals differ — never which player is wrong. */
export function checkDetail(check: ValidateCheck): string {
  if (check.ok) return "相符";
  const differing = (check.comparisons ?? []).filter((c) => !c.ok);
  if (differing.length > 0) {
    return differing
      .map((c) => {
        const parts = [
          `${totalLabel(c.batting, c.stat)} ${c.batting.value}`,
          `${totalLabel(c.pitching, c.stat)} ${c.pitching.value}`,
        ];
        if (c.innings) parts.push(`${totalLabel(c.innings, c.stat)} ${c.innings.value}`);
        return parts.join("，");
      })
      .join("；");
  }
  const errors = check.detail.match(
    /^home: per-player E sum=(\d+) vs team E=(\d+); away: per-player E sum=(\d+) vs team E=(\d+)$/,
  );
  if (errors) {
    return `主隊球員失誤合計 ${errors[1]}，球隊失誤 ${errors[2]}；客隊球員失誤合計 ${errors[3]}，球隊失誤 ${errors[4]}`;
  }
  return "兩邊合計不一致";
}
