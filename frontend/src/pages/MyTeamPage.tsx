import { Badge } from "@astryxdesign/core/Badge";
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

import {
  createPlayerInvitation,
  fetchTeamInvitations,
  fetchTeamPlayers,
  fetchTeams,
  revokeInvitation,
} from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { Invitation, InvitationRecord } from "@/api/types";
import { EmptyState } from "@/components/EmptyState";
import { FormError } from "@/components/FormStatus";
import { InvitationLinkDialog } from "@/components/InvitationLinkDialog";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RevokeInvitationDialog } from "@/components/RevokeInvitationDialog";
import { InvitationStatusBadge } from "@/components/StatusBadge";
import { useMe } from "@/hooks/useMe";
import { LifeEntry } from "@/life/LifeEntry";
import { roleLabel } from "@/lib/roles";
import { formatTaipeiDate } from "@/utils/dateFormat";
import { invitationDisplayStatus } from "@/utils/invitationStatus";


export function MyTeamPage() {
  const meQuery = useMe();
  const queryClient = useQueryClient();
  const teamsQuery = useQuery({ queryKey: ["teams"], queryFn: fetchTeams });

  const myTeam = teamsQuery.data?.find((t) => t.captain_user_id === meQuery.data?.id);

  const playersQuery = useQuery({
    queryKey: ["team", myTeam?.id, "players"],
    queryFn: () => fetchTeamPlayers(myTeam!.id),
    enabled: myTeam !== undefined,
  });
  const invitationsQuery = useQuery({
    queryKey: ["team", myTeam?.id, "invitations"],
    queryFn: () => fetchTeamInvitations(myTeam!.id),
    enabled: myTeam !== undefined,
  });

  const [generatedInvitation, setGeneratedInvitation] = useState<Invitation | null>(null);
  const [pendingRevoke, setPendingRevoke] = useState<InvitationRecord | null>(null);
  const [revoking, setRevoking] = useState(false);
  const [inviteError, setInviteError] = useState<string | null>(null);

  function refreshInvitations() {
    queryClient.invalidateQueries({ queryKey: ["team", myTeam?.id, "invitations"] });
  }

  async function handleInvitePlayer(playerId: number) {
    setInviteError(null);
    try {
      const invitation = await createPlayerInvitation(playerId);
      setGeneratedInvitation(invitation);
      refreshInvitations();
    } catch (err) {
      setInviteError(apiErrorMessage(err, "產生邀請連結失敗"));
    }
  }

  async function handleConfirmRevoke() {
    if (!pendingRevoke || revoking) return;
    setRevoking(true);
    setInviteError(null);
    try {
      await revokeInvitation(pendingRevoke.id);
      refreshInvitations();
    } catch (err) {
      setInviteError(apiErrorMessage(err, "撤銷邀請失敗"));
    } finally {
      setRevoking(false);
      setPendingRevoke(null);
    }
  }

  if (teamsQuery.isLoading || meQuery.isLoading) return <LoadingBlock />;

  if (!myTeam) {
    return (
      <div className="max-w-4xl">
        <PageHeader title="我的球隊" />
        <LifeEntry />
        <EmptyState message="找不到你擔任球隊管理員的球隊。" />
      </div>
    );
  }

  return (
    <div className="max-w-4xl">
      <PageHeader title={myTeam.name} description="邀請隊上還沒有帳號的球員加入系統。" />
      <LifeEntry />
      <FormError message={inviteError} />

      <Card className="mb-6">
        <div className="grid gap-4">
          <Heading level={2}>球員名單</Heading>
          {playersQuery.isLoading ? (
            <LoadingBlock />
          ) : (
            <Table hasHover>
              <TableHeader>
                <TableRow isHeaderRow>
                  <TableHeaderCell>背號</TableHeaderCell>
                  <TableHeaderCell>姓名</TableHeaderCell>
                  <TableHeaderCell>守位</TableHeaderCell>
                  <TableHeaderCell>帳號</TableHeaderCell>
                </TableRow>
              </TableHeader>
              <TableBody>
                {playersQuery.data?.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell>
                      <Badge label={String(p.number)} variant="neutral" />
                    </TableCell>
                    <TableCell>
                      <Text weight="medium">{p.name}</Text>
                    </TableCell>
                    <TableCell>{p.positions ?? ""}</TableCell>
                    <TableCell>
                      {p.user_id ? (
                        <Text type="supporting">已建立</Text>
                      ) : (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          label="產生邀請連結"
                          onClick={() => handleInvitePlayer(p.id)}
                        />
                      )}
                    </TableCell>
                  </TableRow>
                ))}
                {playersQuery.data?.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={4} className="text-center">
                      <Text type="supporting">尚無球員——請聯絡聯盟管理員新增名單。</Text>
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          )}
        </div>
      </Card>

      <Card>
        <div className="grid min-w-0 gap-4">
          <Heading level={2}>邀請紀錄</Heading>
          <Table density="compact">
            <TableHeader>
              <TableRow isHeaderRow>
                <TableHeaderCell className="whitespace-nowrap">身分</TableHeaderCell>
                <TableHeaderCell className="whitespace-nowrap">狀態</TableHeaderCell>
                <TableHeaderCell className="whitespace-nowrap">到期日</TableHeaderCell>
                <TableHeaderCell></TableHeaderCell>
              </TableRow>
            </TableHeader>
            <TableBody>
              {invitationsQuery.data?.map((inv) => {
                // Same rule as the admin card: a pending link past expiry is 已過期, not revocable.
                const status = invitationDisplayStatus(inv, invitationsQuery.dataUpdatedAt);
                return (
                  <TableRow key={inv.id}>
                    <TableCell className="whitespace-nowrap">{roleLabel(inv.role)}</TableCell>
                    <TableCell className="whitespace-nowrap">
                      <InvitationStatusBadge status={status} />
                    </TableCell>
                    <TableCell className="stat-figure whitespace-nowrap">
                      {formatTaipeiDate(inv.expires_at)}
                    </TableCell>
                    <TableCell>
                      {status === "pending" && (
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          label="撤銷"
                          onClick={() => {
                            setInviteError(null);
                            setPendingRevoke(inv);
                          }}
                        />
                      )}
                    </TableCell>
                  </TableRow>
                );
              })}
              {invitationsQuery.data?.length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-center">
                    <Text type="supporting">尚無邀請紀錄。</Text>
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      </Card>

      <InvitationLinkDialog
        invitation={generatedInvitation}
        onOpenChange={(open) => {
          if (!open) setGeneratedInvitation(null);
        }}
        title="球員邀請連結"
      />
      <RevokeInvitationDialog
        invitation={pendingRevoke}
        onOpenChange={(open) => {
          if (!open) setPendingRevoke(null);
        }}
        onConfirm={handleConfirmRevoke}
        busy={revoking}
      />
    </div>
  );
}
