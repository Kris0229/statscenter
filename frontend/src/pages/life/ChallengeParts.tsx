import { Text } from "@astryxdesign/core/Text";
import {
  Archive,
  Award,
  CircleCheck,
  CircleDashed,
  FilePenLine,
  Flag,
  Hourglass,
  Medal,
  NotebookPen,
  Replace,
  Stamp,
  Target,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";

import type { CardDetail, CardStats, LifeMeBound, MilestoneProgress } from "@/api/life";
import { RouterLink } from "@/components/RouterLink";
import { BATTING_FIELDS, BB_HP_LABEL, PITCHING_FIELDS, inningsText, signed, isZero } from "@/life/cardCodes";
import { ATTRIBUTE_ORDER, attributeName } from "@/life/catalog";
import {
  MILESTONE_ORDER,
  badgeInfo,
  challengeReason,
  challengeStatus,
  revisionReason,
  targetInfo,
  waitingGameText,
} from "@/life/challengeCodes";
import { useBadges } from "@/life/challengeQueries";
import { LIFE_CHALLENGE_PATH, LIFE_COLLECTION_PATH } from "@/life/paths";
import { useLifeViewScope } from "@/life/viewScope";

import { NOT_RECORDED_TEXT, milestoneText, taipeiTime } from "@/life/challengeCodes";

const STATUS_ICONS: Record<string, LucideIcon> = {
  selected: Target,
  personal_goal_only: NotebookPen,
  waiting_previous: Hourglass,
  achieved: Stamp,
  not_achieved: CircleDashed,
  superseded: Replace,
  archived: Archive,
};

/** 挑戰狀態：圖示＋文字（不只靠顏色）。 */
export function ChallengeStatusTag({ status }: { status: string }) {
  const Icon = STATUS_ICONS[status] ?? Hourglass;
  return (
    <span className="life-state" data-challenge-status={status}>
      <Icon aria-hidden className="size-4 shrink-0" />
      <span>{challengeStatus(status).label}</span>
    </span>
  );
}

/** 一枚徽章：里程碑用獎牌、挑戰用印章，都有文字。 */
export function BadgeTag({ code }: { code: string }) {
  const info = badgeInfo(code);
  const Icon = info.kind === "milestone" ? Medal : info.kind === "challenge" ? Stamp : Award;
  return (
    <span className="life-chip" data-badge={code}>
      <Icon aria-hidden className="size-4 shrink-0" />
      {info.label}
    </span>
  );
}

export function MilestoneLine({ milestone, linkGame = false }: { milestone: MilestoneProgress; linkGame?: boolean }) {
  const Icon = milestone.achieved ? CircleCheck : !milestone.observable ? CircleDashed : Flag;
  const { cardPath } = useLifeViewScope();
  return (
    <span className="life-state life-milestone-row" data-milestone={milestone.code}>
      <Icon aria-hidden className="mt-0.5 size-4 shrink-0" />
      <span>
        {milestoneText(milestone)}
        {linkGame && milestone.achieved && milestone.game_id !== null && (
          <>
            {" "}
            <RouterLink href={cardPath(milestone.game_id)} className="life-inline-link life-nowrap">
              看那場賽後卡
            </RouterLink>
          </>
        )}
      </span>
    </span>
  );
}

function sortMilestones(items: MilestoneProgress[]): MilestoneProgress[] {
  const rank = (c: string) => (MILESTONE_ORDER.indexOf(c) < 0 ? 99 : MILESTONE_ORDER.indexOf(c));
  return [...items].sort((a, b) => rank(a.code) - rank(b.code));
}

export function MilestoneList({ milestones, linkGame = false }: { milestones: MilestoneProgress[]; linkGame?: boolean }) {
  return (
    <ul className="life-plain-list" aria-label="四個里程碑的進度">
      {sortMilestones(milestones).map((m) => (
        <li key={m.code}>
          <MilestoneLine milestone={m} linkGame={linkGame} />
        </li>
      ))}
    </ul>
  );
}

/** 下一個里程碑（首頁、賽後卡）。/me 有 next_milestone 就直接用；是 null 時再看徽章端點，
 * 分辨「全部達成」與「其餘的本聯盟未記錄」。 */
export function NextMilestone({ me, characterId }: { me: LifeMeBound; characterId: number }) {
  const next = me.next_milestone ?? null;
  const badges = useBadges(characterId);
  let body: ReactNode;
  if (next) {
    body = <MilestoneLine milestone={next} />;
  } else if (badges.data) {
    const ms = badges.data.milestones;
    const open = ms.filter((m) => !m.achieved);
    body =
      ms.length > 0 && open.length === 0 ? (
        <span className="life-state">
          <CircleCheck aria-hidden className="size-4 shrink-0" />
          <span>本季四個里程碑都已達成。</span>
        </span>
      ) : ms.length === 0 ? (
        <Text type="supporting">還沒有里程碑進度。</Text>
      ) : (
        <span className="life-state">
          <CircleDashed aria-hidden className="size-4 shrink-0" />
          <span>其餘里程碑{NOT_RECORDED_TEXT}，無法顯示進度。</span>
        </span>
      );
  } else {
    body = <Text type="supporting">{badges.isError ? "暫時無法讀取里程碑進度。" : "讀取里程碑進度中…"}</Text>;
  }
  return (
    <div className="grid gap-1" data-testid="next-milestone">
      <span className="font-bold">下一個里程碑</span>
      {body}
    </div>
  );
}

/** 首頁的下一場目標摘要（來自 /me 的 active_challenge）。沒選也沒關係，不催促。 */
export function ActiveChallengeSummary({ me }: { me: LifeMeBound }) {
  const active = me.active_challenge ?? null;
  return (
    <div className="grid gap-1" data-testid="active-challenge">
      <span className="font-bold">下一場目標</span>
      {active ? (
        <>
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <span>{targetInfo(active.target_code).label}</span>
            <ChallengeStatusTag status={active.status} />
          </span>
          {active.status === "waiting_previous" && <WaitingFor game={active.waiting_game} />}
          {active.status === "personal_goal_only" && (
            <Text type="supporting">當作自己的目標就好：本聯盟目前不自動授章，這不是出了問題。</Text>
          )}
        </>
      ) : (
        <Text type="supporting">目前沒有選目標。可以不選，不影響成長。</Text>
      )}
    </div>
  );
}

/** 首頁的兩個入口。 */
export function LifeLinks() {
  return (
    <nav aria-label="野球人生" className="flex flex-wrap gap-x-4 gap-y-2">
      <RouterLink href={LIFE_CHALLENGE_PATH} className="life-inline-link">
        <Target aria-hidden className="size-4 shrink-0" />
        下一場挑戰
      </RouterLink>
      <RouterLink href={LIFE_COLLECTION_PATH} className="life-inline-link">
        <Medal aria-hidden className="size-4 shrink-0" />
        收藏室
      </RouterLink>
    </nav>
  );
}

/** 賽後卡上的徽章與挑戰結果。徽章只是紀念，不改變屬性。 */
export function CardBadgesAndChallenge({ card }: { card: CardDetail }) {
  const badges = card.badges ?? [];
  const challenge = card.challenge ?? null;
  if (badges.length === 0 && !challenge) return null;
  return (
    <section className="grid gap-3" aria-labelledby="life-card-badges">
      <h2 id="life-card-badges" className="life-subheading">
        里程碑與挑戰
      </h2>
      {badges.length > 0 && (
        <div className="grid gap-2">
          <ul className="life-chip-list" aria-label="這場的紀念章">
            {badges.map((code) => (
              <li key={code}>
                <BadgeTag code={code} />
              </li>
            ))}
          </ul>
          <Text as="p" type="supporting">
            紀念章只是紀錄，不會改變任何屬性。
            {!card.counts_for_growth &&
              "這場不計入屬性成長，但里程碑依本季全部正式比賽計算（包括創角前的比賽），所以這張卡仍然有章。"}
          </Text>
        </div>
      )}
      {challenge && <CardChallengeResult challenge={challenge} />}
    </section>
  );
}

function CardChallengeResult({ challenge }: { challenge: NonNullable<CardDetail["challenge"]> }) {
  const target = targetInfo(challenge.target_code);
  const { archived } = useLifeViewScope();
  return (
    <div className="grid gap-1" data-testid="card-challenge">
      <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-bold">下一場挑戰：{target.label}</span>
        <ChallengeStatusTag status={challenge.status} />
      </span>
      {target.condition && <Text type="supporting">目標：{target.condition}</Text>}
      {challenge.status === "achieved" ? (
        <Text type="supporting">在這場達成，蓋上挑戰紀念章。紀念章不增加任何屬性。</Text>
      ) : challenge.status === "not_achieved" ? (
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Text type="supporting">這場未達成，不影響任何屬性。</Text>
          {!archived && (
            <RouterLink href={LIFE_CHALLENGE_PATH} className="life-inline-link">
              再試一次
            </RouterLink>
          )}
        </span>
      ) : (
        <Text type="supporting">{challengeReason(challenge.reason_code) ?? challengeStatus(challenge.status).description}</Text>
      )}
    </div>
  );
}

type StatRow = { key: string; label: string; text: string };

function statRows(stats: CardStats): StatRow[] {
  const missing = new Set(stats.not_recorded);
  const rows: StatRow[] = [];
  for (const [key, label] of BATTING_FIELDS) {
    const m = missing.has(`batting.${key}`);
    rows.push({ key: `batting.${key}`, label: `打擊・${label}`, text: m ? NOT_RECORDED_TEXT : String(stats.batting[key as keyof typeof stats.batting]) });
  }
  const bbHp = stats.batting.bb_hp;
  const bbHpMissing = missing.has("batting.bb_hp") || bbHp === null || bbHp === undefined;
  rows.push({ key: "batting.bb_hp", label: `打擊・${BB_HP_LABEL}`, text: bbHpMissing ? NOT_RECORDED_TEXT : String(bbHp) });
  for (const [key, label] of PITCHING_FIELDS) {
    const m = missing.has(`pitching.${key}`);
    const v = stats.pitching[key as keyof typeof stats.pitching];
    rows.push({ key: `pitching.${key}`, label: `投球・${label}`, text: m ? NOT_RECORDED_TEXT : key === "outs" ? inningsText(v) : String(v) });
  }
  return rows;
}

/** 修訂說明（BL12 審查 1 判斷 b）。以卡片 state 為準：待結算、修訂中不顯示舊的修訂。 */
export function RevisionBlock({ card }: { card: CardDetail }) {
  const revision = card.revision ?? null;
  if (!revision || card.state === "pending" || card.state === "revising") return null;
  const cancelled = card.state === "cancelled";
  const currentAfter = new Map(card.attributes.map((a) => [a.code as string, a.after]));
  const codes = ATTRIBUTE_ORDER.filter((c) => c in revision.previous_after_attrs || c in revision.after_diffs);

  const prevStats = revision.previous_stats ?? null;
  let statChanges: { label: string; before: string; after: string }[] | null = null;
  if (prevStats) {
    const before = statRows(prevStats);
    const after = card.stats && !cancelled ? new Map(statRows(card.stats).map((r) => [r.key, r.text])) : null;
    statChanges = before
      .map((r) => ({ label: r.label, before: r.text, after: after ? (after.get(r.key) ?? "—") : "不列入" }))
      .filter((r) => (after ? r.before !== r.after : r.before !== NOT_RECORDED_TEXT && r.before !== "0" && r.before !== "0 局"));
  }

  return (
    <section className="grid gap-3" aria-labelledby="life-card-revision" data-testid="revision">
      <h2 id="life-card-revision" className="life-subheading flex items-center gap-2">
        <FilePenLine aria-hidden className="size-4 shrink-0" />
        已修訂
      </h2>
      <dl className="grid gap-1">
        <div className="flex flex-wrap gap-2">
          <dt className="font-bold">原因</dt>
          <dd>{revisionReason(revision.reason)}</dd>
        </div>
        <div className="flex flex-wrap gap-2">
          <dt className="font-bold">修訂時間</dt>
          <dd>{taipeiTime(revision.revised_at)}</dd>
        </div>
      </dl>
      {cancelled && (
        <Text as="p" type="supporting">
          比賽取消後，這場原本計入的成長已經移除；下表的差額就是移除的部分。
        </Text>
      )}
      {statChanges !== null && (
        <div className="grid gap-1">
          <span className="font-bold">{cancelled ? "上一版的個人成績（已不列入）" : "個人成績的變化"}</span>
          {statChanges.length === 0 ? (
            <Text type="supporting">
              {cancelled ? "上一版沒有可列出的個人成績。" : "個人成績沒有變化；這次重新計算來自其他原因（例如規則版本或先前場次）。"}
            </Text>
          ) : (
            <ul className="life-plain-list" aria-label="個人成績：上一版 → 目前">
              {statChanges.map((r) => (
                <li key={r.label}>
                  {r.label}：<span className="stat-figure">{r.before}</span> → <span className="stat-figure">{r.after}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {prevStats === null && <Text type="supporting">沒有上一版的個人成績可以對照。</Text>}
      {codes.length > 0 && (
        <div className="life-table-wrap">
          <table className="life-compare life-revision-table">
            <caption className="sr-only">八項屬性：上一版 → 目前（差額）</caption>
            <thead>
              <tr>
                <th scope="col">屬性</th>
                <th scope="col">上一版</th>
                <th scope="col">目前</th>
                <th scope="col">差額</th>
              </tr>
            </thead>
            <tbody>
              {codes.map((code) => {
                const diff = revision.after_diffs[code];
                return (
                  <tr key={code}>
                    <th scope="row">{attributeName(code)}</th>
                    <td className="stat-figure">{revision.previous_after_attrs[code] ?? "—"}</td>
                    <td className={cancelled ? undefined : "stat-figure"}>
                      {cancelled ? "不列入" : (currentAfter.get(code) ?? "—")}
                    </td>
                    <td className="stat-figure">{diff === undefined ? "—" : isZero(diff) ? "±0" : signed(diff)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** 單張卡的規則版次。「本聯盟未記錄」逐張依這張卡自己的 not_recorded 判斷。 */
export function RulesetNote({ card }: { card: CardDetail }) {
  if (card.ruleset_version === null || card.ruleset_version === undefined) return null;
  const hasMissing = (card.stats?.not_recorded.length ?? 0) > 0;
  return (
    <div className="flex flex-wrap gap-2">
      <dt className="font-bold">規則</dt>
      <dd>
        規則第 <span className="stat-figure">{card.ruleset_version}</span> 版
        {hasMissing && "（「本聯盟未記錄」的項目依這一版判斷，不同場次可能不同）"}
      </dd>
    </div>
  );
}

/** 等待前場結果：有 waiting_game 就說出是哪一場，沒有就用一般說明。 */
export function WaitingFor({ game }: { game: Parameters<typeof waitingGameText>[0] }) {
  const text = waitingGameText(game);
  return (
    <p className="flex items-start gap-2" data-testid="waiting-for">
      <Hourglass aria-hidden className="mt-1 size-4 shrink-0" />
      <Text>
        {text
          ? `正在等待 ${text} 定稿；定稿後會依實際比賽順序判定。`
          : "正在等待球隊較早開賽、還沒有定稿的比賽；定稿後會依實際比賽順序判定。"}
      </Text>
    </p>
  );
}
