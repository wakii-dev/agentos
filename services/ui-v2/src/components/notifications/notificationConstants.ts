/**
 * Hằng số MỘT chỗ cho thông báo portal (spec portal-notifications §Design "Autonomous Decisions").
 * Phía server (cửa sổ 7 ngày, 30 mục) sở hữu ở `config_tunables.py`; FE chỉ giữ số để hiển thị/gọi.
 */

/** Khoá TanStack Query của feed (một nguồn cho chuông, toast và mutation đánh dấu đã đọc). */
export const NOTIFICATIONS_QUERY_KEY = ["me", "notifications"] as const;

/** Khoá danh sách phiếu chờ duyệt (badge trang Approvals) — invalidate khi có phiếu mới. */
export const APPROVALS_PENDING_QUERY_KEY = ["approvals", "pending"] as const;

/** Nhịp poll feed; dừng khi tab ẩn (`refetchIntervalInBackground: false`). */
export const NOTIFICATIONS_POLL_MS = 30_000;

/** Toast tự tắt sau ngần này (dừng đếm khi di chuột/focus vào). */
export const TOAST_DISMISS_MS = 6_000;

/**
 * Toast chỉ cho mục MỚI XẢY RA: `created_at` không cũ hơn mục mới nhất đã thấy ở lần poll trước quá
 * ngần này (cùng biên 60 giây server dùng cho cursor — sự kiện commit trễ vẫn được báo). Mục cũ chỉ
 * "trượt" vào top 30 (phiếu khác vừa được quyết) thì vào chuông, không bật toast (R-7).
 */
export const TOAST_RECENCY_MARGIN_MS = 60_000;

/** Số toast hiện cùng lúc; nhiều hơn ⇒ viên "+N thông báo khác". */
export const MAX_VISIBLE_TOASTS = 3;

/** Số mục xin server mỗi lần đọc. */
export const FEED_LIMIT = 30;

/** Cửa sổ feed của server (ngày) — chỉ để hiện ở chân panel. */
export const FEED_WINDOW_DAYS = 7;

/** Badge trên chuông: quá số này hiện "99+". */
export const BADGE_CAP = 99;
