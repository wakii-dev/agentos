import { type MessageDescriptor } from "@/lib/i18n";

/** Cổng quyền của một mục nav / route: một permission, hoặc "một trong" các permission. */
export type CapabilityGate = string | readonly string[];

/** MỘT hàm kiểm cổng cho cả bộ lọc nav lẫn route gate: không khai ⇒ qua. */
export function capabilityAllowed(gate: CapabilityGate | undefined, can: (permission: string) => boolean): boolean {
  if (gate === undefined) return true;
  return typeof gate === "string" ? can(gate) : gate.some(can);
}

/** Một mục điều hướng chính của Portal. */
export interface NavItem {
  to: string;
  /** Nhãn dạng descriptor (dịch lúc render qua `t()`). */
  message: MessageDescriptor;
  /** Permission bắt buộc để THẤY mục này — chỉ là lớp hiển thị, quyết định truy cập ở backend. */
  gate?: CapabilityGate;
}

/** Bộ khung (donor skeleton): không còn mục nav sản phẩm nào. */
export const NAV_ITEMS: readonly NavItem[] = [];
