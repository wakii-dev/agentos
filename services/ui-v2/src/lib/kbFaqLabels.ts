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
import { fmtDateTime } from "@/lib/format";
import type { KbDepartmentLevel, KbFaqReviewState } from "@/lib/kbLifecycleTypes";

/**
 * Nhãn trạng thái FAQ theo R-6 (#9) — chữ người duyệt dùng, không phải chữ của
 * cổng tự động: `candidate` là hàng CHỜ DUYỆT (dù do cổng sinh hay người sửa lại
 * gửi lên), `published` là ĐÃ DUYỆT.
 */
const FAQ_STATUS_LABELS: Record<string, string> = {
  candidate: "Chờ duyệt",
  published: "Đã duyệt",
  // spec kb-doc-faq-lifecycle R-2: `rejected` = Huỷ (mã lý do, trạng thái cuối) và
  // `retracted` = Đã gỡ — chữ của tài liệu nghiệp vụ, không còn "Từ chối" / "Đã rút".
  rejected: "Huỷ",
  changes_requested: "Yêu cầu chỉnh sửa",
  retracted: "Đã gỡ",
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
  // kb-quality-wave-2 R-19 + kb-doc-faq-lifecycle D-14 (kb_gate_log.decision).
  submitted: "Gửi duyệt",
  stage_approved: "Duyệt qua bước",
  overridden: "Vượt cổng bám văn bản",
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
  // spec kb-doc-faq-lifecycle
  cancel: "Huỷ",
  remove: "Gỡ",
  override_gate: "Vượt cổng (kèm lý do)",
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

/** `kb_faq.origin_kind` (R-18) → nguồn sinh hiển thị. */
const FAQ_ORIGIN_KIND_LABELS: Record<string, string> = {
  AI: "AI sinh",
  LEAD: "AI sinh (văn bản của Trưởng bộ phận)",
  MANUAL_AUTHOR: "Nhân viên thêm",
  MANUAL_LEAD: "Trưởng bộ phận thêm",
};

/** `kb_faq.removal_code` (R-8, §6.2) → vì sao FAQ rời tra cứu. */
const FAQ_REMOVAL_CODE_LABELS: Record<string, string> = {
  HR_GO_LE: "Trưởng bộ phận gỡ",
  CLEAR_TAI_LAI_FILE: "Gỡ do tải lại tệp",
  CASCADE_VB_GO: "Văn bản bị gỡ",
  CASCADE_HET_HL: "Văn bản hết hiệu lực",
  CASCADE_THAY_THE: "Văn bản bị thay thế",
  CASCADE_TU_CHOI_THAY_THE: "Từ chối văn bản thay thế",
  MIGRATED: "Gỡ trước khi chuyển dữ liệu",
};

export const faqOriginKindLabel = (v: string): string => FAQ_ORIGIN_KIND_LABELS[v] ?? v;
export const faqRemovalCodeLabel = (v: string): string => FAQ_REMOVAL_CODE_LABELS[v] ?? v;
export const faqStatusLabel = (v: string): string => FAQ_STATUS_LABELS[v] ?? v;
export const faqStatusTone = (v: string): string => FAQ_STATUS_TONE[v] ?? "bg-line-soft text-muted";
/** Nhãn nút cho một mã thao tác của server (R-25). Mã lạ ⇒ hiện nguyên trạng. */
export const faqActionLabel = (v: string): string => FAQ_ACTION_LABELS[v] ?? v;
export const gateDecisionLabel = (v: string): string => GATE_DECISION_LABELS[v] ?? v;
export const gateReasonLabel = (v: string): string =>
  GATE_REASON_LABELS[v] ?? FAQ_REMOVAL_CODE_LABELS[v] ?? (v || "—");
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

/**
 * Câu tiếng Việt gắn với mã lỗi — chỉ dùng khi backend KHÔNG kèm `message_vi`.
 *
 * `FORBIDDEN_FAQ_EDIT` (#10) là lỗi hay gặp nhất của HR: trước đây màn chỉ hiện
 * "Không lưu được FAQ", nên người dùng tưởng dữ liệu sai trong khi gốc là thiếu
 * quyền `kb.faq.edit`.
 */
export const ERROR_CODE_MESSAGES: Record<string, string> = {
  FORBIDDEN_FAQ_EDIT: "Anh chị chưa có quyền sửa FAQ (kb.faq.edit) — liên hệ quản trị nền tảng để được cấp quyền.",
  FAQ_NOT_FOUND: "Không tìm thấy FAQ này (có thể đã bị xoá hoặc thuộc đơn vị khác).",
  INVALID_TRANSITION: "Trạng thái hiện tại của FAQ không cho phép thao tác này.",
  PARAPHRASE_UNAVAILABLE: "Tím chưa đề xuất được cách hỏi lúc này — vui lòng thử lại sau ít phút.",
  VALIDATION_ERROR: "Dữ liệu chưa hợp lệ.",
  CATEGORY_IS_SHARED: "Danh mục dùng chung không sửa trực tiếp được.",
  SHORTHAND_SHARED_READONLY: "Mục dùng chung không sửa trực tiếp được.",
  // R-19 — chuỗi phê duyệt. Backend LUÔN kèm `message_vi` cho các mã này (và
  // `stage_key` + `required_role` với 403), nên đây chỉ là lưới cuối khi phong bì
  // lỗi bị proxy/ingress làm mất.
  FORBIDDEN_APPROVAL_STAGE: "Bước duyệt này thuộc vai khác — anh chị không quyết được ở đây.",
  STAGE_NOT_EDITABLE: "Bước duyệt này chỉ soát, không sửa được nội dung FAQ.",
  NOT_IN_CHAIN: "FAQ này không còn chờ ở bước duyệt nào (đã phát hành hoặc đã từ chối).",
  WRONG_GRANULARITY: "Bước duyệt này không nhận thao tác đó — kiểm lại duyệt từng câu hay theo văn bản.",
  NOTHING_PENDING: "Không còn câu nào của văn bản này chờ ở bước duyệt đó.",
  STAGE_NOT_FOUND: "Không có bước duyệt này đang hoạt động.",
  ALREADY_PUBLISHED: "FAQ đang được dùng để trả lời — hãy gỡ hoặc yêu cầu chỉnh sửa trước.",
  NO_CHAIN: "Đơn vị chưa cấu hình chuỗi phê duyệt FAQ.",
  // R-13 — chuỗi theo danh mục + phân tách nhiệm vụ. Backend luôn kèm `message_vi`
  // (có nêu tên danh mục / tên bước trước), đây là lưới cuối.
  STAGE_AMBIGUOUS: "Bước duyệt chỉ cấu hình theo danh mục mà nội dung này chưa có danh mục — hệ thống không chọn hộ.",
  FORBIDDEN_SOD: "Bước này yêu cầu người duyệt khác người đã xử lý ở bước trước.",
  STAGE_IS_SHARED: "Bước dùng chung không sửa trực tiếp được — tạo bước riêng của đơn vị với cùng mã.",
  // R-26a — xuất backlog quá trần: fail-loud thay vì cắt bớt danh sách việc.
  // spec kb-doc-faq-lifecycle — vòng đời Văn bản & FAQ. Backend luôn kèm `message_vi`
  // (STALE_VERSION nêu tên người + thời điểm), đây là lưới cuối khi phong bì bị mất.
  STALE_VERSION: "Bản ghi vừa được người khác xử lý — hãy tải lại rồi thao tác tiếp.",
  GATE_BLOCKED: "Nội dung chưa bám văn bản nguồn nên chưa duyệt được.",
  FAQ_TERMINAL: "FAQ đã huỷ hoặc đã gỡ — không thao tác thêm được.",
  FINAL_STAGE_ONLY: "Chỉ Trưởng bộ phận (Cấp 2) được thao tác với FAQ này.",
  FORBIDDEN_DEPARTMENT: "Anh chị không thuộc phòng ban sở hữu nội dung này.",
  ADMIN_READ_ONLY: "Quản trị nền tảng chỉ xem và cấu hình, không duyệt hay sửa nội dung.",
  OVERRIDE_FORBIDDEN: "Chỉ người ở bước duyệt cuối được vượt cổng bám văn bản.",
  SEND_BACK_DISABLED: "Chuỗi duyệt không có bước trả lại — hãy sửa trực tiếp hoặc huỷ kèm lý do.",
  NOT_PUBLISHED: "Chỉ gỡ được FAQ đang ở trạng thái Đã duyệt.",
  DOCUMENT_NOT_ELIGIBLE: "Văn bản này chưa thêm FAQ được (đang chờ duyệt OCR, đang xử lý hoặc đã kết thúc).",
  USE_LIFECYCLE_ROUTE: "Văn bản theo vòng đời: sửa ngày hoặc gỡ bằng thao tác riêng của văn bản.",
  LEAD_ONLY: "Chỉ Trưởng bộ phận (Cấp 2) được thực hiện thao tác này.",
  FORBIDDEN_LEVEL: "Anh chị chưa được gán cấp duyệt trong phòng ban này.",
  DOCUMENT_TERMINAL: "Văn bản đã kết thúc vòng đời — không thao tác thêm được.",
  DOCUMENT_SERVING: "Văn bản đang được tra cứu — không tải lại tệp được.",
  NOT_LIFECYCLE_MANAGED: "Văn bản này không theo vòng đời mới.",
  NOT_A_REPLACEMENT: "Văn bản này không thay thế văn bản nào.",
  REPLACEMENT_NOT_READY: "Văn bản thay thế chưa đủ điều kiện (chưa xử lý xong hoặc còn FAQ chưa duyệt).",
  ALREADY_CONFIRMED: "Việc thay thế đã được xác nhận trước đó.",
  REPLACEMENT_RESOLVED: "Việc thay thế đã được xử lý xong.",
  REPLACEMENT_IN_PROGRESS: "Văn bản cũ đang có một bản thay thế khác chờ xử lý.",
  DOCUMENT_NOT_IN_OCR_REVIEW: "Văn bản không còn ở hàng chờ duyệt OCR.",
  EXPIRY_PASSED: "Văn bản đã quá ngày hết hiệu lực — không duyệt được.",
  SELF_GRANT_FORBIDDEN: "Không tự cấp hoặc tự đổi quyền thành viên phòng ban của chính mình.",
  ROW_IS_SHARED: "Giá trị mặc định dùng chung không sửa trực tiếp — tạo giá trị riêng cùng mã để ghi đè.",
  MEMBER_ALREADY_ACTIVE: "Người này đang có một vai khác còn hiệu lực trong phòng ban.",
  BACKLOG_EXPORT_TOO_LARGE: "Số câu khớp bộ lọc vượt giới hạn mỗi lần xuất — hãy thu hẹp khoảng ngày rồi xuất lại.",
};

// ── spec kb-doc-faq-lifecycle (R-1, R-2, R-7, R-17, R-21) ────────────────────

/**
 * 5 trạng thái FAQ của tài liệu nghiệp vụ (R-2) — SERVER tính (`review_state` trên hàng
 * `GET /kb/faq` / hàng chờ duyệt, `faq_review_state.review_state`); màn KHÔNG tự suy
 * Mở / Chờ duyệt. `null` (chuỗi duyệt không xác định) ⇒ màn hiện nhãn thô của `status`.
 */
export type FaqLifecycleState = KbFaqReviewState;

export const FAQ_LIFECYCLE_STATES: readonly FaqLifecycleState[] = [
  "open", "pending", "approved", "cancelled", "removed",
];

const FAQ_LIFECYCLE_LABELS: Record<FaqLifecycleState, string> = {
  open: "Mở", pending: "Chờ duyệt", approved: "Đã duyệt", cancelled: "Huỷ", removed: "Đã gỡ",
};

const FAQ_LIFECYCLE_TONE: Record<FaqLifecycleState, string> = {
  open: "bg-status-info-bg text-status-info",
  pending: "bg-status-warn-bg text-status-warn",
  approved: "bg-status-ok-bg text-status-ok",
  cancelled: "bg-status-err-bg text-status-err",
  removed: "bg-line-soft text-muted",
};

export const faqLifecycleLabel = (v: FaqLifecycleState): string => FAQ_LIFECYCLE_LABELS[v];
export const faqLifecycleTone = (v: FaqLifecycleState): string => FAQ_LIFECYCLE_TONE[v];

/** 8 trạng thái văn bản (R-1, `kb_document.lifecycle_status`). */
const DOC_LIFECYCLE_LABELS: Record<string, string> = {
  ocr_review: "Chờ duyệt OCR",
  ocr_rejected: "Từ chối duyệt OCR",
  pending_effective: "Chờ hiệu lực",
  effective: "Hiệu lực",
  removed: "Đã gỡ",
  expired: "Hết hiệu lực",
  superseded: "Bị thay thế",
  replace_rejected: "Từ chối thay thế",
};

const DOC_LIFECYCLE_TONE: Record<string, string> = {
  ocr_review: "bg-status-warn-bg text-status-warn",
  pending_effective: "bg-status-info-bg text-status-info",
  effective: "bg-status-ok-bg text-status-ok",
};

export const DOC_LIFECYCLE_STATES: readonly string[] = Object.keys(DOC_LIFECYCLE_LABELS);
/** Mã lạ hiện nguyên trạng; `null` (văn bản trước vòng đời) ⇒ "Chưa theo vòng đời". */
export const docLifecycleLabel = (v: string | null | undefined): string =>
  (v ? DOC_LIFECYCLE_LABELS[v] ?? v : "Chưa theo vòng đời");
export const docLifecycleTone = (v: string | null | undefined): string =>
  (v ? DOC_LIFECYCLE_TONE[v] ?? "bg-line-soft text-muted" : "bg-line-soft text-muted");

/** `cancel_by_level` (R-7): ai huỷ. */
export const faqCancelLevelLabel = (level: number | null | undefined): string =>
  (level === 2 ? "Trưởng bộ phận (Cấp 2)" : level === 1 ? "Nhân viên soạn (Cấp 1)" : "—");

/**
 * Mã hiển thị FAQ `<VB>-Fnnn` (R-21) — SERVER ghép (`display_code`). Hàng chưa được cấp
 * số (FAQ trước vòng đời) ⇒ nói rõ "chưa có mã", không bịa số và không lộ id nội bộ.
 */
export function faqCodeOf(row: { display_code?: string | null }): string {
  return row.display_code || "FAQ chưa có mã";
}

/** Cấp trong phòng ban (ADR-0097, `GET /kb/me/permissions`). */
export const KB_LEVEL_LABELS: Record<KbDepartmentLevel, string> = {
  author: "Nhân viên soạn (Cấp 1)",
  lead: "Trưởng bộ phận (Cấp 2)",
};

/** Câu R-17 / BR-19 khi bản ghi đã được người khác xử lý (409 `STALE_VERSION`). */
export function staleVersionText(by: string | null | undefined, at: string | null | undefined): string {
  const who = (by || "").trim() || "người khác";
  const when = at ? fmtDateTime(at) : "";
  return `Đã được ${who} xử lý${when ? ` lúc ${when}` : ""}. Màn đã tải lại bản mới nhất — xem lại rồi thao tác tiếp.`;
}
