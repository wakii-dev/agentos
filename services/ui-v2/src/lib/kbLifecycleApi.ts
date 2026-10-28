/**
 * Typed API cho **vòng đời Văn bản & FAQ** (spec kb-doc-faq-lifecycle): thao tác vòng
 * đời văn bản, cảnh báo, chỉ số chất lượng, cấu hình vòng đời.
 *
 * Cùng quy ước với `lib/kbApi.ts` / `lib/kbFaqApi.ts`: mọi request qua `lib/http.ts`
 * (rules.md §3.7 — cấm raw fetch), route KB không prefix `/api` ở backend (rules.md
 * §5.6). Thao tác FAQ (Huỷ / Gỡ / vượt cổng / `row_version`) ở `lib/kbFaqApi.ts`.
 *
 * Mọi thao tác GHI mang `row_version` của hàng đang xem (D-12): thiếu ⇒ 422
 * `fields.row_version`, cũ ⇒ 409 `STALE_VERSION` — đọc bằng `staleVersionOf`.
 * Thông điệp lỗi: `faqErrorMessage` (cùng phong bì `{detail: {error, message_vi}}`).
 */
import { call, qs } from "@/lib/http";
import { faqErrorBody, faqErrorCode } from "@/lib/kbFaqApi";
import type {
  KbDocLinkUnreadable, KbDuplicateCheckInput, KbDuplicateCheckResult,
} from "@/lib/kbDocTypes";
import type {
  KbCancelReason, KbCancelReasonInput, KbCancelReasonList, KbCancelReasonPatch,
  KbDocumentDatesInput, KbDocumentDatesResult, KbDocumentReuploadResult,
  KbDocumentTransitionResult, KbFaqHistory, KbLifecycleSettingInput,
  KbLifecycleSettingKey, KbLifecycleSettingList, KbLifecycleSettingWritten, KbMyPermissions, KbOcrTextOriginal, KbOcrTextResult,
  KbQualityBreaches, KbQualityFacets,
  KbQualityDocumentPage, KbQualityFilters, KbQualityMetrics, KbQualityPeriod,
  KbQualityThreshold, KbQualityThresholdInput, KbQualityThresholdList, KbQualityThresholdPatch,
  KbReplacementConfirmResult, KbWarningCounts, KbWarningFilters, KbWarningList,
} from "@/lib/kbLifecycleTypes";

const doc = (documentId: number, tail: string): string =>
  `/kb/documents/${encodeURIComponent(String(documentId))}/${tail}`;

export const kbLifecycleApi = {
  // ── Văn bản: thao tác vòng đời (kb.admin + Cấp 1/Cấp 2 của phòng ban) ──────

  /**
   * UC11 — sửa ngày hiệu lực / hết hiệu lực. Văn bản đang tra cứu ⇒ chỉ Cấp 2 (403
   * `LEAD_ONLY`); dời ngày hiệu lực sang tương lai ⇒ về Chờ hiệu lực (`result.transition`).
   */
  editDates(documentId: number, input: KbDocumentDatesInput): Promise<KbDocumentDatesResult> {
    return call(doc(documentId, "dates"), { method: "PATCH", body: input });
  },

  /** UC5 / UC12 — gỡ văn bản (lý do bắt buộc); FAQ hoạt động gỡ theo `CASCADE_VB_GO`. */
  removeDocument(
    documentId: number, input: { reason: string; row_version: number },
  ): Promise<KbDocumentTransitionResult> {
    return call(doc(documentId, "remove"), { method: "POST", body: input });
  },

  /**
   * UC6 bước 1 — XEM TRƯỚC tải lại tệp: "Sẽ gỡ N FAQ, trong đó M FAQ thêm thủ công".
   * Không ghi gì, không cần tệp. Văn bản đang tra cứu ⇒ 409 `DOCUMENT_SERVING`.
   */
  previewReupload(documentId: number, rowVersion: number): Promise<KbDocumentReuploadResult> {
    const form = new FormData();
    form.append("row_version", String(rowVersion));
    form.append("confirm", "false");
    return call(doc(documentId, "reupload"), { method: "POST", body: form });
  },

  /**
   * UC6 bước 2 — xác nhận tải lại: FAQ hoạt động gỡ `CLEAR_TAI_LAI_FILE`, tệp mới xử lý
   * trên CÙNG văn bản; poll `kbApi.getJob(job_id)`. 503 `TEMPORAL_UNAVAILABLE` được báo
   * TRƯỚC khi gỡ bất cứ gì.
   */
  confirmReupload(
    documentId: number, rowVersion: number, file: File,
  ): Promise<KbDocumentReuploadResult> {
    const form = new FormData();
    form.append("row_version", String(rowVersion));
    form.append("confirm", "true");
    form.append("file", file);
    return call(doc(documentId, "reupload"), { method: "POST", body: form });
  },

  /**
   * UC8 — Cấp 2 xác nhận văn bản (mới) này thay `supersedes_id`. `result.outcome`:
   * `cut_over` (bản cũ → Bị thay thế ngay) · `deferred` (cắt khi bản mới bắt đầu tra
   * cứu) · `independent` (bản cũ đã kết thúc từ trước).
   */
  confirmReplacement(documentId: number, rowVersion: number): Promise<KbReplacementConfirmResult> {
    return call(doc(documentId, "replacement/confirm"), {
      method: "POST", body: { row_version: rowVersion },
    });
  },

  /** UC8 — Cấp 2 từ chối thay thế (lý do bắt buộc); bản cũ giữ nguyên. */
  rejectReplacement(
    documentId: number, input: { reason: string; row_version: number },
  ): Promise<KbDocumentTransitionResult> {
    return call(doc(documentId, "replacement/reject"), { method: "POST", body: input });
  },

  /**
   * UC3 — sửa chữ OCR (Markdown cả văn bản) trước khi duyệt; xử lý lại trên cùng văn
   * bản, vẫn ở Chờ duyệt OCR. Duyệt / từ chối OCR: `kbApi.reviewOcrDocument(..., {row_version})`.
   */
  editOcrText(documentId: number, input: { text: string; row_version: number }): Promise<KbOcrTextResult> {
    return call(doc(documentId, "ocr-text"), { method: "PATCH", body: input });
  },

  /**
   * UC3 — chữ OCR GỐC để mở ô sửa (KHÔNG dùng `/content`: đó là chữ đã che, lưu lại sẽ
   * ghi đè bản gốc ⇒ 422 `OCR_TEXT_REDACTED`). Chỉ Cấp 1/Cấp 2 (403 `ADMIN_READ_ONLY`…).
   */
  readOcrText(documentId: number): Promise<KbOcrTextOriginal> {
    return call(doc(documentId, "ocr-text"));
  },

  /** Lịch sử một FAQ: các phiên bản + nhật ký duyệt (ai, vai, bước, quyết định, lý do, lúc). */
  faqHistory(faqId: number): Promise<KbFaqHistory> {
    return call(`/kb/faq/${encodeURIComponent(String(faqId))}/history`);
  },

  /**
   * v2 R-31 — kiểm trùng TRƯỚC khi tải: cùng tệp (SHA-256) / cùng số hiệu, CHỈ trong phòng
   * ban sở hữu danh mục. Chỉ đọc; danh mục chưa có phòng ban ⇒ 422 `DEPARTMENT_REQUIRED`.
   */
  duplicateCheck(input: KbDuplicateCheckInput): Promise<KbDuplicateCheckResult> {
    return call(`/kb/documents/duplicate-check`, { method: "POST", body: input });
  },

  // ── Cảnh báo (kb.read) ──────────────────────────────────────────────────────

  /** Số đếm theo loại cảnh báo trong phòng ban của người xem (badge). */
  warningCounts(): Promise<KbWarningCounts> {
    return call(`/kb/warnings/counts`);
  },

  /** Danh sách cảnh báo; `kind` rỗng = mọi loại. Loại lạ ⇒ 422 (`allowed`). */
  listWarnings(filters: KbWarningFilters = {}): Promise<KbWarningList> {
    return call(`/kb/warnings${qs({
      kind: filters.kind?.length ? filters.kind.join(",") : undefined,
      department: filters.department,
    })}`);
  },

  // ── Chỉ số chất lượng M1–M9 (kb.read) ───────────────────────────────────────

  /** Phòng ban ngoài phạm vi người xem ⇒ 403 `FORBIDDEN_DEPARTMENT` (không phải "0 %"). */
  qualityMetrics(filters: KbQualityFilters = {}): Promise<KbQualityMetrics> {
    return call(`/kb/quality/metrics${qs({ ...filters })}`);
  },

  /** M8 (+ M9) theo văn bản, M8 xấu nhất trước, phân trang. */
  qualityDocuments(
    filters: KbQualityFilters & { min_decided?: number; limit?: number; offset?: number } = {},
  ): Promise<KbQualityDocumentPage> {
    return call(`/kb/quality/metrics/documents${qs({ ...filters })}`);
  },

  /** Ngưỡng §11.3 kiểm tại thời điểm gọi (chỉ đọc). */
  qualityBreaches(period: KbQualityPeriod = "week", today?: string): Promise<KbQualityBreaches> {
    return call(`/kb/quality/breaches${qs({ period, today })}`);
  },

  /** Giá trị ô lọc (model, prompt, loại nguồn, phòng ban) trong phạm vi người xem. */
  qualityFacets(): Promise<KbQualityFacets> {
    return call("/kb/quality/facets");
  },

  // ── Quyền của tôi (ADR-0097) ────────────────────────────────────────────────

  /**
   * Quyền KB của người đang xem (phòng ban × cấp), đọc từ token — CHỈ ĐỌC. AgentOS
   * không giữ dữ liệu phân quyền: muốn đổi thì nhờ quản trị SSO/IAM/Keycloak.
   */
  myPermissions(): Promise<KbMyPermissions> {
    return call("/kb/me/permissions");
  },

  // ── Cấu hình vòng đời (kb.admin) ────────────────────────────────────────────

  listCancelReasons(includeArchived = false): Promise<KbCancelReasonList> {
    return call(`/kb/admin/cancel-reasons${qs({ include_archived: includeArchived })}`);
  },

  /** Mã riêng — hoặc ghi đè mặc định dùng chung cùng `code` (`status: archived` = tắt). */
  upsertCancelReason(input: KbCancelReasonInput): Promise<KbCancelReason> {
    return call(`/kb/admin/cancel-reasons`, { method: "POST", body: input });
  },

  /** Hàng dùng chung ⇒ 409 `ROW_IS_SHARED`; `code` không sửa được. */
  patchCancelReason(reasonId: number, body: KbCancelReasonPatch): Promise<KbCancelReason> {
    return call(`/kb/admin/cancel-reasons/${encodeURIComponent(String(reasonId))}`, {
      method: "PATCH", body,
    });
  },

  listQualityThresholds(includeArchived = false): Promise<KbQualityThresholdList> {
    return call(`/kb/admin/quality-thresholds${qs({ include_archived: includeArchived })}`);
  },

  upsertQualityThreshold(input: KbQualityThresholdInput): Promise<KbQualityThreshold> {
    return call(`/kb/admin/quality-thresholds`, { method: "POST", body: input });
  },

  patchQualityThreshold(thresholdId: number, body: KbQualityThresholdPatch): Promise<KbQualityThreshold> {
    return call(`/kb/admin/quality-thresholds/${encodeURIComponent(String(thresholdId))}`, {
      method: "PATCH", body,
    });
  },

  listLifecycleSettings(): Promise<KbLifecycleSettingList> {
    return call(`/kb/admin/lifecycle-settings`);
  },

  /**
   * Giá trị riêng của đơn vị cho một khoá (kiểm theo khoá ở server — sai ⇒ 422). Kết quả
   * kèm `previous_value` (v2 R-27); giờ chạy job lỗi lịch ⇒ 503 `SCHEDULE_UPDATE_FAILED`.
   */
  putLifecycleSetting(
    key: KbLifecycleSettingKey, input: KbLifecycleSettingInput,
  ): Promise<KbLifecycleSettingWritten> {
    return call(`/kb/admin/lifecycle-settings/${encodeURIComponent(key)}`, { method: "PUT", body: input });
  },
};

/**
 * `PATCH /kb/documents/{id}` trả 409 `USE_LIFECYCLE_ROUTE` cho văn bản theo vòng đời
 * khi đổi ngày / trạng thái — màn chuyển sang `editDates` / `removeDocument`.
 */
export function isUseLifecycleRoute(err: unknown): boolean {
  return faqErrorCode(err) === "USE_LIFECYCLE_ROUTE";
}

/**
 * v2 R-33 — `POST /kb/documents/link` không đọc được nội dung ⇒ 422 `QMS_UNREADABLE`
 * (`reason` + `reason_text` + `message_vi`, không lưu gì). Lỗi khác ⇒ `null`.
 */
export function linkUnreadableOf(err: unknown): KbDocLinkUnreadable | null {
  const body = faqErrorBody<KbDocLinkUnreadable>(err);
  return body?.error === "QMS_UNREADABLE" ? body : null;
}
