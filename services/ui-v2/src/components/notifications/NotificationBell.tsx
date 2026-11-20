/**
 * Nút chuông + panel thả xuống (spec portal-notifications R-4, R-9): badge số chưa đọc ("99+"),
 * `aria-label` kèm số, `aria-expanded`; panel là dialog không-modal có focus trap (Tab/Shift+Tab
 * xoay vòng), Esc đóng và trả focus về chuông, bấm ra ngoài thì đóng. Cùng mẫu trap với
 * `components/DatePicker.tsx` / `components/sessions/Modal.tsx`.
 */
import { useEffect, useId, useRef, type KeyboardEvent } from "react";
import { Bell } from "lucide-react";
import type { NotificationItem } from "@/lib/notificationsApi";
import { t } from "@/lib/i18n";
import { BADGE_CAP } from "@/components/notifications/notificationConstants";
import { NOTIF_MSG, badgeText } from "@/components/notifications/notificationMessages";
import { NotificationPanel } from "@/components/notifications/NotificationPanel";

const FOCUSABLE =
  'a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

export function NotificationBell({ open, onOpenChange, items, unread, loading, isError, onOpenItem, onMarkRead, onMarkAll }: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  items: NotificationItem[];
  unread: number;
  loading: boolean;
  isError: boolean;
  onOpenItem: (item: NotificationItem) => void;
  onMarkRead: (key: string) => void;
  onMarkAll: () => void;
}) {
  const wrapRef = useRef<HTMLDivElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const buttonRef = useRef<HTMLButtonElement | null>(null);
  const titleId = useId();
  const panelId = useId();
  const onOpenChangeRef = useRef(onOpenChange);
  useEffect(() => {
    onOpenChangeRef.current = onOpenChange;
  }, [onOpenChange]);

  // Mở ⇒ focus phần tử đầu tiên của panel; bấm ra ngoài vùng chuông + panel ⇒ đóng.
  useEffect(() => {
    if (!open) return undefined;
    panelRef.current?.querySelector<HTMLElement>(FOCUSABLE)?.focus();
    const onDown = (e: MouseEvent) => {
      if (!wrapRef.current?.contains(e.target as Node)) onOpenChangeRef.current(false);
    };
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, [open]);

  const onPanelKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      onOpenChange(false);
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

  const label = unread > 0 ? t(NOTIF_MSG.bellUnread, { count: unread }) : t(NOTIF_MSG.title);

  return (
    <div ref={wrapRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        aria-label={label}
        aria-haspopup="dialog"
        aria-expanded={open}
        aria-controls={open ? panelId : undefined}
        onClick={() => onOpenChange(!open)}
        className="relative grid h-11 w-11 place-items-center rounded-full border border-line bg-card text-ink transition hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <Bell className="h-5 w-5" aria-hidden="true" />
        {unread > 0 && (
          <span
            className="absolute -right-1 -top-1 min-w-5 rounded-full bg-status-err px-1.5 text-center text-[11px] font-bold leading-5 text-card"
            aria-hidden="true"
            data-testid="notification-badge"
          >
            {badgeText(unread, BADGE_CAP)}
          </span>
        )}
      </button>
      {open && (
        <div
          ref={panelRef}
          id={panelId}
          role="dialog"
          aria-labelledby={titleId}
          onKeyDown={onPanelKey}
          className="absolute right-0 top-full z-50 mt-2 w-[400px] max-w-[calc(100vw-2rem)] overflow-hidden rounded-2xl border border-line bg-card shadow-2xl"
        >
          <NotificationPanel
            titleId={titleId}
            items={items}
            unread={unread}
            loading={loading}
            isError={isError}
            onOpen={(item) => {
              onOpenChange(false);
              onOpenItem(item);
            }}
            onMarkRead={onMarkRead}
            onMarkAll={onMarkAll}
          />
        </div>
      )}
    </div>
  );
}
