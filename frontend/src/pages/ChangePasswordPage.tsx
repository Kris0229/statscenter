import { useState } from "react";
import type { FormEvent } from "react";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { TextInput } from "@astryxdesign/core/TextInput";

import { ApiError, changePassword, SERVER_BUSY_MESSAGE, TemporaryAuthError } from "@/api/client";
import { FormError, FormSuccess } from "@/components/FormStatus";
import { PageHeader } from "@/components/PageHeader";
import {
  PASSWORD_BLANK_MESSAGE,
  PASSWORD_HINT,
  PASSWORD_INVALID_CHAR_MESSAGE,
  PASSWORD_TOO_LONG_MESSAGE,
  PASSWORD_TOO_SHORT_MESSAGE,
  validateNewPassword,
} from "@/utils/passwordPolicy";

/** Checks the form before sending: the same rules the server applies
 * (at least 8 characters, not all whitespace, and differs from the current one). */
function validatePasswordForm(current: string, next: string, confirm: string): string | null {
  if (!current) return "請輸入目前密碼。";
  if (!next) return "請輸入新密碼。";
  const passwordProblem = validateNewPassword(next);
  if (passwordProblem) return passwordProblem;
  if (next !== confirm) return "兩次輸入的新密碼不一致。";
  if (next === current) return "新密碼不能與目前密碼相同。";
  return null;
}

function errorMessage(err: unknown): string {
  if (!(err instanceof ApiError)) return "修改密碼失敗，請檢查網路連線後再試。";
  // The session check couldn't run (e.g. offline while the token expired): say so.
  if (err instanceof TemporaryAuthError) return err.message;
  if (err.code === "invalid_current_password") return "目前密碼不正確。";
  if (err.code === "password_too_short") return PASSWORD_TOO_SHORT_MESSAGE;
  if (err.code === "password_too_long") return PASSWORD_TOO_LONG_MESSAGE;
  if (err.code === "password_blank") return PASSWORD_BLANK_MESSAGE;
  if (err.code === "password_invalid_char") return PASSWORD_INVALID_CHAR_MESSAGE;
  if (err.code === "password_unchanged") return "新密碼不能與目前密碼相同。";
  if (err.code === "invalid_input") return "請輸入新密碼。";
  if (err.status === 429) {
    const minutes = err.retryAfterSeconds ? Math.ceil(err.retryAfterSeconds / 60) : null;
    return minutes ? `密碼錯誤次數太多，請 ${minutes} 分鐘後再試。` : "密碼錯誤次數太多，請稍後再試。";
  }
  if (err.status === 503) return SERVER_BUSY_MESSAGE;
  return "修改密碼失敗，請稍後再試。";
}

export function ChangePasswordPage() {
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSuccess(null);
    const problem = validatePasswordForm(current, next, confirm);
    if (problem) {
      setError(problem);
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      await changePassword(current, next);
      setCurrent("");
      setNext("");
      setConfirm("");
      setSuccess("密碼已更新。其他裝置需要用新密碼重新登入，這個裝置維持登入。");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-md">
      <PageHeader title="修改密碼" description="密碼屬於你的帳號，所有聯盟共用同一組密碼。" />
      <Card width="100%" elevation="low">
        <form onSubmit={handleSubmit} className="grid gap-4" noValidate>
          <TextInput
            id="current-password"
            label="目前密碼"
            type="password"
            value={current}
            onChange={(value) => setCurrent(value)}
            isRequired
            autoComplete="current-password"
            width="100%"
          />
          <TextInput
            id="new-password"
            label="新密碼"
            description={PASSWORD_HINT}
            type="password"
            value={next}
            onChange={(value) => setNext(value)}
            isRequired
            autoComplete="new-password"
            width="100%"
          />
          <TextInput
            id="confirm-new-password"
            label="確認新密碼"
            type="password"
            value={confirm}
            onChange={(value) => setConfirm(value)}
            isRequired
            autoComplete="new-password"
            width="100%"
          />
          <FormError message={error} />
          <FormSuccess message={success} />
          <Button
            type="submit"
            variant="primary"
            label={submitting ? "更新中…" : "更新密碼"}
            isLoading={submitting}
            width="100%"
          />
        </form>
      </Card>
    </div>
  );
}
