import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "@/lib/queryClient";
import { initLocale, useLocale } from "@/lib/i18n";
import { initTheme } from "@/lib/theme";
import { ErrorBoundary } from "@/components/ErrorBoundary";
import App from "./App";
import "./styles.css";

/**
 * Gốc vẽ lại khi đổi ngôn ngữ (spec ui-i18n-en T-1): key theo locale ⇒ mọi màn dựng lại
 * với chữ mới, kể cả chuỗi đã tính trong useMemo/state. Router và cache query nằm NGOÀI
 * key nên URL và dữ liệu giữ nguyên (query được làm mới bởi `setLocale`).
 */
function LocaleRoot() {
  const locale = useLocale();
  return (
    <ErrorBoundary key={locale}>
      <App />
    </ErrorBoundary>
  );
}

// Đồng bộ theme (thuộc tính + listener hệ thống) trước initLocale và trước createRoot.
initTheme();

// Khôi phục ngôn ngữ đã lưu TRƯỚC lần render đầu ⇒ màn đầu và request đầu đã đúng ngôn ngữ.
void initLocale().finally(() => {
  createRoot(document.getElementById("root")!).render(
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <LocaleRoot />
      </QueryClientProvider>
    </BrowserRouter>,
  );
});
