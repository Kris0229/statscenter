import { useState } from "react";
import type { FormEvent } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";

import { getToken, tokenRole } from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import { useAuth } from "@/auth/AuthContext";
import { FormError } from "@/components/FormStatus";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // The page the visitor was sent away from, if any; otherwise a home page by role.
  const from = (location.state as { from?: Location })?.from?.pathname;

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    // Astryx TextInput sets aria-required, not native `required`; check here.
    if (!email.trim() || !password) {
      setError("請輸入 Email 和密碼");
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await login(email, password);
      // super_admin belongs to no league, so its home is league management.
      // Ignore "/" or league-scoped `from` paths (e.g. "/games") that would only
      // bounce back to /admin/leagues.
      const isSuperAdmin = tokenRole(getToken()) === "super_admin";
      const home = isSuperAdmin ? "/admin/leagues" : "/games";
      const safeFrom =
        from && from !== "/" && (!isSuperAdmin || from === "/admin/leagues" || from === "/account/password")
          ? from
          : undefined;
      navigate(safeFrom ?? home, { replace: true });
    } catch (err) {
      setError(apiErrorMessage(err, "登入失敗"));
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
          <Heading level={1}>登入</Heading>
          <Text as="p" type="supporting">
            棒壘聯盟成績管理系統
          </Text>
        </div>
        <form onSubmit={handleSubmit} className="grid gap-4">
          <TextInput
            id="login-email"
            label="Email"
            type="email"
            value={email}
            onChange={(value) => setEmail(value)}
            isRequired
            autoComplete="username"
          />
          <TextInput
            id="login-password"
            label="密碼"
            type="password"
            value={password}
            onChange={(value) => setPassword(value)}
            isRequired
            autoComplete="current-password"
          />
          <FormError message={error} />
          <Button
            type="submit"
            variant="primary"
            label={submitting ? "登入中…" : "登入"}
            isLoading={submitting}
            width="100%"
          />
        </form>
      </Card>
    </div>
  );
}
