/**
 * Giá trị trễ (debounce) cho ô gõ chữ có gọi API: chỉ đổi sau khi người dùng NGỪNG gõ
 * `delayMs` ms, nên gõ cả từ chỉ tốn MỘT request thay vì một request mỗi phím.
 * (`useDeferredValue` của React KHÔNG debounce — nó chỉ hạ ưu tiên render.)
 * Lần render đầu trả ngay giá trị ban đầu (vd bộ lọc khôi phục từ URL không bị trễ).
 */
import { useEffect, useState } from "react";

export const TEXT_DEBOUNCE_MS = 300;

export function useDebouncedValue<T>(value: T, delayMs: number = TEXT_DEBOUNCE_MS): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}
