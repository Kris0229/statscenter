import type { InvitationRecord } from "@/api/types";

/** A pending link past its expiry can no longer be accepted; show it as 已過期. */
export function invitationDisplayStatus(inv: InvitationRecord, now: number): string {
  return inv.status === "pending" && Date.parse(inv.expires_at) < now ? "expired" : inv.status;
}
