import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Text } from "@astryxdesign/core/Text";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { CircleAlert, CircleCheck, Hourglass, Loader, RotateCcw, ShieldQuestion } from "lucide-react";
import { type ReactNode, useId, useRef, useState } from "react";

import { type JobState, type LifeJob, retryLifeJob } from "@/api/lifeAdmin";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { LoadingBlock } from "@/components/Loading";
import { JOB_STATES, jobEventLabel, jobStateLabel, timeText } from "@/life/admin/adminCodes";
import { LIFE_ADMIN_KEY, adminErrorMessage, useLifeJobs } from "@/life/admin/adminQueries";

import { AdminSection, ErrorNotice } from "./AdminParts";

const STATE_ICONS: Record<JobState, ReactNode> = {
  pending: <Hourglass aria-hidden className="size-4" />,
  running: <Loader aria-hidden className="size-4" />,
  done: <CircleCheck aria-hidden className="size-4" />,
  failed: <CircleAlert aria-hidden className="size-4" />,
  needs_review: <ShieldQuestion aria-hidden className="size-4" />,
};

function newKey(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/** 工作列表與重排（設計 §10.2）。只有失敗或待核實可以重排，必須填原因。 */
export function JobsSection() {
  const filterId = useId();
  const [state, setState] = useState<JobState | null>(null);
  const [target, setTarget] = useState<LifeJob | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const jobs = useLifeJobs(state);
  const items = jobs.data?.pages.flatMap((p) => p.items) ?? [];

  return (
    <AdminSection
      id="life-admin-jobs"
      title="結算工作"
      actions={
        <label htmlFor={filterId} className="flex items-center gap-2">
          <span>狀態</span>
          <select
            id={filterId}
            className="life-admin-select"
            value={state ?? ""}
            onChange={(e) => setState((e.target.value || null) as JobState | null)}
          >
            <option value="">全部</option>
            {Object.entries(JOB_STATES).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
      }
    >
      <Text as="p" type="supporting">
        只列出工作的識別碼、類型、狀態與原因碼，不含任何球員的賽後內容。
      </Text>
      {done && <Banner status="success" title={done} />}
      {jobs.isLoading ? (
        <LoadingBlock />
      ) : jobs.error ? (
        <ErrorNotice message={adminErrorMessage(jobs.error)} />
      ) : items.length === 0 ? (
        <Text as="p">{state ? `沒有「${jobStateLabel(state)}」的工作。` : "目前沒有任何工作。"}</Text>
      ) : (
        <ol className="life-admin-list" aria-label="結算工作（新的在前）">
          {items.map((job) => (
            <li key={job.id} className="life-admin-item">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-bold">#{job.id}</span>
                  <span>{jobEventLabel(job.event_type)}</span>
                  <span className="life-state">
                    {STATE_ICONS[job.state] ?? null}
                    {jobStateLabel(job.state)}
                  </span>
                </div>
                {job.retryable && (
                  <Button
                    label={`重排工作 #${job.id}`}
                    variant="secondary"
                    size="sm"
                    icon={<RotateCcw aria-hidden className="size-4" />}
                    onClick={() => {
                      setDone(null);
                      setTarget(job);
                    }}
                  />
                )}
              </div>
              <dl className="life-admin-job-facts">
                {job.game_id !== null && (
                  <div>
                    <dt>比賽</dt>
                    <dd>
                      #{job.game_id}
                      {job.game_date ? `（${job.game_date}）` : ""}
                    </dd>
                  </div>
                )}
                {job.character_id !== null && (
                  <div>
                    <dt>角色</dt>
                    <dd>#{job.character_id}</dd>
                  </div>
                )}
                <div>
                  <dt>嘗試次數</dt>
                  <dd>{job.attempts}</dd>
                </div>
                {job.last_error_code && (
                  <div>
                    <dt>原因碼</dt>
                    <dd>
                      <code>{job.last_error_code}</code>
                    </dd>
                  </div>
                )}
                <div>
                  <dt>{job.state === "pending" ? "預定執行" : "最後更新"}</dt>
                  <dd>{timeText(job.state === "pending" ? job.next_run_at : job.updated_at)}</dd>
                </div>
              </dl>
            </li>
          ))}
        </ol>
      )}
      {jobs.hasNextPage && (
        <div>
          <Button label="載入更多" variant="secondary" onClick={() => void jobs.fetchNextPage()} isLoading={jobs.isFetchingNextPage} />
        </div>
      )}
      {target && (
        <RetryDialog
          job={target}
          onClose={() => setTarget(null)}
          onDone={(id) => {
            setTarget(null);
            setDone(`工作 #${id} 已重新排入，結算程序下一輪會處理。`);
          }}
        />
      )}
    </AdminSection>
  );
}

function RetryDialog({ job, onClose, onDone }: { job: LifeJob; onClose: () => void; onDone: (id: number) => void }) {
  const queryClient = useQueryClient();
  const reasonId = useId();
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  // 同一次重排（含網路失敗後再按）用同一個識別碼；伺服器會回首次結果，不會重排兩次。
  const keyRef = useRef<{ reason: string; key: string } | null>(null);
  const retry = useMutation({
    mutationFn: (text: string) => {
      if (!keyRef.current || keyRef.current.reason !== text) keyRef.current = { reason: text, key: newKey() };
      return retryLifeJob(job.id, text, keyRef.current.key);
    },
    onSuccess: async (res) => {
      await queryClient.invalidateQueries({ queryKey: LIFE_ADMIN_KEY });
      onDone(res.job_id);
    },
    onError: async (err) => {
      setError(adminErrorMessage(err));
      await queryClient.invalidateQueries({ queryKey: LIFE_ADMIN_KEY });
    },
  });
  return (
    <ConfirmDialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
      title={`重排工作 #${job.id}`}
      confirmLabel="重排"
      busy={retry.isPending}
      onConfirm={() => {
        const text = reason.trim();
        if (!text) {
          setError("請填寫原因。");
          return;
        }
        retry.mutate(text);
      }}
    >
      <Text as="p">
        工作會回到待處理，嘗試次數歸零，結算程序下一輪就會處理。重排不會改動任何角色的數值。
      </Text>
      <label htmlFor={reasonId} className="font-bold">
        原因（必填，會記在稽核紀錄）
      </label>
      <textarea
        id={reasonId}
        className="life-admin-textarea"
        value={reason}
        maxLength={500}
        rows={3}
        onChange={(e) => setReason(e.target.value)}
      />
      <ErrorNotice message={error} />
    </ConfirmDialog>
  );
}
