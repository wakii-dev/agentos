/* global window, document */
// Chạy chặn trong <head>, trước bundle: đặt <html data-theme="light|dark"> để không nháy sai màu.
// Cùng khoá và cùng bảng giải với src/lib/theme.ts (themeInit.test.ts ghim hợp đồng này).
try {
  var stored = window.localStorage.getItem("agentos-v3.theme");
  var dark =
    stored === "dark" ||
    (stored !== "light" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches);
  document.documentElement.setAttribute("data-theme", dark ? "dark" : "light");
} catch {
  /* kho/matchMedia không dùng được: để initTheme() trong bundle đặt lại */
}
