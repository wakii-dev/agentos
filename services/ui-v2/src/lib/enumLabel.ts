/**
 * Nhãn cho giá trị enum DO MÁY CHỦ TRẢ — MỘT chỗ để giá trị mới ở backend không bao giờ làm sập trang.
 *
 * `t(TABLE[value])` với `value` ngoài bảng ⇒ `t(undefined)` ⇒ ném `TypeError` lúc render và ErrorBoundary
 * che cả trang (#1682: `token_strategy = runner_pat` làm sập /admin/mcp-servers). `enumLabel` trả nhãn
 * dịch khi có, còn không thì mã gốc đã làm đẹp ("some_new_value" → "Some new value"); không bao giờ ném.
 * Mã gốc luôn tra lại được: cho nó vào `title` nơi hiển thị.
 */
import { t, type MessageDescriptor } from "@/lib/i18n";

/** "some_new-value" → "Some new value"; chuỗi đã là chữ người đọc (có dấu cách/hoa/dấu tiếng Việt) giữ nguyên. */
export function prettifyCode(code: string): string {
  if (!/^[a-z0-9_.:-]+$/.test(code)) return code || "—";
  const spaced = code.replace(/[._:-]+/g, " ").trim();
  return spaced ? spaced.charAt(0).toUpperCase() + spaced.slice(1) : "—";
}

export function enumLabel(
  table: Readonly<Record<string, MessageDescriptor | undefined>>,
  value: string | null | undefined,
): string {
  if (value == null || value === "") return "—";
  const descriptor = Object.prototype.hasOwnProperty.call(table, value) ? table[value] : undefined;
  return descriptor ? t(descriptor) : prettifyCode(value);
}
