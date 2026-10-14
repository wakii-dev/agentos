import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "path";

// UI-V2 (tầng E) — app FE độc lập, build riêng, KHÔNG share config với v1.
// Runtime endpoint config (apiBase/wsBase) resolve tại runtime qua
// window.__APP_CONFIG__ (sinh bởi container entrypoint) — xem src/lib/runtimeConfig.ts —
// nên 1 image chạy nhiều env không rebuild (spec R-7).
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { "@": path.resolve(__dirname, "./src") },
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          "react-vendor": ["react", "react-dom", "react-router-dom"],
          query: ["@tanstack/react-query"],
        },
      },
    },
  },
  // Test (vitest) — DOM env cho router/component test; setup đăng ký RTL cleanup.
  // Không ảnh hưởng `vite build` (block này bị bỏ qua khi build production).
  // `include` khoanh vào `src/`: lane E2E Playwright ở `e2e/*.spec.ts` dùng
  // runner KHÁC (cần cluster sống) nên không được lọt vào `npm test` mặc định —
  // chạy riêng bằng `npm run e2e:kb`.
  test: {
    environment: "jsdom",
    include: ["src/**/*.{test,spec}.{ts,tsx}"],
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
  server: {
    port: 5273,
    // Local dev proxy: FE gọi /api/* → API (port-forward svc/agentops-api 8080:8000).
    proxy: {
      "/api": {
        target: "http://localhost:8080",
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ""),
      },
    },
  },
});
