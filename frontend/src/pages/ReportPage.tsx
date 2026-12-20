import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { Link } from "@astryxdesign/core/Link";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextArea } from "@astryxdesign/core/TextArea";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import {
  fetchGameMedia,
  fetchReport,
  publishReport,
  resolveMediaUrl,
  updateReport,
} from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { RouterLink } from "@/components/RouterLink";
import { ReportStatusBadge } from "@/components/StatusBadge";
import { useMe } from "@/hooks/useMe";
import "./ReportPage.css";

export function ReportPage() {
  const params = useParams<{ reportId: string }>();
  const reportId = Number(params.reportId);
  const queryClient = useQueryClient();

  const reportQuery = useQuery({
    queryKey: ["report", reportId],
    queryFn: () => fetchReport(reportId),
    enabled: Number.isFinite(reportId),
  });
  const meQuery = useMe();

  const gameId = reportQuery.data?.game_id;
  const mediaQuery = useQuery({
    queryKey: ["media", "game", gameId],
    queryFn: () => fetchGameMedia(gameId!),
    enabled: gameId !== undefined,
  });

  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [publishing, setPublishing] = useState(false);
  const [confirmPublishOpen, setConfirmPublishOpen] = useState(false);

  useEffect(() => {
    if (reportQuery.data) {
      setTitle(reportQuery.data.title);
      setContent(reportQuery.data.content ?? "");
    }
  }, [reportQuery.data]);

  async function handleSave() {
    if (!reportQuery.data) return;
    setSaving(true);
    setError(null);
    try {
      await updateReport(reportQuery.data.id, { title, content });
      queryClient.invalidateQueries({ queryKey: ["report", reportId] });
    } catch (err) {
      setError(apiErrorMessage(err, "儲存失敗"));
    } finally {
      setSaving(false);
    }
  }

  async function handlePublish() {
    if (!reportQuery.data) return;
    setPublishing(true);
    setError(null);
    try {
      await publishReport(reportQuery.data.id);
      queryClient.invalidateQueries({ queryKey: ["report", reportId] });
      setConfirmPublishOpen(false);
    } catch (err) {
      setError(apiErrorMessage(err, "發布失敗"));
    } finally {
      setPublishing(false);
    }
  }

  if (reportQuery.isLoading) return <LoadingBlock />;
  if (reportQuery.isError || !reportQuery.data) {
    return <FormError message="無法載入報導（可能尚未發布）" />;
  }

  const report = reportQuery.data;
  const isAdmin = meQuery.data?.role === "admin";
  const cover = mediaQuery.data?.find((m) => m.id === report.cover_media_id);

  return (
    <div className="max-w-2xl">
      <div className="no-print mb-4 flex items-center justify-between gap-3">
        <Link as={RouterLink} href={`/games/${report.game_id}/boxscore`} size="sm">
          <span className="inline-flex items-center gap-1">
            <ArrowLeft className="size-4" />
            回比賽紀錄表
          </span>
        </Link>
        <Button
          type="button"
          variant="secondary"
          icon={<Printer className="size-4" />}
          label="列印"
          onClick={() => window.print()}
        />
      </div>

      {cover && cover.type === "photo" && (
        <img src={resolveMediaUrl(cover.url)} alt="" className="mb-4 w-full rounded-lg object-cover" />
      )}

      {isAdmin ? (
        <>
          {/* Admin sees the edit form on screen; on paper that form is
           * meaningless, so a plain formatted article prints instead. */}
          <div className="print-only">
            <Heading level={1}>{title}</Heading>
            <div className="mt-4 whitespace-pre-wrap">{content}</div>
          </div>
          <Card className="no-print">
            <div className="grid gap-4">
              <div className="flex items-center gap-2">
                <ReportStatusBadge publishedAt={report.published_at} />
              </div>
              <TextInput
                id="report-title"
                label="標題"
                value={title}
                onChange={(value) => setTitle(value)}
                width="100%"
              />
              <TextArea
                id="report-content"
                label="內容"
                value={content}
                onChange={(value) => setContent(value)}
                rows={12}
                width="100%"
              />
              <FormError message={error} />
              <div className="flex gap-3">
                <Button
                  type="button"
                  variant="secondary"
                  label={saving ? "儲存中…" : "儲存"}
                  onClick={handleSave}
                  isLoading={saving}
                />
                <Button
                  type="button"
                  variant="primary"
                  label={report.published_at ? "已發布" : publishing ? "發布中…" : "發布"}
                  onClick={() => setConfirmPublishOpen(true)}
                  isLoading={publishing}
                  isDisabled={!!report.published_at}
                />
              </div>
            </div>
          </Card>
        </>
      ) : (
        <>
          <Heading level={1}>{report.title}</Heading>
          <Text as="div" className="mt-4 whitespace-pre-wrap">
            {report.content}
          </Text>
        </>
      )}

      <ConfirmDialog
        open={confirmPublishOpen}
        onOpenChange={setConfirmPublishOpen}
        title="確認發布這篇報導？"
        description="發布後將公開顯示，此動作無法復原。"
        confirmLabel="確認發布"
        onConfirm={handlePublish}
        busy={publishing}
      />
    </div>
  );
}
