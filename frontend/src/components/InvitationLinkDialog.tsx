import { useState } from "react";

import { invitationLinkUrl } from "@/api/client";
import type { Invitation } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";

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

  return (
    <Dialog
      open={invitation !== null}
      onOpenChange={(open) => {
        if (!open) setCopied(false);
        onOpenChange(open);
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
        </DialogHeader>
        <p className="text-sm text-muted-foreground">
          把這個連結傳給對方,對方點開後自己設定帳號密碼即可加入。連結
          {invitation ? `於 ${new Date(invitation.expires_at).toLocaleDateString()} 前` : ""}
          有效。
        </p>
        <div className="flex items-center gap-2">
          <Input readOnly value={link} onFocus={(e) => e.target.select()} />
          <Button type="button" onClick={handleCopy}>
            {copied ? "已複製" : "複製連結"}
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  );
}
