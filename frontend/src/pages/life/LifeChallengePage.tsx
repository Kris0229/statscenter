import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CircleAlert, CircleCheck, CircleSlash, Info, NotebookPen, SkipForward, WifiOff } from "lucide-react";
import { useId, useRef, useState } from "react";

import { ApiError } from "@/api/client";
import { putChallenge } from "@/api/life";
import type { ChallengeHistoryItem, ChallengeState, ChallengeTarget, LifeCharacter } from "@/api/life";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { gameDateText } from "@/life/cardCodes";
import { TARGET_ORDER, challengeReason, challengeStatus, targetInfo, taipeiTime } from "@/life/challengeCodes";
import { challengeKeyFor, forgetChallengeKey } from "@/life/challengeKey";
import { applyChallengeChoice, useChallenge } from "@/life/challengeQueries";
import { lifeErrorMessage } from "@/life/errors";
import { LIFE_ME_QUERY_KEY } from "@/life/lifeCache";
import { LIFE_HOME_PATH, lifeCardPath } from "@/life/paths";
import { useOnline } from "@/life/useOnline";

import { ChallengeStatusTag, WaitingFor } from "./ChallengeParts";
import { LifeGate } from "./LifeGate";
import "./lifeCreate.css";

/** 下一場挑戰（BL13b；規格 §3.1.3、§13.2、§13.3）。 */
export function LifeChallengePage() {
  return (
    <LifeGate title="下一場挑戰">
      {(_, character) => <ChallengeView key={character.id} character={character} />}
    </LifeGate>
  );
}

type Notice = { tone: "success" | "error"; text: string };

const CHALLENGE_ERRORS: Record<string, string> = {
  idempotency_conflict: "這筆選擇和先前送出、還沒有結果的那一筆內容不同。已重新讀取目前的挑戰，請確認後再選一次。",
  idempotency_key_required: "選擇需要一個識別碼，請重新整理後再試。",
  invalid_idempotency_key: "選擇的識別碼格式不正確，請重新整理後再試。",
};

function challengeErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.code && CHALLENGE_ERRORS[err.code]) return CHALLENGE_ERRORS[err.code];
  return lifeErrorMessage(err);
}

function ChallengeView({ character }: { character: LifeCharacter }) {
  const queryClient = useQueryClient();
  const online = useOnline();
  const query = useChallenge(character.id);
  const data = query.data;
  const [picked, setPicked] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const groupName = useId();

  async function submit(target: ChallengeTarget | null) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setNotice(null);
    // 同一個目標沿用上次沒有結論的鍵（網路失敗或 5xx 後保留）；伺服器若已經收過，會回原筆，不會多一筆。
    const key = challengeKeyFor(character.id, target);
    try {
      const result = await putChallenge(character.id, target, key);
      forgetChallengeKey(character.id);
      applyChallengeChoice(queryClient, character.id, result);
      setPicked(null);
      setNotice({
        tone: "success",
        text:
          target === null
            ? "已略過這次挑戰。之後想選的時候再回來就好。"
            : `已選定「${targetInfo(target).label}」：只套用在 ${taipeiTime(result.effective_after)} 之後開賽的比賽。選擇不會改變任何屬性。`,
      });
    } catch (err) {
      if (err instanceof ApiError && err.status < 500) forgetChallengeKey(character.id);
      if (err instanceof ApiError && err.status === 401) return;
      // 先查詢原交易的結果：重新讀取挑戰與 /me，畫面顯示伺服器目前的狀態。
      await Promise.all([
        query.refetch(),
        queryClient.invalidateQueries({ queryKey: LIFE_ME_QUERY_KEY }),
      ]);
      const unknownOutcome = !(err instanceof ApiError) || err.status >= 500;
      setNotice({
        tone: "error",
        text: unknownOutcome
          ? `${challengeErrorMessage(err)}已重新讀取目前的挑戰；如果畫面上還不是你要的目標，可以再送一次，會沿用同一筆選擇，不會重複。`
          : challengeErrorMessage(err),
      });
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  if (!data) {
    if (query.isError) {
      if (query.error instanceof ApiError && query.error.status === 404) {
        return (
          <div className="grid max-w-3xl gap-4">
            <PageHeader title="下一場挑戰" />
            <EmptyState message="找不到這個角色的挑戰，或這項功能目前沒有開放。" />
          </div>
        );
      }
      return (
        <div className="grid max-w-3xl gap-4">
          <PageHeader title="下一場挑戰" />
          <EmptyState
            message={online ? lifeErrorMessage(query.error) : "目前離線：挑戰需要連線，恢復連線後再試。"}
            icon={online ? undefined : WifiOff}
            action={<Button type="button" variant="secondary" label="重新整理" onClick={() => void query.refetch()} />}
          />
        </div>
      );
    }
    if (!online) {
      return (
        <div className="grid max-w-3xl gap-4">
          <PageHeader title="下一場挑戰" />
          <EmptyState message="目前離線：挑戰需要連線，恢復連線後再試。" icon={WifiOff} />
        </div>
      );
    }
    return <LoadingBlock />;
  }

  const active = data.character_status === "active";
  const current = data.current;
  const selection = picked ?? current?.target_code ?? null;
  const canSubmit = active && online && !busy;
  const disabledReason = !active
    ? data.character_status === "archived"
      ? "本季角色已封存，不能再選目標；下面的紀錄保留供回顧。"
      : "角色確認後才能選目標。"
    : !online
      ? "目前離線：選擇目標需要連線，恢復連線後再選。"
      : null;

  return (
    <div className="grid max-w-3xl gap-4">
      <div>
        <Button
          as={RouterLink}
          href={LIFE_HOME_PATH}
          variant="ghost"
          size="sm"
          label="回到角色首頁"
          icon={<ArrowLeft aria-hidden className="size-4" />}
        />
      </div>
      <PageHeader
        title="下一場挑戰"
        description="每個角色同時最多一項，可以不選。達成時只在那場賽後卡蓋紀念章，不增加屬性；沒達成也不影響任何屬性。"
      />

      {!online && (
        <Banner
          status="warning"
          icon={<WifiOff aria-hidden className="size-4" />}
          title="目前離線：顯示的是先前讀取的內容。選擇、改選、略過需要連線。"
        />
      )}

      {data.personal_goal_only && <PersonalGoalExplainer reason={data.personal_goal_reason} />}

      <Card padding={4}>
        <section className="grid gap-2" aria-labelledby="life-challenge-current">
          <Heading level={2} id="life-challenge-current">
            目前的目標
          </Heading>
          {current ? <CurrentChallenge state={data} /> : <Text>目前沒有選目標。可以不選，角色照常依正式比賽成長。</Text>}
        </section>
      </Card>

      <LastResult state={data} />

      <div role="status" aria-live="polite">
        {notice && (
          <Banner
            status={notice.tone === "success" ? "success" : "error"}
            icon={
              notice.tone === "success" ? (
                <CircleCheck aria-hidden className="size-4" />
              ) : (
                <CircleAlert aria-hidden className="size-4" />
              )
            }
            title={notice.text}
          />
        )}
      </div>

      <Card padding={4}>
        <form
          className="grid gap-3"
          aria-labelledby="life-challenge-choose"
          onSubmit={(e) => {
            e.preventDefault();
            if (selection && canSubmit) void submit(selection as ChallengeTarget);
          }}
        >
          <Heading level={2} id="life-challenge-choose">
            {current ? "改選目標" : "選一個目標"}
          </Heading>
          <Text as="p" type="supporting">
            以伺服器收到選擇的時間為準，只套用在那之後開賽的下一場適用比賽。沒有出賽、比賽取消、缺少該項紀錄，或投手挑戰當場沒有投球時，會順延到下一場。
          </Text>
          <fieldset className="grid gap-2" disabled={!canSubmit}>
            <legend className="sr-only">五個目標</legend>
            {TARGET_ORDER.map((code) => {
              const info = targetInfo(code);
              const availability = data.available_targets.find((t) => t.target_code === code);
              return (
                <label key={code} className="life-choice life-target" data-target={code}>
                  <input
                    type="radio"
                    name={groupName}
                    value={code}
                    checked={selection === code}
                    onChange={() => setPicked(code)}
                  />
                  <span className="grid gap-1">
                    <span className="font-bold">
                      {info.label}
                      {current?.target_code === code && "（目前的目標）"}
                    </span>
                    <span>{info.condition}</span>
                    <span className="life-card-note">適用紀錄：{info.record}</span>
                    <span className="life-state">
                      {availability?.can_auto_judge ? (
                        <>
                          <CircleCheck aria-hidden className="size-4 shrink-0" />
                          本聯盟可以自動判定
                        </>
                      ) : (
                        <>
                          <CircleSlash aria-hidden className="size-4 shrink-0" />
                          {data.personal_goal_only && availability?.reason_code === data.personal_goal_reason
                            ? "不自動判定（原因見上方說明）"
                            : `不自動判定：${challengeReason(availability?.reason_code ?? null) ?? "本聯盟目前無法自動判定。"}`}
                        </>
                      )}
                    </span>
                  </span>
                </label>
              );
            })}
          </fieldset>
          {disabledReason && (
            <p className="flex items-start gap-2">
              <Info aria-hidden className="mt-1 size-4 shrink-0" />
              <Text>{disabledReason}</Text>
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              type="submit"
              variant="primary"
              label={busy ? "送出中…" : current ? "改選這個目標" : "選這個目標"}
              isDisabled={!canSubmit || !selection || selection === current?.target_code}
              isLoading={busy}
            />
            {current && (
              <Button
                type="button"
                variant="secondary"
                label="略過這次挑戰"
                icon={<SkipForward aria-hidden className="size-4" />}
                isDisabled={!canSubmit}
                onClick={() => void submit(null)}
              />
            )}
          </div>
          <Text as="p" type="supporting">
            選擇、改選或略過都不會改變任何屬性數值。
          </Text>
        </form>
      </Card>

      <Card padding={4}>
        <section className="grid gap-2" aria-labelledby="life-challenge-history">
          <Heading level={2} id="life-challenge-history">
            近期紀錄
          </Heading>
          {data.recent_results.length === 0 ? (
            <Text type="supporting">還沒有紀錄。</Text>
          ) : (
            <ol className="life-card-list" aria-label="近期的挑戰紀錄（新的在前）">
              {data.recent_results.map((item) => (
                <li key={item.choice_id} className="life-history-item" data-status={item.status}>
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                    <span className="font-bold">{targetInfo(item.target_code).label}</span>
                    <ChallengeStatusTag status={item.status} />
                  </span>
                  <span className="life-card-note">
                    {challengeReason(item.reason_code) ?? challengeStatus(item.status).description}
                  </span>
                  <span className="life-card-note">選擇時間：{taipeiTime(item.selected_at)}</span>
                  {item.game_id !== null && (
                    <RouterLink href={lifeCardPath(item.game_id)} className="life-inline-link">
                      {item.game_date ? `${gameDateText(item.game_date)} 的賽後卡` : "看那場賽後卡"}
                    </RouterLink>
                  )}
                  {item.status === "not_achieved" && (
                    <span className="life-card-note">不影響任何屬性，可以在上面再選一次。</span>
                  )}
                </li>
              ))}
            </ol>
          )}
        </section>
      </Card>
    </div>
  );
}

/** 「只顯示個人目標」：試辦預設下所有挑戰都是這個狀態。說清楚原因，不是出了問題。 */
function PersonalGoalExplainer({ reason }: { reason: string | null }) {
  const description =
    reason === "unreliable_game_order"
      ? challengeReason("unreliable_game_order")!
      : "目前聯盟的比賽紀錄沒有記錄準確的開賽時間，挑戰會先當成你自己的下場目標，不會自動判定，也不會出挑戰章。這不是故障，選擇照樣會保留。";
  return (
    <Banner
      status="info"
      icon={<NotebookPen aria-hidden className="size-4" />}
      title="目前只顯示個人目標"
      description={`${description} 聯盟開始記錄可信的開賽時間與同日場序後，之後開賽的比賽才會自動判定。`}
    />
  );
}

const SETTLED = new Set(["achieved", "not_achieved"]);

/** 最近一筆已結算的結果：優先用 last_result，還沒有這個欄位時從 recent_results 找。 */
function LastResult({ state }: { state: ChallengeState }) {
  const last: ChallengeHistoryItem | null =
    state.last_result !== undefined ? state.last_result : (state.recent_results.find((r) => SETTLED.has(r.status)) ?? null);
  if (!last) return null;
  return (
    <Card padding={4}>
      <section className="grid gap-2" aria-labelledby="life-challenge-last" data-testid="last-result">
        <Heading level={2} id="life-challenge-last">
          最近結果
        </Heading>
        <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="font-bold">{targetInfo(last.target_code).label}</span>
          <ChallengeStatusTag status={last.status} />
        </span>
        <Text type="supporting">
          {last.status === "not_achieved"
            ? "這場未達成，不影響任何屬性。想再試的話，在下面選一個目標就好。"
            : (challengeReason(last.reason_code) ?? challengeStatus(last.status).description)}
        </Text>
        {last.game_id !== null && (
          <RouterLink href={lifeCardPath(last.game_id)} className="life-inline-link">
            {last.game_date ? `${gameDateText(last.game_date)} 的賽後卡` : "看那場賽後卡"}
          </RouterLink>
        )}
      </section>
    </Card>
  );
}

function CurrentChallenge({ state }: { state: ChallengeState }) {
  const current = state.current!;
  const info = targetInfo(current.target_code);
  const reason = challengeReason(current.reason_code);
  // 聯盟已可自動判定，但這個選擇是試辦期選的：下一場結算前狀態仍是 personal_goal_only（審查細節 2）。
  const transition = current.status === "personal_goal_only" && !state.personal_goal_only;
  return (
    <div className="grid gap-2" data-testid="current-challenge">
      <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="font-bold">{info.label}</span>
        <ChallengeStatusTag status={current.status} />
      </span>
      <Text>{info.condition}</Text>
      <dl className="grid gap-1">
        <div className="flex flex-wrap gap-2">
          <dt className="font-bold">選擇時間</dt>
          <dd>{taipeiTime(current.selected_at)}</dd>
        </div>
        <div className="flex flex-wrap gap-2">
          <dt className="font-bold">開始適用</dt>
          <dd>{taipeiTime(current.effective_after)} 之後開賽的比賽</dd>
        </div>
      </dl>
      {!transition && (
        <p className="flex items-start gap-2">
          <Info aria-hidden className="mt-1 size-4 shrink-0" />
          <Text>{challengeStatus(current.status).description}</Text>
        </p>
      )}
      {reason && current.status !== "personal_goal_only" && <Text type="supporting">{reason}</Text>}
      {transition && (
        <p className="flex items-start gap-2" data-testid="auto-judge-transition">
          <CircleCheck aria-hidden className="mt-1 size-4 shrink-0" />
          <Text>本聯盟已經開始自動判定：這個目標會從下一場比賽起自動判定，不需要重選。</Text>
        </p>
      )}
      {current.status === "waiting_previous" && <WaitingFor game={current.waiting_game} />}
    </div>
  );
}

