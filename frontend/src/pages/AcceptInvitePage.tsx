import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import type { FormEvent } from "react";
import { useNavigate, useParams } from "react-router-dom";

import { acceptInvitation, ApiError, fetchInvitationPreview } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import { useAuth } from "@/auth/AuthContext";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { roleLabel } from "@/lib/roles";


const INVALID_REASON_MESSAGES: Record<string, string> = {
  not_found: "找不到這個邀請連結，請確認網址是否正確。",
  expired: "這個邀請連結已經過期，請聯絡邀請你的人重新產生一個。",
  used: "這個邀請連結已經被使用過了。",
  revoked: "這個邀請連結已經被撤銷。",
};

const INVITE_PASSWORD_HINT =
  "第一次使用請設定密碼：至少 8 個字元、最多 72 個英數字（中文字約 24 個）。已經有帳號請輸入原本的密碼。";

const NEW_PASSWORD_ERROR_CODES = new Set([
  "password_blank",
  "password_invalid_char",
  "password_too_short",
  "password_too_long",
]);

function inviteErrorMessage(err: unknown): string {
  const base = apiErrorMessage(err, "加入失敗");
  if (err instanceof ApiError && err.code && NEW_PASSWORD_ERROR_CODES.has(err.code)) {
    return `${base}如果你已經有帳號，請確認 Email 是否輸入正確。`;
  }
  return base;
}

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
      setError(inviteErrorMessage(err));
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
              你正在以「{roleLabel(preview.role ?? "")}」的身分加入{" "}
              <Text weight="semibold" color="primary">
                {preview.league_name}
              </Text>{" "}
              <Text weight="semibold" color="primary">
                {preview.team_name}
              </Text>
              {preview.player_name && (
                <>
                  ，綁定球員：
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
              description={INVITE_PASSWORD_HINT}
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
