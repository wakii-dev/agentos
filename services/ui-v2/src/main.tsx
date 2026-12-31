import { lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "@/lib/queryClient";
import { initLocale } from "@/lib/i18n";
import { initThemePrefs } from "@/lib/themePrefs";
import App from "./App";
import "./styles.css";

const DeveloperShowcase = lazy(() =>
  import("./pages/DeveloperShowcase").then((m) => ({ default: m.DeveloperShowcase })),
);

initThemePrefs();

// Khôi phục ngôn ngữ đã lưu TRƯỚC lần render đầu ⇒ màn đầu đã đúng ngôn ngữ.
void initLocale().finally(() => {
  createRoot(document.getElementById("root")!).render(
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <Routes>
          <Route
            path="/showcase"
            element={
              <Suspense fallback={null}>
                <DeveloperShowcase />
              </Suspense>
            }
          />
          <Route path="*" element={<App />} />
        </Routes>
      </QueryClientProvider>
    </BrowserRouter>,
  );
});
