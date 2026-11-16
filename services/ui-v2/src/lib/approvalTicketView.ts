/**
 * Đọc khối chỉ-đọc `payload.ticket_view` của phiếu duyệt (spec ams-w1-02-approval-ticket-view).
 * Tách khỏi `approvalsApi.ts` để giữ ngân sách kích thước file.
 */
import { isPlainObject, type Approval } from "@/lib/approvalsApi";

/**
 * Thông tin ticket chỉ-đọc trên phiếu (spec ams-w1-02-approval-ticket-view R-1/R-3):
 * các trường do bước duyệt khai trong `payload.ticket_view` từ `${s02a_jira_get_issue.*}`.
 * Mọi khoá optional — bước duyệt khác / phiếu cũ không có khối này. Epic để GĐ-2.
 */
export interface TicketView {
  issue_key?: string | null;
  title?: string | null;
  priority?: string | null;
  reporter?: string | null;
  status?: string | null;
  /** Tài khoản Monitor đã gắn (#2144); vắng/rỗng ⇒ không hiện. */
  monitor?: string | null;
}

/** Một giá trị ticket đã có mặt: string khác rỗng (sau trim). Dùng để quyết "chưa có". */
export function ticketFieldValue(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

/**
 * Đọc `payload.ticket_view` phòng thủ (cùng lối `egressBindingsOf`): không phải object ⇒
 * `null` (FE không render khối). Chỉ nhận khoá string; khoá sai kiểu bị bỏ. `null` khi
 * không có khối nào, hoặc có nhưng mọi trường hiển thị đều rỗng ⇒ ẩn cả khối.
 */
export function ticketViewOf(approval: Approval | null | undefined): TicketView | null {
  const raw = approval?.payload?.ticket_view;
  if (!isPlainObject(raw)) return null;
  const view: TicketView = {
    issue_key: ticketFieldValue(raw.issue_key),
    title: ticketFieldValue(raw.title),
    priority: ticketFieldValue(raw.priority),
    reporter: ticketFieldValue(raw.reporter),
    status: ticketFieldValue(raw.status),
    monitor: ticketFieldValue(raw.monitor),
  };
  // Epic để GĐ-2 (OQ-5): chưa đọc, chưa hiện — không tính vào "có gì để xem".
  const hasAny = Object.values(view).some((v) => v !== null);
  return hasAny ? view : null;
}
