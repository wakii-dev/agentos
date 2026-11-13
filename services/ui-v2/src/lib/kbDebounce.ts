/**
 * Giá trị trễ (debounce) cho ô gõ chữ có gọi API: chỉ đổi sau khi người dùng NGỪNG gõ
 * `delayMs` ms, nên gõ cả từ chỉ tốn MỘT request thay vì một request mỗi phím.
 * (`useDeferredValue` của React KHÔNG debounce — nó chỉ hạ ưu tiên render.)
 * Lần render đầu trả ngay giá trị ban đầu (vd bộ lọc khôi phục từ URL không bị trễ).
 */
import { useEffect, useRef, useState } from "react";

export const TEXT_DEBOUNCE_MS = 300;

export function useDebouncedValue<T>(value: T, delayMs: number = TEXT_DEBOUNCE_MS): T {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

/**
 * Ô tìm của một bộ lọc: sau khi người dùng NGỪNG gõ, gọi `commit(giá trị trễ)` — luôn là
 * `commit` của lần render MỚI NHẤT, nên đổi bộ lọc khác trong lúc chờ không bị bộ lọc cũ
 * (giữ trong closure của timer) ghi đè lại. `commit` tự so với giá trị đang áp.
 */
export function useDebouncedCommit<T>(value: T, commit: (debounced: T) => void,
  delayMs: number = TEXT_DEBOUNCE_MS): void {
  const debounced = useDebouncedValue(value, delayMs);
  const latest = useRef(commit);
  useEffect(() => { latest.current = commit; });
  useEffect(() => { latest.current(debounced); }, [debounced]);
}
