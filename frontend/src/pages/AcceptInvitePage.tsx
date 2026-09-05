import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { acceptInvitation, ApiError, fetchInvitationPreview } from "@/api/client";
import { useAuth } from "@/auth/AuthContext";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { FormError } from "@/components/FormStatus";
import { FormField } from "@/components/FormField";
import { LoadingBlock } from "@/components/Loading";

const ROLE_LABELS: Record<string, string> = { power: "隊長", user: "隊員" };

const INVALID_REASON_MESSAGES: Record<string, string> = {
  not_found: "找不到這個邀請連結,請確認網址是否正確。",
  expired: "這個邀請連結已經過期,請聯絡邀請你的人重新產生一個。",
  used: "這個邀請連結已經被使用過了。",
  revoked: "這個邀請連結已經被撤銷。",
};

export function AcceptInvitePage() {
  const { token = "" } = useParams();
  const navigate = useNavigate();
  const { markAuthenticated } = useAuth();

  const previewQuery = useQuery({
    queryKey: ["invitation-preview", token],
    queryFn: () => fetchInvitationPreview(token),
  });

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [displayName, setDisplayName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const preview = previewQuery.data;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      await acceptInvitation(token, {
        email,
        password,
        display_name: displayName || undefined,
      });
      markAuthenticated();
      navigate("/games", { replace: true });
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "加入失敗,請稍後再試");
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div
      className="flex min-h-[calc(100vh-4rem)] items-center justify-center px-4"
      style={{
        backgroundImage:
          "linear-gradient(rgba(244,239,226,.85), rgba(244,239,226,.85)), url(/assets/dawn-field.jpg)",
        backgroundSize: "cover",
        backgroundPosition: "center",
      }}
    >
      <Card className="w-full max-w-sm">
        <CardHeader>
          <h1 className="text-2xl font-bold tracking-tight text-foreground">加入球隊</h1>
          <CardDescription>棒壘聯盟成績管理系統</CardDescription>
        </CardHeader>
        <CardContent>
          {previewQuery.isLoading && <LoadingBlock />}

          {preview && !preview.valid && (
            <FormError
              message={INVALID_REASON_MESSAGES[preview.reason ?? ""] ?? "這個邀請連結無法使用。"}
            />
          )}

          {preview?.valid && (
            <form onSubmit={handleSubmit} className="grid gap-4">
              <p className="text-sm text-muted-foreground">
                你正在以「{ROLE_LABELS[preview.role ?? ""] ?? preview.role}」的身分加入{" "}
                <span className="font-medium text-foreground">{preview.league_name}</span>{" "}
                <span className="font-medium text-foreground">{preview.team_name}</span>
                {preview.player_name && (
                  <>
                    ，球員：<span className="font-medium text-foreground">{preview.player_name}</span>
                  </>
                )}
                。
              </p>
              <FormField label="姓名" htmlFor="invite-name" required>
                <Input
                  id="invite-name"
                  value={displayName || preview.player_name || ""}
                  onChange={(e) => setDisplayName(e.target.value)}
                  required
                />
              </FormField>
              <FormField label="Email" htmlFor="invite-email" required>
                <Input
                  id="invite-email"
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  autoComplete="username"
                />
              </FormField>
              <FormField label="設定密碼" htmlFor="invite-password" required>
                <Input
                  id="invite-password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoComplete="new-password"
                />
              </FormField>
              <FormError message={error} />
              <Button type="submit" disabled={submitting} className="w-full">
                {submitting ? "加入中…" : "加入"}
              </Button>
            </form>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
