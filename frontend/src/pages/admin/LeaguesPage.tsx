import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { Link } from "@astryxdesign/core/Link";
import { Selector } from "@astryxdesign/core/Selector";
import { Switch } from "@astryxdesign/core/Switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHeaderCell,
  TableRow,
} from "@astryxdesign/core/Table";
import { Tab, TabList } from "@astryxdesign/core/TabList";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate } from "react-router-dom";

import {
  bootstrapLeagueAdmin,
  createLeague,
  fetchLeagueAdmins,
  fetchLeagues,
  fetchLeagueUsers,
  promoteLeagueAdmin,
  publicLeagueUrl,
  updateLeague,
} from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { League } from "@/api/types";
import { startViewLeague } from "@/auth/viewLeague";
import { FormError, FormSuccess } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { EntityStatusBadge } from "@/components/StatusBadge";
import { PASSWORD_HINT, validateNewPassword } from "@/utils/passwordPolicy";

const SPORT_OPTIONS = [
  { value: "baseball", label: "棒球" },
  { value: "softball", label: "壘球" },
];

export function LeaguesPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const leaguesQuery = useQuery({ queryKey: ["admin", "leagues"], queryFn: fetchLeagues });

  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [sport, setSport] = useState<"baseball" | "softball">("baseball");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [publicError, setPublicError] = useState<string | null>(null);
  const [togglingLeagueId, setTogglingLeagueId] = useState<number | null>(null);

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
    if (!name.trim() || !slug.trim()) {
      setError("請填寫聯盟名稱與 Slug");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await createLeague({ name: name.trim(), slug: slug.trim(), sport });
      setName("");
      setSlug("");
      setSport("baseball");
      refresh();
    } catch (err) {
      setError(apiErrorMessage(err, "建立聯盟失敗"));
    } finally {
      setSubmitting(false);
    }
  }

  async function handleTogglePublic(league: League) {
    setPublicError(null);
    setTogglingLeagueId(league.id);
    try {
      const updated = await updateLeague(league.id, { public_enabled: !league.public_enabled });
      queryClient.setQueryData<League[]>(["admin", "leagues"], (prev) =>
        prev?.map((item) => (item.id === updated.id ? updated : item)),
      );
      refresh();
    } catch (err) {
      setPublicError(apiErrorMessage(err, "更新公開頁面設定失敗"));
    } finally {
      setTogglingLeagueId(null);
    }
  }

  async function handleCreateAdmin(e: FormEvent) {
    e.preventDefault();
    if (adminFormLeagueId === null) return;
    if (!adminEmail.trim() || !adminName.trim() || !adminPassword) {
      setAdminError("請填寫 Email、姓名與初始密碼");
      return;
    }
    const passwordProblem = validateNewPassword(adminPassword);
    if (passwordProblem) {
      setAdminError(passwordProblem);
      return;
    }
    setAdminError(null);
    setAdminSuccess(null);
    setAdminSubmitting(true);
    try {
      const created = await bootstrapLeagueAdmin(adminFormLeagueId, {
        email: adminEmail.trim(),
        display_name: adminName.trim(),
        password: adminPassword,
      });
      setAdminSuccess(`已建立聯盟管理員：${created.email}`);
      setAdminEmail("");
      setAdminName("");
      setAdminPassword("");
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "admins"] });
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "users"] });
    } catch (err) {
      setAdminError(apiErrorMessage(err, "指派聯盟管理員失敗"));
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
      setAdminSuccess(`已指派為聯盟管理員：${promoted.email}`);
      setPromoteUserId("");
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "admins"] });
      queryClient.invalidateQueries({ queryKey: ["admin", "leagues", adminFormLeagueId, "users"] });
    } catch (err) {
      setAdminError(apiErrorMessage(err, "指派聯盟管理員失敗"));
    } finally {
      setAdminSubmitting(false);
    }
  }

  if (leaguesQuery.isLoading) return <LoadingBlock />;

  const adminFormLeague = leaguesQuery.data?.find((l) => l.id === adminFormLeagueId);
  const promoteOptions = (leagueUsersQuery.data ?? []).map((u) => ({
    value: String(u.id),
    label: `${u.display_name}（${u.email}）`,
  }));

  return (
    <div className="max-w-5xl">
      <PageHeader title="聯盟管理" />

      <Card className="mb-6">
        <div className="grid gap-4">
          <Heading level={2}>新增聯盟</Heading>
          <form onSubmit={handleCreateLeague} className="flex flex-wrap items-end gap-3">
            <div className="w-48">
              <TextInput
                id="league-name"
                label="聯盟名稱"
                isRequired
                value={name}
                onChange={(value) => setName(value)}
                width="100%"
              />
            </div>
            <div className="w-48">
              <TextInput
                id="league-slug"
                label="Slug（英數/連字號）"
                isRequired
                value={slug}
                onChange={(value) => setSlug(value)}
                width="100%"
              />
            </div>
            <div className="w-32">
              <Selector
                id="league-sport"
                label="球種"
                isRequired
                value={sport}
                onChange={(v) => setSport(v as "baseball" | "softball")}
                options={SPORT_OPTIONS}
                width="100%"
              />
            </div>
            <Button
              type="submit"
              variant="primary"
              label={submitting ? "建立中…" : "建立"}
              isLoading={submitting}
            />
          </form>
          <FormError message={error} />
        </div>
      </Card>

      <div className="mb-2">
        <Heading level={2}>聯盟列表</Heading>
      </div>
      <FormError message={publicError} />
      <Table hasHover>
        <TableHeader>
          <TableRow isHeaderRow>
            <TableHeaderCell>名稱</TableHeaderCell>
            <TableHeaderCell>Slug</TableHeaderCell>
            <TableHeaderCell>球種</TableHeaderCell>
            <TableHeaderCell>狀態</TableHeaderCell>
            <TableHeaderCell>公開頁面</TableHeaderCell>
            <TableHeaderCell>聯盟管理員</TableHeaderCell>
            <TableHeaderCell></TableHeaderCell>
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
                <LeaguePublicPageCell
                  league={league}
                  disabled={togglingLeagueId === league.id}
                  onToggle={() => handleTogglePublic(league)}
                />
              </TableCell>
              <TableCell>
                <LeagueAdminsCell leagueId={league.id} />
              </TableCell>
              <TableCell>
                <div className="flex items-center gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    label="查看"
                    onClick={() => {
                      startViewLeague({ id: league.id, name: league.name }, queryClient);
                      navigate("/games");
                    }}
                  />
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    label="指派聯盟管理員"
                    onClick={() => {
                      setAdminFormLeagueId(league.id);
                      setAdminMode("create");
                      setPromoteUserId("");
                      setAdminError(null);
                      setAdminSuccess(null);
                    }}
                  />
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>

      <Dialog
        isOpen={adminFormLeagueId !== null}
        onOpenChange={(open) => {
          if (!open) setAdminFormLeagueId(null);
        }}
        width={480}
        padding={4}
        purpose="form"
      >
        <div className="grid gap-4">
          <DialogHeader
            title={`指派聯盟管理員 — ${adminFormLeague?.name ?? ""}`}
            onOpenChange={(open) => {
              if (!open) setAdminFormLeagueId(null);
            }}
          />
          <TabList
            role="tablist"
            hasDivider
            value={adminMode}
            onChange={(v) => {
              setAdminMode(v as "create" | "promote");
              setAdminError(null);
              setAdminSuccess(null);
            }}
          >
            <Tab value="create" label="建立新帳號" panelId="admin-panel-create" />
            <Tab value="promote" label="指派現有帳號" panelId="admin-panel-promote" />
          </TabList>

          {adminMode === "create" ? (
            <div id="admin-panel-create" role="tabpanel">
              <form onSubmit={handleCreateAdmin} className="grid gap-4">
                <TextInput
                  id="admin-email"
                  label="Email"
                  type="email"
                  isRequired
                  value={adminEmail}
                  onChange={(value) => setAdminEmail(value)}
                  width="100%"
                />
                <TextInput
                  id="admin-name"
                  label="姓名"
                  isRequired
                  value={adminName}
                  onChange={(value) => setAdminName(value)}
                  width="100%"
                />
                <TextInput
                  id="admin-password"
                  label="初始密碼"
                  description={PASSWORD_HINT}
                  type="password"
                  isRequired
                  value={adminPassword}
                  onChange={(value) => setAdminPassword(value)}
                  width="100%"
                />
                <FormError message={adminError} />
                <FormSuccess message={adminSuccess} />
                <Button
                  type="submit"
                  variant="primary"
                  label={adminSubmitting ? "建立中…" : "建立聯盟管理員帳號"}
                  isLoading={adminSubmitting}
                />
              </form>
            </div>
          ) : (
            <div id="admin-panel-promote" role="tabpanel">
              <form onSubmit={handlePromoteAdmin} className="grid gap-4">
                <Text as="p" type="supporting">
                  從這個聯盟已有的球隊管理員或球員帳號中指派——沿用原本的 Email 與密碼，不需另建帳號。
                </Text>
                <Selector
                  id="admin-promote-user"
                  label="選擇帳號"
                  isRequired
                  value={promoteUserId || undefined}
                  onChange={(value) => setPromoteUserId(value)}
                  placeholder={
                    leagueUsersQuery.isLoading
                      ? "載入中…"
                      : promoteOptions.length
                        ? "請選擇帳號"
                        : "此聯盟尚無可指派的現有帳號"
                  }
                  options={promoteOptions}
                  width="100%"
                />
                <FormError message={adminError} />
                <FormSuccess message={adminSuccess} />
                <Button
                  type="submit"
                  variant="primary"
                  label={adminSubmitting ? "指派中…" : "指派為聯盟管理員"}
                  isLoading={adminSubmitting}
                  isDisabled={promoteUserId === ""}
                />
              </form>
            </div>
          )}
        </div>
      </Dialog>
    </div>
  );
}

function LeaguePublicPageCell({
  league,
  disabled,
  onToggle,
}: {
  league: League;
  disabled: boolean;
  onToggle: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const enabled = Boolean(league.public_enabled);
  const url = publicLeagueUrl(league.slug);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      // clipboard API unavailable — the URL text remains visible/selectable
    }
  }

  return (
    <div className="grid gap-1.5">
      <div className="flex items-center gap-2">
        <Switch
          label={`公開頁面 — ${league.name}`}
          isLabelHidden
          size="sm"
          value={enabled}
          isDisabled={disabled}
          onChange={() => onToggle()}
        />
        <Text type="supporting" size="sm">
          {enabled ? "已開啟" : "未開啟"}
        </Text>
      </div>
      {enabled && (
        <div className="flex flex-wrap items-center gap-1.5">
          <Link href={url} target="_blank" rel="noreferrer" hasUnderline size="sm">
            {url}
          </Link>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            label={copied ? "已複製" : "複製"}
            onClick={handleCopy}
          />
        </div>
      )}
    </div>
  );
}

function LeagueAdminsCell({ leagueId }: { leagueId: number }) {
  const { data, isLoading } = useQuery({
    queryKey: ["admin", "leagues", leagueId, "admins"],
    queryFn: () => fetchLeagueAdmins(leagueId),
  });

  if (isLoading) return <Text type="supporting">載入中…</Text>;
  if (!data || data.length === 0) {
    return <Text type="supporting">尚無聯盟管理員</Text>;
  }
  return (
    <div className="grid gap-0.5">
      {data.map((admin) => (
        <Text key={admin.id} size="sm">
          {admin.display_name}（{admin.email}）
        </Text>
      ))}
    </div>
  );
}
