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

/** `kb_faq.status` — từ vựng đóng của migration (`DERIVED_STATUSES`). */
export type KbFaqStatus = "candidate" | "published" | "rejected" | "retracted" | "archived";

/** `kb_faq.origin` — `generated` = cổng tự xuất bản, `manual` = người sửa/thêm. */
export type KbFaqOrigin = "generated" | "manual";

/** `kb_gate_log.decision`. */
export type KbGateDecision = "published" | "rejected" | "retracted" | "restored" | "superseded";

/** `kb_conflict.kind`: `value` = khác giá trị cùng phạm vi · `doc_date` = không xếp được thứ tự hai bản. */
export type KbConflictKind = "value" | "doc_date";

export interface KbFaq {
  id: number;
  question: string;
  /** Đáp án hiển thị. Với `origin='generated'` đây là các đoạn trích nguyên văn ghép lại. */
  answer: string;
  /** Các đoạn trích đã được cổng xác thực. Rỗng với bản sửa tay. */
  answer_spans: string[];
  /** Cách hỏi khác — CHỈ dùng làm khoá tìm kiếm, không hiển thị như khẳng định (R-24). */
  paraphrases: string[];
  section_path: string;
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
  /** Nguyên văn mục nguồn — dùng để người sửa đối chiếu số/ngày trước khi lưu. */
  source_section_text: string;
  unhelpful_in_window: number;
  retract_threshold: number;
  retract_window_days: number;
}

export interface KbFaqListResponse {
  faq: KbFaq[];
  retract_threshold: number;
  retract_window_days: number;
}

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
  subject_kind: "faq" | "fact";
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
}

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
}

export interface KbFaqPatchInput {
  question?: string;
  answer?: string;
  paraphrases?: string[];
  effective_from?: string;
  effective_to?: string;
}
