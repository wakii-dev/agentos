/**
 * Typed API cho **thông báo của chính người dùng** (spec portal-notifications §Design "API").
 *
 * `GET /me/notifications` dựng feed lúc đọc (phiếu chờ mình duyệt + mốc ca làm tự động của
 * workflow mình sở hữu); `POST /me/notifications/read` đánh dấu đã đọc theo khoá hoặc tất cả.
 * Cùng quy ước với `meApi` ở `lib/adminApi.ts`: route `/me/*` đăng ký thẳng trên API app, KHÔNG
 * prefix `/api` (rules P3.3) ⇒ đi qua `call()` của `lib/http.ts` (BFF `/bff/api/me/...`).
 *
 * Server KHÔNG trả câu chữ: `kind` + `params` là dữ liệu, FE dịch (`components/notifications/`).
 */
import { call, qs } from "@/lib/http";

export type NotificationKind =
  | "approval_new"
  | "run_started"
  | "run_succeeded"
  | "run_failed"
  | "run_waiting";

export type NotificationSeverity = "info" | "warn" | "error";

/** Tham số hiển thị — mọi field đều có thể vắng (FE có câu dự phòng). */
export interface NotificationParams {
  workflow_name?: string;
  step?: string;
  [key: string]: unknown;
}

export interface NotificationItem {
  /** Khoá ổn định, mờ với FE (`approval:<id>` | `run:<run_id>:<event>:<audit_id>`) — dùng cho đã đọc. */
  key: string;
  kind: NotificationKind;
  severity: NotificationSeverity;
  /** Mức 2 tầng (R-3) do server quyết: `false` ⇒ chỉ vào chuông, không bật toast. */
  toast: boolean;
  title_key: string;
  params: NotificationParams;
  /** Đường nội bộ của portal (`/approvals?id=…` | `/runs/<run_id>`). */
  href: string;
  created_at: string;
  read: boolean;
}

export interface NotificationFeed {
  items: NotificationItem[];
  unread: number;
  cursor: string;
  /** Cờ kênh `in_app` của người dùng (R-6): `false` ⇒ không toast, chuông vẫn liệt kê. */
  in_app: boolean;
}

export const notificationsApi = {
  /** Feed ~30 mục gần nhất trong cửa sổ 7 ngày của server; `since` là cursor mờ của lần đọc trước. */
  list(params: { since?: string; limit?: number } = {}): Promise<NotificationFeed> {
    return call(`/me/notifications${qs(params)}`);
  },

  /** Đánh dấu đã đọc theo khoá (204). */
  markRead(keys: string[]): Promise<void> {
    return call(`/me/notifications/read`, { method: "POST", body: { keys } });
  },

  /** Đánh dấu tất cả đã đọc (204). */
  markAllRead(): Promise<void> {
    return call(`/me/notifications/read`, { method: "POST", body: { all: true } });
  },
};
