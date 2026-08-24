import { useEffect, useState } from "react";

/** DESIGN_SPEC §4 desktop breakpoint (>=1200px is "desktop", but score-entry/roster
 * admin must be unavailable at any non-desktop width, so BUILD_SPEC's <768px mobile
 * cutoff is used as the gate here — anything narrower never registers those routes. */
const MOBILE_BREAKPOINT_QUERY = "(min-width: 768px)";

export function useIsDesktopWidth(): boolean {
  const [isDesktop, setIsDesktop] = useState(
    () => typeof window !== "undefined" && window.matchMedia(MOBILE_BREAKPOINT_QUERY).matches,
  );

  useEffect(() => {
    const mql = window.matchMedia(MOBILE_BREAKPOINT_QUERY);
    const listener = () => setIsDesktop(mql.matches);
    listener();
    mql.addEventListener("change", listener);
    return () => mql.removeEventListener("change", listener);
  }, []);

  return isDesktop;
}
