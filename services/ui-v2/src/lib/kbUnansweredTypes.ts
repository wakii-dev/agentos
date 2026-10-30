/**
 * Backlog câu chưa trả lời được (`GET /kb/unanswered`, R-26a; v2 R-37 / R-52).
 *
 * Tách khỏi `lib/kbFaqTypes.ts` (rules.md §6.2 budget) — `kbFaqTypes.ts` re-export mọi tên
 * ở đây nên chỗ import cũ không đổi. Tên field ĐÚNG snake_case của
 * `services/api/routes_kb_unanswered.py` (`_COLUMNS`).
 */
import type { KbFaqStatus } from "@/lib/kbFaqTypes";
import type { KbUnanswered } from "@/lib/kbTypes";

/**
 * Một dòng backlog `GET /kb/unanswered`.
 *
 * Mở rộng `KbUnanswered` (7 trường gốc, `lib/kbTypes.ts`) bằng 2 trường R-26a thay
 * vì khai lại từ đầu — một mô tả cho một bảng. `category_label` do BACKEND resolve
 * (`kb_category.label`): FE **không** tra lại từ `GET /kb/categories`.
 */
export interface KbUnansweredRow extends KbUnanswered {
  category_id?: number | null;
  category_label?: string | null;
  /** v2 R-37 — phòng ban sở hữu danh mục; `null` = "chưa phân loại" (OQ-15). */
  department_slug?: string | null;
  /** v2 R-52 — FAQ mới nhất tạo từ câu này ("Đã tạo VB-…-Fnnn · trạng thái"). */
  created_faq_id?: number | null;
  /** `VB-…-Fnnn`; `null` khi FAQ chưa được cấp số. */
  created_faq_code?: string | null;
  /** `kb_faq.status` thô của FAQ đó — màn dịch qua `faqStatusLabel`. */
  created_faq_status?: KbFaqStatus | null;
  /** kb-learning-loop R-2 — nhóm nguyên nhân đã chẩn đoán; `null` = dòng cũ chưa chẩn đoán. */
  diagnosis_group?: string | null;
  /** `<trace version>/<rules version>` dùng khi phân nhóm. */
  diagnosis_version?: string | null;
}

/** Ba trường "đã tạo FAQ" của một dòng backlog (v2 R-52), gom để màn đọc một lần. */
export type KbUnansweredCreatedFaq = Pick<
  KbUnansweredRow, "created_faq_id" | "created_faq_code" | "created_faq_status"
>;

/**
 * Phong bì `GET /kb/unanswered` (R-26a — các khoá ngoài `unanswered` là bổ sung).
 *
 * `total` đếm theo **đúng bộ lọc đang áp** (không phải tổng kho) nên nó là con số
 * cảnh báo trước khi xuất; `reasons` là TỪ VỰNG của ô lọc lý do — `kb_unanswered.reason`
 * không có CHECK và mã lý do rải trong các tầng của cascade, nên một bản copy trong
 * FE sẽ lệch ngày một tầng thêm mã mới.
 */
export interface KbUnansweredPage {
  unanswered: KbUnansweredRow[];
  /** Số dòng của TRANG này. */
  count: number;
  /** Số dòng KHỚP BỘ LỌC (có thể > `count`). */
  total: number;
  /** `limit` backend thực sự dùng sau khi kẹp (≤ 500). */
  limit: number;
  reasons: string[];
}

/** Bộ lọc backlog — dùng CHUNG cho danh sách và cho lần xuất (một bộ vị từ). */
export interface KbUnansweredFilters {
  limit?: number;
  include_resolved?: boolean;
  /** `YYYY-MM-DD`, **bao gồm** cả ngày này (ngày làm việc `Asia/Ho_Chi_Minh`). */
  date_from?: string;
  date_to?: string;
  /** Khớp CHÍNH XÁC một mã trong `KbUnansweredPage.reasons`. */
  reason?: string;
  category_id?: number;
  /** kb-learning-loop R-2 — mã nhóm của bộ luật (`GET /kb/unanswered/groups`); lạ ⇒ 422. */
  group?: string;
}

/** Định dạng tệp xuất backlog (`?format=`); giá trị khác ⇒ 422. */
export type KbExportFormat = "xlsx" | "csv";

/** Tệp nhị phân đã tải về + tên tệp để lưu. */
export interface KbExportFile {
  blob: Blob;
  filename: string;
}
