/**
 * Hằng số bố cục khung portal — gom MỘT nơi (spec portal-shell-layout). Mọi chuỗi class là literal
 * đầy đủ để bộ quét của Tailwind thấy. Biến `--shell-topbar-h` / `--shell-page-inset` khai ở styles.css.
 */

/** Khoá localStorage: sidebar thu gọn ("1" = thu gọn; mặc định mở rộng). */
export const SIDEBAR_COLLAPSED_KEY = "agentos-v3.sidebar-collapsed";

/** Khoá localStorage: ẩn lịch sử hội thoại KB ("1" = ẩn; mặc định hiện). */
export const KB_HISTORY_HIDDEN_KEY = "agentos-v3.kb-history-hidden";

/** Chiều cao trang làm việc từ `lg`: 100dvh trừ thanh trên và lề trang. */
export const SHELL_PAGE_HEIGHT_CLASS = "lg:h-[calc(100dvh-var(--shell-topbar-h)-var(--shell-page-inset))]";

/** Chiều cao thanh trên của khung. */
export const SHELL_TOPBAR_HEIGHT_CLASS = "h-[var(--shell-topbar-h)]";

/** Độ rộng sidebar (desktop) khi mở rộng. */
export const SIDEBAR_EXPANDED_CLASS = "lg:w-64";

/** Độ rộng sidebar (desktop) khi thu gọn (chỉ icon). */
export const SIDEBAR_COLLAPSED_CLASS = "lg:w-16 lg:px-2";
