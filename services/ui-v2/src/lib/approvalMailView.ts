/**
 * Đọc khối chỉ-đọc `payload.mail_view` của phiếu duyệt GỬI THƯ (spec approval-mail-card R-2).
 * Chỉ bước duyệt của `wf_mail_send` khai khối này; phiếu khác không có ⇒ `mailViewOf` trả `null`
 * và mọi chỗ dùng nó thoát ngay (phiếu khác hiển thị y như cũ, R-6).
 *
 * Mẫu: `lib/approvalTicketView.ts`. Đọc qua `approval.payload.mail_view` (chữ ký chỉ mục của
 * `ApprovalPayload`), nên KHÔNG đụng `lib/approvalsApi.ts`.
 */
import { isPlainObject, type Approval } from "@/lib/approvalsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  lineTo: { id: "work.approvals.mail-view.line-to", defaultMessage: "Tới {to}", description: "Dòng phụ của phiếu gửi thư trên danh sách; {to} = các địa chỉ nhận cách nhau dấu phẩy" },
});

/** Giới hạn phòng thủ số địa chỉ / tệp đọc từ payload. */
const LIST_MAX = 50;

/** Thông tin thư sẽ gửi (đã chuẩn hoá để vẽ): tệp chỉ còn TÊN, không còn đường dẫn lưu trữ. */
export interface MailView {
  to: string[];
  cc: string[];
  subject: string | null;
  /** Tên tệp (phần cuối đường dẫn), theo thứ tự payload. */
  attachments: string[];
  /** Ghi chú của quy trình gọi; giữ xuống dòng, đã trim hai đầu. */
  note: string | null;
}

function text(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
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
    note: text(raw.note),
  };
  return view.to.length > 0 || view.subject !== null ? view : null;
}

/** Dòng phụ của danh sách: "Tới a, b · tiêu đề" (thiếu phần nào bỏ phần đó); không có gì ⇒ `null`. */
export function mailLineOf(view: MailView | null | undefined): string | null {
  if (!view) return null;
  const parts = [view.to.length > 0 ? t(MSG.lineTo, { to: view.to.join(", ") }) : null, view.subject];
  return parts.filter(Boolean).join(" · ") || null;
}
