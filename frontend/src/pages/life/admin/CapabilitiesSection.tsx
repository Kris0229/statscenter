import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Text } from "@astryxdesign/core/Text";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { History, Lock } from "lucide-react";
import { useId, useState } from "react";

import {
  type CapabilityValue,
  type LifeAdminSettings,
  createLifeRuleset,
  putLifeAdminSettings,
} from "@/api/lifeAdmin";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { LoadingBlock } from "@/components/Loading";
import { CAPABILITIES, CAPABILITY_VALUES, timeText } from "@/life/admin/adminCodes";
import { LIFE_ADMIN_KEY, adminErrorMessage, useLifeAdminSettings, useLifeRulesets } from "@/life/admin/adminQueries";

import { AdminSection, ChangeList, ErrorNotice } from "./AdminParts";

/** 能力開關編輯、「已儲存、尚未生效」與建立新版本、版本歷史（設計 §9.1、§10.2）。 */
export function CapabilitiesSection() {
  const settings = useLifeAdminSettings();
  const rulesets = useLifeRulesets();
  // 放在外層：儲存後設定重新讀取、編輯器重新建立時，提示仍要留著。
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);
  return (
    <>
      <AdminSection id="life-admin-capabilities" title="能力開關">
        <Text as="p" type="supporting">
          只有「有完整記錄」會讓對應的成長來源計入。儲存後不會立刻生效：要建立新版本，之後開賽的比賽才會使用；
          已經結算的比賽維持原本的版本，球員已拿到的成長不會改變。
        </Text>
        {settings.data ? (
          <CapabilityEditor key={settings.dataUpdatedAt} settings={settings.data} onNotice={setNotice} />
        ) : settings.isLoading ? (
          <LoadingBlock />
        ) : (
          <ErrorNotice message={adminErrorMessage(settings.error)} />
        )}
        {notice && <Banner status={notice.ok ? "success" : "error"} title={notice.text} />}
        {rulesets.data?.settings_pending && <PendingVersion changes={rulesets.data.pending_changes} />}
      </AdminSection>
      <AdminSection id="life-admin-versions" title="版本歷史">
        {rulesets.data ? (
          rulesets.data.items.length === 0 ? (
            <Text as="p">還沒有任何版本。第一次結算時，會以當時的能力設定自動建立第 1 版。</Text>
          ) : (
            <ol className="life-admin-list" aria-label="規則版本（新的在前）">
              {rulesets.data.items.map((v) => (
                <li key={v.id} className="life-admin-item">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-bold">第 {v.version} 版</span>
                    {v.is_current && <span className="life-chip">目前生效</span>}
                  </div>
                  <Text as="p" type="supporting">
                    {timeText(v.effective_at)} 起生效・建立者：{v.created_by_you ? "你" : v.created_by ? `聯盟管理員 #${v.created_by}` : "系統"}
                  </Text>
                  {v.capability_changes.length + v.param_changes.length === 0 ? (
                    <Text as="p" type="supporting">
                      {v.version === 1 ? "第 1 版（起始設定）" : "與前一版相同"}
                    </Text>
                  ) : (
                    <ChangeList changes={[...v.capability_changes, ...v.param_changes]} label={`第 ${v.version} 版的變更`} />
                  )}
                </li>
              ))}
            </ol>
          )
        ) : rulesets.isLoading ? (
          <LoadingBlock />
        ) : (
          <ErrorNotice message={adminErrorMessage(rulesets.error)} />
        )}
      </AdminSection>
    </>
  );
}

function CapabilityEditor({
  settings,
  onNotice,
}: {
  settings: LifeAdminSettings;
  onNotice: (notice: { ok: boolean; text: string } | null) => void;
}) {
  const queryClient = useQueryClient();
  const [values, setValues] = useState<Record<string, CapabilityValue>>(settings.capabilities);
  const dirty = CAPABILITIES.some((c) => values[c.key] !== settings.capabilities[c.key]);
  const save = useMutation({
    mutationFn: () => {
      onNotice(null);
      return putLifeAdminSettings({ capabilities: values });
    },
    onSuccess: async (saved) => {
      // 依 PUT 的回應判斷是否「已儲存但尚未生效」（設計 §10.5）
      onNotice({
        ok: true,
        text: saved.settings_pending
          ? "設定已儲存，尚未生效。確認無誤後請建立新版本。"
          : "設定已儲存，與生效中的版本相同，不需要建立新版本。",
      });
      await queryClient.invalidateQueries({ queryKey: LIFE_ADMIN_KEY });
    },
    onError: (err) => onNotice({ ok: false, text: adminErrorMessage(err) }),
  });

  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (dirty) save.mutate();
      }}
    >
      <ul className="life-admin-caps">
        {CAPABILITIES.map((cap) => (
          <CapabilityRow
            key={cap.key}
            capKey={cap.key}
            name={cap.name}
            counts={cap.counts}
            unsupported={cap.unsupported ?? false}
            value={values[cap.key]}
            onChange={(v) => setValues((prev) => ({ ...prev, [cap.key]: v }))}
          />
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button type="submit" label="儲存設定" isDisabled={!dirty} isLoading={save.isPending} />
        {dirty && (
          <Button
            label="還原未儲存的變更"
            variant="secondary"
            onClick={() => setValues(settings.capabilities)}
            isDisabled={save.isPending}
          />
        )}
      </div>
    </form>
  );
}

function CapabilityRow({
  capKey,
  name,
  counts,
  unsupported,
  value,
  onChange,
}: {
  capKey: string;
  name: string;
  counts: string;
  unsupported: boolean;
  value: CapabilityValue;
  onChange: (v: CapabilityValue) => void;
}) {
  const id = useId();
  return (
    <li className="life-admin-cap">
      <div className="grid gap-1">
        <label htmlFor={id} className="font-bold">
          {name}
        </label>
        <Text as="p" type="supporting" id={`${id}-desc`}>
          計入的成長來源：{counts}
          {unsupported && "。M1 尚未支援：即使設為有完整記錄，結算也還不會帶入這項資料，所以暫時不能切換。"}
        </Text>
        <code className="life-admin-code">{capKey}</code>
      </div>
      <div className="flex items-center gap-2">
        {unsupported && (
          <span className="life-chip">
            <Lock aria-hidden className="size-3" />
            M1 尚未支援
          </span>
        )}
        <select
          id={id}
          className="life-admin-select"
          aria-describedby={`${id}-desc`}
          value={value}
          disabled={unsupported}
          onChange={(e) => onChange(e.target.value as CapabilityValue)}
        >
          {CAPABILITY_VALUES.map((v) => (
            <option key={v.value} value={v.value}>
              {v.label}
            </option>
          ))}
        </select>
      </div>
    </li>
  );
}

function PendingVersion({ changes }: { changes: Parameters<typeof ChangeList>[0]["changes"] }) {
  const queryClient = useQueryClient();
  const reasonId = useId();
  const [open, setOpen] = useState(false);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [created, setCreated] = useState<number | null>(null);
  const create = useMutation({
    mutationFn: () => createLifeRuleset(reason.trim()),
    onSuccess: async (version) => {
      setOpen(false);
      setReason("");
      setCreated(version.version);
      await queryClient.invalidateQueries({ queryKey: LIFE_ADMIN_KEY });
    },
    onError: (err) => setError(adminErrorMessage(err)),
  });
  return (
    <div className="life-admin-pending grid gap-2" role="status">
      <div className="flex items-center gap-2 font-bold">
        <History aria-hidden className="size-4" />
        設定已儲存，尚未生效
      </div>
      <ChangeList changes={changes} label="尚未生效的變更" />
      {created !== null && <Text as="p">已建立第 {created} 版。</Text>}
      <div>
        <Button
          label="建立新版本"
          onClick={() => {
            setError(null);
            setOpen(true);
          }}
        />
      </div>
      <ConfirmDialog
        open={open}
        onOpenChange={setOpen}
        title="建立新的規則版本"
        confirmLabel="建立"
        busy={create.isPending}
        onConfirm={() => {
          if (!reason.trim()) {
            setError("請填寫原因。");
            return;
          }
          create.mutate();
        }}
      >
        <Text as="p">
          新版本從現在起生效：之後開賽的比賽使用新版；之前的比賽即使日後改判重算，也維持當時的版本。版本建立後不能修改或刪除。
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
    </div>
  );
}
