import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Text } from "@astryxdesign/core/Text";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CirclePause, CirclePlay } from "lucide-react";
import { useState } from "react";

import { putLifeAdminSettings, type LifeAdminOverview } from "@/api/lifeAdmin";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { JOB_STATES, timeText, waitText, warningText } from "@/life/admin/adminCodes";
import { LIFE_ADMIN_KEY, adminErrorMessage, useLifeAdminOverview } from "@/life/admin/adminQueries";

import { AdminSection, ErrorNotice } from "./AdminParts";
import { AuditSection } from "./AuditSection";
import { CapabilitiesSection } from "./CapabilitiesSection";
import { JobsSection } from "./JobsSection";
import { SeasonCloseSection } from "./SeasonCloseSection";
import { TrialSection } from "./TrialSection";
import "../lifeCreate.css";
import "./lifeAdmin.css";

/** 野球人生管理頁（BL15，設計 §10.4）。只有該聯盟的 admin；功能未開放的聯盟顯示說明。 */
export function LifeAdminPage() {
  const overview = useLifeAdminOverview();
  return (
    <div className="life-admin grid gap-6">
      <PageHeader title="野球人生管理" />
      {overview.isLoading ? (
        <LoadingBlock />
      ) : overview.data ? (
        <>
          <AdminPageNav />
          <OverviewSection overview={overview.data} />
          <LeagueSwitchSection overview={overview.data} />
          <CapabilitiesSection />
          <TrialSection />
          <SeasonCloseSection />
          <JobsSection />
          <AuditSection />
        </>
      ) : (
        <Text as="p">{adminErrorMessage(overview.error)}</Text>
      )}
    </div>
  );
}

/** 頁內連結：管理頁很長（能力開關、規則試算有幾十個欄位），封季在手機上要捲很久才看得到。
 * 保留 BL15 既有區塊順序，在頁首列出各區塊讓管理員直接跳過去。 */
const NAV_ITEMS: [string, string][] = [
  ["life-admin-overview", "總覽"],
  ["life-admin-switch", "聯盟開關"],
  ["life-admin-capabilities", "能力開關"],
  ["life-admin-trial", "規則試算"],
  ["life-admin-close", "封季"],
  ["life-admin-jobs", "結算工作"],
  ["life-admin-audit", "稽核紀錄"],
];

function AdminPageNav() {
  return (
    <nav aria-label="管理頁區塊" className="life-admin-nav">
      <ul>
        {NAV_ITEMS.map(([id, label]) => (
          <li key={id}>
            <a href={`#${id}-title`}>{label}</a>
          </li>
        ))}
      </ul>
    </nav>
  );
}

function OverviewSection({ overview }: { overview: LifeAdminOverview }) {
  const q = overview.queue;
  return (
    <AdminSection id="life-admin-overview" title="總覽">
      {overview.warnings.length > 0 && (
        <ul className="life-admin-warnings" aria-label="提醒">
          {overview.warnings.map((code) => (
            <li key={code}>
              <CircleAlert aria-hidden className="size-4 shrink-0" />
              <span>{warningText(code)}</span>
            </li>
          ))}
        </ul>
      )}
      <dl className="life-admin-facts">
        <div>
          <dt>聯盟開關</dt>
          <dd>{overview.enabled ? "開啟中" : "已停用"}</dd>
        </div>
        <div>
          <dt>生效中的規則</dt>
          <dd>
            {overview.ruleset
              ? `第 ${overview.ruleset.version} 版（${timeText(overview.ruleset.effective_at)} 起）`
              : "尚未建立（第一次結算時會以當時設定建立第 1 版）"}
          </dd>
        </div>
        <div>
          <dt>已確認的角色</dt>
          <dd>{overview.active_characters} 個</dd>
        </div>
        <div>
          <dt>最老待辦的等待時間</dt>
          <dd>
            {waitText(q.oldest_pending_wait_seconds)}
            {!overview.active && q.oldest_pending_wait_seconds !== null && "（聯盟停用中，恢復後才會處理）"}
          </dd>
        </div>
        <div>
          <dt>最近一次工作處理完成</dt>
          <dd>{timeText(q.last_job_finished_at)}</dd>
        </div>
        {overview.unscanned_final_games > 0 && (
          <div>
            <dt>超過 10 分鐘仍未掃描的比賽</dt>
            <dd>{overview.unscanned_final_games} 場</dd>
          </div>
        )}
      </dl>
      <dl className="life-admin-counts" aria-label="各狀態的工作數">
        {Object.entries(JOB_STATES).map(([state, label]) => (
          <div key={state}>
            <dt>{label}</dt>
            <dd className="stat-figure">{q.jobs_by_state[state as keyof typeof q.jobs_by_state] ?? 0}</dd>
          </div>
        ))}
      </dl>
    </AdminSection>
  );
}

function LeagueSwitchSection({ overview }: { overview: LifeAdminOverview }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const turningOff = overview.enabled;
  const mutation = useMutation({
    mutationFn: () => putLifeAdminSettings({ enabled: !turningOff }),
    onSuccess: async () => {
      setOpen(false);
      setError(null);
      await queryClient.invalidateQueries({ queryKey: LIFE_ADMIN_KEY });
      await queryClient.invalidateQueries({ queryKey: ["life", "me"] });
    },
    onError: (err) => {
      setOpen(false);
      setError(adminErrorMessage(err));
    },
  });
  return (
    <AdminSection id="life-admin-switch" title="聯盟開關">
      <Text as="p">
        {overview.enabled
          ? "野球人生在本聯盟開啟中。停用會立即生效。"
          : "野球人生在本聯盟已停用。恢復會立即生效。"}
      </Text>
      <ErrorNotice message={error} />
      <div>
        <Button
          label={turningOff ? "停用野球人生" : "恢復野球人生"}
          icon={turningOff ? <CirclePause aria-hidden className="size-4" /> : <CirclePlay aria-hidden className="size-4" />}
          variant={turningOff ? "destructive" : "primary"}
          onClick={() => setOpen(true)}
        />
      </div>
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        title={turningOff ? "確定停用野球人生？" : "確定恢復野球人生？"}
        confirmLabel={turningOff ? "停用" : "恢復"}
        destructive={turningOff}
        busy={mutation.isPending}
        onConfirm={() => mutation.mutate()}
      >
        {turningOff ? (
          <ul className="life-admin-impact">
            <li>球員看不到野球人生的入口與頁面。</li>
            <li>結算程序暫停處理本聯盟，已有的角色與賽後卡都保留。</li>
            <li>比賽記錄、定稿、戰報完全不受影響。</li>
            <li>之後恢復時，停用期間定稿的比賽會自動補上結算。</li>
          </ul>
        ) : (
          <ul className="life-admin-impact">
            <li>球員重新看得到野球人生的入口與自己的角色。</li>
            <li>結算程序恢復處理本聯盟，停用期間定稿的比賽會自動補上。</li>
          </ul>
        )}
      </ConfirmDialog>
      {!overview.enabled && (
        <Banner status="info" title="停用期間仍可調整能力設定、查看工作與稽核紀錄。" />
      )}
    </AdminSection>
  );
}
