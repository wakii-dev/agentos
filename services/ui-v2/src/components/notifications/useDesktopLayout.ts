/**
 * Shell đang ở bố cục desktop (≥ `lg`, sidebar dọc) hay mobile (sidebar thành header ngang)?
 * Chuông chỉ được render MỘT lần (một feed, một chồng toast), nên AppShell chọn chỗ đặt theo đây
 * thay vì render hai bản rồi ẩn bằng CSS. Không có `matchMedia` (jsdom) ⇒ coi là desktop.
 */
import { useSyncExternalStore } from "react";

/** Khớp breakpoint `lg` của Tailwind (64rem) mà AppShell dùng cho `lg:flex`. */
const DESKTOP_QUERY = "(min-width: 64rem)";

function mediaQuery(): MediaQueryList | null {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    ? window.matchMedia(DESKTOP_QUERY)
    : null;
}

function subscribe(onChange: () => void): () => void {
  const mql = mediaQuery();
  if (!mql) return () => undefined;
  mql.addEventListener("change", onChange);
  return () => mql.removeEventListener("change", onChange);
}

export function useDesktopLayout(): boolean {
  return useSyncExternalStore(subscribe, () => mediaQuery()?.matches ?? true, () => true);
}
