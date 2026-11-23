/**
 * Theme sáng/tối (spec portal-shell-layout R-1, ADR-0110).
 *
 * `<html data-theme>` LUÔN là `light` hoặc `dark` (không bao giờ "system"): chế độ "Theo hệ thống"
 * được giải ở JS bằng `matchMedia("(prefers-color-scheme: dark)")` + listener `change`, nên CSS
 * chỉ cần MỘT khối token dark theo thuộc tính. `public/theme-init.js` chạy trước bundle với CÙNG
 * khoá và CÙNG bảng giải; `themeInit.test.ts` ghim hợp đồng giữa hai phía.
 */
import { useSyncExternalStore } from "react";

/** Khoá localStorage: giá trị ∈ {light, dark}; vắng hoặc giá trị lạ = theo hệ thống. */
export const THEME_KEY = "agentos-v3.theme";

export type ThemeMode = "system" | "light" | "dark";
export type ResolvedTheme = "light" | "dark";

const DARK_QUERY = "(prefers-color-scheme: dark)";

/** Bảng giải DUY NHẤT: chế độ cố định bỏ qua hệ thống; "system" theo `prefersDark`. */
export function resolveTheme(mode: ThemeMode, prefersDark: boolean): ResolvedTheme {
  if (mode === "light" || mode === "dark") return mode;
  return prefersDark ? "dark" : "light";
}

/** Chế độ giữ trong phiên khi ghi kho thất bại (chế độ riêng tư, hết quota); null = theo kho. */
let sessionFallback: ThemeMode | null = null;
const listeners = new Set<() => void>();
let mql: MediaQueryList | null = null;

/** Đọc kho phòng thủ: không có `localStorage` / ném lỗi / giá trị lạ ⇒ "system". */
function readStored(): ThemeMode {
  try {
    const raw = globalThis.localStorage?.getItem(THEME_KEY);
    return raw === "light" || raw === "dark" ? raw : "system";
  } catch {
    return "system";
  }
}

/** Ghi/xoá khoá; trả về false nếu kho không dùng được. */
function writeStored(mode: ThemeMode): boolean {
  try {
    const store = globalThis.localStorage;
    if (!store) return false;
    if (mode === "system") store.removeItem(THEME_KEY);
    else store.setItem(THEME_KEY, mode);
    return true;
  } catch {
    return false;
  }
}

/** jsdom không có `matchMedia` ⇒ coi là sáng. */
function systemPrefersDark(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  try {
    return window.matchMedia(DARK_QUERY).matches;
  } catch {
    return false;
  }
}

export function readThemeMode(): ThemeMode {
  return sessionFallback ?? readStored();
}

function applyTheme(): void {
  if (typeof document === "undefined") return;
  document.documentElement.dataset.theme = resolveTheme(readThemeMode(), systemPrefersDark());
}

function notify(): void {
  listeners.forEach((l) => l());
}

export function setThemeMode(mode: ThemeMode): void {
  sessionFallback = writeStored(mode) ? null : mode;
  applyTheme();
  notify();
}

function subscribe(onChange: () => void): () => void {
  listeners.add(onChange);
  return () => listeners.delete(onChange);
}

export function useThemeMode(): ThemeMode {
  return useSyncExternalStore(subscribe, readThemeMode, () => "system" as ThemeMode);
}

/** Đồng bộ thuộc tính + gắn listener hệ thống (một lần); gọi lại chỉ áp lại thuộc tính. */
export function initTheme(): void {
  applyTheme();
  if (mql || typeof window === "undefined" || typeof window.matchMedia !== "function") return;
  try {
    mql = window.matchMedia(DARK_QUERY);
    mql.addEventListener("change", () => {
      // Chỉ theo hệ thống khi người dùng chưa chọn cố định.
      if (readThemeMode() !== "system") return;
      applyTheme();
      notify();
    });
  } catch {
    mql = null;
  }
}
