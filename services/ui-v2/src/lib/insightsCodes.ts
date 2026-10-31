/**
 * Đổi mã máy mà backend phân tích trả về (lý do điểm nghẽn, cảnh báo giá trị) sang câu người dùng
 * đọc được theo ngôn ngữ đang chọn (R-1, `en == vi`). Nguồn mã:
 *   • lý do điểm nghẽn  ← services/runtime/analytics/bottleneck_service.py (`pending_over_sla`)
 *   • cảnh báo giá trị   ← services/runtime/metrics/value_service.py (`assumptions not configured`)
 * Mã lạ KHÔNG bao giờ được in nguyên ra màn hình: thay bằng câu trung tính (G0 inv. 4).
 */
import { defineMessages, t } from "@/lib/i18n";

const MSG = defineMessages({
  pendingOverSla: { id: "misc.insights.reason.pending-over-sla", defaultMessage: "Còn yêu cầu duyệt chờ quá hạn", description: "Lý do điểm nghẽn: có yêu cầu duyệt đang chờ quá thời hạn cam kết (mã pending_over_sla)" },
  otherReason: { id: "misc.insights.reason.other", defaultMessage: "Lý do khác của hệ thống", description: "Lý do điểm nghẽn là một mã hệ thống chưa có bản dịch" },
  otherWarning: { id: "misc.insights.warning.other", defaultMessage: "Hệ thống có thêm một lưu ý chưa có bản dịch.", description: "Cảnh báo số liệu giá trị là một chuỗi hệ thống chưa có bản dịch" },
});

/** Lý do đã biết, khoá theo mã backend phát ra. */
const REASON_LABELS = { pending_over_sla: MSG.pendingOverSla } as const;

/** Cảnh báo đã biết mà UI đã nói bằng băng riêng ⇒ không in lại (giá trị `null`). */
const KNOWN_WARNINGS: Record<string, null> = { "assumptions not configured": null };

/** Dạng mã máy: không khoảng trắng, nối bằng `_`, `.`, `:` hoặc `-` (vd `pending_over_sla`). */
const MACHINE_CODE = /^[a-z][a-z0-9]*(?:[_.:-][a-z0-9]+)+$/;

/**
 * Nhãn một lý do điểm nghẽn. Lý do đến từ chính sách có thể là câu người viết (`chờ người duyệt`) ⇒
 * giữ nguyên; chỉ mã máy lạ mới đổi sang câu trung tính.
 */
export function bottleneckReasonLabel(reason: string): string {
  const known = (REASON_LABELS as Record<string, (typeof REASON_LABELS)[keyof typeof REASON_LABELS]>)[reason];
  if (known) return t(known);
  return MACHINE_CODE.test(reason) ? t(MSG.otherReason) : reason;
}

/** Nhãn một cảnh báo của tab Giá trị; `null` = đã có băng riêng, không in lại. */
export function valueWarningLabel(warning: string): string | null {
  if (warning in KNOWN_WARNINGS) return KNOWN_WARNINGS[warning];
  return t(MSG.otherWarning);
}
