import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import {
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHeaderCell,
  TableRow,
} from "@astryxdesign/core/Table";
import { Heading, Text } from "@astryxdesign/core/Text";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import { fetchTeamInvitations, revokeInvitation } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { InvitationRecord } from "@/api/types";
import { FormError, FormSuccess } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { RevokeInvitationDialog } from "@/components/RevokeInvitationDialog";
import { InvitationStatusBadge } from "@/components/StatusBadge";
import { roleLabel } from "@/lib/roles";
import { formatTaipeiDate } from "@/utils/dateFormat";
import { invitationDisplayStatus } from "@/utils/invitationStatus";

function targetLabel(inv: InvitationRecord): string {
  if (inv.role === "power") return "—";
  return inv.player_name ?? "（球員已移除）";
}

/** T43: a league admin's view of one team's invitation history, with revoke
 * for links that are still usable. Shown at every width (unlike the roster
 * editing tools), so the table scrolls sideways on a phone. */
export function TeamInvitationsCard({ teamId }: { teamId: number }) {
  const queryClient = useQueryClient();
  const invitationsQuery = useQuery({
    queryKey: ["team", teamId, "invitations"],
    queryFn: () => fetchTeamInvitations(teamId),
  });
  const [pendingRevoke, setPendingRevoke] = useState<InvitationRecord | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  // Judge expiry against when the list was fetched, keeping render pure.
  const now = invitationsQuery.dataUpdatedAt;

  async function handleConfirmRevoke() {
    if (!pendingRevoke) return;
    setBusy(true);
    setError(null);
    setSuccess(null);
    try {
      await revokeInvitation(pendingRevoke.id);
      setSuccess("已撤銷邀請，這個連結無法再使用。");
    } catch (err) {
      setError(apiErrorMessage(err, "撤銷邀請失敗"));
    } finally {
      setBusy(false);
      setPendingRevoke(null);
      queryClient.invalidateQueries({ queryKey: ["team", teamId, "invitations"] });
    }
  }

  const rows = invitationsQuery.data ?? [];

  return (
    <Card className="mb-6">
      <div className="grid min-w-0 gap-4">
        <Heading level={2}>邀請紀錄</Heading>
        <Text type="supporting" size="sm">
          這支球隊的球隊管理員與球員邀請。連結只在產生時顯示一次，這裡不會再顯示；尚未使用的邀請可以撤銷。
        </Text>
        <FormError message={error} />
        {success && <FormSuccess message={success} />}
        {invitationsQuery.isLoading ? (
          <LoadingBlock />
        ) : invitationsQuery.isError ? (
          <FormError message={apiErrorMessage(invitationsQuery.error, "讀取邀請紀錄失敗")} />
        ) : (
          <div className="overflow-x-auto">
            <Table density="compact">
              <TableHeader>
                <TableRow isHeaderRow>
                  <TableHeaderCell className="whitespace-nowrap">身分</TableHeaderCell>
                  <TableHeaderCell className="whitespace-nowrap">綁定球員</TableHeaderCell>
                  <TableHeaderCell className="whitespace-nowrap">狀態</TableHeaderCell>
                  <TableHeaderCell className="whitespace-nowrap">到期日</TableHeaderCell>
                  <TableHeaderCell className="whitespace-nowrap">建立者</TableHeaderCell>
                  <TableHeaderCell></TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((inv) => {
                  const status = invitationDisplayStatus(inv, now);
                  return (
                    <TableRow key={inv.id}>
                      <TableCell className="whitespace-nowrap">{roleLabel(inv.role)}</TableCell>
                      <TableCell className="whitespace-nowrap">{targetLabel(inv)}</TableCell>
                      <TableCell className="whitespace-nowrap">
                        <InvitationStatusBadge status={status} />
                      </TableCell>
                      <TableCell className="stat-figure whitespace-nowrap">
                        {formatTaipeiDate(inv.expires_at)}
                      </TableCell>
                      <TableCell className="whitespace-nowrap">{inv.created_by_name ?? "—"}</TableCell>
                      <TableCell>
                        {status === "pending" && (
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            label="撤銷"
                            onClick={() => {
                              setError(null);
                              setSuccess(null);
                              setPendingRevoke(inv);
                            }}
                          />
                        )}
                      </TableCell>
                    </TableRow>
                  );
                })}
                {rows.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={6} className="text-center">
                      <Text type="supporting">尚無邀請紀錄。</Text>
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </div>
        )}
      </div>

      <RevokeInvitationDialog
        invitation={pendingRevoke}
        onOpenChange={(open) => {
          if (!open) setPendingRevoke(null);
        }}
        onConfirm={handleConfirmRevoke}
        busy={busy}
      />
    </Card>
  );
}
