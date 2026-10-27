/**
 * Hợp đồng FE↔BE của **bề mặt quản trị kho văn bản** — tìm/lọc, phân trang, sửa
 * metadata, nội dung đã trích, phụ thuộc, danh mục nghiệp vụ
 * (spec kb-feedback-wave R-2 · R-5 · R-7 · R-10 · R-12).
 *
 * Tách khỏi `lib/kbTypes.ts` theo đúng ranh giới bề mặt — `kbTypes` là hợp đồng
 * của màn **hỏi đáp** (hội thoại, trích dẫn, phạm vi) cộng hình dạng CỐT LÕI của
 * một văn bản (`KbDocument`, `KbDocumentSource`); file này là những shape chỉ màn
 * **quản trị** dùng. Gộp cả hai làm `kbTypes` vượt ngân sách 500 LOC (rules.md
 * §6.2) và trộn hai bề mặt có người đọc khác nhau.
 *
 * Tên field giữ ĐÚNG snake_case như backend trả về — KHÔNG reshape sang camelCase
 * (rules.md §8.5). Nguồn sự thật: `services/api/routes_kb_admin.py`,
 * `routes_kb_doc_detail.py`, `routes_kb_categories.py`, `_kb_docs_db.py`,
 * `_kb_categories_db.py`.
 */
import type { KbAudienceEntry, KbDocument, KbOcrReviewResult } from "@/lib/kbTypes";

/**
 * `kb_document.lifecycle_status` (spec kb-doc-faq-lifecycle D-1, R-1) — trục NGHIỆP
 * VỤ; `status` vẫn là trục xử lý. Cuối (không có đường ra): `ocr_rejected`,
 * `removed`, `expired`, `superseded`, `replace_rejected`. `null` = văn bản trước vòng
 * đời (connector / gói nạp) — các thao tác vòng đời KHÔNG áp.
 */
export type KbDocumentLifecycleStatus =
  | "ocr_review" | "ocr_rejected" | "pending_effective" | "effective" | "removed"
  | "expired" | "superseded" | "replace_rejected";

/** Các trạng thái cuối — màn ẩn mọi nút ghi (server trả 409 `DOCUMENT_TERMINAL`). */
export const KB_DOCUMENT_TERMINAL_STATES: readonly KbDocumentLifecycleStatus[] = [
  "ocr_rejected", "removed", "expired", "superseded", "replace_rejected",
];

/**
 * Cột vòng đời của một văn bản (`_kb_docs_db.DOC_COLS`, mọi hàng list/detail). Optional
 * vì `KbDocument` (lib/kbTypes) là hình dạng cốt lõi dùng chung với màn hỏi đáp.
 */
export interface KbDocumentLifecycleFields {
  lifecycle_status?: KbDocumentLifecycleStatus | null;
  /** Đang được dùng để trả lời (cổng tra cứu, R-3). */
  serving?: boolean;
  serving_since?: string | null;
  /** BR-06 — không còn FAQ hoạt động từ lúc này. */
  empty_faq_since?: string | null;
  /** Lần sinh FAQ không ra câu nào. */
  ai_no_faq?: boolean;
  uploader_username?: string | null;
  file_revision?: number;
  /** UC8 — `null` = không phải bản thay thế; `false` = chờ Cấp 2 xác nhận. */
  replace_confirmed?: boolean | null;
  /** D-12 — gửi lại ở mọi thao tác vòng đời (409 `STALE_VERSION` khi cũ). */
  row_version?: number;
  /** Mã hiển thị của văn bản. */
  display_code?: string | null;
  /** Phòng ban sở hữu danh mục (`null` = không có). */
  department_slug?: string | null;
  /** List + detail — nút văn bản NGƯỜI XEM được bấm (server tính, cùng luật endpoint ghi). */
  allowed_actions?: KbDocumentAction[];
  /** List + detail — số FAQ theo trạng thái (một truy vấn cho cả trang). */
  faq_counts?: KbDocumentFaqCounts;
}

/** Từ vựng nút văn bản (`doc_actions.DOC_ACTIONS`) — mỗi nút = một endpoint. */
export type KbDocumentAction =
  | "dates" | "remove" | "reupload" | "replacement_confirm" | "replacement_reject"
  | "ocr_approve" | "ocr_reject" | "ocr_edit" | "add_faq";

/** FAQ của văn bản theo trạng thái R-2; `served` = FAQ Đã duyệt đang phục vụ tra cứu. */
export interface KbDocumentFaqCounts {
  open: number;
  pending: number;
  approved: number;
  cancelled: number;
  removed: number;
  /** Đang chờ duyệt nhưng chuỗi duyệt không xác định (STAGE_AMBIGUOUS). */
  unresolved: number;
  served: number;
  total: number;
}

/**
 * R-22 lớp 1 — trùng tệp / trùng số hiệu với một văn bản đang mở. CHỈ là gợi ý
 * ("Văn bản thay thế?"), không bao giờ chặn; chỉ có ở `GET /kb/documents/{id}`.
 */
export interface KbDocumentDuplicateWarning {
  document_id: number;
  display_code: string | null;
  title: string;
  doc_code: string | null;
  lifecycle_status: string | null;
  match: ("same_file" | "same_code")[];
  suggest_replacement: boolean;
  message_vi: string;
}

/** Một văn bản như list/detail trả, kèm cột vòng đời. */
export type KbLifecycleDocument = KbDocument & KbDocumentLifecycleFields;

/** `GET /kb/documents/{id}` — thêm `duplicate_warnings` (chỉ ở chi tiết). */
export interface KbLifecycleDocumentDetail extends KbLifecycleDocument {
  duplicate_warnings?: KbDocumentDuplicateWarning[];
}

/** Một bước chuyển vòng đời (`doc_lifecycle.transition`). */
export interface KbDocumentTransition {
  document_id: number;
  from: string | null;
  to: KbDocumentLifecycleStatus;
  /** FAQ bị gỡ theo dây chuyền (BR-02). */
  retracted_faq: number[];
  serving: boolean;
  journal_id: number | null;
}

/** `POST …/ocr-review` — văn bản theo vòng đời trả thêm `lifecycle`. */
export interface KbOcrReviewLifecycleResult extends KbOcrReviewResult {
  lifecycle?: KbDocumentTransition | null;
}

/** Giá trị hợp lệ của `?effective=` (R-10) — so với `CURRENT_DATE` của DB. */
export type KbEffectiveFilter = "current" | "expired" | "future";

/** Bộ lọc của `GET /kb/documents` (R-7 · R-10) — tất cả optional, AND với nhau. */
export interface KbDocumentFilters {
  /** Tìm theo ID chính xác / mã hiệu / tên; bỏ dấu 2 chiều (`kb_unaccent`). */
  q?: string;
  status?: string;
  scope_id?: number;
  category_id?: number;
  effective?: KbEffectiveFilter;
  /** Danh sách `KbDocumentLifecycleStatus` cách nhau dấu phẩy (giá trị lạ ⇒ 422). */
  lifecycle_status?: string;
  serving?: boolean;
  /** Slug phòng ban sở hữu danh mục. */
  department?: string;
  /** Văn bản có FAQ NGƯỜI XEM được duyệt ngay. */
  needs_my_review?: boolean;
  /** BR-06 — văn bản đang trong cảnh báo "thiếu FAQ". */
  empty_faq_warning?: boolean;
  limit?: number;
  offset?: number;
}

/**
 * MỘT TRANG của `GET /kb/documents` (R-10). `total` đếm theo ĐÚNG bộ lọc đang áp
 * (backend dùng chung một `_filters` cho trang và count) nên thanh phân trang
 * không bao giờ nói khác danh sách bên dưới.
 */
export interface KbDocumentPage {
  documents: KbLifecycleDocument[];
  /** Số dòng của trang này. */
  count: number;
  total: number;
  limit: number;
  offset: number;
  /** Từ vựng nút văn bản (để màn đối chiếu, không tự bịa). */
  actions?: KbDocumentAction[];
}

/** Body của `PATCH /kb/documents/{id}` — `clear_*` vì JSON không phân biệt "không gửi" với null. */
export interface KbDocumentPatch {
  title?: string;
  effective_from?: string;
  effective_to?: string;
  clear_effective_to?: boolean;
  status?: "archived" | "ready";
  audience?: KbAudienceEntry[];
  scope_ids?: number[];
  allow_download?: boolean;
  category_id?: number;
  clear_category?: boolean;
  /** PHẢI là `http(s)://` — backend trả 422 VALIDATION_ERROR nếu khác. */
  external_url?: string;
  clear_external_url?: boolean;
}

/**
 * Kết quả `PATCH /kb/documents/{id}` = document (không có `processing`) + vết
 * cascade R-2: `retracted_faq_ids` là các FAQ bị RÚT do chính lần PATCH này
 * (gỡ hoặc cho hết hiệu lực). Màn quản trị hiện số này — KHÔNG tự đếm lại.
 */
export interface KbDocumentPatchResult extends KbDocument {
  retracted_faq_ids: number[];
  /** `source_not_effective` (gỡ/hết hiệu lực) — khác `source_changed` (bị bản mới thay). */
  retract_reason: string | null;
}

/**
 * `mode` của `POST /kb/documents/link` (R-17) — từ vựng ĐÓNG
 * (`_kb_upload.LINK_MODES`, giá trị khác ⇒ 422):
 *  - `auto` — THỬ lấy nội dung qua HTTP gateway; không lấy được thì tự rơi về
 *    nhánh (b) kèm lý do máy đọc được;
 *  - `link_only` — KHÔNG fetch gì, chỉ lưu metadata + liên kết.
 */
export type KbDocumentLinkMode = "auto" | "link_only";

/**
 * Body của `POST /kb/documents/link` (R-17) — cùng metadata với upload multipart,
 * chỉ thay tệp bằng `url`. Khác upload ở chỗ đây là **JSON** (không phải Form) nên
 * `audience`/`scope_ids` đi thẳng dạng mảng, không phải JSON-string.
 */
export interface KbDocumentLinkInput {
  /** http(s), không khoảng trắng — backend trả 422 `VALIDATION_ERROR` nếu khác. */
  url: string;
  mode?: KbDocumentLinkMode;
  /** Để trống ⇒ backend suy tiêu đề từ URL. */
  title?: string;
  doc_code?: string | null;
  audience?: KbAudienceEntry[];
  scope_ids?: number[];
  effective_from?: string | null;
  effective_to?: string | null;
  owner_contact?: string | null;
  category_id?: number | null;
}

/**
 * Kết quả `POST /kb/documents/link` — **hai nhánh, không có gì ở giữa**
 * (handoff stage-2-2H §2.1):
 *
 *  - `mode="ingest"` ⇒ lấy được nội dung, văn bản đi ĐÚNG đường ingest của upload:
 *    `document_id` còn `null` (dòng `kb_document` tạo trong activity), FE poll
 *    `GET /kb/jobs/{job_id}` y như upload;
 *  - `mode="link_only"` ⇒ KHÔNG lấy được nội dung: `document` có NGAY, `status`
 *    là `link_only` (không phải `ready` ⇒ truy xuất không bao giờ lấy nó làm căn
 *    cứ), `reason` là mã máy đọc (= `kb_document.error_code`) và `reason_text` là
 *    câu tiếng Việt **do backend trả** — hiện NGUYÊN VĂN, không ghép lại ở FE.
 *
 * Địa chỉ nội bộ (SSRF) KHÔNG phải nhánh (b): backend trả 422
 * `LINK_ADDRESS_BLOCKED` và không tạo dòng nào.
 */
export interface KbDocumentLinkResult {
  mode: string;
  document_id: number | null;
  job_id: string | null;
  status: string;
  external_url: string;
  reason: string | null;
  reason_text: string | null;
  document: KbDocument | null;
}

/** Một MỤC của văn bản đã trích xuất (`/content` — R-10 #6/#7). */
export interface KbDocumentSection {
  section_id: number;
  section_path: string;
  ord: number;
  chunk_count: number;
  /**
   * Chữ retrieval TRÍCH DẪN được (sau parse + redaction) — đúng cái Tím có thể
   * dẫn, nên đây là màn trả lời câu "vì sao Tím nói vậy".
   */
  text: string;
}

/** MỘT TRANG của `GET /kb/documents/{id}/content` (R-10). */
export interface KbDocumentContentPage {
  document_id: number;
  sections: KbDocumentSection[];
  count: number;
  limit: number;
  offset: number;
  /** Tổng số MỤC của văn bản. */
  total: number;
  /** Tổng chunk — lệch với tổng `chunk_count` của các mục ⇒ có chunk mất mục. */
  chunk_total: number;
}

/**
 * `GET /kb/documents/{id}/dependents` — những thứ sẽ bị RÚT nếu gỡ/ngừng hiệu lực
 * (R-2 #14). Gọi TRƯỚC khi hiện hộp xác nhận; `faq_published` khớp đúng số FAQ mà
 * PATCH sẽ rút (backend có test chốt), nên câu "sẽ rút N câu hỏi đáp" là lời hứa
 * giữ được.
 */
export interface KbDocumentDependents {
  document_id: number;
  faq_published: number;
  faq_total: number;
  facts: number;
}

/**
 * Một dòng `kb_category` (R-12) — danh mục nghiệp vụ là DỮ LIỆU, HR/AF tự sửa.
 *
 * `shared === true` ⇒ **hàng dùng chung** (10 dòng seed): read-only với FE,
 * backend trả 409 `CATEGORY_IS_SHARED` kèm hướng dẫn tạo bản riêng cùng `slug`.
 */
export interface KbCategory {
  id: number;
  /** Hàng dùng chung (không thuộc chuỗi nào, chỉ đọc). R-21: API không trả `tenant_id`. */
  shared: boolean;
  /** Định danh máy (ASCII kebab-case) — đi trên filter đã lưu, KHÔNG sửa được. */
  slug: string;
  /** Nhãn tiếng Việt để hiển thị. */
  label: string;
  ord: number;
  status: string;
  created_at?: string | null;
  updated_at?: string | null;
}

/**
 * `GET /kb/categories`. `statuses` là từ vựng do migration sở hữu — FE đọc từ đây,
 * KHÔNG tự đánh lại danh sách (hai bản copy là cách chúng lệch nhau).
 */
export interface KbCategoryListResponse {
  categories: KbCategory[];
  count: number;
  statuses: string[];
}
