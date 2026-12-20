import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import * as apiClient from "@/api/client";
import type { Media } from "@/api/types";
import { MediaWall } from "./MediaWall";

vi.mock("@/api/client", async () => {
  const actual = await vi.importActual<typeof import("@/api/client")>("@/api/client");
  return {
    ...actual,
    fetchGameMedia: vi.fn(),
    deleteMedia: vi.fn(),
    updateMediaStatus: vi.fn(),
  };
});

vi.mock("@/hooks/useMe", () => ({
  useMe: () => ({
    data: {
      id: 1,
      email: "admin@x.test",
      display_name: "聯盟管理員",
      role: "admin",
      league_id: 1,
      league_name: "台北業餘聯盟",
      status: "active",
    },
  }),
}));

const MEDIA_ITEMS: Media[] = [
  {
    id: 101,
    game_id: 7,
    player_id: null,
    uploader_id: 1,
    type: "photo",
    url: "/media/game7-photo.jpg",
    status: "active",
    created_at: "2026-05-01T10:00:00Z",
  },
  {
    id: 102,
    game_id: 7,
    player_id: null,
    uploader_id: 1,
    type: "video",
    url: "https://youtu.be/baseball-highlight-7",
    status: "active",
    created_at: "2026-05-01T10:05:00Z",
  },
  {
    id: 103,
    game_id: 7,
    player_id: null,
    uploader_id: 1,
    type: "link",
    url: "https://photos.example.com/album/game-7",
    status: "inactive",
    created_at: "2026-05-01T10:10:00Z",
  },
];

function renderWall() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <MediaWall gameId={7} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(apiClient.fetchGameMedia).mockResolvedValue(MEDIA_ITEMS);
  vi.mocked(apiClient.updateMediaStatus).mockResolvedValue({ ...MEDIA_ITEMS[0], status: "inactive" });
});

describe("MediaWall — 刪除站內確認視窗（T50）", () => {
  it("asks confirmation with photo preview before deleting a photo; cancel does not delete", async () => {
    renderWall();
    const deleteButtons = await screen.findAllByRole("button", { name: "刪除" });
    fireEvent.click(deleteButtons[0]);

    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("確定要刪除這張照片？")).toBeInTheDocument();
    expect(within(dialog).getByText("刪除後會永久移除這張照片與檔案，無法復原。")).toBeInTheDocument();
    const preview = within(dialog).getByAltText("即將刪除的照片預覽");
    expect(preview).toHaveAttribute("src", expect.stringContaining("/media/game7-photo.jpg"));
    expect(apiClient.deleteMedia).not.toHaveBeenCalled();

    fireEvent.click(within(dialog).getByRole("button", { name: "取消" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(apiClient.deleteMedia).not.toHaveBeenCalled();
  });

  it("shows exact URL for video/link, prevents duplicate requests while deleting, and refreshes on success", async () => {
    let releaseDelete!: () => void;
    vi.mocked(apiClient.deleteMedia).mockImplementation(
      () =>
        new Promise<void>((resolve) => {
          releaseDelete = resolve;
        }),
    );

    renderWall();
    const deleteButtons = await screen.findAllByRole("button", { name: "刪除" });

    // 一般連結文字確認
    fireEvent.click(deleteButtons[2]);
    const linkDialog = await screen.findByRole("dialog");
    expect(within(linkDialog).getByText("確定要刪除這個連結？")).toBeInTheDocument();
    expect(within(linkDialog).getByText("刪除後會從媒體牆永久移除這個連結，無法復原。")).toBeInTheDocument();
    expect(within(linkDialog).getByText("https://photos.example.com/album/game-7")).toBeInTheDocument();
    fireEvent.click(within(linkDialog).getByRole("button", { name: "取消" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());

    // 影片連結刪除＋處理中防重複送出
    fireEvent.click(deleteButtons[1]);
    const videoDialog = await screen.findByRole("dialog");
    expect(within(videoDialog).getByText("確定要刪除這個影片連結？")).toBeInTheDocument();
    expect(within(videoDialog).getByText("刪除後會從媒體牆永久移除這個影片連結，無法復原。")).toBeInTheDocument();
    expect(within(videoDialog).getByText("https://youtu.be/baseball-highlight-7")).toBeInTheDocument();

    const confirmBtn = within(videoDialog).getByRole("button", { name: "確認刪除" });
    fireEvent.click(confirmBtn);
    fireEvent.click(confirmBtn); // 連點不重複送出

    expect(apiClient.deleteMedia).toHaveBeenCalledTimes(1);
    expect(apiClient.deleteMedia).toHaveBeenCalledWith(102);
    expect(within(videoDialog).getByRole("button", { name: "取消" })).toHaveAttribute("aria-disabled", "true");
    expect(within(videoDialog).getByRole("button", { name: /處理中/ })).toBeInTheDocument();

    releaseDelete();
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(apiClient.fetchGameMedia).toHaveBeenCalledTimes(2);
  });

  it("keeps dialog open and shows Chinese error message when delete fails, then allows retry", async () => {
    vi.mocked(apiClient.deleteMedia)
      .mockRejectedValueOnce(
        new apiClient.ApiError(403, "only the uploader or an admin can delete this media", "forbidden"),
      )
      .mockResolvedValueOnce(undefined);

    renderWall();
    const deleteButtons = await screen.findAllByRole("button", { name: "刪除" });
    fireEvent.click(deleteButtons[1]);

    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "確認刪除" }));

    expect(await within(dialog).findByText("只有上傳者或聯盟管理員可以刪除這則內容。")).toBeInTheDocument();
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    // 失敗時亦重新載入列表，避免畫面過期
    await waitFor(() => expect(apiClient.fetchGameMedia).toHaveBeenCalledTimes(2));

    // 重試成功後關閉視窗
    fireEvent.click(within(dialog).getByRole("button", { name: "確認刪除" }));
    await waitFor(() => expect(apiClient.deleteMedia).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("closes dialog, refreshes list, and shows notice when media was already deleted (404)", async () => {
    let items = [...MEDIA_ITEMS];
    vi.mocked(apiClient.fetchGameMedia).mockImplementation(async () => items);
    vi.mocked(apiClient.deleteMedia).mockImplementation(async (id) => {
      // 模擬已被他人刪除：後端列表已無此筆，DELETE 回 404
      items = items.filter((m) => m.id !== id);
      throw new apiClient.ApiError(404, "media not found", "not_found");
    });

    renderWall();
    expect(await screen.findByRole("link", { name: "影片連結" })).toBeInTheDocument();
    const deleteButtons = screen.getAllByRole("button", { name: "刪除" });
    fireEvent.click(deleteButtons[1]);

    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "確認刪除" }));

    // 404 關閉對話框、重整列表移除該筆、並在媒體牆顯示提示
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    const notice = await screen.findByText("這則內容已被刪除。");
    expect(notice.closest('[role="status"]')).not.toBeNull();
    await waitFor(() => expect(screen.queryByRole("link", { name: "影片連結" })).not.toBeInTheDocument());
    expect(apiClient.fetchGameMedia).toHaveBeenCalledTimes(2);
  });

  it("shows fallback text when photo preview fails to load", async () => {
    renderWall();
    const deleteButtons = await screen.findAllByRole("button", { name: "刪除" });
    fireEvent.click(deleteButtons[0]);

    const dialog = await screen.findByRole("dialog");
    const preview = within(dialog).getByAltText("即將刪除的照片預覽");
    fireEvent.error(preview);

    expect(within(dialog).getByText("無法載入預覽")).toBeInTheDocument();
    expect(within(dialog).queryByAltText("即將刪除的照片預覽")).not.toBeInTheDocument();
  });

  it("keeps 隱藏/顯示 status toggle immediate without opening a confirmation dialog", async () => {
    renderWall();
    const hideBtn = await screen.findAllByRole("button", { name: "隱藏" });
    fireEvent.click(hideBtn[0]);

    await waitFor(() => expect(apiClient.updateMediaStatus).toHaveBeenCalledWith(101, "inactive"));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });
});
