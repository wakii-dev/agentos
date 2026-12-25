import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import formatjs from "@formatjs/unplugin/vite";
import path from "path";
import { assetFileNames } from "./src/lib/buildAssetNames";
// Biên dịch catalog lúc build (spec ui-i18n-en Rev 2 / R-10, ADR-0100). Nằm ở scripts/ cùng
// cổng check-fe-i18n.mjs; image build chép nó vào đúng vị trí (infra/docker/ui-v2.Dockerfile).
import { i18nBuildPlugins } from "../../scripts/build-fe-i18n.mjs";

// UI-V2 (tầng E) — app FE độc lập, build riêng, KHÔNG share config với v1.
// Runtime endpoint config (apiBase/wsBase) resolve tại runtime qua
// window.__APP_CONFIG__ (sinh bởi container entrypoint) — xem src/lib/runtimeConfig.ts —
// nên 1 image chạy nhiều env không rebuild (spec R-7).
//
// i18n — CHỈ khi `vite build` (command === "build"): id đọc được → id băm 6 ký tự, bỏ
// `defaultMessage` + `description` khỏi bundle, catalog vi/en thay bằng AST biên dịch sẵn,
// và bỏ parser ICU khỏi runtime (alias `no-parser`, đúng hướng dẫn formatjs "Remove the
// parser"). Dev server + vitest giữ NGUYÊN nguồn đọc được (vi = `defaultMessage`, en = JSON
// theo id đọc được): test không phụ thuộc bước băm, sửa chữ thấy ngay khi dev — và sự nhất
// quán nguồn ↔ bundle do chính bước build chứng minh (overrideIdFn so với vi.json, fail-loud)
// cùng `scripts/check-fe-bundle-i18n.mjs` sau build.
export default defineConfig(({ command }) => ({
  plugins: [...(command === "build" ? i18nBuildPlugins(formatjs) : []), react(), tailwindcss()],
  resolve: {
    alias: [
      { find: "@", replacement: path.resolve(__dirname, "./src") },
      ...(command === "build"
        ? [{
            find: /^@formatjs\/icu-messageformat-parser$/,
            replacement: "@formatjs/icu-messageformat-parser/no-parser.js",
          }]
        : []),
    ],
  },
  build: {
    rollupOptions: {
      // Hai trang HTML: portal (`index.html`) và trang chat nhúng cho WebView của app di động
      // (`embed-kb-chat.html`, spec kb-chat-mobile-embed). Dùng chung chunk vendor/i18n.
      input: {
        main: path.resolve(__dirname, "index.html"),
        "embed-kb-chat": path.resolve(__dirname, "embed-kb-chat.html"),
      },
      output: {
        // Asset `.mjs` (worker pdf.js) → đuôi `.js`: nginx không map `mjs` (#1749, xem buildAssetNames.ts).
        assetFileNames,
        manualChunks: {
          "react-vendor": ["react", "react-dom", "react-router-dom"],
          query: ["@tanstack/react-query"],
          // Catalog vi: import tĩnh từ lib/i18n.ts ⇒ tải song song với bundle chính, cache riêng.
          "i18n-vi": [path.resolve(__dirname, "./src/i18n/viMessages.ts")],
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
    // jsdom + web primitive native của Node (AbortController/AbortSignal cùng
    // realm với `Request`, Storage thật của jsdom trên Node ≥ 24) — lý do đầy
    // đủ trong `src/test/jsdomNodeWeb.ts`. Đường dẫn bắt đầu bằng "./" nên
    // vitest resolve theo file, không tìm package `vitest-environment-*`.
    environment: "./src/test/jsdomNodeWeb.ts",
    // `mammoth` có hai bản: node (`lib/`, đọc `buffer`) và trình duyệt (`browser` field, đọc `arrayBuffer`).
    // `vite build` tự chọn bản trình duyệt; vitest resolve kiểu node ⇒ trỏ tường minh về bản trình duyệt
    // để test chạy đúng đường mã đã ship (xem trước DOCX, #1727).
    alias: [{ find: /^mammoth$/, replacement: path.resolve(__dirname, "node_modules/mammoth/mammoth.browser.js") }],
    include: ["src/**/*.{test,spec}.{ts,tsx}"],
    setupFiles: ["./src/test/setup.ts"],
    // 15s/test thay vì 5s mặc định (#3154): trên runner chung, setup + render của một test nặng
    // có lúc vượt 5s; nới từng test (#2977) chỉ dời lỗi sang test khác.
    testTimeout: 15_000,
    css: false,
  },
  server: {
    port: 5273,
    // Cho phép truy cập qua ngrok tunnel (host đổi mỗi lần restart).
    allowedHosts: true,
    // Local dev proxy: FE gọi /api/* → API (port-forward svc/agentos-api 8080:8000).
    proxy: {
      "/api": {
        target: "http://localhost:8080",
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ""),
      },
    },
  },
}));
