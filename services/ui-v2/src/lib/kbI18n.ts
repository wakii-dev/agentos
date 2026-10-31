/**
 * Bảng nhãn của kho văn bản theo ngôn ngữ hiện hành (spec ui-i18n-en R-2/R-3, ADR-0100).
 *
 * Nhiều bảng `Record<mã, string>` của `lib/kb*.ts` được nhiều màn và test đọc thẳng
 * (`ERROR_CODE_MESSAGES[code]`, `TIM.role`…). Giữ nguyên kiểu đó nhưng mỗi khoá là một
 * GETTER gọi `t()` lúc ĐỌC — không dịch lúc nạp module (đổi ngôn ngữ không bị "đóng băng"),
 * cùng cách `NavItem.label` của `lib/nav.ts`.
 */
import { t, type MessageDescriptor } from "@/lib/i18n";

/** `{khoá: descriptor}` ⇒ `{khoá: chữ đã dịch}` (getter, liệt kê được, chỉ đọc). */
export function translatedTable<K extends string>(
  messages: Readonly<Record<K, MessageDescriptor>>,
): Readonly<Record<K, string>> {
  const out = {} as Record<K, string>;
  for (const key of Object.keys(messages) as K[]) {
    Object.defineProperty(out, key, { get: () => t(messages[key]), enumerable: true });
  }
  return out;
}

/** Tra nhãn theo mã của server; mã lạ ⇒ `fallback` (thường là chính mã — không ẩn đi). */
export function labelOf(
  messages: Readonly<Record<string, MessageDescriptor>>, code: string, fallback: string = code,
): string {
  return Object.prototype.hasOwnProperty.call(messages, code) ? t(messages[code]) : fallback;
}

/** Nhãn `{text, cls}` với `text` dịch lúc đọc (getter) — dùng cho bảng nhãn + tông màu. */
export function kbLabel(text: MessageDescriptor, cls: string): { readonly text: string; cls: string } {
  return { get text() { return t(text); }, cls };
}
