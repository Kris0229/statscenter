import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { acceptInvitation, ApiError, fetchInvitationPreview } from "@/api/client";
import { useAuth } from "@/auth/AuthContext";
import { FormError } from "@/components/FormStatus";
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
    const effectiveName = (displayName || preview?.player_name || "").trim();
    if (!effectiveName || !email.trim() || !password) {
      setError("請填寫姓名、Email 與密碼");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await acceptInvitation(token, {
        email: email.trim(),
        password,
        display_name: effectiveName || undefined,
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
      <Card width="100%" maxWidth={384} elevation="low">
        <div className="mb-4 grid gap-1">
          <Heading level={1}>加入球隊</Heading>
          <Text as="p" type="supporting">
            棒壘聯盟成績管理系統
          </Text>
        </div>

        {previewQuery.isLoading && <LoadingBlock />}

        {preview && !preview.valid && (
          <FormError
            message={INVALID_REASON_MESSAGES[preview.reason ?? ""] ?? "這個邀請連結無法使用。"}
          />
        )}

        {preview?.valid && (
          <form onSubmit={handleSubmit} className="grid gap-4">
            <Text as="p" type="supporting">
              你正在以「{ROLE_LABELS[preview.role ?? ""] ?? preview.role}」的身分加入{" "}
              <Text weight="semibold" color="primary">
                {preview.league_name}
              </Text>{" "}
              <Text weight="semibold" color="primary">
                {preview.team_name}
              </Text>
              {preview.player_name && (
                <>
                  ，球員：
                  <Text weight="semibold" color="primary">
                    {preview.player_name}
                  </Text>
                </>
              )}
              。
            </Text>
            <TextInput
              id="invite-name"
              label="姓名"
              value={displayName || preview.player_name || ""}
              onChange={(value) => setDisplayName(value)}
              isRequired
              width="100%"
            />
            <TextInput
              id="invite-email"
              label="Email"
              type="email"
              value={email}
              onChange={(value) => setEmail(value)}
              isRequired
              autoComplete="username"
              width="100%"
            />
            <TextInput
              id="invite-password"
              label="設定密碼"
              type="password"
              value={password}
              onChange={(value) => setPassword(value)}
              isRequired
              autoComplete="new-password"
              width="100%"
            />
            <FormError message={error} />
            <Button
              type="submit"
              variant="primary"
              label={submitting ? "加入中…" : "加入"}
              isLoading={submitting}
              width="100%"
            />
          </form>
        )}
      </Card>
    </div>
  );
}
