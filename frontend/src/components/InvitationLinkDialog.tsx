import { Button } from "@astryxdesign/core/Button";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useState } from "react";

import { invitationLinkUrl } from "@/api/client";
import type { Invitation } from "@/api/types";
import { formatTaipeiDate } from "@/utils/dateFormat";

/** Shown right after generating an invite link — the one chance to copy it
 * before the dialog closes (the token itself isn't shown again in any list). */
export function InvitationLinkDialog({
  invitation,
  onOpenChange,
  title,
}: {
  invitation: Invitation | null;
  onOpenChange: (open: boolean) => void;
  title: string;
}) {
  const [copied, setCopied] = useState(false);
  const link = invitation ? invitationLinkUrl(invitation.token) : "";

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(link);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // clipboard API unavailable — the input is still selectable/copyable by hand
    }
  }

  function handleOpenChange(open: boolean) {
    if (!open) setCopied(false);
    onOpenChange(open);
  }

  return (
    <Dialog isOpen={invitation !== null} onOpenChange={handleOpenChange} width={520} padding={4}>
      <div className="grid gap-4">
        <DialogHeader title={title} onOpenChange={handleOpenChange} />
        <Text as="p" type="supporting">
          把這個連結傳給對方，對方點開後自己設定帳號密碼即可加入。連結
          {invitation ? `於 ${formatTaipeiDate(invitation.expires_at)} 前` : ""}
          有效。
        </Text>
        <div className="flex items-end gap-2">
          <div className="min-w-0 flex-1">
            <TextInput label="邀請連結" isLabelHidden value={link} isReadOnly width="100%" />
          </div>
          <Button label={copied ? "已複製" : "複製連結"} variant="primary" onClick={handleCopy} />
        </div>
      </div>
    </Dialog>
  );
}
