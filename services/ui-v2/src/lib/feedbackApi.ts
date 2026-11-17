/**
 * Typed API cho "Báo lỗi & góp ý" (spec platform-feedback T-7). Mọi request qua `lib/http.ts::call`
 * (rules P4 — cấm raw fetch); route backend không có tiền tố `/api` (P3.3), `call()` tự thêm base BFF.
 * Không có `useQuery` ở đây — component tự gọi qua TanStack Query.
 *
 * Lỗi: `{"detail": {"error": CODE, "detail": "<câu tiếng Việt>"}}` (như `/uploads`) ⇒ hiển thị bằng
 * `formatApiError` dùng chung (đọc `detail.detail`); mã máy đọc bằng `feedbackErrorCode`.
 */
import { ApiError, BASE, call, qs } from "@/lib/http";
import { datedExportFilename, type ExportFile } from "@/lib/fileDownload";
import type {
  Feedback, FeedbackCreateInput, FeedbackDetail, FeedbackEvent, FeedbackExportParams, FeedbackListFilters,
  FeedbackPage, FeedbackSettings, FeedbackTriagePatch,
} from "@/lib/feedbackTypes";

const one = (feedbackId: string): string => `/feedback/${encodeURIComponent(feedbackId)}`;

/** Multipart `POST /feedback`: `category`, `severity`, `description`, `context` (chuỗi JSON), `files` lặp lại. */
export function buildCreateForm(input: FeedbackCreateInput): FormData {
  const form = new FormData();
  form.append("category", input.category);
  form.append("severity", input.severity);
  form.append("description", input.description);
  if (input.context !== undefined) form.append("context", JSON.stringify(input.context));
  for (const file of input.files ?? []) form.append("files", file, file.name);
  return form;
}

/** Multipart `POST /feedback/{id}/replies`: `body`, `files` lặp lại. */
export function buildReplyForm(body: string, files: File[] = []): FormData {
  const form = new FormData();
  form.append("body", body);
  for (const file of files) form.append("files", file, file.name);
  return form;
}

/** Mã lỗi máy đọc (`detail.error`) của một lỗi API feedback; không phải lỗi API ⇒ `null`. */
export function feedbackErrorCode(error: unknown): string | null {
  if (!(error instanceof ApiError)) return null;
  try {
    const body = JSON.parse(error.body) as { detail?: { error?: unknown } };
    return typeof body.detail?.error === "string" ? body.detail.error : null;
  } catch {
    return null;
  }
}

export const feedbackApi = {
  /**
   * Cấu hình + giới hạn. Kill switch tắt ⇒ 404 `FEEDBACK_DISABLED` (widget ẩn). `noAuthRedirect`:
   * nút nổi không được tự đưa người dùng về /login — các request của trang đã lo việc đó.
   */
  settings(): Promise<FeedbackSettings> {
    return call("/feedback/settings", { noAuthRedirect: true });
  },

  /** Gửi báo cáo (FormData từ `buildCreateForm`) ⇒ 201 `Feedback` có mã `FB-xxxx`. */
  submit(form: FormData): Promise<Feedback> {
    return call("/feedback", { method: "POST", body: form });
  },

  /** Báo cáo của chính người gọi, mới nhất trước; phân trang bằng cursor. */
  listMine(params: { cursor?: string | null; limit?: number } = {}): Promise<FeedbackPage> {
    return call(`/feedback/mine${qs({ cursor: params.cursor, limit: params.limit })}`);
  },

  /**
   * Báo cáo của MẢNG mình (1c, R-21): người có `feedback.view_domain` thấy báo cáo của người cùng mảng, cùng
   * tenant — chỉ xem; có `feedback.view_all` (R-24) ⇒ mọi báo cáo mọi tenant. Không có quyền ⇒ 403; không lead
   * mảng nào ⇒ trang rỗng.
   */
  listDomain(params: FeedbackListFilters & { cursor?: string | null; limit?: number } = {}): Promise<FeedbackPage> {
    const { status, category, cursor, limit } = params;
    return call(`/feedback/domain${qs({ status, category, cursor, limit })}`);
  },

  /**
   * Hàng đợi của team AI (R-25): mọi báo cáo mọi tenant, lọc trạng thái/loại. Chỉ `feedback.triage` (khác ⇒ 403).
   */
  listTriage(params: FeedbackListFilters & { cursor?: string | null; limit?: number } = {}): Promise<FeedbackPage> {
    const { status, category, cursor, limit } = params;
    return call(`/feedback/triage${qs({ status, category, cursor, limit })}`);
  },

  /**
   * Xuất báo cáo cho team AI (1d, R-22/R-23): `xlsx` (sheet "Báo cáo" + "Tổng hợp") hoặc `csv`, cùng bộ lọc
   * với hàng đợi triage. Chỉ `feedback.triage`. Quá trần ⇒ 422 `FEEDBACK_EXPORT_TOO_LARGE` kèm số dòng khớp
   * trong `detail.detail` (fail-loud, không cắt bớt). Phản hồi nhị phân: `call()` trả `Blob`; lưu bằng
   * `saveExportFile` của `lib/fileDownload.ts` (đường tải duy nhất).
   */
  async exportFile(params: FeedbackExportParams = {}): Promise<ExportFile> {
    const { format = "xlsx", status, category, tenant_id } = params;
    const blob = await call<Blob>(`/feedback/export${qs({ format, status, category, tenant_id })}`);
    return { blob, filename: datedExportFilename("feedback", format) };
  },

  /** Chi tiết lồng `{feedback, events, attachments}`; không phải của mình (và không thuộc mảng mình lead) ⇒ 404. */
  get(feedbackId: string): Promise<FeedbackDetail> {
    return call(one(feedbackId));
  },

  /** Trả lời (FormData từ `buildReplyForm`) ⇒ 201 `FeedbackEvent`. Lúc `need_info` server tự chuyển về `triaging`. */
  reply(feedbackId: string, form: FormData): Promise<FeedbackEvent> {
    return call(`${one(feedbackId)}/replies`, { method: "POST", body: form });
  },

  /** Team AI xử lý (R-28): đổi trạng thái / lời nhắn công khai / mã việc ⇒ `Feedback`. Bước sai ⇒ 409. */
  update(feedbackId: string, patch: FeedbackTriagePatch): Promise<Feedback> {
    return call(one(feedbackId), { method: "PATCH", body: patch });
  },

  /**
   * URL tải tệp (cho `<a href>`): đi qua BFF (cookie phiên ⇒ BFF gắn Bearer), core trả 302 tới URL
   * ký sẵn (Content-Disposition: attachment) hoặc stream. Không gọi `call()` vì trình duyệt tự tải.
   */
  attachmentUrl(feedbackId: string, attachmentId: string): string {
    return `${BASE}${one(feedbackId)}/attachments/${encodeURIComponent(attachmentId)}`;
  },
};
