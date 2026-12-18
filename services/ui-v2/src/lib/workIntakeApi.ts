/**
 * Typed API cho "Đăng ký Oshin số" (spec work-intake R-20, T-14). Mọi request qua `lib/http.ts::call`
 * (rules P4 — cấm raw fetch); route backend không có tiền tố `/api` (P3.3), `call()` tự thêm base BFF.
 * Khuôn: `feedbackApi.ts` (client) + `components/feedback/useFeedbackSettings.ts` (một object query key).
 * Không có `useQuery` ở đây — component tự gọi qua TanStack Query với `WORK_INTAKE_KEYS`.
 *
 * Lỗi: `{"detail": {"error": CODE, "detail": "<câu tiếng Việt>"}}` (cùng phong bì với feedback) ⇒ hiển thị
 * bằng `formatApiError`; mã máy (vd `WORK_INTAKE_STALE_REVISION` ⇒ HYDRATE rồi gửi lại) đọc bằng
 * `workIntakeErrorCode`.
 */
import { BASE, call, qs } from "@/lib/http";
import { feedbackErrorCode } from "@/lib/feedbackApi";
import { datedExportFilename, type ExportFile } from "@/lib/fileDownload";
import type {
  DuplicateCheck, TeachBrief, WorkIntake, WorkIntakeAnswer, WorkIntakeAskResult, WorkIntakeAttachmentInput,
  WorkIntakeAttachmentsResult, WorkIntakeRevisionResult, WorkIntakeCreate, WorkIntakeDetail, WorkIntakeDuplicateAckPost, WorkIntakeReplyResult,
  WorkIntakeExamples, WorkIntakeExportParams, WorkIntakeManageFilters, WorkIntakePage, WorkIntakePatch,
  WorkIntakeSettings, WorkIntakeSixClearFieldId, WorkIntakeSixClearResult, WorkIntakeStatus, WorkIntakeStoryPut,
  WorkIntakeWorkplaceMode,
} from "@/lib/workIntakeTypes";

/**
 * Khoá query DUY NHẤT của work-intake (mẫu `FEEDBACK_KEYS`). Bộ lọc nằm trong khoá ⇒ đổi lọc tải lại từ
 * trang đầu; mọi khoá bắt đầu bằng `all` ⇒ `invalidateQueries({queryKey: WORK_INTAKE_KEYS.all})` làm mới hết.
 */
export const WORK_INTAKE_KEYS = {
  all: ["work-intake"] as const,
  settings: ["work-intake", "settings"] as const,
  examples: (mode: WorkIntakeWorkplaceMode) => ["work-intake", "examples", mode] as const,
  mine: (filters: { status?: WorkIntakeStatus }) => ["work-intake", "mine", filters] as const,
  manage: (filters: WorkIntakeManageFilters) => ["work-intake", "manage", filters] as const,
  detail: (intakeId: string) => ["work-intake", "detail", intakeId] as const,
  teachBrief: (intakeId: string) => ["work-intake", "teach-brief", intakeId] as const,
};

const one = (intakeId: string): string => `/work-intake/${encodeURIComponent(intakeId)}`;

/** Multipart `POST /work-intake/{id}/attachments`: `files` lặp lại, `role`, `step_key?`, `source_link?`. */
export function buildAttachmentForm(input: WorkIntakeAttachmentInput): FormData {
  const form = new FormData();
  for (const file of input.files) form.append("files", file, file.name);
  form.append("role", input.role);
  if (input.step_key) form.append("step_key", input.step_key);
  if (input.source_link) form.append("source_link", input.source_link);
  return form;
}

/** Mã lỗi máy đọc (`detail.error`); cùng phong bì lỗi với feedback nên dùng lại đúng một bộ đọc. */
export const workIntakeErrorCode = feedbackErrorCode;

function managedQuery(filters: WorkIntakeManageFilters): Record<string, unknown> {
  const { status, lane, tenant_id, workplace_mode, workplace_chain, assignee, dup, q } = filters;
  return { status, lane, tenant_id, workplace_mode, workplace_chain, assignee, dup, q };
}

/** Tệp mẫu không đọc được nguyên byte (server trả JSON đã parse) — người gọi hiện câu kèm tên tệp. */
export class WorkIntakeSampleBytesError extends Error {
  constructor(readonly fileName: string) {
    super(`work-intake sample not readable as bytes: ${fileName}`);
    this.name = "WorkIntakeSampleBytesError";
  }
}

export const workIntakeApi = {
  /** Trần tệp, vốn từ, 15 ô 6 RÕ (chế độ bắt buộc + làn), ngưỡng trùng, bảng chuyển trạng thái. */
  settings(): Promise<WorkIntakeSettings> {
    return call("/work-intake/settings");
  },

  /** 10 ví dụ seed theo chế độ (AD-17), trả nguyên như lưu. */
  examples(mode: WorkIntakeWorkplaceMode): Promise<WorkIntakeExamples> {
    return call(`/work-intake/examples${qs({ mode })}`);
  },

  /** Tạo nháp ⇒ 201 `WorkIntake` (`draft`, chưa có mã). */
  createDraft(body: WorkIntakeCreate): Promise<WorkIntake> {
    return call("/work-intake", { method: "POST", body });
  },

  /** Chi tiết lồng; không đọc được theo luật `_load` ⇒ 404. */
  get(intakeId: string): Promise<WorkIntakeDetail> {
    return call(one(intakeId));
  },

  /**
   * Lưu lời kể (+ `title`, + `workplace_mode` khi đổi chế độ sau khi đã có nháp, D4); lệch revision ⇒ 409
   * `WORK_INTAKE_STALE_REVISION`.
   */
  putStory(intakeId: string, body: WorkIntakeStoryPut, expectedRevision: number): Promise<WorkIntake> {
    return call(`${one(intakeId)}/story`, { method: "PUT", body: { ...body, expected_revision: expectedRevision } });
  },

  /** Tải tệp theo bước (FormData từ `buildAttachmentForm`) ⇒ 201 `{attachments, revision}` (D34: tệp tăng revision). */
  uploadFiles(intakeId: string, form: FormData): Promise<WorkIntakeAttachmentsResult> {
    return call(`${one(intakeId)}/attachments`, { method: "POST", body: form });
  },

  /** Bỏ tệp (trước submit hoặc khi `need_info`) ⇒ 200 `{revision}` (D34). */
  removeFile(intakeId: string, attachmentId: string): Promise<WorkIntakeRevisionResult> {
    return call(`${one(intakeId)}/attachments/${encodeURIComponent(attachmentId)}`, { method: "DELETE" });
  },

  /** "Gửi cho Oshin số": draft→asking, kiểm trùng, dựng câu hỏi. */
  ask(intakeId: string, expectedRevision: number): Promise<WorkIntakeAskResult> {
    return call(`${one(intakeId)}/ask`, { method: "POST", body: { expected_revision: expectedRevision } });
  },

  putAnswers(
    intakeId: string,
    body: { answers: WorkIntakeAnswer[]; missing_file_notes?: Record<string, string> | null; expected_revision: number },
  ): Promise<WorkIntake> {
    return call(`${one(intakeId)}/answers`, { method: "PUT", body });
  },

  /** Ô 6 RÕ sửa tay (`null` bỏ sửa) — đường `/six-clear` (G4), trả `{six_ro, revision}` (D5). */
  putSixRo(
    intakeId: string,
    overrides: Partial<Record<WorkIntakeSixClearFieldId, string | null>>,
    expectedRevision: number,
  ): Promise<WorkIntakeSixClearResult> {
    return call(`${one(intakeId)}/six-clear`, { method: "PUT", body: { overrides, expected_revision: expectedRevision } });
  },

  /** Kiểm trùng lại (chỉ endpoint này có hạn mức ⇒ 429). Body rỗng `{}`. */
  duplicateCheck(intakeId: string): Promise<DuplicateCheck> {
    return call(`${one(intakeId)}/duplicate-check`, { method: "POST", body: {} });
  },

  duplicateAck(intakeId: string, body: WorkIntakeDuplicateAckPost): Promise<WorkIntake> {
    return call(`${one(intakeId)}/duplicate-ack`, { method: "POST", body });
  },

  /** "Tôi xác nhận phiếu 6 RÕ" ⇒ cấp mã OS-xxxx; thiếu mục ⇒ 422, chưa trả lời thẻ trùng ⇒ 409. */
  submit(intakeId: string, expectedRevision: number): Promise<WorkIntake> {
    return call(`${one(intakeId)}/submit`, { method: "POST", body: { expected_revision: expectedRevision } });
  },

  withdraw(intakeId: string, reason?: string): Promise<WorkIntake> {
    return call(`${one(intakeId)}/withdraw`, { method: "POST", body: reason ? { reason } : {} });
  },

  /** Trả lời / lời nhắn (D5: kèm revision mới). */
  reply(intakeId: string, body: string): Promise<WorkIntakeReplyResult> {
    return call(`${one(intakeId)}/replies`, { method: "POST", body: { body } });
  },

  listMine(params: { status?: WorkIntakeStatus; cursor?: string | null; limit?: number } = {}): Promise<WorkIntakePage> {
    return call(`/work-intake/mine${qs({ status: params.status, cursor: params.cursor, limit: params.limit })}`);
  },

  listManage(params: WorkIntakeManageFilters & { cursor?: string | null; limit?: number } = {}): Promise<WorkIntakePage> {
    return call(`/work-intake/manage${qs({ ...managedQuery(params), cursor: params.cursor, limit: params.limit })}`);
  },

  /** Team xử lý: trạng thái / lane / lời nhắn / người phụ trách ⇒ `WorkIntake`. Bước sai ⇒ 409. */
  patch(intakeId: string, body: WorkIntakePatch): Promise<WorkIntake> {
    return call(one(intakeId), { method: "PATCH", body });
  },

  /**
   * Xuất theo bộ lọc màn quản lý (mặc định xlsx). >5000 dòng ⇒ 422 kèm tổng. `call()` trả `Blob` cho tệp nhị
   * phân, object cho `json` ⇒ gói lại thành `Blob` để mọi định dạng đi chung `saveExportFile`.
   */
  async exportFile(params: WorkIntakeExportParams = {}): Promise<ExportFile> {
    const { format = "xlsx", ...filters } = params;
    const res = await call<unknown>(`/work-intake/export${qs({ format, ...managedQuery(filters) })}`);
    const blob = res instanceof Blob ? res : new Blob([JSON.stringify(res)], { type: "application/json" });
    return { blob, filename: datedExportFilename("work-intake", format) };
  },

  teachBrief(intakeId: string): Promise<TeachBrief> {
    return call(`${one(intakeId)}/teach-brief`);
  },

  teachLink(intakeId: string, sessionId: string): Promise<WorkIntake> {
    return call(`${one(intakeId)}/teach-link`, { method: "POST", body: { session_id: sessionId } });
  },

  /**
   * Nội dung một tệp của phiếu thành `File` (cầu nối Dạy việc gắn lại tệp mẫu vào phiên dạy, P4). Cùng đường
   * `GET /{id}/attachments/{att}` (luật đọc `_load`, 307 tới URL ký sẵn); `call()` trả `Blob` cho tệp nhị phân.
   * Tệp mẫu phải đi NGUYÊN BYTE: `call()` đọc `application/json` thành object, chép lại bằng `JSON.stringify` là
   * đổi byte (khoảng trắng, thứ tự, số) ⇒ ném lỗi nhìn thấy thay vì gửi bản khác (G0 inv. 4).
   */
  async attachmentFile(intakeId: string, attachmentId: string, fileName: string): Promise<File> {
    const res = await call<unknown>(`${one(intakeId)}/attachments/${encodeURIComponent(attachmentId)}`);
    if (!(res instanceof Blob)) throw new WorkIntakeSampleBytesError(fileName);
    return new File([res], fileName, { type: res.type });
  },

  /** URL tải tệp cho `<a href>` (BFF gắn phiên; core trả 307 tới URL ký sẵn). Không gọi `call()`. */
  attachmentUrl(intakeId: string, attachmentId: string): string {
    return `${BASE}${one(intakeId)}/attachments/${encodeURIComponent(attachmentId)}`;
  },
};
