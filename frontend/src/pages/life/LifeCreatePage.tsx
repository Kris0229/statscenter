import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Info, WifiOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { ApiError } from "@/api/client";
import {
  conflictCharacter,
  confirmLifeCharacter,
  createLifeCharacter,
  isLifeBound,
  putLifeAllocation,
  rollLifeDice,
} from "@/api/life";
import type {
  AttributeCode,
  LifeCharacter,
  LifeConfirmResult,
  LifeDraftPlacement,
  LifeMe,
  LifeMeBound,
  LineageCode,
  OriginCode,
} from "@/api/life";
import { EmptyState } from "@/components/EmptyState";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { useMe } from "@/hooks/useMe";
import { topTwo } from "@/life/catalog";
import { stepFor } from "@/life/createSteps";
import type { Step } from "@/life/createSteps";
import { lifeErrorMessage } from "@/life/errors";
import { LIFE_ME_QUERY_KEY } from "@/life/lifeCache";
import { forgetRerollKey, rerollKeyFor } from "@/life/rerollKey";
import { useLifeMe } from "@/life/useLifeMe";
import { useOnline } from "@/life/useOnline";

import { ConfirmStep, ScoutReport } from "./ConfirmAndReport";
import type { ReportData } from "./ConfirmAndReport";
import { DiceStep } from "./DiceStep";
import { LineageStep, OriginStep } from "./LifeSteps";
import "./lifeCreate.css";

const STEP_LABELS: [Step, string][] = [
  ["intro", "確認身分"],
  ["origin", "出身"],
  ["lineage", "流派"],
  ["dice", "擲骰配點"],
  ["confirm", "確認"],
  ["report", "球探報告"],
];

const ROLL_ANIMATION_MS = 900;

function prefersReducedMotion(): boolean {
  return typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

type Notice = { tone: "info" | "warning" | "error" | "success"; text: string };

const NOTICE_ICONS = { info: Info, warning: CircleAlert, error: CircleAlert, success: CircleCheck };

/** 創角（規格 §13.1；BL07）。 */
export function LifeCreatePage() {
  const lifeQuery = useLifeMe();
  const meQuery = useMe();
  const online = useOnline();
  const data = lifeQuery.data;

  if (meQuery.data?.role === "super_admin" || (lifeQuery.allowed && data && !data.enabled)) {
    return <Unavailable />;
  }
  if (!data) {
    if (!online) return <Unavailable message="目前離線：創角需要連線，恢復連線後會自動讀取。" />;
    if (lifeQuery.isError) return <Unavailable message="暫時無法讀取野球人生的資料，請稍後再試。" />;
    return <LoadingBlock />;
  }
  if (!data.enabled) return <Unavailable />;
  if (data.binding.state === "unbound") {
    return (
      <div className="max-w-3xl">
        <PageHeader title="野球人生" />
        <EmptyState message={data.binding.message} />
      </div>
    );
  }
  if (!isLifeBound(data)) return <Unavailable />;
  return <CreateFlow me={data} leagueName={meQuery.data?.league_name ?? null} />;
}

function Unavailable({ message = "這個頁面目前沒有內容。" }: { message?: string }) {
  return (
    <div className="max-w-3xl">
      <PageHeader title="野球人生" />
      <EmptyState message={message} />
    </div>
  );
}

function CreateFlow({ me, leagueName }: { me: LifeMeBound; leagueName: string | null }) {
  const queryClient = useQueryClient();
  const lifeQuery = useLifeMe();
  const online = useOnline();
  const character = me.character;
  const draft = character?.draft ?? null;

  const [chosenStep, setChosenStep] = useState<Step | null>(null);
  const [origin, setOrigin] = useState<OriginCode | null>(null);
  const [lineage, setLineage] = useState<LineageCode | null>(null);
  const [busy, setBusy] = useState(false);
  const busyRef = useRef(false);
  const [notice, setNotice] = useState<Notice | null>(null);
  const [confirmResult, setConfirmResult] = useState<LifeConfirmResult | null>(null);
  const [animating, setAnimating] = useState(false);
  const animationTimer = useRef<number | undefined>(undefined);
  const headingRef = useRef<HTMLHeadingElement>(null);

  const step = chosenStep ?? stepFor(character);
  const originValue = origin ?? draft?.origin_code ?? character?.origin_code ?? null;
  const lineageValue = lineage ?? draft?.lineage_code ?? character?.lineage_code ?? null;
  const locked = draft?.locked ?? false;
  const offline = !online;

  useEffect(() => () => window.clearTimeout(animationTimer.current), []);

  function goTo(next: Step | null) {
    setChosenStep(next);
    // 換步驟後把焦點移到標題，鍵盤與螢幕閱讀器使用者知道畫面換了。
    window.setTimeout(() => headingRef.current?.focus(), 0);
  }

  function applyCharacter(next: LifeCharacter) {
    queryClient.setQueryData<LifeMe>(LIFE_ME_QUERY_KEY, (old) =>
      isLifeBound(old) ? { ...old, character: next } : old,
    );
  }

  function startRollAnimation() {
    window.clearTimeout(animationTimer.current);
    if (prefersReducedMotion()) return;
    setAnimating(true);
    animationTimer.current = window.setTimeout(() => setAnimating(false), ROLL_ANIMATION_MS);
  }

  function skipAnimation() {
    window.clearTimeout(animationTimer.current);
    setAnimating(false);
  }

  /** 送出期間按鈕停用，連點只會送一次。失敗時：409 用回應帶的最新角色重畫；
   * 其他失敗先重新讀取 /life/me 再說明（規格 §13.2「失敗先查詢原交易結果」）。 */
  async function run<T>(action: () => Promise<T>, onSuccess: (result: T) => void) {
    if (busyRef.current) return;
    busyRef.current = true;
    setBusy(true);
    setNotice(null);
    try {
      onSuccess(await action());
    } catch (err) {
      const latest = conflictCharacter(err);
      if (latest) {
        applyCharacter(latest);
        setOrigin(null);
        setLineage(null);
        goTo(null);
        setNotice({ tone: "warning", text: lifeErrorMessage(err) });
      } else if (err instanceof ApiError && err.status === 401) {
        // 共用的 API 層已清掉登入狀態，RequireAuth 會導回登入頁。
      } else {
        await lifeQuery.refetch();
        setNotice({ tone: "error", text: lifeErrorMessage(err) });
      }
    } finally {
      busyRef.current = false;
      setBusy(false);
    }
  }

  function createDraft() {
    if (!originValue || !lineageValue) return;
    if (locked) {
      goTo("dice");
      return;
    }
    void run(
      () => createLifeCharacter(originValue, lineageValue),
      (next) => {
        applyCharacter(next);
        setOrigin(null);
        setLineage(null);
        goTo("dice");
      },
    );
  }

  function roll() {
    if (!character) return;
    void run(
      () => rollLifeDice(character.id, character.version, false),
      (next) => {
        applyCharacter(next);
        startRollAnimation();
        setNotice({ tone: "info", text: `擲出 ${next.draft?.dice?.join("、")}。出身與流派已鎖定。` });
      },
    );
  }

  function reroll() {
    if (!character) return;
    const key = rerollKeyFor(character.id);
    void run(
      async () => {
        try {
          return await rollLifeDice(character.id, character.version, { idempotencyKey: key });
        } catch (err) {
          // 網路失敗或伺服器錯誤：保留同一個鍵，之後重試時伺服器會認得。
          // 4xx 已有結論（例如 409 重擲已用完），丟掉鍵。
          if (err instanceof ApiError && err.status < 500) forgetRerollKey(character.id);
          throw err;
        }
      },
      (next) => {
        forgetRerollKey(character.id);
        applyCharacter(next);
        startRollAnimation();
        setNotice({ tone: "info", text: `重擲結果：${next.draft?.dice?.join("、")}。配點已清空。` });
      },
    );
  }

  function saveAllocation(allocation: LifeDraftPlacement[]) {
    if (!character) return;
    void run(() => putLifeAllocation(character.id, character.version, allocation), applyCharacter);
  }

  function place(die: number, attribute: AttributeCode) {
    if (!draft) return;
    saveAllocation([...draft.allocation.filter((p) => p.die !== die), { die, attribute }]);
  }

  function unplace(die: number) {
    if (!draft) return;
    saveAllocation(draft.allocation.filter((p) => p.die !== die));
  }

  function confirm() {
    if (!character) return;
    void run(
      () => confirmLifeCharacter(character.id, character.version),
      (result) => {
        setConfirmResult(result);
        applyCharacter(result.character);
        goTo("report");
      },
    );
  }

  const canCreate = me.player.can_create;
  const report: ReportData | null =
    character?.status === "active" && character.initial_attributes
      ? {
          attributes: confirmResult?.initial_attributes ?? character.initial_attributes,
          total: confirmResult?.total ?? character.total ?? 0,
          top: confirmResult?.top_attributes ?? character.top_attributes ?? topTwo(character.initial_attributes),
          activatedAt: confirmResult?.activated_at ?? character.activated_at,
          origin: character.origin_code,
          lineage: character.lineage_code,
        }
      : null;

  const visibleStep: Step = step === "report" && !report ? stepFor(character) : step;
  const blockedReason =
    character && character.status !== "draft" && character.status !== "active"
      ? "本季角色已封存，不能再建立或修改。"
      : !canCreate && visibleStep !== "report"
        ? "目前不能建立或繼續創角：球員或球隊不是在隊狀態，或聯盟沒有進行中的賽季。草稿會保留。如有疑問請聯絡聯盟管理員。"
        : null;
  const NoticeIcon = notice ? NOTICE_ICONS[notice.tone] : null;

  return (
    <div className="grid max-w-3xl gap-4">
      <PageHeader title="野球人生：建立角色" description={me.season ? `${me.season.name}` : undefined} />

      <nav aria-label="創角步驟">
        <ol className="life-steps">
          {STEP_LABELS.map(([key, label], i) => (
            <li key={key} aria-current={visibleStep === key ? "step" : undefined}>
              <span aria-hidden>{visibleStep === key ? "▶" : `${i + 1}.`}</span>
              {label}
              {visibleStep === key && <span className="sr-only">（目前步驟）</span>}
            </li>
          ))}
        </ol>
      </nav>

      <h2 ref={headingRef} tabIndex={-1} className="sr-only">
        {STEP_LABELS.find(([key]) => key === visibleStep)?.[1]}
      </h2>

      {offline && (
        <Banner
          status="warning"
          icon={<WifiOff aria-hidden className="size-4" />}
          title="目前離線：擲骰、配點與確認需要連線，恢復連線後再繼續。"
        />
      )}
      <div aria-live="polite" role="status">
        {notice && NoticeIcon && (
          <Banner
            status={notice.tone}
            icon={<NoticeIcon aria-hidden className="size-4" />}
            title={notice.text}
          />
        )}
      </div>
      {blockedReason && (
        <Banner status="warning" icon={<CircleAlert aria-hidden className="size-4" />} title={blockedReason} />
      )}

      {visibleStep === "intro" && (
        <Card padding={4}>
          <div className="grid gap-4">
            <Heading level={2}>先確認身分</Heading>
            <dl className="grid gap-1">
              <Row label="聯盟" value={leagueName ?? "—"} />
              <Row label="賽季" value={me.season ? `${me.season.name}（${me.season.year}）` : "目前沒有進行中的賽季"} />
              <Row label="球員" value={me.player.name} />
              <Row label="球隊" value={me.player.team_name ?? "—"} />
            </dl>
            <Text as="p" type="supporting">
              一位球員在一個賽季只有一個角色。確認後本季不能更改，下一季可以重新創角。資料不對請聯絡聯盟管理員。
            </Text>
            <div>
              <Button
                type="button"
                variant="primary"
                label="資料正確，開始創角"
                onClick={() => goTo("origin")}
                isDisabled={!canCreate || !me.season || (character !== null && character.status !== "draft")}
              />
            </div>
          </div>
        </Card>
      )}

      {visibleStep === "origin" && (
        <OriginStep
          value={originValue}
          locked={locked}
          onChange={setOrigin}
          onBack={() => goTo("intro")}
          onNext={() => goTo("lineage")}
        />
      )}

      {visibleStep === "lineage" && (
        <LineageStep
          value={lineageValue}
          locked={locked}
          capabilities={me.capabilities}
          busy={busy}
          offline={offline}
          onChange={setLineage}
          onBack={() => goTo("origin")}
          onNext={createDraft}
        />
      )}

      {visibleStep === "dice" && draft && (
        <DiceStep
          draft={draft}
          busy={busy}
          offline={offline || !canCreate}
          animating={animating}
          onRoll={roll}
          onReroll={reroll}
          onPlace={place}
          onUnplace={unplace}
          onClear={() => saveAllocation([])}
          onSkipAnimation={skipAnimation}
          onBack={() => goTo("lineage")}
          onNext={() => goTo("confirm")}
        />
      )}

      {visibleStep === "confirm" && draft && (
        <ConfirmStep
          draft={draft}
          busy={busy}
          offline={offline || !canCreate}
          onBack={() => goTo("dice")}
          onConfirm={confirm}
        />
      )}

      {visibleStep === "report" && report && (
        <ScoutReport data={report} playerName={me.player.name} playerId={me.player.id} />
      )}
    </div>
  );
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex flex-wrap gap-2">
      <dt className="font-bold">{label}</dt>
      <dd>{value}</dd>
    </div>
  );
}
