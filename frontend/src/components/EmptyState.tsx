import { EmptyState as AstryxEmptyState } from "@astryxdesign/core/EmptyState";
import type { LucideIcon } from "lucide-react";
import { Inbox } from "lucide-react";
import type { ReactNode } from "react";

interface EmptyStateProps {
  message: string;
  icon?: LucideIcon;
  action?: ReactNode;
}

export function EmptyState({ message, icon: Icon = Inbox, action }: EmptyStateProps) {
  return <AstryxEmptyState title={message} icon={<Icon className="size-8" />} actions={action} isCompact />;
}
