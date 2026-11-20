/**
 * Câu chữ của thông báo portal (spec portal-notifications R-3/R-4/R-9). Server không trả câu:
 * tiêu đề chọn theo `kind`, mô tả ghép từ `params` — descriptor khai TẠI ĐÂY để `i18n:extract`
 * thấy được (không dịch động theo `title_key`).
 */
import { defineMessages, t, type MessageDescriptor } from "@/lib/i18n";
import type { NotificationItem, NotificationKind } from "@/lib/notificationsApi";

export const NOTIF_MSG = defineMessages({
  title: { id: "notifications.bell.title", defaultMessage: "Thông báo", description: "Tiêu đề panel thông báo và nhãn chuông khi không có mục chưa đọc" },
  bellUnread: { id: "notifications.bell.label-unread", defaultMessage: "Thông báo, {count} chưa đọc", description: "aria-label nút chuông khi có thông báo chưa đọc; {count} = số chưa đọc" },
  unreadCount: { id: "notifications.panel.unread-count", defaultMessage: "{count} chưa đọc", description: "Dòng phụ cạnh tiêu đề panel; {count} = số chưa đọc" },
  markAll: { id: "notifications.panel.mark-all", defaultMessage: "Đánh dấu tất cả đã đọc", description: "Nút đánh dấu mọi thông báo đã đọc" },
  markRead: { id: "notifications.panel.mark-read", defaultMessage: "Đánh dấu đã đọc", description: "aria-label nút chấm xanh đánh dấu một thông báo đã đọc" },
  empty: { id: "notifications.panel.empty", defaultMessage: "Không có thông báo mới", description: "Panel trống" },
  loadError: { id: "notifications.panel.load-error", defaultMessage: "Không tải được thông báo — sẽ thử lại sau ít phút.", description: "Lỗi khi đọc feed thông báo" },
  window: { id: "notifications.panel.window", defaultMessage: "Hiển thị thông báo trong {days} ngày gần nhất", description: "Chân panel; {days} = số ngày của cửa sổ feed" },
  overflow: { id: "notifications.toast.overflow", defaultMessage: "+{count} thông báo khác", description: "Viên gộp khi có hơn 3 toast; bấm mở panel; {count} = số toast bị ẩn" },
  dismiss: { id: "notifications.toast.dismiss", defaultMessage: "Đóng thông báo", description: "aria-label nút X đóng một toast" },
  region: { id: "notifications.toast.region", defaultMessage: "Thông báo mới", description: "aria-label vùng hiện toast" },
  approvalNew: { id: "notifications.kind.approval-new", defaultMessage: "Phiếu duyệt mới", description: "Tiêu đề: có phiếu mới chờ người dùng duyệt" },
  runFailed: { id: "notifications.kind.run-failed", defaultMessage: "Ca làm lỗi", description: "Tiêu đề: ca làm tự động lỗi/dừng/huỷ" },
  runWaiting: { id: "notifications.kind.run-waiting", defaultMessage: "Ca làm chờ người xử lý", description: "Tiêu đề: ca làm tự động đang chờ duyệt hoặc chờ đăng nhập" },
  runSucceeded: { id: "notifications.kind.run-succeeded", defaultMessage: "Ca làm hoàn thành", description: "Tiêu đề: ca làm tự động chạy xong" },
  runStarted: { id: "notifications.kind.run-started", defaultMessage: "Ca làm bắt đầu", description: "Tiêu đề: ca làm tự động vừa bắt đầu" },
  openApproval: { id: "notifications.link.open-approval", defaultMessage: "Mở phiếu", description: "Link mở phiếu duyệt từ thông báo" },
  viewRun: { id: "notifications.link.view-run", defaultMessage: "Xem ca làm", description: "Link mở trang ca làm từ thông báo" },
  viewResult: { id: "notifications.link.view-result", defaultMessage: "Xem kết quả", description: "Link mở kết quả ca làm đã hoàn thành" },
  descStep: { id: "notifications.desc.workflow-step", defaultMessage: "{workflow} — bước {step}", description: "Mô tả thông báo; {workflow} = tên quy trình, {step} = tên bước" },
  descUnknown: { id: "notifications.desc.unknown-workflow", defaultMessage: "Quy trình không rõ tên", description: "Mô tả dự phòng khi server không trả tên quy trình" },
});

const TITLE: Record<NotificationKind, MessageDescriptor> = {
  approval_new: NOTIF_MSG.approvalNew,
  run_failed: NOTIF_MSG.runFailed,
  run_waiting: NOTIF_MSG.runWaiting,
  run_succeeded: NOTIF_MSG.runSucceeded,
  run_started: NOTIF_MSG.runStarted,
};

const LINK: Record<NotificationKind, MessageDescriptor> = {
  approval_new: NOTIF_MSG.openApproval,
  run_failed: NOTIF_MSG.viewRun,
  run_waiting: NOTIF_MSG.viewRun,
  run_succeeded: NOTIF_MSG.viewResult,
  run_started: NOTIF_MSG.viewRun,
};

/** Tiêu đề theo `kind`; kind lạ (server mới hơn FE) ⇒ "Thông báo" thay vì chữ trống. */
export function notificationTitle(item: NotificationItem): string {
  const msg = TITLE[item.kind];
  return t(msg ?? NOTIF_MSG.title);
}

export function notificationLinkLabel(item: NotificationItem): string {
  const msg = LINK[item.kind];
  return t(msg ?? NOTIF_MSG.viewRun);
}

function text(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

/** Mô tả: "<quy trình> — bước <bước>" | "<quy trình>" | câu dự phòng. */
export function notificationDesc(item: NotificationItem): string {
  const workflow = text(item.params?.workflow_name);
  const step = text(item.params?.step);
  if (workflow && step) return t(NOTIF_MSG.descStep, { workflow, step });
  if (workflow) return workflow;
  return t(NOTIF_MSG.descUnknown);
}

/** "99+" khi vượt ngưỡng. */
export function badgeText(count: number, cap: number): string {
  return count > cap ? `${cap}+` : String(count);
}
