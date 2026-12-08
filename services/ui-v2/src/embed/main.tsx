/**
 * Entry của trang chat nhúng (`embed-kb-chat.html`) trong WebView của app di động hoặc iframe của web nội bộ.
 *
 * Thứ tự quan trọng: (1) cài cầu nối — `window.__kbChat` phải tồn tại TRƯỚC khi gửi `ready`, vì
 * host chỉ đưa token sau khi thấy `ready`; (2) cài transport bearer — từ đây mọi `call`/`streamSse`
 * đi tới API bằng `Authorization: Bearer` (kênh WebView: token Keycloak đổi từ token SSO, `embedSession.ts`; kênh iframe: token Keycloak của web host — `embedTransport.ts`), không cookie, không CSRF; (3) mới dựng React.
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
import { setupEmbedTransport } from "@/embed/embedTransport";
import { installWindowBridge, selectHostChannel } from "@/embed/hostBridge";
import { installExternalOpen, installLinkInterceptor } from "@/embed/hostLinks";
import "../styles.css";

// Chọn kênh MỘT lần (spec §3b): WebView (`KbChatHost`) · iframe (`postMessage` tới trang cha) · không có.
const hostChannel = selectHostChannel();
const bridge = installWindowBridge(window, hostChannel);
// Trong WebView của app hoặc iframe của web host: mọi lối ra khỏi trang (window.open, bấm link) đi qua host
// (`open_url` / `open_portal`, R-11) — `bridge.notify` gửi đúng kênh đã chọn. Không có host (vite dev trong
// trình duyệt) giữ hành vi gốc của trình duyệt để còn thử được.
if (hostChannel !== "none") {
  installExternalOpen(window, bridge.notify);
  installLinkInterceptor(document, bridge.notify);
}
const apiBase = resolveEmbedApiBase(getEmbedApiBase(), getApiBase());
// Token Bearer theo kênh (R-13, AD-26 — `embedTransport.ts`): WebView/none đổi token SSO lấy token Keycloak
// qua `POST {apiBase}/embed/session`; iframe dùng thẳng token Keycloak của web host, KHÔNG gọi `/embed/session`.
const { transport, session } = setupEmbedTransport({ channel: hostChannel, bridge, base: apiBase });
if (transport) installTransport(transport);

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
