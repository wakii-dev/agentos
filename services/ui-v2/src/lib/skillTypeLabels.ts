/**
 * Tên hiển thị của loại kỹ năng DỰNG SẴN (registry `services/runtime/skill_types/`).
 *
 * Máy chủ trả `display_name` tiếng Việt cố định ⇒ giao diện EN lẫn chữ Việt (#1673). Loại dựng
 * sẵn tra theo `type_id` qua `t()`; loại do tenant đề xuất/đăng ký (không có trong bảng) là DỮ LIỆU
 * người dùng đặt ⇒ giữ nguyên tên máy chủ trả. Thêm loại dựng sẵn mới ⇒ thêm vào bảng dưới.
 */
import { translatedTable } from "@/lib/kbI18n";
import { currentLocale, defineMessages } from "@/lib/i18n";
import { prettifyCode } from "@/lib/enumLabel";

const MSG = defineMessages({
  formUpload: { id: "work.skill-type.form-upload", defaultMessage: "Nhận file từ người dùng", description: "Tên loại kỹ năng `form_upload`" },
  fetch: { id: "work.skill-type.fetch", defaultMessage: "Thu thập dữ liệu", description: "Tên loại kỹ năng `fetch`" },
  detect: { id: "work.skill-type.detect", defaultMessage: "Phát hiện bất thường", description: "Tên loại kỹ năng `detect`" },
  mapping: { id: "work.skill-type.mapping", defaultMessage: "Ánh xạ cột", description: "Tên loại kỹ năng `mapping`" },
  narrative: { id: "work.skill-type.narrative", defaultMessage: "Tường thuật AI", description: "Tên loại kỹ năng `narrative`" },
  reconcile: { id: "work.skill-type.reconcile", defaultMessage: "Đối soát", description: "Tên loại kỹ năng `reconcile`" },
  approval: { id: "work.skill-type.approval", defaultMessage: "Phê duyệt", description: "Tên loại kỹ năng `approval`" },
  transform: { id: "work.skill-type.transform", defaultMessage: "Chuẩn hoá dữ liệu", description: "Tên loại kỹ năng `transform`" },
  report: { id: "work.skill-type.report", defaultMessage: "Xuất báo cáo", description: "Tên loại kỹ năng `report`" },
  action: { id: "work.skill-type.action", defaultMessage: "Hành động", description: "Tên loại kỹ năng `action`" },
  notify: { id: "work.skill-type.notify", defaultMessage: "Thông báo", description: "Tên loại kỹ năng `notify`" },
  sentinel: { id: "work.skill-type.sentinel", defaultMessage: "Giám sát liên tục", description: "Tên loại kỹ năng `sentinel`" },
  evaluator: { id: "work.skill-type.evaluator", defaultMessage: "Đánh giá chất lượng", description: "Tên loại kỹ năng `evaluator`" },
  dbInsert: { id: "work.skill-type.db-insert", defaultMessage: "Lưu vào Database", description: "Tên loại kỹ năng `db_insert`" },
  datasetSink: { id: "work.skill-type.dataset-sink", defaultMessage: "Lưu vào kho dữ liệu kỳ", description: "Tên loại kỹ năng `dataset_sink`" },
  datasetSource: { id: "work.skill-type.dataset-source", defaultMessage: "Đọc kho dữ liệu kỳ", description: "Tên loại kỹ năng `dataset_source`" },
  extractor: { id: "work.skill-type.extractor", defaultMessage: "Trích xuất trường dữ liệu", description: "Tên loại kỹ năng `extractor`" },
});

const BUILTIN_NAMES: Readonly<Record<string, string>> = translatedTable({
  form_upload: MSG.formUpload,
  fetch: MSG.fetch,
  detect: MSG.detect,
  mapping: MSG.mapping,
  narrative: MSG.narrative,
  reconcile: MSG.reconcile,
  approval: MSG.approval,
  transform: MSG.transform,
  report: MSG.report,
  action: MSG.action,
  notify: MSG.notify,
  sentinel: MSG.sentinel,
  evaluator: MSG.evaluator,
  db_insert: MSG.dbInsert,
  dataset_sink: MSG.datasetSink,
  dataset_source: MSG.datasetSource,
  extractor: MSG.extractor,
});

/** Tên loại kỹ năng theo ngôn ngữ hiện tại; loại ngoài bảng ⇒ `serverName` (rồi tới chính mã). */
export function skillTypeName(typeId: string, serverName?: string | null): string {
  return Object.prototype.hasOwnProperty.call(BUILTIN_NAMES, typeId)
    ? BUILTIN_NAMES[typeId]
    : (serverName || typeId);
}

/**
 * Nhãn nhóm (category) của loại kỹ năng theo ngôn ngữ giao diện (#1701). Máy chủ trả `category` (mã) +
 * `category_label` (VI cố định) + `category_label_en`: EN KHÔNG được dùng nhãn VI. Thiếu nhãn của ngôn ngữ
 * đang chọn ⇒ mã đã làm đẹp; không có cả mã ⇒ `null` (không hiện badge).
 */
export function skillTypeCategoryLabel(
  st: { category?: string | null; category_label?: string | null; category_label_en?: string | null },
): string | null {
  const localized = currentLocale() === "en" ? st.category_label_en : st.category_label;
  if (localized) return localized;
  return st.category ? prettifyCode(st.category) : null;
}
