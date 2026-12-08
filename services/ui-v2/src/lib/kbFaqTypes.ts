/**
 * Kiểu dữ liệu cho màn sửa FAQ + nhật ký cổng xuất bản + mâu thuẫn
 * (spec kb-policy-chatbot R-24, R-25, R-27, R-28 · T-17, T-20, T-21).
 *
 * Tách khỏi `lib/kbTypes.ts` (tài liệu / hội thoại / phạm vi) vì đây là bề mặt
 * riêng của tri thức tự sinh — và để hai nhánh làm việc song song không tranh file.
 *
 * Mọi tên trường ở đây PHẢI khớp `snake_case` của backend
 * (`services/api/routes_kb_faq.py` + `services/runtime/knowledge/faq_store.py`);
 * FE không tự đổi sang camelCase.
 */
import type { KbFaqReviewState } from "@/lib/kbLifecycleTypes";

/**
 * `kb_faq.status` — từ vựng đóng của migration
 * (`migrations/kb_feedback_wave.FAQ_STATUSES` = `DERIVED_STATUSES` + `changes_requested`).
 *
 * `changes_requested` (R-6) = **Yêu cầu chỉnh sửa**: người duyệt gửi lại kèm ghi chú.
 * Nó rời T1 **do cấu trúc** (router chỉ phục vụ `published`), không nhờ một cờ phụ.
 */
export type KbFaqStatus =
  | "candidate" | "published" | "rejected" | "retracted" | "archived"
  | "changes_requested"
  /**
   * R-32 (wave-4 T-13) — xoá mềm: trạng thái CUỐI, FAQ-only, không nằm trong bất kỳ
   * truy vấn khôi phục nào (quyết định của con người không bị hồi sinh). Backend chỉ
   * thêm vào CHECK, FE đọc được khi nó xuất hiện. Optional về mặt từ vựng: `statuses`
   * do backend gửi kèm mới là nguồn danh sách lọc.
   */
  | "deleted";

/** `kb_faq.origin` — `generated` = cổng tự xuất bản, `manual` = người sửa/thêm. */
export type KbFaqOrigin = "generated" | "manual";

/**
 * Một thao tác trên MỘT hàng FAQ mà server cho phép CHÍNH người đang xem thực hiện
 * (R-25 / R-12). FE **render tập này**, không suy ra từ `status`: quyền của một nút
 * thuộc về Governance, không thuộc client. `delete` (R-32) chỉ xuất hiện khi server
 * đưa vào `allowed_actions`/`actions` — FE không tự bịa ra nó.
 *
 * Kiểu để mở (`| string`) vì `actions` của response là nguồn từ vựng: backend thêm
 * thao tác mới thì FE có ngay mà không phải sửa union này (một bản copy là cách chúng
 * lệch nhau — rules.md §13.1.5).
 */
export type KbFaqAction =
  | "edit" | "approve" | "request_changes" | "retract" | "restore"
  | "acknowledge" | "delete"
  /**
   * spec kb-doc-faq-lifecycle — có chuỗi duyệt: `cancel` = Huỷ (R-7, `cancelFaq`),
   * `remove` = Gỡ một FAQ Đã duyệt (R-8, `removeFaq`), `override_gate` = người ở bước
   * cuối được gửi lại approve / PATCH kèm `override_gate` + `override_reason`.
   * `retract` / `request_changes` chỉ còn khi KHÔNG có chuỗi.
   */
  | "cancel" | "remove" | "override_gate"
  | (string & {});

/** `kb_faq.origin_kind` (R-18) — ghi lúc tạo, không bao giờ đổi. */
export type KbFaqOriginKind = "AI" | "LEAD" | "MANUAL_AUTHOR" | "MANUAL_LEAD";
/** `kb_faq.source_kind` — lớp chữ của văn bản nguồn. */
export type KbFaqSourceKind = "TEXT" | "OCR";
/** `kb_faq.removal_code` (R-8, tài liệu yêu cầu §6.2) — `GO_LE` = Cấp 2 gỡ một FAQ (v2 R-36). */
export type KbFaqRemovalCode =
  | "GO_LE" | "CLEAR_TAI_LAI_FILE" | "CASCADE_VB_GO" | "CASCADE_HET_HL"
  | "CASCADE_THAY_THE" | "CASCADE_TU_CHOI_THAY_THE" | "MIGRATED";

/** v2 `cancel_by` (`_kb_vocab.CANCEL_BY_CODES`): Nhân viên soạn | Trưởng bộ phận. */
export type KbFaqCancelBy = "AUTHOR" | "LEAD";
/** v2 `cancel_level` (`_kb_vocab.CANCEL_LEVEL_CODES`). */
export type KbFaqCancelLevel = "CAP_1" | "CAP_2";

/**
 * Cột vòng đời của một hàng FAQ (spec kb-doc-faq-lifecycle, hợp đồng `KbFaq` trong
 * `contracts/openapi/agentos-core.yaml`). `row_version` + bối cảnh (`origin_kind`,
 * `source_kind`, `cancel_reason_code`, `removal_code`, `document_serving`,
 * `department_slug`) có ở MỌI hàng của `GET /kb/faq`; chi tiết + kết quả ghi trả đủ
 * bộ. Optional vì bản backend trước đợt này không trả.
 */
export interface KbFaqLifecycleFields {
  /** D-12 / BR-19 — gửi lại ĐÚNG số này ở mọi thao tác ghi (409 `STALE_VERSION` khi cũ). */
  row_version?: number;
  origin_kind?: KbFaqOriginKind | null;
  source_kind?: KbFaqSourceKind | null;
  /** Số thứ tự hiển thị trong văn bản (không tái dùng). */
  display_seq?: number | null;
  ai_model_version?: string | null;
  prompt_version?: string | null;
  first_decided_at?: string | null;
  /** `published` (Đã duyệt) | `rejected` (Huỷ). */
  first_decision?: string | null;
  /** 1 = Cấp 1, 2 = Cấp 2. */
  cancel_by_level?: number | null;
  /** 1 = huỷ ở Mở, 2 = ở Chờ duyệt. */
  cancel_stage?: number | null;
  cancel_reason_code?: string | null;
  cancel_note?: string | null;
  cancel_revision?: number | null;
  cancel_edited_before?: boolean | null;
  /** v2 R-36 / D-22 — "Huỷ bởi" trên dây (hàng list / hàng chờ duyệt); `null` = chưa huỷ. */
  cancel_by?: KbFaqCancelBy | null;
  /** v2 — FAQ ở cấp nào khi bị huỷ (Mở = `CAP_1`, Chờ duyệt = `CAP_2`). */
  cancel_level?: KbFaqCancelLevel | null;
  removal_code?: KbFaqRemovalCode | null;
  removal_note?: string | null;
  /** `{by, reason, verdict}` khi bước cuối vượt cổng bám văn bản. */
  gate_override?: Record<string, unknown> | null;
  /**
   * #2769 — phán quyết của cổng bám văn bản, không phải của người: `kind` = `proposed`
   * (Đề xuất huỷ, đang chờ HR quyết) | `blocked` (Cổng chặn: `rejected`, không ai huỷ);
   * `reason` = mã lý do của cổng (`gateReasonLabel`), `detail` = câu của cổng. `null` = không có.
   */
  cancel_proposal?: { kind: "proposed" | "blocked"; reason: string; detail: string } | null;
  /** R-2 — trạng thái do SERVER tính (list + hàng chờ duyệt); `null` = chuỗi không xác định. */
  review_state?: KbFaqReviewState | null;
  /** R-21 `VB-YYYY-NNNNN-Fnnn`; `null` khi văn bản chưa có mã hoặc FAQ chưa có số. */
  display_code?: string | null;
  document_display_code?: string | null;
  /** Văn bản nguồn đang tra cứu ⇒ Cấp 1 chỉ thêm lẻ (D-4 owner-lock). */
  document_serving?: boolean | null;
  document_lifecycle?: string | null;
  document_uploader?: string | null;
  /** Phòng ban sở hữu danh mục của văn bản nguồn. */
  department_slug?: string | null;
}

/**
 * `kb_gate_log.decision` — `FAQ_GATE_DECISIONS` = `GATE_DECISIONS` + `changes_requested`
 * (R-6: mọi chuyển trạng thái đều ghi journal, nên journal phải gọi được tên mới).
 * `deleted` (R-32 / wave-4 T-13) là verdict xoá mềm — cũng ghi journal như mọi chuyển.
 * `created` / `reingested` / `recategorized` (wave-4 T-4) là verdict vòng đời VĂN BẢN
 * (`subject_kind='document'`), cùng một journal.
 */
export type KbGateDecision =
  | "published" | "rejected" | "retracted" | "restored" | "superseded"
  | "changes_requested" | "deleted"
  | "created" | "reingested" | "recategorized"
  | "submitted" | "stage_approved" | "overridden";

/** `kb_conflict.kind`: `value` = khác giá trị cùng phạm vi · `doc_date` = không xếp được thứ tự hai bản. */
export type KbConflictKind = "value" | "doc_date";

export interface KbFaq extends KbFaqLifecycleFields {
  id: number;
  question: string;
  /** Đáp án hiển thị. Với `origin='generated'` đây là các đoạn trích nguyên văn ghép lại. */
  answer: string;
  /** Các đoạn trích đã được cổng xác thực. Rỗng với bản sửa tay. */
  answer_spans: string[];
  /** Cách hỏi khác — CHỈ dùng làm khoá tìm kiếm, không hiển thị như khẳng định (R-24). */
  paraphrases: string[];
  section_path: string;
  /**
   * Lá ĐỌC ĐƯỢC của `section_path`, đã sạch toạ độ ô ("Bảng phụ cấp" thay cho
   * "Bảng phụ cấp › Bảng phụ cấp · dòng 154") — R-5. Backend dựng bằng ĐÚNG luật
   * của chip trích dẫn trong chat (`services/runtime/ai/kb_citation_compact.py ::
   * section_label`, row adapter `with_section_label`), nên màn quản trị và màn chat
   * không bao giờ gọi một mục bằng hai tên.
   *
   * `""` là một CÂU TRẢ LỜI ("cả thang mục chỉ là địa chỉ ô, không có lá đọc
   * được"), không phải thiếu dữ liệu ⇒ chỗ hiển thị dùng `??` chứ không `||`
   * (`faqSectionLabel`). Optional vì bản backend trước đợt này không trả khoá này.
   */
  section_label?: string | null;
  source_document_id: number | null;
  section_id: number | null;
  origin: KbFaqOrigin;
  status: KbFaqStatus;
  /** `true` ⇒ mục nguồn đã đổi, bản sửa tay tạm bị gỡ khỏi T1 tới khi người sửa xác nhận. */
  needs_review: boolean;
  needs_review_reason: string | null;
  effective_from: string | null;
  effective_to: string | null;
  /** `gate:<version>` khi cổng tự xuất bản, `manual:<user>` khi người sửa. */
  published_by: string | null;
  published_at: string | null;
  reject_reason: string | null;
  retract_reason: string | null;
  /**
   * R-6 — ghi chú của người duyệt khi bấm "Yêu cầu chỉnh sửa" (BẮT BUỘC khi gửi
   * lại). Còn nguyên sau khi người sửa lưu lại (row về `candidate`) để người duyệt
   * vẫn thấy mình đã yêu cầu gì; chỉ bị xoá khi FAQ được duyệt (`published`).
   */
  review_note?: string | null;
  /**
   * R-12 — danh mục KẾ THỪA từ văn bản nguồn
   * (`kb_faq.source_document_id → kb_document.category_id`, AD-10: không có
   * `kb_faq.category_id` để lệch với văn bản). `?category_id=` lọc đúng cột đó.
   */
  category_id?: number | null;
  category_slug?: string | null;
  category_label?: string | null;
  /**
   * R-19 — bước duyệt mà FAQ ĐANG CHỜ (`kb_faq.approval_stage_id`). `null` = ngoài
   * chuỗi (đã phát hành, đã từ chối, hoặc tenant chưa cấu hình chuỗi). Dùng để đối
   * chiếu với `stage.id` của hàng chờ, KHÔNG để đoán tên/thứ tự bước — tên bước chỉ
   * có ở `GET /kb/approval/chain`.
   */
  approval_stage_id?: number | null;
  /** R-23 — nửa BỀN của khoá FAQ↔mục (`(source_document_id, section_ord)`). */
  section_ord?: number | null;
  /** R-26b — câu chưa trả lời mà FAQ này sinh ra để trả lời. */
  source_unanswered_id?: number | null;
  /**
   * kb-harness-hardening **R-11** — nghi TRÙNG với một FAQ khác cùng tenant (độ
   * giống embedding ≥ ngưỡng cấu hình, mặc định 0,90).
   *
   * Chỉ là **cờ nhờ người xem lại**: FAQ bị gắn cờ VẪN được dùng để trả lời (router
   * cố tình không lọc cột này), và hệ thống KHÔNG tự xoá/gộp — hai FAQ đọc giống
   * nhau có thể đang cho hai quyền lợi khác nhau, nên người quyết định là HR.
   *
   * `near_dup_of` là FAQ đối ứng (có thể về `null` nếu FAQ đó bị xoá —
   * `ON DELETE SET NULL`), `near_dup_question` là câu hỏi của chính nó do BACKEND
   * resolve (FE không tra lại), `near_dup_score` là cosine similarity trong `[-1, 1]`.
   * Optional vì bản backend trước đợt này không trả các khoá này.
   */
  needs_dup_review?: boolean;
  near_dup_of?: number | null;
  near_dup_score?: number | null;
  near_dup_question?: string | null;
  revision: number;
  edited_by: string | null;
  edited_at: string | null;
  created_at: string;
  updated_at: string;
  /** Không có embedding ⇒ không bao giờ được trả ở T1 (chốt fail-closed thứ hai). */
  has_embedding: boolean;
  doc_code: string | null;
  document_title: string | null;
  document_status: string | null;
  scope_ids: number[] | null;
  /** Tổng số 👎 mọi thời điểm (cửa sổ 30 ngày nằm ở `KbFaqDetail`). */
  unhelpful_total: number;
  /**
   * R-25 / R-12 — các thao tác mà CHÍNH người đang xem được phép làm trên HÀNG này,
   * do SERVER quyết (từ trạng thái vòng đời + chuỗi duyệt Governance). FE **render
   * đúng tập này** và **không suy ra gì từ `status`**: một nút chỉ hiện khi chuỗi
   * thao tác của nó nằm trong tập này — nên không còn cảnh "bấm xong mới 422".
   *
   * Optional vì bản backend trước wave-4 không gửi khoá này; thiếu khoá ⇒ coi như
   * tập rỗng (fail-closed: không hiện nút nào thay vì đoán quyền).
   */
  allowed_actions?: KbFaqAction[];
}

export interface KbFaqRevision {
  id: number;
  revision: number;
  question: string;
  answer: string;
  origin: KbFaqOrigin;
  status: KbFaqStatus;
  edited_by: string;
  note: string;
  created_at: string;
}

export interface KbFaqDetail extends KbFaq {
  revisions: KbFaqRevision[];
  source_section_path: string;
  /**
   * Nhãn sạch toạ độ của mục nguồn ĐÃ RESOLVE — khác `section_label` của chính
   * dòng FAQ khi mục được gắn lại hoặc khi xác thực rơi về cả văn bản
   * (`services/api/_kb_faq_db.py :: detail`), nên nhãn của dòng KHÔNG thay nó được.
   * Optional vì bản backend trước đợt này không trả khoá này.
   */
  source_section_label?: string | null;
  /** Nguyên văn mục nguồn — dùng để người sửa đối chiếu số/ngày trước khi lưu. */
  source_section_text: string;
  /**
   * #2789 — luật "đủ các mức" (`faq_levels.review_state`): `full_block` = đáp án chép đủ
   * mọi dòng của bảng/danh sách mức trong mục nguồn; `single_row` = chỉ một mức và câu hỏi
   * chưa nêu dòng; `over_cap` / `prose` / `partial` = chỉ một phần các mức, ghi chú cho HR;
   * `section_levels` (#2813) = FAQ AI sinh từ mục nguồn có nhiều mức mà luật bảng không đọc được.
   * Optional vì bản backend trước đợt này không trả khoá này.
   */
  answer_levels?:
    | "full_block" | "single_row" | "over_cap" | "prose" | "partial" | "section_levels" | null;
  unhelpful_in_window: number;
  retract_threshold: number;
  retract_window_days: number;
}

export interface KbFaqListResponse {
  faq: KbFaq[];
  retract_threshold: number;
  retract_window_days: number;
  /**
   * Từ vựng trạng thái do backend gửi kèm dữ liệu (R-6) ⇒ FE **không hardcode**
   * danh sách trạng thái. Optional vì bản backend trước R-6 không trả khoá này.
   */
  statuses?: string[];
  /**
   * R-25 — TOÀN BỘ từ vựng thao tác server có thể gán cho một hàng
   * (`faq_store.FAQ_ACTIONS`). FE **không tự đánh vần** tên thao tác: nó chỉ ánh xạ
   * những chuỗi có trong `allowed_actions` của từng hàng sang nút/nhãn. Optional vì
   * bản backend trước wave-4 không trả khoá này.
   */
  actions?: KbFaqAction[];
}

/**
 * `POST /kb/faq/{id}/paraphrase-suggestions` (R-11) — gợi ý cách hỏi tương đương.
 *
 * **KHÔNG LƯU GÌ** (HITL): người sửa chọn/sửa rồi mới `PATCH paraphrases` (≤10).
 * Model không dùng được ⇒ backend trả **503 `PARAPHRASE_UNAVAILABLE`** chứ không
 * trả mảng rỗng — mảng rỗng sẽ bị đọc thành "FAQ này không cần cách hỏi nào".
 */
export interface KbParaphraseSuggestions {
  faq_id: number;
  /** Model đã sinh gợi ý — hiện để người duyệt biết nguồn. */
  model: string;
  suggestions: string[];
}

/** Trần số cách hỏi khác lưu được trên một FAQ (backend `PATCH` chốt ≤ 10). */
export const MAX_PARAPHRASES = 10;

export interface KbFact {
  id: number;
  attribute: string;
  value: string;
  unit: string | null;
  value_type: "number" | "date" | "duration" | "money" | "text";
  section_id: number | null;
  section_path: string | null;
  document_id: number | null;
  evidence_span: string;
  status: KbFaqStatus;
  published_by: string | null;
  published_at: string | null;
  reject_reason: string | null;
  scope_ids: number[] | null;
  created_at: string;
  updated_at: string;
}

export interface KbGateLogEntry {
  id: number;
  /**
   * Loại chủ thể của dòng nhật ký. `document` (wave-4 T-4) = nhật ký VÒNG ĐỜI văn
   * bản (nạp / nạp lại / đổi danh mục) do writer duy nhất `faq_store.log_gate` ghi
   * với `subject_kind='document'`.
   */
  subject_kind: "faq" | "fact" | "document";
  subject_id: number | null;
  document_id: number | null;
  section_path: string;
  decision: KbGateDecision;
  /** Mã lý do thuộc tập đóng `faq_gate.REASONS` — FE dịch sang tiếng Việt. */
  reason_code: string;
  detail: string;
  gate_version: string;
  actor: string;
  created_at: string;
  /** v2 R-37 — phòng ban của văn bản (FAQ: văn bản nguồn); `null` = không thuộc phòng ban nào. */
  department_slug?: string | null;
  /** v2 R-52 — `human` = người quyết (có bước duyệt / vai), `system` = cổng tự động. */
  origin?: KbGateLogOrigin;
}

/** `GET /kb/gate-log?origin=` — tách "Huỷ" (người) khỏi "Cổng chặn" (cổng). */
export type KbGateLogOrigin = "human" | "system";

export interface KbConflict {
  id: number;
  kind: KbConflictKind;
  attribute: string;
  subject_a: string;
  subject_b: string;
  detail: string;
  status: "open" | "resolved";
  scope_id: number | null;
  scope_label: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  created_at: string;
}

export interface KbFaqCreateInput {
  question: string;
  answer: string;
  /** Bắt buộc: bản sửa tay luôn phải giữ liên kết tới văn bản nguồn (ADR-0055 §6b). */
  source_document_id: number;
  section_id?: number | null;
  paraphrases?: string[];
  /**
   * R-26b — id câu chưa trả lời mà FAQ này được tạo để trả lời. Câu chưa trả lời
   * CHỈ chuyển "đã xử lý" khi FAQ qua bước duyệt cuối, không phải lúc tạo. Id
   * không tồn tại trong tenant ⇒ 422 `VALIDATION_ERROR` ngay khi tạo.
   */
  source_unanswered_id?: number | null;
  /** R-10b — chỉ bước cuối (403 `OVERRIDE_FORBIDDEN`); kèm `override_reason` bắt buộc. */
  override_gate?: boolean;
  override_reason?: string;
}

export interface KbFaqPatchInput {
  question?: string;
  answer?: string;
  paraphrases?: string[];
  effective_from?: string;
  effective_to?: string;
  /** D-12 — server BẮT BUỘC (thiếu ⇒ 422 `fields.row_version`); lấy từ hàng đang xem. */
  row_version?: number;
  override_gate?: boolean;
  override_reason?: string;
}

/** Vượt cổng bám văn bản (R-10b) — chỉ gửi khi `allowed_actions` có `override_gate`. */
export interface KbFaqGateOverride {
  override_gate?: boolean;
  /** Bắt buộc khi `override_gate` (≤ 500 ký tự). */
  override_reason?: string;
}

/** Body `POST /kb/faq/{id}/cancel` (Huỷ, R-7). */
export interface KbFaqCancelInput {
  /** Mã đang hoạt động của `GET /kb/admin/cancel-reasons`. */
  reason_code: string;
  /** Bắt buộc khi mã yêu cầu (`requires_note`, vd `KHAC`); ≤ 500 ký tự. */
  note?: string;
  row_version: number;
}

/** Body `POST /kb/faq/{id}/remove` (Gỡ, R-8) — lý do bắt buộc. */
export interface KbFaqRemoveInput {
  reason: string;
  row_version: number;
}

/** Gợi ý trùng khi thêm FAQ (UC13) — không bao giờ chặn. */
export interface KbFaqDuplicateWarning {
  code: "DUPLICATE_QUESTION" | "NEAR_DUPLICATE" | (string & {});
  faq_id: number;
  message_vi: string;
}

/**
 * Kết quả `POST /kb/faq` = hàng FAQ + `warnings[]`. Server LUÔN gửi `warnings` (rỗng khi
 * không trùng); optional ở đây theo lệ của module (bản backend cũ không có khoá này).
 */
export interface KbFaqCreated extends KbFaq {
  warnings?: KbFaqDuplicateWarning[];
}

/** `detail` của 409 `STALE_VERSION` (BR-19): ai đã xử lý, lúc nào. */
export interface KbStaleVersion {
  error: "STALE_VERSION";
  code: "STALE_VERSION";
  edited_by: string;
  /** ISO date-time; `""` khi không rõ. */
  updated_at: string;
  current_row_version: number | null;
  message_vi: string;
}

/** `detail` của 422 `GATE_BLOCKED` (R-10/R-10b): cổng bám văn bản từ chối. */
export interface KbGateBlocked {
  error: "GATE_BLOCKED";
  code: "GATE_BLOCKED";
  reason: string;
  /** Chỗ nội dung lệch văn bản nguồn. */
  mismatch: string;
  message_vi: string;
}

// ── Chuỗi phê duyệt FAQ (R-19 · D-2 · R-13) ──────────────────────────────────
// Tách sang `lib/kbApprovalTypes.ts` (rules.md §6.2 budget). Re-export để mọi
// caller/test import `@/lib/kbFaqTypes` vẫn thấy đúng các kiểu này — không đổi
// bề mặt công khai của module.
export type {
  KbApprovalGranularity, KbApprovalSodMode, KbApprovalStage, KbApprovalChain,
  KbApprovalAmbiguity, KbApprovalWarning, KbApprovalStageRow, KbApprovalStageList,
  KbApprovalStageInput, KbApprovalStagePatch, KbApprovalQueue, KbDocumentRelease,
} from "@/lib/kbApprovalTypes";

// ── Câu chưa trả lời được (R-26a) — tách sang `lib/kbUnansweredTypes.ts` (rules.md §6.2
// budget); re-export để mọi chỗ import `@/lib/kbFaqTypes` không đổi một dòng.
export type {
  KbExportFile, KbExportFormat, KbUnansweredCreatedFaq, KbUnansweredFilters, KbUnansweredPage,
  KbUnansweredRow,
} from "@/lib/kbUnansweredTypes";
