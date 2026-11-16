/**
 * Khối chỉ-đọc "Thông tin ticket" trên phiếu duyệt (spec ams-w1-02-approval-ticket-view
 * R-3): Tiêu đề / Mức ưu tiên / Người tạo / Trạng thái / Mã ticket của ticket Jira, lấy
 * từ `payload.ticket_view` (bước duyệt khai từ `${s02a_jira_get_issue.*}`). Thuần trình
 * bày — không ô nhập, không nút; AMS đọc để quyết, các khối "Sửa trước khi duyệt" và
 * "Nếu duyệt sẽ ghi gì" không đổi.
 *
 * Trường vắng (null / "" / khoảng trắng — `ticketViewOf` đã chuẩn hoá) ⇒ dòng đó hiện
 * "chưa có". Không có `ticket_view` ⇒ component không render (phiếu khác không đổi).
 * GĐ-1 KHÔNG có dòng Epic (đọc-path epic để GĐ-2) — tránh đọc nhầm "ticket không có epic".
 */
import { defineMessages, t } from "@/lib/i18n";
import { type Approval } from "@/lib/approvalsApi";
import { ticketViewOf } from "@/lib/approvalTicketView";

const MSG = defineMessages({
  heading: { id: "work.approvals.ticket-view.heading", defaultMessage: "Thông tin ticket", description: "Tiêu đề khối thông tin ticket trên phiếu duyệt" },
  key: { id: "work.approvals.ticket-view.key", defaultMessage: "Mã ticket", description: "Nhãn mã ticket Jira" },
  title: { id: "work.approvals.ticket-view.title", defaultMessage: "Tiêu đề", description: "Nhãn tiêu đề ticket" },
  priority: { id: "work.approvals.ticket-view.priority", defaultMessage: "Mức ưu tiên", description: "Nhãn mức ưu tiên ticket" },
  reporter: { id: "work.approvals.ticket-view.reporter", defaultMessage: "Người tạo", description: "Nhãn người tạo ticket" },
  status: { id: "work.approvals.ticket-view.status", defaultMessage: "Trạng thái", description: "Nhãn trạng thái ticket" },
  monitor: { id: "work.approvals.ticket-view.monitor", defaultMessage: "Monitor", description: "Nhãn tài khoản Monitor đã gắn cho ticket" },
  empty: { id: "work.approvals.ticket-view.empty", defaultMessage: "chưa có", description: "Giá trị ticket chưa có" },
});

/** Một dòng nhãn → giá trị; giá trị rỗng hiện "chưa có".*/
function Row({ label, value }: { label: string; value: string | null | undefined }) {
  const has = typeof value === "string" && value !== "";
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
      <dt className="shrink-0 font-medium text-muted sm:w-28">{label}</dt>
      <dd className="text-ink" data-i18n="user-content">
        {has ? value : <span className="text-muted">{t(MSG.empty)}</span>}
      </dd>
    </div>
  );
}

export function TicketViewPanel({ approval }: { approval: Approval }) {
  const view = ticketViewOf(approval);
  if (!view) return null;
  return (
    <section data-testid="ticket-view" className="rounded-xl border border-line bg-card-2 px-4 py-3">
      <h3 className="mb-2 text-sm font-semibold text-ink">{t(MSG.heading)}</h3>
      <dl className="flex flex-col gap-2 text-sm leading-6">
        <Row label={t(MSG.title)} value={view.title} />
        <Row label={t(MSG.priority)} value={view.priority} />
        <Row label={t(MSG.reporter)} value={view.reporter} />
        <Row label={t(MSG.status)} value={view.status} />
        <Row label={t(MSG.key)} value={view.issue_key} />
        {view.monitor && <Row label={t(MSG.monitor)} value={view.monitor} />}
      </dl>
    </section>
  );
}
