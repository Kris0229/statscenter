import { Button } from "@astryxdesign/core/Button";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { Text } from "@astryxdesign/core/Text";
import type { ReactNode } from "react";

interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: string;
  children?: ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  onConfirm: () => void;
  busy?: boolean;
  destructive?: boolean;
}

export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  children,
  confirmLabel = "確認",
  cancelLabel = "取消",
  onConfirm,
  busy = false,
  destructive = false,
}: ConfirmDialogProps) {
  return (
    <Dialog isOpen={open} onOpenChange={onOpenChange} width={440} padding={4}>
      <div className="grid gap-4">
        <DialogHeader title={title} onOpenChange={onOpenChange} />
        {description && (
          <Text as="p" type="supporting">
            {description}
          </Text>
        )}
        {children}
        <div className="flex justify-end gap-2">
          <Button label={cancelLabel} variant="secondary" onClick={() => onOpenChange(false)} isDisabled={busy} />
          <Button
            label={busy ? "處理中…" : confirmLabel}
            variant={destructive ? "destructive" : "primary"}
            onClick={onConfirm}
            isLoading={busy}
          />
        </div>
      </div>
    </Dialog>
  );
}
