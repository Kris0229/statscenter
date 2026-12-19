import { TopNavItem } from "@astryxdesign/core/TopNav";
import { BellDot, Sparkles } from "lucide-react";
import { matchPath, useLocation } from "react-router-dom";

import { isLifeBound } from "@/api/life";
import { RouterLink } from "@/components/RouterLink";

import { LIFE_HOME_PATH } from "./paths";
import { useLifeMe } from "./useLifeMe";

/** 導覽列的「野球人生」直達入口（BL07 審查判斷 b-1）。只在已登入、不是 super_admin、
 * 功能開啟時顯示；功能沒開、讀取中、讀取失敗都不顯示也不報錯。
 * 有未讀賽後卡時，名稱與圖示都會提示，但不強制逐張點開。 */
export function LifeNavItem() {
  const { pathname } = useLocation();
  const { data, allowed } = useLifeMe();
  if (!allowed || !data || !data.enabled) return null;
  const unread = isLifeBound(data) ? data.unread_count : 0;
  const label = unread > 0 ? `野球人生（${unread} 張未讀）` : "野球人生";
  return (
    <TopNavItem
      as={RouterLink}
      href={LIFE_HOME_PATH}
      label={label}
      icon={unread > 0 ? <BellDot aria-hidden className="size-4" /> : <Sparkles aria-hidden className="size-4" />}
      isSelected={matchPath({ path: LIFE_HOME_PATH, end: false }, pathname) !== null}
    />
  );
}
