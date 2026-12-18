/**
 * Tên bước dưới tiêu đề phiếu duyệt (#3287, spec ams-w1-02-monitor-stale-guard R-8).
 *
 * Server (`approval_ticket.enrich_card`) ghi `payload.step_label` = tiêu đề tĩnh của bước khi
 * tiêu đề phiếu được thay bằng tên quy trình — mọi phiếu của một ca làm khi đó cùng tiêu đề, dòng
 * này cho người duyệt biết phiếu thuộc bước nào. Danh sách và hộp quyết định cùng đọc ở đây.
 */
import type { Approval } from "@/lib/approvalsApi";

/** Chuỗi đã trim của `payload.step_label`; không phải chuỗi / rỗng / trùng tiêu đề ⇒ `null`. */
export function approvalStepLabelOf(approval: Approval | null, title?: string): string | null {
  const v = approval?.payload?.step_label;
  if (typeof v !== "string") return null;
  const label = v.trim();
  return label && label !== (title ?? "").trim() ? label : null;
}
