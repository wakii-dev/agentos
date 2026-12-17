/**
 * Đọc khối chỉ-đọc `payload.mail_view` của phiếu duyệt GỬI THƯ (spec approval-mail-card R-2, và
 * approval-mail-row-reject-note R-1/R-2). Chỉ bước duyệt của `wf_mail_send` khai khối này; phiếu
 * khác không có ⇒ `mailViewOf` trả `null` và mọi chỗ dùng nó thoát ngay (phiếu khác hiển thị y như cũ).
 *
 * Mẫu: `lib/approvalTicketView.ts`. Đọc qua `approval.payload.mail_view` (chữ ký chỉ mục của
 * `ApprovalPayload`), nên KHÔNG đụng `lib/approvalsApi.ts`.
 */
import { isPlainObject, type Approval } from "@/lib/approvalsApi";
import { defineMessages, t } from "@/lib/i18n";

/** Nhãn hai dòng của phiếu thư trên danh sách (`ApprovalMailLines`) và `aria-label` nút mở phiếu. */
export const MAIL_LINE_MSG = defineMessages({
  subject: { id: "work.approvals.mail-lines.subject", defaultMessage: "Tiêu đề", description: "Nhãn dòng tiêu đề thư trên dòng phiếu gửi thư ở danh sách; theo sau là dấu hai chấm" },
  to: { id: "work.approvals.mail-lines.to", defaultMessage: "To", description: "Nhãn dòng người nhận thư trên dòng phiếu gửi thư ở danh sách; theo sau là dấu hai chấm" },
  missing: { id: "work.approvals.mail-lines.missing", defaultMessage: "chưa có", description: "Giá trị thư còn thiếu (người nhận / tiêu đề) trên dòng phiếu gửi thư" },
});

/** Giới hạn phòng thủ số địa chỉ / tệp đọc từ payload. */
const LIST_MAX = 50;

/** Cùng dạng `ISSUE_KEY_RE` của server (`approval_ticket.py`): khớp TOÀN BỘ chuỗi. */
const TICKET_KEY_RE = /^[A-Za-z][A-Za-z0-9_]*-[0-9]+$/;

/** Thông tin thư sẽ gửi (đã chuẩn hoá để vẽ): tệp chỉ còn TÊN, không còn đường dẫn lưu trữ. */
export interface MailView {
  to: string[];
  cc: string[];
  subject: string | null;
  /** Tên tệp (phần cuối đường dẫn), theo thứ tự payload. */
  attachments: string[];
  /** Mã ticket của thư (`mail.correlation_id`); vắng hoặc không đúng dạng mã ⇒ `null`. */
  ticketKey: string | null;
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

/** Mã ticket: chỉ nhận chuỗi khớp toàn bộ dạng mã (`TADS-68989`); sai dạng ⇒ `null`. */
function ticketKeyOf(raw: unknown): string | null {
  const value = text(raw);
  return value !== null && TICKET_KEY_RE.test(value) ? value : null;
}

/** Địa chỉ: mảng chuỗi, hoặc một chuỗi (tách theo , ; xuống dòng); bỏ rỗng, bỏ trùng, tối đa 50. */
function addressesOf(raw: unknown): string[] {
  const items = Array.isArray(raw) ? raw : typeof raw === "string" ? raw.split(/[,;\n]/) : [];
  const out: string[] = [];
  for (const item of items) {
    const value = text(item);
    if (value !== null && !out.includes(value)) out.push(value);
    if (out.length >= LIST_MAX) break;
  }
  return out;
}

/** Tên tệp từ một tham chiếu (`minio://bucket/a/b/Test.xlsx?x=1` ⇒ `Test.xlsx`); không tách được ⇒ nguyên chuỗi. */
export function attachmentNameOf(ref: string): string {
  const clean = ref.trim().split(/[?#]/)[0] ?? "";
  const last = clean.split(/[\\/]/).filter((part) => part !== "").pop() ?? "";
  if (last === "") return ref.trim();
  try {
    return decodeURIComponent(last);
  } catch {
    return last; // %xx hỏng: giữ nguyên, không ném lỗi
  }
}

/** Tệp: mảng (chuỗi, hoặc `{filename|name|ref}`) hoặc một chuỗi ⇒ danh sách TÊN. */
function attachmentNamesOf(raw: unknown): string[] {
  const items = Array.isArray(raw) ? raw : typeof raw === "string" ? [raw] : [];
  const out: string[] = [];
  for (const item of items) {
    const ref = isPlainObject(item) ? text(item.filename) ?? text(item.name) ?? text(item.ref) : text(item);
    if (ref !== null) out.push(attachmentNameOf(ref));
    if (out.length >= LIST_MAX) break;
  }
  return out;
}

/**
 * Đọc `payload.mail_view` phòng thủ: không phải object ⇒ `null`; vừa không có người nhận vừa không
 * có tiêu đề ⇒ `null` (không dựng khối rỗng). Khoá sai kiểu bị bỏ, không ném lỗi.
 */
export function mailViewOf(approval: Approval | null | undefined): MailView | null {
  const raw = approval?.payload?.mail_view;
  if (!isPlainObject(raw)) return null;
  const view: MailView = {
    to: addressesOf(raw.to),
    cc: addressesOf(raw.cc),
    subject: text(raw.subject),
    attachments: attachmentNamesOf(raw.attachments),
    ticketKey: ticketKeyOf(raw.ticket_key),
  };
  return view.to.length > 0 || view.subject !== null ? view : null;
}

/**
 * Chữ đọc màn hình của nút mở một phiếu thư: tiêu đề phiếu, tiêu đề thư, người nhận — để các phiếu
 * thư của cùng một ticket không trùng tên. Thiếu phần nào bỏ phần đó.
 */
export function mailOpenTitleOf(view: MailView, title: string): string {
  const parts = [
    title,
    view.subject !== null ? `${t(MAIL_LINE_MSG.subject)}: ${view.subject}` : null,
    view.to.length > 0 ? `${t(MAIL_LINE_MSG.to)}: ${view.to.join(", ")}` : null,
  ];
  return parts.filter((part) => part !== null).join(" — ");
}

/**
 * Tiêu đề phiếu thư: có mã ticket ⇒ `[MÃ] - tiêu đề` (mẫu tiêu đề phiếu AMS); không có mã ⇒ tiêu đề
 * nguyên. Tiêu đề đã chứa mã (không phân biệt hoa thường) thì không ghép lần hai.
 */
export function mailTitleOf(view: MailView | null | undefined, title: string): string {
  const key = view?.ticketKey;
  if (!key || title.toLowerCase().includes(key.toLowerCase())) return title;
  return `[${key}] - ${title}`;
}
