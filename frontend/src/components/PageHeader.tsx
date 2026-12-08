import { Heading, Text } from "@astryxdesign/core/Text";
import type { ReactNode } from "react";

interface PageHeaderProps {
  title: string;
  description?: string;
  action?: ReactNode;
}

export function PageHeader({ title, description, action }: PageHeaderProps) {
  return (
    <div className="mb-6 flex flex-wrap items-center justify-between gap-4">
      <div className="grid gap-1">
        <Heading level={1}>{title}</Heading>
        {description && (
          <Text as="p" type="supporting">
            {description}
          </Text>
        )}
      </div>
      {action && <div className="flex items-center gap-2">{action}</div>}
    </div>
  );
}
