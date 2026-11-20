/**
 * Nguồn dữ liệu DUY NHẤT của chuông + toast (spec portal-notifications R-3/R-4/R-6/R-7).
 *
 *   • Poll `GET /me/notifications` mỗi 30 giây, dừng khi tab ẩn.
 *   • Nhớ khoá đã thấy TRONG TAB NÀY: lần nạp đầu chỉ ghi nhớ, không bật toast (R-7) — mở portal
 *     không bị một loạt toast của sự kiện cũ. Chỉ mục xuất hiện ở lần poll sau mới được xét.
 *   • Mục chưa thấy nhưng CŨ (trượt vào top 30 khi mục mới hơn biến mất) không bật toast: chỉ mục
 *     có `created_at` ≥ mốc mới nhất của lần poll trước − `TOAST_RECENCY_MARGIN_MS`.
 *   • Toast chỉ cho mục `toast: true` (server quyết 2 mức) + chưa đọc + cờ `in_app` bật (R-6).
 *   • Có phiếu duyệt mới ⇒ làm mới `["approvals","pending"]` (badge trang Phiếu duyệt).
 *   • Đánh dấu đã đọc: sửa cache ngay (optimistic), lỗi thì trả lại bản cũ, xong thì đọc lại server.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { notificationsApi, type NotificationFeed, type NotificationItem } from "@/lib/notificationsApi";
import {
  APPROVALS_PENDING_QUERY_KEY, FEED_LIMIT, NOTIFICATIONS_POLL_MS, NOTIFICATIONS_QUERY_KEY,
  TOAST_RECENCY_MARGIN_MS,
} from "@/components/notifications/notificationConstants";

type MarkInput = { keys: string[] } | { all: true };

/** Mốc thời gian (ms) mới nhất trong danh sách; `-Infinity` khi trống / không đọc được. */
function newestTime(items: NotificationItem[]): number {
  return items.reduce((max, item) => {
    const at = Date.parse(item.created_at);
    return Number.isNaN(at) ? max : Math.max(max, at);
  }, Number.NEGATIVE_INFINITY);
}

/** Bản feed sau khi đánh dấu đã đọc (thuần — dùng cho optimistic update). */
export function markFeedRead(feed: NotificationFeed, input: MarkInput): NotificationFeed {
  if ("all" in input) {
    return { ...feed, unread: 0, items: feed.items.map((item) => (item.read ? item : { ...item, read: true })) };
  }
  const keys = new Set(input.keys);
  let changed = 0;
  const items = feed.items.map((item) => {
    if (item.read || !keys.has(item.key)) return item;
    changed += 1;
    return { ...item, read: true };
  });
  return { ...feed, items, unread: Math.max(0, feed.unread - changed) };
}

export function useNotificationFeed() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const feed = useQuery({
    queryKey: NOTIFICATIONS_QUERY_KEY,
    queryFn: () => notificationsApi.list({ limit: FEED_LIMIT }),
    refetchInterval: NOTIFICATIONS_POLL_MS,
    refetchIntervalInBackground: false,
  });
  const seen = useRef<Set<string> | null>(null);
  const highWater = useRef(Number.NEGATIVE_INFINITY);
  const [toasts, setToasts] = useState<NotificationItem[]>([]);

  useEffect(() => {
    const data = feed.data;
    if (!data) return;
    const previousHigh = highWater.current;
    highWater.current = Math.max(previousHigh, newestTime(data.items));
    if (seen.current === null) {
      // Lần nạp đầu của tab (R-7): chỉ ghi nhớ.
      seen.current = new Set(data.items.map((item) => item.key));
      return;
    }
    const known = seen.current;
    const fresh = data.items.filter((item) => !known.has(item.key));
    if (fresh.length === 0) return;
    for (const item of fresh) known.add(item.key);
    if (fresh.some((item) => item.kind === "approval_new")) {
      void queryClient.invalidateQueries({ queryKey: APPROVALS_PENDING_QUERY_KEY });
    }
    const recent = (item: NotificationItem) =>
      !(Date.parse(item.created_at) < previousHigh - TOAST_RECENCY_MARGIN_MS);
    const toastable = data.in_app ? fresh.filter((item) => item.toast && !item.read && recent(item)) : [];
    if (toastable.length === 0) return;
    const freshKeys = new Set(toastable.map((item) => item.key));
    setToasts((prev) => [...toastable, ...prev.filter((item) => !freshKeys.has(item.key))]);
  }, [feed.data, queryClient]);

  const mark = useMutation({
    mutationFn: (input: MarkInput) =>
      "all" in input ? notificationsApi.markAllRead() : notificationsApi.markRead(input.keys),
    onMutate: async (input) => {
      await queryClient.cancelQueries({ queryKey: NOTIFICATIONS_QUERY_KEY });
      const previous = queryClient.getQueryData<NotificationFeed>(NOTIFICATIONS_QUERY_KEY);
      if (previous) queryClient.setQueryData(NOTIFICATIONS_QUERY_KEY, markFeedRead(previous, input));
      return { previous };
    },
    onError: (_err, _input, context) => {
      if (context?.previous) queryClient.setQueryData(NOTIFICATIONS_QUERY_KEY, context.previous);
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: NOTIFICATIONS_QUERY_KEY }),
  });
  const { mutate } = mark;

  const dismiss = useCallback((key: string) => {
    setToasts((prev) => prev.filter((item) => item.key !== key));
  }, []);
  const clearToasts = useCallback(() => setToasts([]), []);
  const markRead = useCallback((key: string) => {
    mutate({ keys: [key] });
    dismiss(key);
  }, [mutate, dismiss]);
  const markAllRead = useCallback(() => {
    mutate({ all: true });
    setToasts([]);
  }, [mutate]);

  /** Bấm toast/dòng: đánh dấu đã đọc rồi đi tới trang đích qua router. */
  const open = useCallback((item: NotificationItem) => {
    if (!item.read) mutate({ keys: [item.key] });
    dismiss(item.key);
    navigate(item.href);
  }, [mutate, dismiss, navigate]);

  return {
    items: feed.data?.items ?? [],
    unread: feed.data?.unread ?? 0,
    loading: feed.isLoading,
    isError: feed.isError && !feed.data,
    toasts,
    dismiss,
    clearToasts,
    markRead,
    markAllRead,
    open,
  };
}
