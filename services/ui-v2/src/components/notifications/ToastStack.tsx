/**
 * Chồng toast góc phải dưới chuông (spec portal-notifications R-3, R-9). Tự viết, không thêm
 * thư viện toast. Hai vùng `aria-live` luôn có mặt trong DOM (vùng live phải tồn tại TRƯỚC khi chữ
 * được chèn thì trình đọc màn hình mới đọc): lỗi ở vùng `assertive`, còn lại ở `polite`.
 */
import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, ClipboardCheck, Info, X, XCircle } from "lucide-react";
import type { NotificationItem, NotificationKind } from "@/lib/notificationsApi";
import { cn, fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { MAX_VISIBLE_TOASTS, TOAST_DISMISS_MS } from "@/components/notifications/notificationConstants";
import {
  NOTIF_MSG, notificationDesc, notificationLinkLabel, notificationTitle,
} from "@/components/notifications/notificationMessages";

/** Chip icon theo loại — chỉ token màu trạng thái. */
const KIND_STYLE: Record<NotificationKind, { icon: typeof Info; chip: string }> = {
  approval_new: { icon: ClipboardCheck, chip: "bg-status-warn-bg text-status-warn" },
  run_failed: { icon: XCircle, chip: "bg-status-err-bg text-status-err" },
  run_waiting: { icon: AlertTriangle, chip: "bg-status-warn-bg text-status-warn" },
  run_succeeded: { icon: CheckCircle2, chip: "bg-status-ok-bg text-status-ok" },
  run_started: { icon: Info, chip: "bg-status-info-bg text-status-info" },
};

export function kindStyle(kind: NotificationKind) {
  return KIND_STYLE[kind] ?? KIND_STYLE.run_started;
}

function Toast({ item, onDismiss, onOpen }: {
  item: NotificationItem;
  onDismiss: (key: string) => void;
  onOpen: (item: NotificationItem) => void;
}) {
  const [paused, setPaused] = useState(false);
  useEffect(() => {
    if (paused) return undefined;
    const timer = setTimeout(() => onDismiss(item.key), TOAST_DISMISS_MS);
    return () => clearTimeout(timer);
  }, [paused, item.key, onDismiss]);
  const { icon: Icon, chip } = kindStyle(item.kind);

  return (
    <div
      className="pointer-events-auto flex w-full gap-3 rounded-2xl border border-line bg-card p-3 shadow-xl"
      data-testid="notification-toast"
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setPaused(false);
      }}
    >
      <span className={cn("grid h-9 w-9 shrink-0 place-items-center rounded-xl", chip)} aria-hidden="true">
        <Icon className="h-4 w-4" />
      </span>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-ink">{notificationTitle(item)}</p>
        <p className="truncate text-sm text-muted" data-i18n="user-content">{notificationDesc(item)}</p>
        <div className="mt-1 flex items-center gap-3 text-xs">
          <button
            type="button"
            onClick={() => onOpen(item)}
            className="font-semibold text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {notificationLinkLabel(item)}
          </button>
          <span className="text-muted">{fmtDateTime(item.created_at)}</span>
        </div>
      </div>
      <button
        type="button"
        aria-label={t(NOTIF_MSG.dismiss)}
        onClick={() => onDismiss(item.key)}
        className="h-7 w-7 shrink-0 rounded-lg text-muted hover:bg-card-2 hover:text-ink focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <X className="mx-auto h-4 w-4" aria-hidden="true" />
      </button>
    </div>
  );
}

export function ToastStack({ toasts, hidden, onDismiss, onOpen, onOverflow }: {
  toasts: NotificationItem[];
  /** Panel chuông đang mở ⇒ không hiện toast. */
  hidden: boolean;
  onDismiss: (key: string) => void;
  onOpen: (item: NotificationItem) => void;
  onOverflow: () => void;
}) {
  const visible = hidden ? [] : toasts.slice(0, MAX_VISIBLE_TOASTS);
  const overflow = hidden ? 0 : Math.max(0, toasts.length - MAX_VISIBLE_TOASTS);
  const urgent = visible.filter((item) => item.severity === "error");
  const calm = visible.filter((item) => item.severity !== "error");
  const render = (item: NotificationItem) => (
    <Toast key={item.key} item={item} onDismiss={onDismiss} onOpen={onOpen} />
  );

  return (
    <section
      aria-label={t(NOTIF_MSG.region)}
      className="pointer-events-none fixed inset-x-4 top-16 z-50 flex flex-col gap-2 lg:inset-x-auto lg:right-6 lg:w-[360px]"
    >
      <div aria-live="assertive" className="flex flex-col gap-2">{urgent.map(render)}</div>
      <div aria-live="polite" className="flex flex-col gap-2">{calm.map(render)}</div>
      {overflow > 0 && (
        <button
          type="button"
          onClick={onOverflow}
          className="pointer-events-auto self-end rounded-full border border-line bg-card px-4 py-1.5 text-sm font-semibold text-ink shadow-lg hover:bg-card-2 focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {t(NOTIF_MSG.overflow, { count: overflow })}
        </button>
      )}
    </section>
  );
}
