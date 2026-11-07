/**
 * Focus trap for modal surfaces (worker profile drawer): Tab/Shift+Tab cycle inside the container,
 * Escape calls `onEscape`, initial focus goes to the first focusable element (or the container),
 * and on deactivate focus returns to the element that had it — or to the body when that element
 * is gone (e.g. a 3D nameplate click).
 */
import { useEffect, useRef, type RefObject } from "react";

const FOCUSABLE =
  'a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

export function useFocusTrap(ref: RefObject<HTMLElement | null>, active: boolean, onEscape: () => void): void {
  const escapeRef = useRef(onEscape);
  useEffect(() => { escapeRef.current = onEscape; }, [onEscape]);

  useEffect(() => {
    if (!active) return;
    const root = ref.current;
    if (!root) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const focusables = () =>
      Array.from(root.querySelectorAll<HTMLElement>(FOCUSABLE)).filter((el) => el.offsetParent !== null);

    const first = focusables()[0];
    (first ?? root).focus({ preventScroll: true });

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        escapeRef.current();
        return;
      }
      if (e.key !== "Tab") return;
      const els = focusables();
      if (els.length === 0) { e.preventDefault(); root.focus(); return; }
      const firstEl = els[0];
      const lastEl = els[els.length - 1];
      const current = document.activeElement;
      if (e.shiftKey && (current === firstEl || current === root)) { e.preventDefault(); lastEl.focus(); }
      else if (!e.shiftKey && current === lastEl) { e.preventDefault(); firstEl.focus(); }
    };
    root.addEventListener("keydown", onKey);
    return () => {
      root.removeEventListener("keydown", onKey);
      if (previous && previous.isConnected && !root.contains(previous)) previous.focus({ preventScroll: true });
      else if (document.activeElement instanceof HTMLElement) document.activeElement.blur();
    };
  }, [ref, active]);
}
