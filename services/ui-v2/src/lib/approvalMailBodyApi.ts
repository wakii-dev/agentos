/**
 * Đọc NỘI DUNG THƯ của phiếu duyệt gửi thư (spec approval-mail-row-reject-note R-9, R-10):
 * `GET /approvals/{id}/mail-body` → `{html}`. Server kiểm quyền như khi quyết định phiếu (403), chỉ
 * trả thư của chính phiếu đó (404 cho phiếu không phải phiếu thư, tệp không thuộc lượt chạy, quá cỡ
 * hoặc mất — không lộ đường dẫn), và 409 khi phiếu không còn đọc được. Mỗi lần đọc server ghi nhật ký
 * `approval.mail_body_viewed` (chỉ mã phiếu).
 *
 * Tách khỏi `approvalsApi.ts` (đã đủ budget 500 dòng). Cùng quy ước: route đăng ký thẳng trên API app,
 * không prefix `/api`. HTML trả về là CHƯA tin cậy — chỉ được vẽ sau `sanitizePreviewHtml`.
 */
import { ApiError, call, isPermissionDenied, noPermissionMessage } from "@/lib/http";
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  noRead: { id: "work.approvals.mail-body.error-no-read", defaultMessage: "Bạn không có quyền đọc nội dung mail của phiếu này.", description: "Lỗi 403 khi đọc nội dung mail của phiếu duyệt gửi thư" },
  notFound: { id: "work.approvals.mail-body.error-not-found", defaultMessage: "Không đọc được nội dung mail của phiếu này — tệp thư không còn hoặc quá lớn để xem trên phiếu.", description: "Lỗi 404 khi đọc nội dung mail (không nêu đường dẫn tệp)" },
  notPending: { id: "work.approvals.mail-body.error-not-pending", defaultMessage: "Phiếu này không còn chờ duyệt nên không đọc được nội dung mail.", description: "Lỗi 409 khi đọc nội dung mail của phiếu không còn chờ" },
  retry: { id: "work.approvals.mail-body.error-retry", defaultMessage: "Không tải được nội dung mail — vui lòng thử lại.", description: "Lỗi chung khi tải nội dung mail của phiếu duyệt (thao tác ĐỌC, chưa ghi gì)" },
});

/** Thân trả về của `GET /approvals/{id}/mail-body`. */
export interface MailBody {
  html: string;
}

export const approvalMailBodyApi = {
  /** `GET /approvals/{id}/mail-body` — thân sai hình dạng (không có chuỗi `html`) ⇒ ném lỗi, không đoán. */
  async get(approvalId: string, signal?: AbortSignal): Promise<MailBody> {
    const body = await call<unknown>(`/approvals/${encodeURIComponent(approvalId)}/mail-body`, { signal });
    const html = (body as { html?: unknown } | null)?.html;
    if (typeof html !== "string") throw new Error("mail-body: unexpected response shape");
    return { html };
  },
};

/** Câu lỗi đọc được cho người duyệt; FE tự viết (không đưa lời server vào) vì 404 phải không lộ gì thêm. */
export function mailBodyErrorMessage(error: unknown): string {
  if (isPermissionDenied(error)) return noPermissionMessage();
  if (error instanceof ApiError) {
    if (error.status === 403) return t(MSG.noRead);
    if (error.status === 404) return t(MSG.notFound);
    if (error.status === 409) return t(MSG.notPending);
  }
  return t(MSG.retry);
}
