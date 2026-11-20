/**
 * Nội dung panel chuông (spec portal-notifications R-4): tiêu đề + số chưa đọc + "Đánh dấu tất cả
 * đã đọc", danh sách ~30 mục (dòng chưa đọc tô nền + chấm đánh dấu đã đọc), chân "7 ngày gần nhất".
 * Chỉ hiển thị — dữ liệu + hành động do `useNotificationFeed` cấp qua props.
 */
import type { NotificationItem } from "@/lib/notificationsApi";
import { cn, fmtDateTime } from "@/lib/format";
import { t } from "@/lib/i18n";
import { Spinner } from "@/components/ui";
import { FEED_WINDOW_DAYS } from "@/components/notifications/notificationConstants";
import {
  NOTIF_MSG, notificationDesc, notificationLinkLabel, notificationTitle,
} from "@/components/notifications/notificationMessages";
import { kindStyle } from "@/components/notifications/ToastStack";

function Row({ item, onOpen, onMarkRead }: {
  item: NotificationItem;
  onOpen: (item: NotificationItem) => void;
  onMarkRead: (key: string) => void;
}) {
  const { icon: Icon, chip } = kindStyle(item.kind);
  return (
    <li className={cn("flex items-start gap-2 border-b border-line-soft px-4 py-3", !item.read && "bg-status-info-bg")}>
      <button
        type="button"
        onClick={() => onOpen(item)}
        className="flex min-w-0 flex-1 gap-3 rounded-lg text-left focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
      >
        <span className={cn("grid h-8 w-8 shrink-0 place-items-center rounded-lg", chip)} aria-hidden="true">
          <Icon className="h-4 w-4" />
        </span>
        <span className="min-w-0 flex-1">
          <span className={cn("block text-sm text-ink", !item.read && "font-semibold")}>{notificationTitle(item)}</span>
          <span className="block truncate text-sm text-muted" data-i18n="user-content">{notificationDesc(item)}</span>
          <span className="mt-0.5 flex gap-3 text-xs">
            <span className="font-semibold text-accent">{notificationLinkLabel(item)}</span>
            <span className="text-muted">{fmtDateTime(item.created_at)}</span>
          </span>
        </span>
      </button>
      {!item.read && (
        <button
          type="button"
          aria-label={t(NOTIF_MSG.markRead)}
          title={t(NOTIF_MSG.markRead)}
          onClick={() => onMarkRead(item.key)}
          className="grid h-7 w-7 shrink-0 place-items-center rounded-full hover:bg-card focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          <span className="h-2.5 w-2.5 rounded-full bg-accent" aria-hidden="true" />
        </button>
      )}
    </li>
  );
}

export function NotificationPanel({ titleId, items, unread, loading, isError, onOpen, onMarkRead, onMarkAll }: {
  titleId: string;
  items: NotificationItem[];
  unread: number;
  loading: boolean;
  isError: boolean;
  onOpen: (item: NotificationItem) => void;
  onMarkRead: (key: string) => void;
  onMarkAll: () => void;
}) {
  return (
    <>
      <div className="flex items-center justify-between gap-3 border-b border-line px-4 py-3">
        <h2 id={titleId} className="text-base font-semibold text-ink">
          {t(NOTIF_MSG.title)}
          {unread > 0 && <span className="ml-2 text-sm font-normal text-muted">{t(NOTIF_MSG.unreadCount, { count: unread })}</span>}
        </h2>
        <button
          type="button"
          onClick={onMarkAll}
          disabled={unread === 0}
          className="text-sm font-medium text-accent hover:underline disabled:cursor-not-allowed disabled:text-muted disabled:no-underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
        >
          {t(NOTIF_MSG.markAll)}
        </button>
      </div>
      <div className="max-h-[60vh] scrollbar-ui overflow-y-auto">
        {loading && <div className="p-4"><Spinner /></div>}
        {isError && <p className="px-4 py-6 text-sm text-status-err" role="alert">{t(NOTIF_MSG.loadError)}</p>}
        {!loading && !isError && items.length === 0 && (
          <p className="px-4 py-8 text-center text-sm text-muted">{t(NOTIF_MSG.empty)}</p>
        )}
        {items.length > 0 && (
          <ul>
            {items.map((item) => <Row key={item.key} item={item} onOpen={onOpen} onMarkRead={onMarkRead} />)}
          </ul>
        )}
      </div>
      <p className="border-t border-line px-4 py-2.5 text-center text-xs text-muted">
        {t(NOTIF_MSG.window, { days: FEED_WINDOW_DAYS })}
      </p>
    </>
  );
}
