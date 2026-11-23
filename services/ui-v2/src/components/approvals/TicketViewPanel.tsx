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
import { useId, useState } from "react";
import { defineMessages, t } from "@/lib/i18n";
import { cn, fmtConversationTime } from "@/lib/format";
import { type Approval } from "@/lib/approvalsApi";
import { ticketSetLine, ticketViewOf } from "@/lib/approvalTicketView";

const MSG = defineMessages({
  heading: { id: "work.approvals.ticket-view.heading", defaultMessage: "Thông tin ticket", description: "Tiêu đề khối thông tin ticket trên phiếu duyệt" },
  key: { id: "work.approvals.ticket-view.key", defaultMessage: "Mã ticket", description: "Nhãn mã ticket Jira" },
  title: { id: "work.approvals.ticket-view.title", defaultMessage: "Tiêu đề", description: "Nhãn tiêu đề ticket" },
  priority: { id: "work.approvals.ticket-view.priority", defaultMessage: "Mức ưu tiên", description: "Nhãn mức ưu tiên ticket" },
  reporter: { id: "work.approvals.ticket-view.reporter", defaultMessage: "Người tạo", description: "Nhãn người tạo ticket" },
  status: { id: "work.approvals.ticket-view.status", defaultMessage: "Trạng thái", description: "Nhãn trạng thái ticket" },
  monitor: { id: "work.approvals.ticket-view.monitor", defaultMessage: "Monitor", description: "Nhãn tài khoản Monitor đã gắn cho ticket" },
  setLabel: { id: "work.approvals.ticket-view.set-label", defaultMessage: "Các ticket", description: "Nhãn dòng tóm tắt tập ticket của phiếu gom nhiều ticket" },
  description: { id: "work.approvals.ticket-view.description", defaultMessage: "Mô tả", description: "Nhãn mô tả ticket Jira (bản chụp lúc tạo phiếu)" },
  descriptionMore: { id: "work.approvals.ticket-view.description-more", defaultMessage: "Xem thêm", description: "Nút mở rộng mô tả ticket đang bị thu gọn" },
  descriptionLess: { id: "work.approvals.ticket-view.description-less", defaultMessage: "Thu gọn", description: "Nút thu gọn mô tả ticket đang mở rộng" },
  captured: { id: "work.approvals.ticket-view.captured", defaultMessage: "Dữ liệu ticket ghi nhận lúc {time}", description: "Thời điểm hệ thống ghi nhận dữ liệu ticket vào phiếu; {time} = dd/mm/yyyy · hh:mm giờ địa phương" },
  capturedHint: { id: "work.approvals.ticket-view.captured-hint", defaultMessage: "Bản chụp lúc tạo phiếu, có thể đã đổi trên Jira", description: "Chú thích: dữ liệu ticket là bản chụp, Jira có thể đã đổi" },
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

/** Mô tả dài (không đo layout, để test được trong jsdom — AD-15): hơn 5 dòng chữ hoặc hơn 350 ký tự. */
const DESC_MAX_LINES = 5;
const DESC_MAX_CHARS = 350;

/** Mô tả ticket: chữ thô (React tự escape, không HTML/wiki markup), giữ xuống dòng, thu gọn khi dài (R-9). */
function DescriptionRow({ text }: { text: string }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  const long = text.length > DESC_MAX_CHARS || text.split(/\r\n|\r|\n/).length > DESC_MAX_LINES;
  return (
    <div className="flex flex-col gap-0.5 sm:flex-row sm:gap-2">
      <dt className="shrink-0 font-medium text-muted sm:w-28">{t(MSG.description)}</dt>
      <dd className="min-w-0 text-ink">
        <div
          id={id}
          data-testid="ticket-description"
          data-i18n="user-content"
          className={cn("whitespace-pre-wrap break-words", long && !open && "line-clamp-5")}
        >
          {text}
        </div>
        {long && (
          <button
            type="button"
            aria-expanded={open}
            aria-controls={id}
            onClick={() => setOpen((v) => !v)}
            className="mt-1 rounded text-xs text-accent hover:underline focus:outline-none focus-visible:ring-2 focus-visible:ring-accent"
          >
            {t(open ? MSG.descriptionLess : MSG.descriptionMore)}
          </button>
        )}
      </dd>
    </div>
  );
}

export function TicketViewPanel({ approval }: { approval: Approval }) {
  const view = ticketViewOf(approval);
  if (!view) return null;
  const isSet = view.issue_keys.length > 0;
  const captured = view.captured_at ? fmtConversationTime(view.captured_at) : null;
  return (
    <section data-testid="ticket-view" className="rounded-xl border border-line bg-card-2 px-4 py-3">
      <h3 className="mb-2 text-sm font-semibold text-ink">{t(MSG.heading)}</h3>
      <dl className="flex flex-col gap-2 text-sm leading-6">
        {/* Phiếu gom nhiều ticket (R-3): một dòng tóm tắt; danh sách đầy đủ ở "Nếu duyệt, hệ thống sẽ". */}
        {isSet && <Row label={t(MSG.setLabel)} value={ticketSetLine(view.issue_keys)} />}
        {(!isSet || view.title) && <Row label={t(MSG.title)} value={view.title} />}
        {(!isSet || view.priority) && <Row label={t(MSG.priority)} value={view.priority} />}
        {(!isSet || view.reporter) && <Row label={t(MSG.reporter)} value={view.reporter} />}
        {(!isSet || view.status) && <Row label={t(MSG.status)} value={view.status} />}
        {(!isSet || view.issue_key) && <Row label={t(MSG.key)} value={view.issue_key} />}
        {view.monitor && <Row label={t(MSG.monitor)} value={view.monitor} />}
        {view.description && <DescriptionRow text={view.description} />}
      </dl>
      {captured && captured !== "—" && (
        <p className="mt-2 text-xs text-muted" data-testid="ticket-captured">
          {t(MSG.captured, { time: captured })}
          <span className="block">{t(MSG.capturedHint)}</span>
        </p>
      )}
    </section>
  );
}
