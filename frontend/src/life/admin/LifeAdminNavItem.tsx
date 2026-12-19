import { TopNavItem } from "@astryxdesign/core/TopNav";
import { SlidersHorizontal } from "lucide-react";
import { matchPath, useLocation } from "react-router-dom";

import { RouterLink } from "@/components/RouterLink";

import { useLifeAdminOverview } from "./adminQueries";

export const LIFE_ADMIN_PATH = "/admin/life";

/** 聯盟管理員的「野球人生管理」入口。只有 admin，而且聯盟在試辦名單、全域開關開啟時才顯示
 * （總覽回 200）；聯盟開關停用時仍顯示，才能重新開啟。讀取中或失敗都不顯示。 */
export function LifeAdminNavItem() {
  const { pathname } = useLocation();
  const { data, allowed } = useLifeAdminOverview();
  if (!allowed || !data) return null;
  const attention = data.warnings.length > 0;
  return (
    <TopNavItem
      as={RouterLink}
      href={LIFE_ADMIN_PATH}
      label={attention ? "野球人生管理（有提醒）" : "野球人生管理"}
      icon={<SlidersHorizontal aria-hidden className="size-4" />}
      isSelected={matchPath({ path: LIFE_ADMIN_PATH, end: false }, pathname) !== null}
    />
  );
}
