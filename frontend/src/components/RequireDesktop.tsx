import type { ReactNode } from "react";
import { Navigate } from "react-router-dom";

import { useIsDesktopWidth } from "@/hooks/useIsDesktopWidth";

/** BUILD_SPEC §1.1/§5.2: score entry and roster administration exist only at
 * desktop widths — at mobile widths those routes are not registered at all,
 * not merely hidden with CSS. Redirecting here (rather than styling the page
 * away) means the view never mounts at a mobile viewport. */
export function RequireDesktop({ children, fallback = "/games" }: { children: ReactNode; fallback?: string }) {
  const isDesktop = useIsDesktopWidth();
  if (!isDesktop) {
    return <Navigate to={fallback} replace />;
  }
  return <>{children}</>;
}
