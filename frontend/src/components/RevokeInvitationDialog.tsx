import type { InvitationRecord } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { roleLabel } from "@/lib/roles";

export interface RevokeInvitationDialogProps {
  invitation: Pick<InvitationRecord, "role" | "player_name"> | null;
  onOpenChange: (open: boolean) => void;
  onConfirm: () => void;
  busy?: boolean;
}

/** Shared between TeamInvitationsCard (league admin) and MyTeamPage (team manager)
 * so revoking an invitation always asks with the exact same wording. */
export function RevokeInvitationDialog({
  invitation,
  onOpenChange,
  onConfirm,
  busy = false,
}: RevokeInvitationDialogProps) {
  return (
    <ConfirmDialog
      open={invitation !== null}
      onOpenChange={(open) => {
        if (!busy) onOpenChange(open);
      }}
      title="確定要撤銷這個邀請？"
      description={
        invitation
          ? `撤銷後，這個${roleLabel(invitation.role)}邀請連結${
              invitation.player_name ? `（${invitation.player_name}）` : ""
            }就不能再使用；需要時可以重新產生。`
          : ""
      }
      confirmLabel="確認撤銷"
      onConfirm={onConfirm}
      busy={busy}
      destructive
    />
  );
}
