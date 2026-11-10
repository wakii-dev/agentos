/**
 * Where the header's popovers ("Hiển thị", "Thêm") open: right under their button, right edges aligned, on the drawer
 * layer (z-30, AppShell's order: stage · chrome · HUD · drawer · presentation). Rendered at the document's root, since
 * inside the header they belong to the chrome layer (z-10) and the HUD cards under the header (the mission card, the
 * proposal card) and the KPI and team strips painted over them and took their clicks.
 */
import { useLayoutEffect, useState, type ReactNode, type RefObject } from "react";
import { createPortal } from "react-dom";

const GAP = 8;

type At = { top: number; right: number } | null;

function under(anchor: HTMLElement | null): At {
  const r = anchor?.getBoundingClientRect();
  return r ? { top: r.bottom + GAP, right: window.innerWidth - r.right } : null;
}

/** Opened from a click on its (mounted) button, so it is placed in its first render: what it holds can take focus at once. */
export function HeaderPopover({ anchor, children }: { anchor: RefObject<HTMLElement | null>; children: ReactNode }) {
  const [at, setAt] = useState<At>(() => under(anchor.current));
  useLayoutEffect(() => {
    const place = () => setAt(under(anchor.current));
    window.addEventListener("resize", place);
    return () => window.removeEventListener("resize", place);
  }, [anchor]);
  if (!at) return null;
  return createPortal(
    <div className="pointer-events-none fixed z-30" style={{ top: at.top, right: at.right }}>{children}</div>,
    document.body,
  );
}
