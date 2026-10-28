/**
 * Màn quản lý đánh giá câu trả lời (spec kb-feedback-wave R-9 · #5).
 *
 * Tách khỏi `lib/kbTypes.ts` (văn bản / hội thoại) và `lib/kbFaqTypes.ts` (tri thức
 * tự sinh) vì đây là bề mặt riêng: lượt hỏi ĐÃ ĐƯỢC ĐÁNH GIÁ, đọc bằng `kb.admin`.
 *
 * Tên field giữ ĐÚNG snake_case của backend
 * (`services/api/routes_kb_feedback.py` + `services/runtime/ai/kb_feedback_store.py`).
 *
 * File này cũng là **một chỗ duy nhất** cho nhãn tiếng Việt của lý do nhanh: màn
 * chat (nơi nhân viên chọn lý do) và màn quản trị (nơi lọc theo lý do) dùng CÙNG
 * bộ chữ — hai bản copy là cách chúng lệch nhau.
 */
import type { KbCitation, KbFeedbackReason, KbVerdict } from "@/lib/kbTypes";

/**
 * Lý do nhanh + nhãn tiếng Việt, THEO THỨ TỰ hiển thị (R-9).
 *
 * Giá trị (`id`) là từ vựng đóng của backend (`FEEDBACK_REASONS`); chữ hiển thị
 * KHÔNG bao giờ vào DB. "Khác" đứng cuối vì nó là lối thoát, không phải lựa chọn
 * mặc định.
 */
export const FEEDBACK_REASONS: { id: KbFeedbackReason; label: string }[] = [
  { id: "wrong_info", label: "Sai thông tin" },
  { id: "missing_info", label: "Thiếu thông tin" },
  { id: "irrelevant", label: "Không liên quan" },
  { id: "hard_to_understand", label: "Khó hiểu" },
  { id: "other", label: "Khác" },
];

/** Nhãn tiếng Việt của một lý do; mã lạ hiện nguyên trạng (không ẩn đi). */
export function feedbackReasonLabel(reason: string | null | undefined): string {
  if (!reason) return "—";
  return FEEDBACK_REASONS.find((r) => r.id === reason)?.label ?? reason;
}

/** Nhãn 👍/👎 — dùng chung cho bảng và thẻ tổng hợp. */
export function feedbackValueLabel(value: number | null | undefined): string {
  if (value === 1) return "Hữu ích";
  if (value === -1) return "Chưa hữu ích";
  return "Chưa đánh giá";
}

/**
 * Một lượt hỏi đã được đánh giá (`GET /kb/feedback`).
 *
 * `question` là ĐÚNG chữ nhân viên gõ (backend lấy bằng LATERAL "dòng user mới
 * nhất TRƯỚC câu trả lời"), còn `standalone_question` là bản viết lại (R-29) nên
 * có thể null — hiện cả hai thì người đọc thấy được chỗ hiểu lệch.
 */
export interface KbFeedbackRow {
  /** = `kb_message.id` của câu TRẢ LỜI (id dạng `kbm_…`). */
  id: string;
  conversation_id: string;
  /** Người gửi đánh giá (chủ hội thoại) — `sub` trong SSO. */
  user_sub: string | null;
  conversation_title: string | null;
  question: string | null;
  standalone_question: string | null;
  answer: string;
  citations: KbCitation[] | null;
  verdict: KbVerdict | null;
  tier: string | null;
  intent: string | null;
  scope_id: number | null;
  /** 1 = 👍, -1 = 👎 (danh sách chỉ trả lượt ĐÃ đánh giá nên không bao giờ null). */
  feedback: number | null;
  feedback_reason: KbFeedbackReason | null;
  feedback_note: string | null;
  created_at: string | null;
  /**
   * v2 R-37 — phòng ban của lượt (danh mục của văn bản được trích đầu tiên); `null` =
   * lượt không trích phòng ban nào. Backend đã lọc theo phòng ban của người xem.
   */
  department_slug?: string | null;
  /** v2 R-39 — câu trả lời dựng từ đâu (đọc từ trích dẫn ĐÃ LƯU, không tính lại). */
  answer_source?: KbFeedbackAnswerSource;
}

/** `answer_source.kind`: `faq` (trích dẫn đầu có `faq_id`) · `document` · `none`. */
export type KbFeedbackSourceKind = "faq" | "document" | "none";

export interface KbFeedbackAnswerSource {
  kind: KbFeedbackSourceKind;
  faq_id: number | null;
  /** `VB-YYYY-NNNNN-Fnnn`; `null` khi FAQ chưa được cấp số. */
  faq_code: string | null;
  document_id: number | null;
  /** Mã hiển thị văn bản `VB-…`. */
  document_code: string | null;
  /** Số hiệu chính thức của văn bản (theo trích dẫn). */
  doc_code: string | null;
}

/** Nhãn nguồn câu trả lời (R-39) — mã lạ hiện nguyên trạng. */
const ANSWER_SOURCE_LABELS: Record<string, string> = {
  faq: "Từ FAQ",
  document: "Từ văn bản",
  none: "Không có nguồn",
};

export const answerSourceLabel = (kind: string | null | undefined): string =>
  (kind ? ANSWER_SOURCE_LABELS[kind] ?? kind : "—");

/**
 * MỘT TRANG `GET /kb/feedback` — phân trang **cursor only**
 * (api-contract §3; `?offset=`/`?page=` bị backend trả 400).
 *
 * `reasons` là từ vựng backend gửi kèm dữ liệu ⇒ FE không tự đánh lại danh sách lọc.
 */
export interface KbFeedbackPage {
  feedback: KbFeedbackRow[];
  next_cursor: string | null;
  has_more: boolean;
  reasons: string[];
}

/**
 * `GET /kb/feedback/summary` — đếm trên CÙNG bộ lọc với danh sách (backend dùng
 * chung một WHERE) nên thẻ tổng hợp không bao giờ nói khác các dòng bên dưới.
 *
 * `by_reason` LUÔN đủ 5 khoá (kể cả 0) ⇒ hàng filter không nhảy chỗ khi dữ liệu đổi.
 * `no_reason` = phiếu bầu trước R-9 hoặc 👍 không kèm lý do.
 */
export interface KbFeedbackSummary {
  total: number;
  up: number;
  down: number;
  no_reason: number;
  by_reason: Record<string, number>;
  reasons: string[];
}

/** Bộ lọc dùng chung cho cả danh sách và tổng hợp (R-9). */
export interface KbFeedbackFilters {
  /** 1 = 👍, -1 = 👎; giá trị khác ⇒ backend trả 422 (không âm thầm bỏ lọc). */
  value?: 1 | -1;
  reason?: KbFeedbackReason;
  /** `YYYY-MM-DD` — đi trên query `?from=`. */
  from?: string;
  /** `YYYY-MM-DD` — BAO TRÙM cả ngày đó (`?to=`). */
  to?: string;
}
