/**
 * Entry của trang chat nhúng trong WebView của app di động (`embed-kb-chat.html`).
 *
 * Thứ tự quan trọng: (1) cài cầu nối — `window.__kbChat` phải tồn tại TRƯỚC khi gửi `ready`, vì
 * host chỉ đưa token sau khi thấy `ready`; (2) cài transport bearer — từ đây mọi `call`/`streamSse`
 * đi tới relay bằng `Authorization: Bearer`, không cookie, không CSRF; (3) mới dựng React.
 *
 * Gốc API chỉ lấy từ cấu hình triển khai và phải qua `safeEmbedApiBase`: token sẽ được gửi tới
 * đúng địa chỉ đó. Sai/thiếu ⇒ KHÔNG cài transport, trang hiện lỗi cấu hình và không gửi gì đi.
 */
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { installTransport } from "@/lib/authTransport";
import { queryClient } from "@/lib/queryClient";
import { initLocale, useLocale } from "@/lib/i18n";
import { getEmbedApiBase } from "@/lib/runtimeConfig";
import { initTheme } from "@/lib/theme";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { EmbedApp } from "@/embed/EmbedApp";
import { safeEmbedApiBase } from "@/embed/embedApiBase";
import { installWindowBridge } from "@/embed/hostBridge";
import "../styles.css";

const bridge = installWindowBridge();
const apiBase = safeEmbedApiBase(getEmbedApiBase());
if (apiBase) {
  installTransport({
    kind: "bearer",
    base: apiBase,
    getToken: bridge.getToken,
    refreshToken: bridge.refreshToken,
    onAuthFailed: bridge.reportAuthFailed,
  });
}

/** Vẽ lại khi đổi ngôn ngữ (host gọi `__kbChat.setLocale`), như `main.tsx` của portal. */
function LocaleRoot() {
  const locale = useLocale();
  return (
    <ErrorBoundary key={locale}>
      <EmbedApp bridge={bridge} apiBaseOk={apiBase !== null} />
    </ErrorBoundary>
  );
}

initTheme();

void initLocale().finally(() => {
  createRoot(document.getElementById("root")!).render(
    <QueryClientProvider client={queryClient}>
      <LocaleRoot />
    </QueryClientProvider>,
  );
});
