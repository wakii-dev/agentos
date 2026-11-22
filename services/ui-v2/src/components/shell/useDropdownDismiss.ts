/**
 * Hành vi đóng/mở của menu thả xuống không-modal (cùng mẫu `NotificationBell`): mở ⇒ focus phần tử
 * đầu của panel; Esc đóng và trả focus về nút; `mousedown` ngoài vùng bọc thì đóng; Tab/Shift+Tab
 * xoay vòng trong panel. Trả về `onKeyDown` gắn vào panel.
 */
import { useEffect, useRef, type KeyboardEvent, type RefObject } from "react";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function useDropdownDismiss({ open, onClose, wrapRef, panelRef, buttonRef }: {
  open: boolean;
  onClose: () => void;
  wrapRef: RefObject<HTMLElement | null>;
  panelRef: RefObject<HTMLElement | null>;
  buttonRef: RefObject<HTMLElement | null>;
}): (e: KeyboardEvent<HTMLElement>) => void {
  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return undefined;
    panelRef.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) onCloseRef.current();
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open, panelRef, wrapRef]);

  return (e) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onClose();
      buttonRef.current?.focus();
      return;
    }
    if (e.key !== "Tab") return;
    const nodes = Array.from(panelRef.current?.querySelectorAll<HTMLElement>(FOCUSABLE) ?? []);
    if (nodes.length === 0) return;
    const first = nodes[0];
    const last = nodes[nodes.length - 1];
    if (e.shiftKey && document.activeElement === first) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && document.activeElement === last) {
      e.preventDefault();
      first.focus();
    }
  };
}
