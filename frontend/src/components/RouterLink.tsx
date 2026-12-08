import type { AnchorHTMLAttributes, Ref } from "react";
import { Link } from "react-router-dom";

type RouterLinkProps = AnchorHTMLAttributes<HTMLAnchorElement> & {
  href?: string;
  ref?: Ref<HTMLAnchorElement>;
};

/** Adapter so Astryx components that take `href` (TopNavItem, Link, menu rows)
 * navigate through React Router instead of reloading the page. External or
 * new-tab links stay plain anchors. */
export function RouterLink({ href = "", ref, target, ...rest }: RouterLinkProps) {
  if (/^[a-z][a-z0-9+.-]*:/i.test(href) || target === "_blank") {
    return <a ref={ref} href={href} target={target} {...rest} />;
  }
  return <Link ref={ref} to={href} target={target} {...rest} />;
}
