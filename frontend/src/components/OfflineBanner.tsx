import { WifiOff } from "lucide-react";
import { useEffect, useState } from "react";

/** DESIGN_SPEC §7: 離線顯示橫幅（琥珀金淡底）；只可開啟快取觀看頁，不可編輯. */
export function OfflineBanner() {
  const [offline, setOffline] = useState(() => typeof navigator !== "undefined" && !navigator.onLine);

  useEffect(() => {
    const goOnline = () => setOffline(false);
    const goOffline = () => setOffline(true);
    window.addEventListener("online", goOnline);
    window.addEventListener("offline", goOffline);
    return () => {
      window.removeEventListener("online", goOnline);
      window.removeEventListener("offline", goOffline);
    };
  }, []);

  if (!offline) return null;

  return (
    <div
      role="status"
      className="no-print flex items-center justify-center gap-2 bg-amber/20 px-4 py-1.5 text-center text-sm font-medium text-amber-text"
    >
      <WifiOff className="size-4" />
      目前離線 — 僅能瀏覽已快取的頁面，無法輸入或儲存成績。
    </div>
  );
}
