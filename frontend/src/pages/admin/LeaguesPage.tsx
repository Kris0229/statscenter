import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";

import {
  ApiError,
  bootstrapLeagueAdmin,
  createLeague,
  fetchLeagueAdmins,
  fetchLeagues,
  fetchLeagueUsers,
  promoteLeagueAdmin,
} from "@/api/client";
import { PageHeader } from "@/components/PageHeader";
import { FormField } from "@/components/FormField";
import { FormError, FormSuccess } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { EntityStatusBadge } from "@/components/StatusBadge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

export function LeaguesPage() {
  const queryClient = useQueryClient();
  const leaguesQuery = useQuery({ queryKey: ["admin", "leagues"], queryFn: fetchLeagues });

  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [sport, setSport] = useState<"baseball" | "softball">("baseball");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const [adminFormLeagueId, setAdminFormLeagueId] = useState<number | null>(null);
  const [adminMode, setAdminMode] = useState<"create" | "promote">("create");
  const [adminEmail, setAdminEmail] = useState("");
  const [adminName, setAdminName] = useState("");
  const [adminPassword, setAdminPassword] = useState("");
  const [promoteUserId, setPromoteUserId] = useState<string>("");
  const [adminError, setAdminError] = useState<string | null>(null);
  const [adminSubmitting, setAdminSubmitting] = useState(false);
  const [adminSuccess, setAdminSuccess] = useState<string | null>(null);

  const leagueUsersQuery = useQuery({
    queryKey: ["admin", "leagues", adminFormLeagueId, "users"],
    queryFn: () => fetchLeagueUsers(adminFormLeagueId as number),
    enabled: adminFormLeagueId !== null,
  });

  function refresh() {
    queryClient.invalidateQueries({ queryKey: ["admin", "leagues"] });
  }

  async function handleCreateLeague(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await createLeague({ name, slug, sport });
      setName("");
      setSlug("");
      setSport("baseball");
      refresh();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "建立聯盟失敗");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleCreateAdmin(e: FormEvent) {
    e.preventDefault();
    if (adminFormLeagueId === null) return;
    setAdminError(null);
    setAdminSuccess(null);
    setAdminSubmitting(true);
    try {
      const created = await bootstrapLeagueAdmin(adminFormLeagueId, {
        email: adminEmail, display_name: adminName, password: adminPassword,
      });
      setAdminSuccess(`已建立管理員:${created.email}`);
      setAdminEmail("");
      setAdminName("");
      setAdminPassword("");
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "admins"] });
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "users"] });
    } catch (err) {
      setAdminError(err instanceof ApiError ? err.message : "指派管理員失敗");
    } finally {
      setAdminSubmitting(false);
    }
  }

  async function handlePromoteAdmin(e: FormEvent) {
    e.preventDefault();
    if (adminFormLeagueId === null || promoteUserId === "") return;
    setAdminError(null);
    setAdminSuccess(null);
    setAdminSubmitting(true);
    try {
      const promoted = await promoteLeagueAdmin(adminFormLeagueId, Number(promoteUserId));
      setAdminSuccess(`已指派為管理員:${promoted.email}`);
      setPromoteUserId("");
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "admins"] });
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "users"] });
    } catch (err) {
      setAdminError(err instanceof ApiError ? err.message : "指派管理員失敗");
    } finally {
      setAdminSubmitting(false);
    }
  }

  if (leaguesQuery.isLoading) return <LoadingBlock />;

  const adminFormLeague = leaguesQuery.data?.find((l) => l.id === adminFormLeagueId);

  return (
    <div className="max-w-3xl">
      <PageHeader title="聯盟管理" />

      <Card className="mb-6">
        <CardHeader>
          <CardTitle>新增聯盟</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleCreateLeague} className="flex flex-wrap items-end gap-3">
            <FormField label="聯盟名稱" htmlFor="league-name" required className="grid gap-1.5">
              <Input id="league-name" value={name} onChange={(e) => setName(e.target.value)} required />
            </FormField>
            <FormField label="Slug（英數/連字號）" htmlFor="league-slug" required className="grid gap-1.5">
              <Input id="league-slug" value={slug} onChange={(e) => setSlug(e.target.value)} required />
            </FormField>
            <FormField label="球種" htmlFor="league-sport" required className="grid gap-1.5">
              <Select value={sport} onValueChange={(v) => setSport(v as "baseball" | "softball")}>
                <SelectTrigger id="league-sport" className="w-32">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="baseball">棒球</SelectItem>
                  <SelectItem value="softball">壘球</SelectItem>
                </SelectContent>
              </Select>
            </FormField>
            <Button type="submit" disabled={submitting}>
              {submitting ? "建立中…" : "建立"}
            </Button>
          </form>
          <FormError message={error} />
        </CardContent>
      </Card>

      <h2 className="mb-2 text-lg font-semibold text-foreground">聯盟列表</h2>
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>名稱</TableHead>
            <TableHead>Slug</TableHead>
            <TableHead>球種</TableHead>
            <TableHead>狀態</TableHead>
            <TableHead>管理員</TableHead>
            <TableHead></TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {leaguesQuery.data?.map((league) => (
            <TableRow key={league.id}>
              <TableCell>{league.name}</TableCell>
              <TableCell>{league.slug}</TableCell>
              <TableCell>{league.sport === "softball" ? "壘球" : "棒球"}</TableCell>
              <TableCell>
                <EntityStatusBadge status={league.status} />
              </TableCell>
              <TableCell>
                <LeagueAdminsCell leagueId={league.id} />
              </TableCell>
              <TableCell>
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() => {
                    setAdminFormLeagueId(league.id);
                    setAdminMode("create");
                    setPromoteUserId("");
                    setAdminError(null);
                    setAdminSuccess(null);
                  }}
                >
                  指派管理員
                </Button>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>

      <Dialog
        open={adminFormLeagueId !== null}
        onOpenChange={(open) => {
          if (!open) setAdminFormLeagueId(null);
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>指派管理員 — {adminFormLeague?.name}</DialogTitle>
          </DialogHeader>
          <Tabs
            value={adminMode}
            onValueChange={(v) => {
              setAdminMode(v as "create" | "promote");
              setAdminError(null);
              setAdminSuccess(null);
            }}
          >
            <TabsList>
              <TabsTrigger value="create">建立新帳號</TabsTrigger>
              <TabsTrigger value="promote">指派現有帳號</TabsTrigger>
            </TabsList>

            <TabsContent value="create">
              <form onSubmit={handleCreateAdmin} className="grid gap-4 pt-2">
                <FormField label="Email" htmlFor="admin-email" required>
                  <Input
                    id="admin-email"
                    type="email"
                    value={adminEmail}
                    onChange={(e) => setAdminEmail(e.target.value)}
                    required
                  />
                </FormField>
                <FormField label="姓名" htmlFor="admin-name" required>
                  <Input id="admin-name" value={adminName} onChange={(e) => setAdminName(e.target.value)} required />
                </FormField>
                <FormField label="初始密碼" htmlFor="admin-password" required>
                  <Input
                    id="admin-password"
                    type="password"
                    value={adminPassword}
                    onChange={(e) => setAdminPassword(e.target.value)}
                    required
                  />
                </FormField>
                <FormError message={adminError} />
                <FormSuccess message={adminSuccess} />
                <Button type="submit" disabled={adminSubmitting}>
                  {adminSubmitting ? "建立中…" : "建立管理員帳號"}
                </Button>
              </form>
            </TabsContent>

            <TabsContent value="promote">
              <form onSubmit={handlePromoteAdmin} className="grid gap-4 pt-2">
                <p className="text-sm text-muted-foreground">
                  從這個聯盟已有的球隊隊長／球員帳號中指派——沿用原本的 Email 與密碼,不需另建帳號。
                </p>
                <FormField label="選擇帳號" htmlFor="admin-promote-user" required>
                  <Select value={promoteUserId} onValueChange={setPromoteUserId}>
                    <SelectTrigger id="admin-promote-user">
                      <SelectValue
                        placeholder={
                          leagueUsersQuery.isLoading
                            ? "載入中…"
                            : leagueUsersQuery.data?.length
                              ? "請選擇帳號"
                              : "此聯盟尚無可指派的現有帳號"
                        }
                      />
                    </SelectTrigger>
                    <SelectContent>
                      {leagueUsersQuery.data?.map((u) => (
                        <SelectItem key={u.id} value={String(u.id)}>
                          {u.display_name}（{u.email}）
                        </SelectItem>
                      ))}
                    </SelectContent>
                  </Select>
                </FormField>
                <FormError message={adminError} />
                <FormSuccess message={adminSuccess} />
                <Button type="submit" disabled={adminSubmitting || promoteUserId === ""}>
                  {adminSubmitting ? "指派中…" : "指派為管理員"}
                </Button>
              </form>
            </TabsContent>
          </Tabs>
        </DialogContent>
      </Dialog>
    </div>
  );
}

function LeagueAdminsCell({ leagueId }: { leagueId: number }) {
  const { data, isLoading } = useQuery({
    queryKey: ["admin", "leagues", leagueId, "admins"],
    queryFn: () => fetchLeagueAdmins(leagueId),
  });

  if (isLoading) return <span className="text-sm text-muted-foreground">載入中…</span>;
  if (!data || data.length === 0) {
    return <span className="text-sm text-muted-foreground">尚無管理員</span>;
  }
  return (
    <div className="grid gap-0.5 text-sm">
      {data.map((admin) => (
        <span key={admin.id}>
          {admin.display_name}（{admin.email}）
        </span>
      ))}
    </div>
  );
}
