/**
 * Từ vựng `verdict` + `tier` của frame `done` (POST /kb/chat) — một chỗ duy nhất.
 *
 * Tách khỏi `kbTypes.ts` vì tệp đó đang ở ĐÚNG trần 500 LOC (rules.md §6.2), cùng
 * khuôn `agentOpAdapterShapes.ts` / `kb_faq_sql.py` / `faq_conflict_store.py` đã
 * dùng trong tình huống này. `kbTypes.ts` re-export cả ba tên nên mọi chỗ gọi cũ
 * (`@/lib/kbTypes`) không đổi một dòng — vẫn MỘT bề mặt import.
 *
 * Nguồn sự thật phía backend: `services/runtime/ai/kb_answer_frames.py` (tier T0_*,
 * `done.data`), `services/api/admission.py :: BUSY_TIER`, và CHECK của
 * `kb_message.verdict` (`migrations/kb_harness_hardening.py :: HARDENING_VERDICTS`).
 * Sửa một phía thì sửa cả hai.
 */

/**
 * done.data.verdict — mirror CHECK constraint của `kb_message.verdict`.
 *
 * `infra_error` (kb-harness-hardening **R-1**): một CHẶNG của harness lỗi
 * (retrieval / embedding / DB / LLM hết lượt thử) nên lượt KHÔNG trả lời được — đây
 * KHÔNG phải "kho văn bản thiếu", và đó chính là điều R-1 đi tách ra: một outage của
 * mình từng được ghi vào `kb_unanswered` như một lỗ hổng tài liệu.
 *
 * Backend trả một done-frame ĐẦY ĐỦ (`tier = TIER_BUSY`, chữ "em đang bận" —
 * `kb_turn_outcome._infra_frame`) THAY cho frame `event: error LLM_UNAVAILABLE` cũ,
 * nên FE phải có nhãn tiếng Việt cho nó (`kbLabels.verdictLabel`): thiếu thì nhánh
 * dự phòng in nguyên chuỗi máy đọc `infra_error` lên badge của người dùng.
 */
export type KbVerdict =
  | "answered"
  | "abstained"
  | "verify_failed"
  | "needs_scope"
  | "needs_clarify"
  | "infra_error"
  /**
   * v2 R-40 / D-18 — công tắc tạm dừng chatbot đang TẮT: lượt KHÔNG vào cascade, `reply`
   * là thông báo của quản trị, `contact` là đầu mối, `message_id` `null` (không 👍/👎).
   * Chỉ có trên frame `done` — hàng `kb_message` lưu `verdict NULL`, `tier = "paused"`.
   */
  | "paused";

/**
 * Ba `tier` mà `verdict` KHÔNG phân biệt được ⇒ nhãn phải đọc THÊM `tier`
 * (`kbLabels.verdictLabel`).
 *
 * `T0_out_of_scope` / `T0_action` (R-15, `kb-quality-wave-2`): cả hai cùng về
 * `verdict="abstained"` nhưng **không phải lỗ hổng tài liệu** — backend cố tình
 * không ghi `kb_unanswered` cho chúng (`kb_answer_frames._not_a_gap`): "ngoài kho
 * văn bản" (giá cổ phiếu FRT hôm nay) và "việc của chính anh chị" (còn mấy ngày
 * phép — một TOOL trả lời, spec D-4). Dán "Không đủ căn cứ" cho hai lớp này chính
 * là chỗ R-15 đi sửa.
 */
export const TIER_OUT_OF_SCOPE = "T0_out_of_scope";
export const TIER_ACTION = "T0_action";

/**
 * Lượt bị chặn vì HỆ THỐNG, không vì nội dung — hai nguồn, một câu cho người đọc:
 * cửa admission từ chối vì quá tải (verdict `abstained`) và R-1 khi một chặng
 * harness lỗi (verdict `infra_error`). Thống kê phân biệt bằng VERDICT, nên nhãn
 * hiển thị đặt trên TIER để cả hai nói đúng một điều: "thử lại".
 */
export const TIER_BUSY = "busy";

/** v2 R-40 — `tier` của lượt bị công tắc tạm dừng chặn (`kb_answer_stages.TIER_PAUSED`). */
export const TIER_PAUSED = "paused";
