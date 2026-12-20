import { Button } from "@astryxdesign/core/Button";
import { Text } from "@astryxdesign/core/Text";

import { LoadingBlock } from "@/components/Loading";
import { auditActionLabel, timeText } from "@/life/admin/adminCodes";
import { adminErrorMessage, useLifeAudit } from "@/life/admin/adminQueries";

import { AdminSection, ChangeList, ErrorNotice } from "./AdminParts";

/** 稽核紀錄（設計 §10.2）：新的在前，只能查看，不能修改或刪除。 */
export function AuditSection() {
  const audit = useLifeAudit();
  const items = audit.data?.pages.flatMap((p) => p.items) ?? [];
  return (
    <AdminSection id="life-admin-audit" title="稽核紀錄">
      <Text as="p" type="supporting">
        聯盟開關、能力設定、建立版本與重排工作都會留下紀錄，只能查看，不能修改或刪除。
      </Text>
      {audit.isLoading ? (
        <LoadingBlock />
      ) : audit.error ? (
        <ErrorNotice message={adminErrorMessage(audit.error)} />
      ) : items.length === 0 ? (
        <Text as="p">還沒有任何紀錄。</Text>
      ) : (
        <ol className="life-admin-list" aria-label="稽核紀錄（新的在前）">
          {items.map((entry) => (
            <li key={entry.id} className="life-admin-item">
              <div className="flex flex-wrap items-center gap-2">
                <span className="font-bold">{auditActionLabel(entry.action)}</span>
                {entry.entity === "life_job" && entry.entity_id !== null && <span>工作 #{entry.entity_id}</span>}
              </div>
              <Text as="p" type="supporting">
                {timeText(entry.occurred_at)}・操作者：
                {entry.actor_is_you ? "你" : entry.actor_id !== null ? `聯盟管理員 #${entry.actor_id}` : "系統"}
              </Text>
              {entry.reason && <Text as="p">原因：{entry.reason}</Text>}
              <ChangeList changes={entry.changes} label={`紀錄 #${entry.id} 的變更`} />
            </li>
          ))}
        </ol>
      )}
      {audit.hasNextPage && (
        <div>
          <Button label="載入更多" variant="secondary" onClick={() => void audit.fetchNextPage()} isLoading={audit.isFetchingNextPage} />
        </div>
      )}
    </AdminSection>
  );
}
