import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";

import {
  ApiError,
  createPlayerInvitation,
  fetchTeamInvitations,
  fetchTeamPlayers,
  fetchTeams,
  revokeInvitation,
} from "@/api/client";
import type { Invitation } from "@/api/types";
import { useMe } from "@/hooks/useMe";
import { PageHeader } from "@/components/PageHeader";
import { EmptyState } from "@/components/EmptyState";
import { FormError } from "@/components/FormStatus";
import { InvitationLinkDialog } from "@/components/InvitationLinkDialog";
import { InvitationStatusBadge } from "@/components/StatusBadge";
import { LoadingBlock } from "@/components/Loading";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

const ROLE_LABELS: Record<string, string> = { power: "隊長", user: "隊員" };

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
      setInviteError(err instanceof ApiError ? err.message : "產生邀請連結失敗");
    }
  }

  async function handleRevoke(invitationId: number) {
    setInviteError(null);
    try {
      await revokeInvitation(invitationId);
      refreshInvitations();
    } catch (err) {
      setInviteError(err instanceof ApiError ? err.message : "撤銷邀請失敗");
    }
  }

  if (teamsQuery.isLoading || meQuery.isLoading) return <LoadingBlock />;

  if (!myTeam) {
    return (
      <div className="max-w-4xl">
        <PageHeader title="我的球隊" />
        <EmptyState message="找不到你擔任隊長的球隊。" />
      </div>
    );
  }

  return (
    <div className="max-w-4xl">
      <PageHeader title={myTeam.name} description="邀請隊上還沒有帳號的球員加入系統。" />
      <FormError message={inviteError} />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>球員名單</CardTitle>
        </CardHeader>
        <CardContent>
          {playersQuery.isLoading ? (
            <LoadingBlock />
          ) : (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>背號</TableHead>
                  <TableHead>姓名</TableHead>
                  <TableHead>守位</TableHead>
                  <TableHead>帳號</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {playersQuery.data?.map((p) => (
                  <TableRow key={p.id}>
                    <TableCell>
                      <span className="jersey-badge">{p.number}</span>
                    </TableCell>
                    <TableCell className="font-medium">{p.name}</TableCell>
                    <TableCell>{p.positions ?? ""}</TableCell>
                    <TableCell>
                      {p.user_id ? (
                        <span className="text-sm text-muted-foreground">已建立</span>
                      ) : (
                        <Button
                          type="button"
                          variant="outline"
                          size="sm"
                          onClick={() => handleInvitePlayer(p.id)}
                        >
                          產生邀請連結
                        </Button>
                      )}
                    </TableCell>
                  </TableRow>
                ))}
                {playersQuery.data?.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={4} className="text-center text-muted-foreground">
                      尚無球員——請聯絡聯盟管理員新增名單。
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          )}
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>邀請紀錄</CardTitle>
        </CardHeader>
        <CardContent>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>身分</TableHead>
                <TableHead>狀態</TableHead>
                <TableHead>到期日</TableHead>
                <TableHead></TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {invitationsQuery.data?.map((inv) => (
                <TableRow key={inv.id}>
                  <TableCell>{ROLE_LABELS[inv.role] ?? inv.role}</TableCell>
                  <TableCell>
                    <InvitationStatusBadge status={inv.status} />
                  </TableCell>
                  <TableCell>{new Date(inv.expires_at).toLocaleDateString()}</TableCell>
                  <TableCell>
                    {inv.status === "pending" && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={() => handleRevoke(inv.id)}
                      >
                        撤銷
                      </Button>
                    )}
                  </TableCell>
                </TableRow>
              ))}
              {invitationsQuery.data?.length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-center text-muted-foreground">
                    尚無邀請紀錄。
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </CardContent>
      </Card>

      <InvitationLinkDialog
        invitation={generatedInvitation}
        onOpenChange={(open) => {
          if (!open) setGeneratedInvitation(null);
        }}
        title="球員邀請連結"
      />
    </div>
  );
}
