import { Banner } from "@astryxdesign/core/Banner";
import { Button } from "@astryxdesign/core/Button";
import { Card } from "@astryxdesign/core/Card";
import { FileInput } from "@astryxdesign/core/FileInput";
import { Link } from "@astryxdesign/core/Link";
import { SegmentedControl, SegmentedControlItem } from "@astryxdesign/core/SegmentedControl";
import { Heading, Text } from "@astryxdesign/core/Text";
import { TextInput } from "@astryxdesign/core/TextInput";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Link2, Play } from "lucide-react";
import { useRef, useState } from "react";
import type { FormEvent } from "react";

import {
  ApiError,
  deleteMedia,
  fetchGameMedia,
  resolveMediaUrl,
  updateMediaStatus,
  uploadMediaLink,
  uploadPhoto,
} from "@/api/client";
import { apiErrorMessage } from "@/api/errorMessages";
import type { Media } from "@/api/types";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { EmptyState } from "@/components/EmptyState";
import { FormError } from "@/components/FormStatus";
import { LoadingBlock } from "@/components/Loading";
import { useMe } from "@/hooks/useMe";

function deleteDialogCopy(media: Media): { title: string; description: string } {
  if (media.type === "photo") {
    return {
      title: "確定要刪除這張照片？",
      description: "刪除後會永久移除這張照片與檔案，無法復原。",
    };
  }
  if (media.type === "video") {
    return {
      title: "確定要刪除這個影片連結？",
      description: "刪除後會從媒體牆永久移除這個影片連結，無法復原。",
    };
  }
  return {
    title: "確定要刪除這個連結？",
    description: "刪除後會從媒體牆永久移除這個連結，無法復原。",
  };
}

export function MediaWall({ gameId }: { gameId: number }) {
  const queryClient = useQueryClient();
  const mediaQuery = useQuery({
    queryKey: ["media", "game", gameId],
    queryFn: () => fetchGameMedia(gameId),
  });
  const meQuery = useMe();

  const [linkType, setLinkType] = useState<"video" | "link">("video");
  const [linkUrl, setLinkUrl] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<Media | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [previewFailed, setPreviewFailed] = useState(false);
  const deletingRef = useRef(false);

  function refresh() {
    queryClient.invalidateQueries({ queryKey: ["media", "game", gameId] });
  }

  async function handleFileChange(files: File | File[] | null) {
    const file = Array.isArray(files) ? files[0] : files;
    if (!file) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await uploadPhoto(gameId, file);
      refresh();
    } catch (err) {
      setError(apiErrorMessage(err, "上傳失敗"));
    } finally {
      setBusy(false);
    }
  }

  async function handleLinkSubmit(e: FormEvent) {
    e.preventDefault();
    if (!linkUrl.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await uploadMediaLink(gameId, linkType, linkUrl.trim());
      setLinkUrl("");
      refresh();
    } catch (err) {
      setError(apiErrorMessage(err, "新增失敗"));
    } finally {
      setBusy(false);
    }
  }

  async function handleToggleHide(media: Media) {
    setNotice(null);
    await updateMediaStatus(media.id, media.status === "active" ? "inactive" : "active");
    refresh();
  }

  function openDeleteDialog(media: Media) {
    setDeleteError(null);
    setNotice(null);
    setPreviewFailed(false);
    setPendingDelete(media);
  }

  async function handleConfirmDelete() {
    if (!pendingDelete || deletingRef.current) return;
    deletingRef.current = true;
    setDeleting(true);
    setDeleteError(null);
    try {
      await deleteMedia(pendingDelete.id);
      setPendingDelete(null);
      refresh();
    } catch (err) {
      refresh();
      if (err instanceof ApiError && err.status === 404) {
        setPendingDelete(null);
        setDeleteError(null);
        setNotice("這則內容已被刪除。");
      } else {
        setDeleteError(apiErrorMessage(err, "刪除失敗"));
      }
    } finally {
      deletingRef.current = false;
      setDeleting(false);
    }
  }

  const isAdmin = meQuery.data?.role === "admin";
  // super_admin only ever sees a league read-only (SPEC §3.7): no upload/add/delete.
  const isSuperAdmin = meQuery.data?.role === "super_admin";
  const myUserId = meQuery.data?.id;

  return (
    <div className="no-print mt-8">
      <div className="mb-3">
        <Heading level={2}>媒體牆</Heading>
      </div>
      {notice && (
        <div role="status" className="mb-3">
          <Banner status="info" title={notice} />
        </div>
      )}
      {mediaQuery.isLoading && <LoadingBlock />}
      {mediaQuery.data && mediaQuery.data.length === 0 && <EmptyState message="尚無媒體。" />}

      {mediaQuery.data && mediaQuery.data.length > 0 && (
        <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
          {mediaQuery.data.map((m) => (
            <Card
              key={m.id}
              padding={3}
              className={m.status === "inactive" ? "opacity-40" : undefined}
            >
              <div className="grid gap-2">
                {m.type === "photo" ? (
                  <img src={resolveMediaUrl(m.url)} alt="" className="block w-full rounded-md object-cover" />
                ) : (
                  <Link href={m.url} target="_blank" rel="noreferrer" size="sm">
                    <span className="inline-flex items-center gap-1.5">
                      {m.type === "video" ? <Play className="size-4" /> : <Link2 className="size-4" />}
                      {m.type === "video" ? "影片連結" : "連結"}
                    </span>
                  </Link>
                )}
                {m.status === "inactive" && (
                  <Text type="supporting" size="sm">
                    （已隱藏）
                  </Text>
                )}
                <div className="flex flex-wrap gap-2">
                  {isAdmin && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      label={m.status === "active" ? "隱藏" : "顯示"}
                      onClick={() => handleToggleHide(m)}
                    />
                  )}
                  {!isSuperAdmin && (isAdmin || m.uploader_id === myUserId) && (
                    <Button
                      type="button"
                      variant="destructive"
                      size="sm"
                      label="刪除"
                      onClick={() => openDeleteDialog(m)}
                    />
                  )}
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}

      {!isSuperAdmin && (
        <div className="grid gap-3">
          <div className="max-w-xs">
            <FileInput
              label="上傳照片"
              accept="image/jpeg,image/png,image/gif,image/webp"
              placeholder="選擇圖片檔案"
              value={null}
              onChange={(files) => void handleFileChange(files)}
              isDisabled={busy}
              isLoading={busy}
              width="100%"
            />
          </div>
          <form onSubmit={handleLinkSubmit} className="flex flex-wrap items-center gap-2">
            <SegmentedControl
              label="連結類型"
              value={linkType}
              onChange={(v) => setLinkType(v as "video" | "link")}
            >
              <SegmentedControlItem value="video" label="影片連結（YouTube）" />
              <SegmentedControlItem value="link" label="其他連結" />
            </SegmentedControl>
            <div className="min-w-48 max-w-sm flex-1">
              <TextInput
                label="連結網址"
                isLabelHidden
                type="url"
                placeholder="https://..."
                value={linkUrl}
                onChange={(value) => setLinkUrl(value)}
                width="100%"
              />
            </div>
            <Button type="submit" variant="primary" label="新增" isLoading={busy} />
          </form>
        </div>
      )}
      <FormError message={error} />
      <ConfirmDialog
        open={pendingDelete !== null}
        onOpenChange={(open) => {
          if (deleting) return;
          if (!open) {
            setPendingDelete(null);
            setDeleteError(null);
            setPreviewFailed(false);
          }
        }}
        title={pendingDelete ? deleteDialogCopy(pendingDelete).title : ""}
        description={pendingDelete ? deleteDialogCopy(pendingDelete).description : ""}
        confirmLabel="確認刪除"
        onConfirm={handleConfirmDelete}
        busy={deleting}
        destructive
      >
        {pendingDelete && (
          <div className="grid gap-2">
            {pendingDelete.type === "photo" ? (
              previewFailed ? (
                <Text
                  as="p"
                  size="sm"
                  type="supporting"
                  className="rounded-md border border-border px-3 py-2"
                >
                  無法載入預覽
                </Text>
              ) : (
                <img
                  src={resolveMediaUrl(pendingDelete.url)}
                  alt="即將刪除的照片預覽"
                  onError={() => setPreviewFailed(true)}
                  className="max-h-40 w-full rounded-md border border-border object-contain"
                />
              )
            ) : (
              <Text
                as="p"
                size="sm"
                type="supporting"
                className="break-all rounded-md border border-border px-3 py-2"
              >
                {pendingDelete.url}
              </Text>
            )}
            <FormError message={deleteError} />
          </div>
        )}
      </ConfirmDialog>
    </div>
  );
}
