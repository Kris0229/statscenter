import { Banner } from "@astryxdesign/core/Banner";
import { Card } from "@astryxdesign/core/Card";
import { Heading } from "@astryxdesign/core/Text";
import type { ReactNode } from "react";

import type { Change } from "@/api/lifeAdmin";
import { changeKeyLabel, changeValueLabel } from "@/life/admin/adminCodes";

/** 管理頁的一個區塊：有標題的 section（用標題當可存取名稱）。 */
export function AdminSection({
  id,
  title,
  actions,
  children,
}: {
  id: string;
  title: string;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby={`${id}-title`}>
      <Card padding={4}>
        <div className="grid gap-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <Heading level={2} id={`${id}-title`}>
              {title}
            </Heading>
            {actions}
          </div>
          {children}
        </div>
      </Card>
    </section>
  );
}

/** 一組差異：「名稱：舊 → 新」。 */
export function ChangeList({ changes, label }: { changes: Change[]; label: string }) {
  if (changes.length === 0) return null;
  return (
    <ul className="life-admin-changes" aria-label={label}>
      {changes.map((c) => (
        <li key={c.key}>
          <span className="font-bold">{changeKeyLabel(c.key)}</span>：{changeValueLabel(c, c.before)} →{" "}
          {changeValueLabel(c, c.after)}
        </li>
      ))}
    </ul>
  );
}

export function ErrorNotice({ message }: { message: string | null }) {
  if (!message) return null;
  return <Banner status="error" title={message} />;
}
