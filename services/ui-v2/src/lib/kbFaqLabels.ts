/**
 * Nhãn tiếng Việt cho các TỪ VỰNG ĐÓNG của backend (trạng thái / thao tác / verdict
 * cổng / lý do / loại mâu thuẫn) + chữ cột "Nguồn" — tách khỏi `lib/kbFaqApi.ts`
 * (rules.md §6.2 budget). Không đổi hành vi: `kbFaqApi.ts` re-export mọi helper ở
 * đây nên caller import `@/lib/kbFaqApi` vẫn thấy đúng các hàm này.
 *
 * MỘT chỗ ánh xạ mã → nhãn cho mọi màn FAQ (rules.md §13.1.5): mã lạ hiện NGUYÊN
 * TRẠNG thay vì ẩn đi, để một thao tác/verdict backend mới không âm thầm biến mất.
 */
import { withoutCellCoords } from "@/lib/kbCellCoords";

/**
 * Nhãn trạng thái FAQ theo R-6 (#9) — chữ người duyệt dùng, không phải chữ của
 * cổng tự động: `candidate` là hàng CHỜ DUYỆT (dù do cổng sinh hay người sửa lại
 * gửi lên), `published` là ĐÃ DUYỆT.
 */
const FAQ_STATUS_LABELS: Record<string, string> = {
  candidate: "Chờ duyệt",
  published: "Đã duyệt",
  rejected: "Từ chối",
  changes_requested: "Yêu cầu chỉnh sửa",
  retracted: "Đã rút",
  archived: "Lưu trữ",
  deleted: "Đã xoá",
};

/** Tông màu theo trạng thái — semantic token (rules.md §3.7), một chỗ duy nhất. */
const FAQ_STATUS_TONE: Record<string, string> = {
  published: "bg-status-ok-bg text-status-ok",
  rejected: "bg-status-err-bg text-status-err",
  changes_requested: "bg-status-warn-bg text-status-warn",
  retracted: "bg-status-warn-bg text-status-warn",
  candidate: "bg-status-info-bg text-status-info",
  archived: "bg-line-soft text-muted",
  deleted: "bg-status-err-bg text-status-err",
};

const GATE_DECISION_LABELS: Record<string, string> = {
  published: "Xuất bản",
  rejected: "Từ chối",
  retracted: "Gỡ",
  restored: "Khôi phục",
  superseded: "Bị thay thế",
  changes_requested: "Yêu cầu chỉnh sửa",
  deleted: "Đã xoá",
  // wave-4 T-4 — nhật ký vòng đời văn bản (`subject_kind='document'`).
  created: "Tạo mới",
  reingested: "Nạp lại",
  recategorized: "Đổi danh mục",
};

/**
 * Tên nút tiếng Việt cho từng thao tác trong `faq_store.FAQ_ACTIONS` (R-25). FE ánh
 * xạ TỪ VỰNG của server sang nhãn ở MỘT chỗ; mã thao tác lạ hiện nguyên trạng thay
 * vì ẩn đi (để một thao tác backend mới không âm thầm biến mất khỏi màn).
 */
const FAQ_ACTION_LABELS: Record<string, string> = {
  edit: "Sửa",
  approve: "Duyệt",
  request_changes: "Yêu cầu chỉnh sửa",
  retract: "Gỡ",
  restore: "Khôi phục",
  acknowledge: "Xác nhận vẫn đúng",
  delete: "Xoá",
};

/** `faq_gate.REASONS` → tiếng Việt. Mã lạ được hiện nguyên trạng, không ẩn đi. */
const GATE_REASON_LABELS: Record<string, string> = {
  ok: "Đạt đủ 5 điều kiện",
  answer_empty: "Đáp án rỗng",
  answer_not_verbatim: "Đáp án không phải trích nguyên văn",
  claim_not_in_source: "Số/ngày không có trong mục nguồn",
  fact_value_unverified: "Giá trị không nằm trong đoạn bằng chứng",
  scope_mismatch: "Phạm vi trích được khác cấu hình nguồn",
  no_scope: "Văn bản nguồn chưa khai phạm vi",
  conflict: "Mâu thuẫn cùng phạm vi",
  source_not_effective: "Văn bản nguồn không còn hiệu lực",
  source_changed: "Mục nguồn đã thay đổi",
  section_missing: "Không tìm thấy mục nguồn",
  duplicate: "Trùng nội dung đã có",
  answer_heading_only: "Đáp án chỉ là tiêu đề, chưa có nội dung",
  question_missing_qualifier: "Câu hỏi thiếu điều kiện (cấp bậc/đối tượng) của mục",
  negative_feedback: "Nhiều lượt 👎",
  manual: "Người dùng thao tác",
  // kb-faq-admin-restore R-8 — `etl_v2.repair_ocr_status` (văn bản OCR kẹt ở "Đang xử lý"
  // sau ETL được đưa lại hàng "Chờ duyệt OCR"); dòng nhật ký `subject_kind='document'`.
  etl_ocr_status_repair: "Đưa lại hàng chờ duyệt OCR sau chuyển dữ liệu từ v2",
};

const CONFLICT_KIND_LABELS: Record<string, string> = {
  value: "Khác giá trị cùng phạm vi",
  doc_date: "Không xếp được thứ tự theo ngày",
};

export const faqStatusLabel = (v: string): string => FAQ_STATUS_LABELS[v] ?? v;
export const faqStatusTone = (v: string): string => FAQ_STATUS_TONE[v] ?? "bg-line-soft text-muted";
/** Nhãn nút cho một mã thao tác của server (R-25). Mã lạ ⇒ hiện nguyên trạng. */
export const faqActionLabel = (v: string): string => FAQ_ACTION_LABELS[v] ?? v;
export const gateDecisionLabel = (v: string): string => GATE_DECISION_LABELS[v] ?? v;
export const gateReasonLabel = (v: string): string => GATE_REASON_LABELS[v] ?? (v || "—");
export const conflictKindLabel = (v: string): string => CONFLICT_KIND_LABELS[v] ?? v;

/**
 * Chữ hiện ở cột "Nguồn" của mọi màn FAQ (tab FAQ · hàng chờ duyệt · Sửa FAQ) —
 * MỘT chỗ cho cả ba, R-5.
 *
 * Nhãn là của BACKEND (`section_label` / `source_section_label`, dựng bằng
 * `kb_citation_compact.section_label` — đúng luật chip trích dẫn trong chat). FE
 * **không** tự cắt `· dòng N` ra khỏi thang mục: đó là bề mặt nhãn thứ hai mà
 * rules.md §13.1 cấm, và là cách hai màn gọi một mục bằng hai tên.
 *
 * Ba trạng thái, phân biệt bằng `??` (KHÔNG phải `||`) — y như `CitationList`:
 *  - có nhãn ⇒ hiện nhãn;
 *  - nhãn `""` ⇒ backend đã kết luận "không có lá đọc được" ⇒ trả `""` để nơi gọi
 *    hiện dấu "—", KHÔNG rơi về thang mục thô (rơi về chính là in ra "dòng 154");
 *  - THIẾU khoá (backend trước đợt này) ⇒ rơi về `section_path`, qua `withoutCellCoords`
 *    (chắn hiển thị dùng chung, mirror `kb_cell_coords.without_coords`) để không rò toạ độ.
 */
export function faqSectionLabel(
  label: string | null | undefined, path: string | null | undefined,
): string {
  return withoutCellCoords(label ?? path).trim();
}
