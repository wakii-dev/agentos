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

/** Cảnh báo đã biết, khoá theo MÃ ổn định (`warning_codes`); `null` = UI đã nói bằng băng riêng ⇒ không in lại. */
const KNOWN_WARNINGS: Record<string, null> = { assumptions_not_configured: null };

/**
 * DỰ PHÒNG chuyển tiếp (#1700): backend cũ chưa trả `warning_codes`, chỉ có câu EN trong `warnings`.
 * Câu → mã tương ứng; câu lạ giữ nguyên (sẽ ra câu trung tính vì không phải mã đã biết).
 * TODO(#1700 bước 5): xoá bảng này + nhánh `warnings` sau khi backend gộp (#1676) đã deploy.
 */
const LEGACY_WARNING_TEXT_TO_CODE: Record<string, string> = { "assumptions not configured": "assumptions_not_configured" };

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

/** Nhãn một cảnh báo của tab Giá trị theo MÃ; `null` = đã có băng riêng, không in lại. Mã lạ ⇒ câu trung tính. */
export function valueWarningLabel(code: string): string | null {
  if (Object.prototype.hasOwnProperty.call(KNOWN_WARNINGS, code)) return KNOWN_WARNINGS[code];
  return t(MSG.otherWarning);
}

/** Mã cảnh báo của một summary: `warning_codes` nếu backend có, không thì suy từ câu EN cũ. */
export function valueWarningCodes(summary: { warning_codes?: string[]; warnings?: string[] } | undefined): string[] {
  if (!summary) return [];
  if (summary.warning_codes) return summary.warning_codes;
  return (summary.warnings ?? []).map((w) => LEGACY_WARNING_TEXT_TO_CODE[w] ?? w);
}
