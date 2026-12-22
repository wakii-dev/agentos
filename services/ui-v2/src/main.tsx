import { createRoot } from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import { QueryClientProvider } from "@tanstack/react-query";
import { queryClient } from "@/lib/queryClient";
import { initLocale } from "@/lib/i18n";
import App from "./App";
import "./styles.css";

// Khôi phục ngôn ngữ đã lưu TRƯỚC lần render đầu ⇒ màn đầu đã đúng ngôn ngữ.
void initLocale().finally(() => {
  createRoot(document.getElementById("root")!).render(
    <BrowserRouter>
      <QueryClientProvider client={queryClient}>
        <App />
      </QueryClientProvider>
    </BrowserRouter>,
  );
});
