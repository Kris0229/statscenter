import { Badge } from "@astryxdesign/core/Badge";
import type { BadgeProps } from "@astryxdesign/core/Badge";

import { effectiveGameStatus } from "@/utils/gameStatus";

type Variant = NonNullable<BadgeProps["variant"]>;
type Meta = { label: string; variant: Variant };

const GAME_STATUS: Record<string, Meta> = {
  scheduled: { label: "未開賽", variant: "neutral" },
  in_progress: { label: "進行中", variant: "warning" },
  final: { label: "已完成", variant: "success" },
  reopened: { label: "修訂中", variant: "warning" },
  postponed: { label: "延賽", variant: "neutral" },
  cancelled: { label: "取消", variant: "error" },
  void: { label: "已作廢", variant: "error" },
};

const ENTITY_STATUS: Record<string, Meta> = {
  active: { label: "啟用", variant: "success" },
  inactive: { label: "已隱藏", variant: "neutral" },
};

const INVITATION_STATUS: Record<string, Meta> = {
  pending: { label: "待接受", variant: "warning" },
  accepted: { label: "已接受", variant: "success" },
  revoked: { label: "已撤銷", variant: "neutral" },
  // Not a server status: shown for a pending invitation past its expiry (T43).
  expired: { label: "已過期", variant: "neutral" },
};

interface StatusBadgeProps {
  className?: string;
}

function StatusBadge({ meta, className }: { meta: Meta } & StatusBadgeProps) {
  return <Badge label={meta.label} variant={meta.variant} className={className} />;
}

function lookup(table: Record<string, Meta>, status: string): Meta {
  return table[status] ?? { label: status, variant: "neutral" };
}

export function GameStatusBadge({
  status,
  dataVersion,
  className,
}: { status: string; dataVersion?: number } & StatusBadgeProps) {
  return <StatusBadge meta={lookup(GAME_STATUS, effectiveGameStatus(status, dataVersion))} className={className} />;
}

export function EntityStatusBadge({ status, className }: { status: string } & StatusBadgeProps) {
  return <StatusBadge meta={lookup(ENTITY_STATUS, status)} className={className} />;
}

export function MediaStatusBadge({ status, className }: { status: string } & StatusBadgeProps) {
  if (status === "active") return null;
  return <EntityStatusBadge status={status} className={className} />;
}

export function ReportStatusBadge({ publishedAt, className }: { publishedAt: string | null } & StatusBadgeProps) {
  const meta: Meta = publishedAt ? { label: "已發布", variant: "success" } : { label: "草稿", variant: "warning" };
  return <StatusBadge meta={meta} className={className} />;
}

export function InvitationStatusBadge({ status, className }: { status: string } & StatusBadgeProps) {
  return <StatusBadge meta={lookup(INVITATION_STATUS, status)} className={className} />;
}
