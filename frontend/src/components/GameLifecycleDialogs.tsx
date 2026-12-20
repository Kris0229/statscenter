import { TextInput } from "@astryxdesign/core/TextInput";
import { useState } from "react";

import { apiErrorMessage } from "@/api/errorMessages";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { FormError } from "@/components/FormStatus";

export interface GameReasonDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Called with the trimmed non-empty reason; throw to keep dialog open and show error. */
  onConfirm: (reason: string) => Promise<void>;
  inputId?: string;
}

interface InternalGameReasonDialogProps extends GameReasonDialogProps {
  title: string;
  description: string;
  confirmLabel: string;
  reasonLabel: string;
  emptyReasonMessage: string;
  fallbackErrorMessage: string;
  defaultInputId: string;
}

function GameReasonDialog({
  open,
  onOpenChange,
  onConfirm,
  inputId,
  title,
  description,
  confirmLabel,
  reasonLabel,
  emptyReasonMessage,
  fallbackErrorMessage,
  defaultInputId,
}: InternalGameReasonDialogProps) {
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  function handleOpenChange(nextOpen: boolean) {
    if (busy) return;
    if (!nextOpen) {
      setReason("");
      setError(null);
    }
    onOpenChange(nextOpen);
  }

  async function handleConfirm() {
    if (busy) return;
    const trimmed = reason.trim();
    if (!trimmed) {
      setError(emptyReasonMessage);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onConfirm(trimmed);
      setReason("");
      setError(null);
      onOpenChange(false);
    } catch (err) {
      setError(apiErrorMessage(err, fallbackErrorMessage));
    } finally {
      setBusy(false);
    }
  }

  return (
    <ConfirmDialog
      open={open}
      onOpenChange={handleOpenChange}
      title={title}
      description={description}
      confirmLabel={confirmLabel}
      onConfirm={handleConfirm}
      busy={busy}
      destructive
    >
      <TextInput
        id={inputId ?? defaultInputId}
        label={reasonLabel}
        isRequired
        isDisabled={busy}
        value={reason}
        onChange={(value) => {
          setReason(value);
          if (error) setError(null);
        }}
        width="100%"
      />
      <FormError message={error} />
    </ConfirmDialog>
  );
}

/** Shared between BoxscorePage and ScoreEntryPage so both reopen flows enforce
 * the same consequence notice and required reason input. */
export function ReopenGameDialog(props: GameReasonDialogProps) {
  return (
    <GameReasonDialog
      {...props}
      title="確定要重新開放修訂這場比賽？"
      description="比賽會改為「修訂中」，並暫時從排行榜與戰績移除；修改完成後需要重新按「完賽」才會再列入。"
      confirmLabel="重新開放修訂"
      reasonLabel="重開修訂原因"
      emptyReasonMessage="請填寫重開修訂原因。"
      fallbackErrorMessage="重新開放修訂失敗"
      defaultInputId="reopen-game-reason"
    />
  );
}

export function VoidGameDialog(props: GameReasonDialogProps) {
  return (
    <GameReasonDialog
      {...props}
      title="確定要作廢這場比賽？"
      description="作廢後這場比賽的資料仍會保留，但不會列入排行榜與戰績統計。"
      confirmLabel="作廢比賽"
      reasonLabel="作廢原因"
      emptyReasonMessage="請填寫作廢原因。"
      fallbackErrorMessage="作廢失敗"
      defaultInputId="void-game-reason"
    />
  );
}
