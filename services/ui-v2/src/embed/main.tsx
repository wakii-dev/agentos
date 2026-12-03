/**
 * Entry của trang chat nhúng trong WebView của app di động (`embed-kb-chat.html`).
 *
 * Thứ tự quan trọng: (1) cài cầu nối — `window.__kbChat` phải tồn tại TRƯỚC khi gửi `ready`, vì
 * host chỉ đưa token sau khi thấy `ready`; (2) cài transport bearer — từ đây mọi `call`/`streamSse`
 * đi tới API bằng `Authorization: Bearer` (token Keycloak đổi từ token SSO, `embedSession.ts`), không cookie, không CSRF; (3) mới dựng React.
 *
 * Gốc API chỉ lấy từ cấu hình triển khai và phải qua `resolveEmbedApiBase`: token sẽ được gửi tới
 * đúng địa chỉ đó. Không cấu hình ⇒ API cùng origin của portal (`/api`); cấu hình sai ⇒ KHÔNG cài
 * transport, trang hiện lỗi cấu hình và không gửi gì đi.
 */
import { createRoot } from "react-dom/client";
import { QueryClientProvider } from "@tanstack/react-query";
import { installTransport } from "@/lib/authTransport";
import { queryClient } from "@/lib/queryClient";
import { initLocale, useLocale } from "@/lib/i18n";
import { getApiBase, getEmbedApiBase } from "@/lib/runtimeConfig";
import { initTheme } from "@/lib/theme";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import { EmbedApp } from "@/embed/EmbedApp";
import { resolveEmbedApiBase } from "@/embed/embedApiBase";
import { createEmbedSession } from "@/embed/embedSession";
import { hasHostChannel, installWindowBridge } from "@/embed/hostBridge";
import { installExternalOpen, installLinkInterceptor } from "@/embed/hostLinks";
import "../styles.css";

const bridge = installWindowBridge();
// Trong WebView của app: mọi lối ra khỏi trang (window.open, bấm link) đi qua app host. Ngoài WebView
// (vite dev trong trình duyệt) giữ hành vi gốc của trình duyệt để còn thử được.
if (hasHostChannel()) {
  installExternalOpen(window, bridge.notify);
  installLinkInterceptor(document, bridge.notify);
}
const apiBase = resolveEmbedApiBase(getEmbedApiBase(), getApiBase());
// Token SSO của app host → token Keycloak qua `POST {apiBase}/embed/session` (spec §5); transport gắn
// token Keycloak, KHÔNG gắn token SSO.
const session = apiBase ? createEmbedSession({ base: apiBase, bridge }) : undefined;
if (apiBase && session) {
  installTransport({
    kind: "bearer",
    base: apiBase,
    getToken: session.getToken,
    refreshToken: session.refreshToken,
    onAuthFailed: session.onAuthFailed,
  });
}

/** Vẽ lại khi đổi ngôn ngữ (host gọi `__kbChat.setLocale`), như `main.tsx` của portal. */
function LocaleRoot() {
  const locale = useLocale();
  return (
    <ErrorBoundary key={locale}>
      <EmbedApp bridge={bridge} apiBaseOk={apiBase !== null} session={session} />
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
