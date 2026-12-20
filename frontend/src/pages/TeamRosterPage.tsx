import { Badge } from "@astryxdesign/core/Badge";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Dialog, DialogHeader } from "@astryxdesign/core/Dialog";
import { FileInput } from "@astryxdesign/core/FileInput";
import { Link } from "@astryxdesign/core/Link";
import { NumberInput } from "@astryxdesign/core/NumberInput";
import { Selector } from "@astryxdesign/core/Selector";
import {
  Table,
  TableBody,
  TableCell,
  TableHeader,
  TableHeaderCell,
  TableRow,
} from "@astryxdesign/core/Table";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { useParams } from "react-router-dom";

import {
  addPlayer,
  createCaptainInvitation,
  createPlayerAccount,
  createPlayerInvitation,
  createTeamCaptainAccount,
  downloadRosterTemplate,
  fetchTeam,
  fetchTeamPlayers,
  importRoster,
} from "@/api/client";
import { apiErrorMessage, importFieldLabel } from "@/api/errorMessages";
import type { ImportResult, Invitation, Player } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { FormError, FormSuccess } from "@/components/FormStatus";
import { InvitationLinkDialog } from "@/components/InvitationLinkDialog";
import { LoadingBlock } from "@/components/Loading";
import { PageHeader } from "@/components/PageHeader";
import { RouterLink } from "@/components/RouterLink";
import { TeamInvitationsCard } from "@/components/TeamInvitationsCard";
import { TransferPlayerDialog } from "@/components/TransferPlayerDialog";
import { useIsDesktopWidth } from "@/hooks/useIsDesktopWidth";
import { useMe } from "@/hooks/useMe";
import { PASSWORD_HINT, validateNewPassword } from "@/utils/passwordPolicy";

const TITLE_LABELS: Record<string, string> = {
  manager: "領隊",
  coach: "教練",
  captain: "隊長",
  member: "隊員",
};

const TITLE_OPTIONS = Object.entries(TITLE_LABELS).map(([value, label]) => ({ value, label }));

const IMPORT_MODE_OPTIONS = [
  { value: "append", label: "附加（保留原名單）" },
  { value: "replace", label: "取代（原名單設為離隊）" },
];

export function TeamRosterPage() {
  const { teamId: teamIdParam } = useParams();
  const teamId = Number(teamIdParam);
  const queryClient = useQueryClient();

  const meQuery = useMe();
  const teamQuery = useQuery({ queryKey: ["team", teamId], queryFn: () => fetchTeam(teamId) });
  const playersQuery = useQuery({
    queryKey: ["team", teamId, "players"],
    queryFn: () => fetchTeamPlayers(teamId),
  });

  const isDesktop = useIsDesktopWidth();
  // BUILD_SPEC §1.1/§5.2: roster administration exists only at desktop widths —
  // gated in logic (not just CSS) so it never mounts at a mobile viewport.
  const isAdmin = meQuery.data?.role === "admin" && isDesktop;

  function refreshPlayers() {
    queryClient.invalidateQueries({ queryKey: ["team", teamId, "players"] });
  }
  function refreshTeam() {
    queryClient.invalidateQueries({ queryKey: ["team", teamId] });
  }

  // --- captain account ---
  const [showCaptainForm, setShowCaptainForm] = useState(false);
  const [captainEmail, setCaptainEmail] = useState("");
  const [captainName, setCaptainName] = useState("");
  const [captainPassword, setCaptainPassword] = useState("");
  const [captainError, setCaptainError] = useState<string | null>(null);
  const [captainSubmitting, setCaptainSubmitting] = useState(false);

  async function handleCreateCaptain(e: FormEvent) {
    e.preventDefault();
    if (!captainEmail.trim() || !captainName.trim() || !captainPassword) {
      setCaptainError("請填寫球隊管理員 Email、姓名與初始密碼");
      return;
    }
    const passwordProblem = validateNewPassword(captainPassword);
    if (passwordProblem) {
      setCaptainError(passwordProblem);
      return;
    }
    setCaptainError(null);
    setCaptainSubmitting(true);
    try {
      await createTeamCaptainAccount(teamId, {
        email: captainEmail.trim(),
        password: captainPassword,
        display_name: captainName.trim(),
      });
      setShowCaptainForm(false);
      setCaptainEmail("");
      setCaptainName("");
      setCaptainPassword("");
      refreshTeam();
    } catch (err) {
      setCaptainError(apiErrorMessage(err, "建立球隊管理員帳號失敗"));
    } finally {
      setCaptainSubmitting(false);
    }
  }

  // --- transfer (SPEC §5.5) ---
  const [transferPlayer, setTransferPlayer] = useState<Player | null>(null);

  // --- invite links (alternative to setting a password directly) ---
  const [generatedInvitation, setGeneratedInvitation] = useState<Invitation | null>(null);
  const [inviteDialogTitle, setInviteDialogTitle] = useState("");
  const [inviteError, setInviteError] = useState<string | null>(null);

  async function handleGenerateCaptainInvite() {
    setInviteError(null);
    try {
      const invitation = await createCaptainInvitation(teamId);
      setInviteDialogTitle("球隊管理員邀請連結");
      setGeneratedInvitation(invitation);
      queryClient.invalidateQueries({ queryKey: ["team", teamId, "invitations"] });
    } catch (err) {
      setInviteError(apiErrorMessage(err, "產生邀請連結失敗"));
    }
  }

  async function handleGeneratePlayerInvite(playerId: number) {
    setInviteError(null);
    try {
      const invitation = await createPlayerInvitation(playerId);
      setInviteDialogTitle("球員邀請連結");
      setGeneratedInvitation(invitation);
      queryClient.invalidateQueries({ queryKey: ["team", teamId, "invitations"] });
    } catch (err) {
      setInviteError(apiErrorMessage(err, "產生邀請連結失敗"));
    }
  }

  // --- per-player account creation ---
  const [accountFormPlayerId, setAccountFormPlayerId] = useState<number | null>(null);
  const [accountEmail, setAccountEmail] = useState("");
  const [accountPassword, setAccountPassword] = useState("");
  const [accountError, setAccountError] = useState<string | null>(null);
  const [accountSubmitting, setAccountSubmitting] = useState(false);

  async function handleCreatePlayerAccount(e: FormEvent) {
    e.preventDefault();
    if (accountFormPlayerId === null) return;
    if (!accountEmail.trim() || !accountPassword) {
      setAccountError("請填寫 Email 與初始密碼");
      return;
    }
    const passwordProblem = validateNewPassword(accountPassword);
    if (passwordProblem) {
      setAccountError(passwordProblem);
      return;
    }
    setAccountError(null);
    setAccountSubmitting(true);
    try {
      await createPlayerAccount(accountFormPlayerId, {
        email: accountEmail.trim(),
        password: accountPassword,
      });
      setAccountFormPlayerId(null);
      setAccountEmail("");
      setAccountPassword("");
      refreshPlayers();
    } catch (err) {
      setAccountError(apiErrorMessage(err, "建立帳號失敗"));
    } finally {
      setAccountSubmitting(false);
    }
  }

  // --- manual add player ---
  const [pName, setPName] = useState("");
  const [pNumber, setPNumber] = useState<number | null>(null);
  const [pNumberEntryError, setPNumberEntryError] = useState(false);
  const [pPositions, setPPositions] = useState("");
  const [pTitle, setPTitle] = useState("member");
  const [pEmail, setPEmail] = useState("");
  const [pPhone, setPPhone] = useState("");
  const [addError, setAddError] = useState<string | null>(null);
  const [addSubmitting, setAddSubmitting] = useState(false);

  async function handleAddPlayer(e: FormEvent) {
    e.preventDefault();
    if (!pName.trim() || pNumber === null || pNumberEntryError) {
      setAddError("請填寫球員姓名與有效背號（0–99 整數）");
      return;
    }
    setAddError(null);
    setAddSubmitting(true);
    try {
      await addPlayer(teamId, {
        name: pName.trim(),
        number: pNumber,
        positions: pPositions || undefined,
        title: pTitle,
        email: pEmail || undefined,
        phone: pPhone || undefined,
      });
      setPName("");
      setPNumber(null);
      setPPositions("");
      setPTitle("member");
      setPEmail("");
      setPPhone("");
      refreshPlayers();
    } catch (err) {
      setAddError(apiErrorMessage(err, "新增球員失敗"));
    } finally {
      setAddSubmitting(false);
    }
  }

  // --- excel import ---
  const [importMode, setImportMode] = useState<"append" | "replace">("append");
  const [importResult, setImportResult] = useState<ImportResult | null>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const [importBusy, setImportBusy] = useState(false);
  const [pendingFile, setPendingFile] = useState<File | null>(null);

  async function handleImportFile(files: File | File[] | null) {
    const file = Array.isArray(files) ? files[0] : files;
    if (!file) return;
    setImportError(null);
    setImportResult(null);
    setImportBusy(true);
    try {
      const result = await importRoster(teamId, file, { mode: importMode });
      setImportResult(result);
      if (result.committed) {
        refreshPlayers();
        setPendingFile(null);
      } else if (result.errors.length === 0) {
        // replace mode preview — needs a second confirm call
        setPendingFile(file);
      }
    } catch (err) {
      setImportError(apiErrorMessage(err, "匯入失敗"));
    } finally {
      setImportBusy(false);
    }
  }

  async function handleConfirmReplace() {
    if (!pendingFile) return;
    setImportBusy(true);
    setImportError(null);
    try {
      const result = await importRoster(teamId, pendingFile, { mode: "replace", confirm: true });
      setImportResult(result);
      setPendingFile(null);
      refreshPlayers();
    } catch (err) {
      setImportError(apiErrorMessage(err, "匯入失敗"));
    } finally {
      setImportBusy(false);
    }
  }

  if (teamQuery.isLoading || playersQuery.isLoading) return <LoadingBlock />;

  const team = teamQuery.data;

  return (
    <div className="max-w-4xl">
      <PageHeader
        title={team?.name ?? ""}
        action={
          isAdmin ? (
            team?.captain_user_id ? (
              <Text type="supporting">此球隊已有球隊管理員帳號。</Text>
            ) : (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  type="button"
                  variant="secondary"
                  label="產生球隊管理員邀請連結"
                  onClick={handleGenerateCaptainInvite}
                />
                <Button
                  type="button"
                  variant="secondary"
                  label="直接建立球隊管理員帳號"
                  onClick={() => setShowCaptainForm(true)}
                />
              </div>
            )
          ) : undefined
        }
      />
      {isAdmin && <FormError message={inviteError} />}

      <Card className="mb-6">
        <div className="grid gap-4">
          <Heading level={2}>球員名單</Heading>
          <Table hasHover>
            <TableHeader>
              <TableRow isHeaderRow>
                <TableHeaderCell>背號</TableHeaderCell>
                <TableHeaderCell>姓名</TableHeaderCell>
                <TableHeaderCell>職稱</TableHeaderCell>
                <TableHeaderCell>守位</TableHeaderCell>
                <TableHeaderCell>Email</TableHeaderCell>
                <TableHeaderCell>電話</TableHeaderCell>
                {isAdmin && <TableHeaderCell>帳號</TableHeaderCell>}
                {isAdmin && <TableHeaderCell>操作</TableHeaderCell>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {playersQuery.data?.map((p) => (
                <TableRow key={p.id}>
                  <TableCell>
                    <Badge label={String(p.number)} variant="neutral" />
                  </TableCell>
                  <TableCell>
                    <Link as={RouterLink} href={`/players/${p.id}`} weight="medium">
                      {p.name}
                    </Link>
                  </TableCell>
                  <TableCell>{TITLE_LABELS[p.title] ?? p.title}</TableCell>
                  <TableCell>{p.positions ?? ""}</TableCell>
                  <TableCell>{p.email ?? ""}</TableCell>
                  <TableCell>{p.phone ?? ""}</TableCell>
                  {isAdmin && (
                    <TableCell>
                      {p.user_id ? (
                        <Text type="supporting">已建立</Text>
                      ) : (
                        <div className="flex flex-wrap items-center gap-2">
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            label="產生邀請連結"
                            onClick={() => handleGeneratePlayerInvite(p.id)}
                          />
                          <Button
                            type="button"
                            variant="secondary"
                            size="sm"
                            label="直接建立帳號"
                            onClick={() => {
                              setAccountFormPlayerId(p.id);
                              setAccountError(null);
                            }}
                          />
                        </div>
                      )}
                    </TableCell>
                  )}
                  {isAdmin && (
                    <TableCell>
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        label="轉隊"
                        onClick={() => setTransferPlayer(p)}
                      />
                    </TableCell>
                  )}
                </TableRow>
              ))}
              {playersQuery.data?.length === 0 && (
                <TableRow>
                  <TableCell colSpan={isAdmin ? 8 : 6} className="text-center">
                    <Text type="supporting">尚無球員。</Text>
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      </Card>

      {isAdmin && (
        <>
          <Card className="mb-6">
            <div className="grid gap-4">
              <Heading level={2}>手動新增球員</Heading>
              <form onSubmit={handleAddPlayer} className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <TextInput
                  id="p-name"
                  label="姓名"
                  isRequired
                  value={pName}
                  onChange={(value) => setPName(value)}
                  width="100%"
                />
                <NumberInput
                  id="p-number"
                  label="背號"
                  isRequired
                  isIntegerOnly
                  min={0}
                  max={99}
                  value={pNumber}
                  onChange={(value) => setPNumber(value)}
                  onEntryErrorChange={(entryError) => setPNumberEntryError(entryError !== null)}
                  width="100%"
                />
                <TextInput
                  id="p-positions"
                  label="守位"
                  value={pPositions}
                  onChange={(value) => setPPositions(value)}
                  width="100%"
                />
                <Selector
                  id="p-title"
                  label="職稱"
                  value={pTitle}
                  onChange={(value) => setPTitle(value)}
                  options={TITLE_OPTIONS}
                  width="100%"
                />
                <TextInput
                  id="p-email"
                  label="Email"
                  type="email"
                  value={pEmail}
                  onChange={(value) => setPEmail(value)}
                  width="100%"
                />
                <TextInput
                  id="p-phone"
                  label="電話"
                  type="tel"
                  value={pPhone}
                  onChange={(value) => setPPhone(value)}
                  width="100%"
                />
                <div className="col-span-2 sm:col-span-4">
                  <Button
                    type="submit"
                    variant="primary"
                    label={addSubmitting ? "新增中…" : "新增球員"}
                    isLoading={addSubmitting}
                  />
                </div>
              </form>
              <FormError message={addError} />
            </div>
          </Card>

          <Card>
            <div className="grid gap-4">
              <Heading level={2}>Excel 匯入球員名單</Heading>
              <div className="flex flex-wrap items-center gap-3">
                <Button
                  type="button"
                  variant="secondary"
                  label="下載範本"
                  onClick={() => downloadRosterTemplate(teamId)}
                />
                <div className="w-52">
                  <Selector
                    label="匯入模式"
                    isLabelHidden
                    value={importMode}
                    onChange={(v) => setImportMode(v as "append" | "replace")}
                    options={IMPORT_MODE_OPTIONS}
                    width="100%"
                  />
                </div>
                <div className="w-72">
                  <FileInput
                    label="匯入名單 Excel"
                    isLabelHidden
                    accept=".xlsx"
                    placeholder="選擇 .xlsx 檔案"
                    value={null}
                    onChange={(files) => void handleImportFile(files)}
                    isDisabled={importBusy}
                    isLoading={importBusy}
                    width="100%"
                  />
                </div>
              </div>
              <FormError message={importError} />
              {importResult && importResult.errors.length > 0 && (
                <Table>
                  <TableHeader>
                    <TableRow isHeaderRow>
                      <TableHeaderCell>列</TableHeaderCell>
                      <TableHeaderCell>欄位</TableHeaderCell>
                      <TableHeaderCell>錯誤</TableHeaderCell>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {importResult.errors.map((e, i) => (
                      <TableRow key={i}>
                        <TableCell>{e.row}</TableCell>
                        <TableCell>{importFieldLabel(e.field)}</TableCell>
                        <TableCell>{e.msg}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              )}
              {importResult && importResult.committed && (
                <FormSuccess message={`匯入成功，共 ${importResult.valid_rows} 筆。`} />
              )}
            </div>
          </Card>
        </>
      )}

      {/* T43: league admins see this team's invitations at every width. */}
      {meQuery.data?.role === "admin" && <TeamInvitationsCard teamId={teamId} />}

      <Dialog
        isOpen={showCaptainForm}
        onOpenChange={setShowCaptainForm}
        width={440}
        padding={4}
        purpose="form"
      >
        <form onSubmit={handleCreateCaptain} className="grid gap-4">
          <DialogHeader title="建立球隊管理員帳號" onOpenChange={setShowCaptainForm} />
          <TextInput
            id="captain-email"
            label="球隊管理員 Email"
            type="email"
            isRequired
            value={captainEmail}
            onChange={(value) => setCaptainEmail(value)}
            width="100%"
          />
          <TextInput
            id="captain-name"
            label="姓名"
            isRequired
            value={captainName}
            onChange={(value) => setCaptainName(value)}
            width="100%"
          />
          <TextInput
            id="captain-password"
            label="初始密碼"
            description={PASSWORD_HINT}
            type="password"
            isRequired
            value={captainPassword}
            onChange={(value) => setCaptainPassword(value)}
            width="100%"
          />
          <FormError message={captainError} />
          <Button
            type="submit"
            variant="primary"
            label={captainSubmitting ? "建立中…" : "建立"}
            isLoading={captainSubmitting}
          />
        </form>
      </Dialog>

      <Dialog
        isOpen={accountFormPlayerId !== null}
        onOpenChange={(open) => {
          if (!open) setAccountFormPlayerId(null);
        }}
        width={440}
        padding={4}
        purpose="form"
      >
        <form onSubmit={handleCreatePlayerAccount} className="grid gap-4">
          <DialogHeader
            title="為球員建立登入帳號"
            onOpenChange={(open) => {
              if (!open) setAccountFormPlayerId(null);
            }}
          />
          <TextInput
            id="account-email"
            label="Email"
            type="email"
            isRequired
            value={accountEmail}
            onChange={(value) => setAccountEmail(value)}
            width="100%"
          />
          <TextInput
            id="account-password"
            label="初始密碼"
            description={PASSWORD_HINT}
            type="password"
            isRequired
            value={accountPassword}
            onChange={(value) => setAccountPassword(value)}
            width="100%"
          />
          <FormError message={accountError} />
          <Button
            type="submit"
            variant="primary"
            label={accountSubmitting ? "建立中…" : "建立"}
            isLoading={accountSubmitting}
          />
        </form>
      </Dialog>

      <ConfirmDialog
        open={pendingFile !== null}
        onOpenChange={(open) => {
          if (!open) setPendingFile(null);
        }}
        title="確認取代目前名單？"
        description={`預覽通過，共 ${importResult?.valid_rows ?? 0} 筆。此動作會將現有球員標記為離隊。`}
        confirmLabel="確認取代"
        onConfirm={handleConfirmReplace}
        busy={importBusy}
        destructive
      />

      <TransferPlayerDialog player={transferPlayer} onClose={() => setTransferPlayer(null)} />

      <InvitationLinkDialog
        invitation={generatedInvitation}
        onOpenChange={(open) => {
          if (!open) setGeneratedInvitation(null);
        }}
        title={inviteDialogTitle}
      />
    </div>
  );
}
