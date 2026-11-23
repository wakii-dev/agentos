/**
 * Đọc khối chỉ-đọc `payload.ticket_view` của phiếu duyệt (spec ams-w1-02-approval-ticket-view).
 * Tách khỏi `approvalsApi.ts` để giữ ngân sách kích thước file.
 */
import { isPlainObject, type Approval } from "@/lib/approvalsApi";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  setSummary: { id: "work.approvals.ticket-set.summary", defaultMessage: "{count, plural, other {{count} ticket}}: {keys}", description: "Tóm tắt tập ticket của phiếu gom nhiều ticket (≤3 mã); {count} = số ticket, {keys} = các mã cách nhau dấu phẩy" },
  setSummaryMore: { id: "work.approvals.ticket-set.summary-more", defaultMessage: "{count, plural, other {{count} ticket}}: {keys} và {more} ticket khác", description: "Tóm tắt tập ticket khi hơn 3 mã; {keys} = 3 mã đầu, {more} = số ticket còn lại" },
});

/** Số mã hiện trong dòng tóm tắt tập; danh sách đầy đủ nằm ở "Nếu duyệt, hệ thống sẽ". */
const SET_LINE_MAX_KEYS = 3;
/** Giới hạn phòng thủ số mã đọc từ payload. */
const ISSUE_KEYS_MAX = 200;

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
  /** Tập mã ticket của phiếu gom nhiều ticket (ams-approval-card-ticket-info R-3); rỗng ⇒ phiếu một ticket. */
  issue_keys: string[];
  /** Mô tả ticket lúc tạo phiếu (R-9), chữ thô, đã trim hai đầu; vắng ⇒ null. */
  description?: string | null;
  /** Thời điểm hệ thống ghi nhận dữ liệu ticket (ISO-8601, server đặt, R-9); sai/vắng ⇒ null. */
  captured_at?: string | null;
}

/** Một giá trị ticket đã có mặt: string khác rỗng (sau trim). Dùng để quyết "chưa có". */
export function ticketFieldValue(value: unknown): string | null {
  return typeof value === "string" && value.trim() !== "" ? value.trim() : null;
}

/** `issue_keys` phòng thủ: chỉ nhận mảng chuỗi khác rỗng sau trim, bỏ trùng, tối đa 200; sai kiểu ⇒ []. */
function issueKeysOf(raw: unknown): string[] {
  if (!Array.isArray(raw)) return [];
  const out: string[] = [];
  for (const item of raw) {
    const key = ticketFieldValue(item);
    if (key !== null && !out.includes(key)) out.push(key);
    if (out.length >= ISSUE_KEYS_MAX) break;
  }
  return out;
}

/** `captured_at` chỉ nhận chuỗi parse được thành thời điểm hợp lệ. */
function capturedAtOf(raw: unknown): string | null {
  const s = ticketFieldValue(raw);
  return s !== null && !Number.isNaN(Date.parse(s)) ? s : null;
}

/** Tóm tắt tập ticket ("N ticket: A, B, C" / "… và M ticket khác"); dùng chung danh sách và khối chi tiết. */
export function ticketSetLine(keys: readonly string[]): string {
  const shown = keys.slice(0, SET_LINE_MAX_KEYS).join(", ");
  const more = keys.length - SET_LINE_MAX_KEYS;
  return more > 0
    ? t(MSG.setSummaryMore, { count: keys.length, keys: shown, more })
    : t(MSG.setSummary, { count: keys.length, keys: shown });
}

/**
 * Dòng ticket của danh sách phiếu: tập ⇒ tóm tắt tập; một ticket đủ tiêu đề ⇒ "ưu tiên · mã · tiêu đề"
 * (như cũ); thiếu tiêu đề ⇒ "ưu tiên · mã" hoặc chỉ mã (OQ-2); không có gì ⇒ null.
 */
export function ticketLineOf(view: TicketView | null | undefined): string | null {
  if (!view) return null;
  if (view.issue_keys.length > 0) return ticketSetLine(view.issue_keys);
  const parts = view.title
    ? [view.priority, view.issue_key, view.title]
    : [view.priority, view.issue_key];
  return parts.filter(Boolean).join(" · ") || null;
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
    issue_keys: issueKeysOf(raw.issue_keys),
    description: ticketFieldValue(raw.description),
    captured_at: capturedAtOf(raw.captured_at),
  };
  // Epic để GĐ-2 (OQ-5): chưa đọc, chưa hiện — không tính vào "có gì để xem".
  // captured_at không tính: khối chỉ có dấu thời gian vẫn ẩn (R-9).
  const { captured_at: _capturedAt, issue_keys: keys, ...rest } = view;
  void _capturedAt;
  const hasAny = keys.length > 0 || Object.values(rest).some((v) => v !== null);
  return hasAny ? view : null;
}
