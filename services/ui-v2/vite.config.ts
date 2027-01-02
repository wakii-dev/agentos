import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import formatjs from "@formatjs/unplugin/vite";
import path from "path";
import { assetFileNames } from "./src/lib/buildAssetNames";
import { createMockApiMiddleware } from "./mockApi.mjs";
import { createOrcaBridge, DEFAULT_DATA_DIR } from "./orcaBridge.mjs";
import { createBackendSupervisor } from "./backendSupervisor.mjs";
// Biên dịch catalog lúc build (spec ui-i18n-en Rev 2 / R-10, ADR-0100). Nằm ở scripts/ cùng
// cổng check-fe-i18n.mjs; image build chép nó vào đúng vị trí (infra/docker/ui-v2.Dockerfile).
import { i18nBuildPlugins } from "../../scripts/build-fe-i18n.mjs";

const proxyTarget = process.env.API_PROXY_TARGET;
const attachBridge = (server) => {
  if (proxyTarget) return;
  if (!process.env.ORCA_AUTO_PROVISION) {
    process.env.ORCA_AUTO_PROVISION = "0";
  }
  const orca = createOrcaBridge();
  const backend = createBackendSupervisor({ orcaDataDir: DEFAULT_DATA_DIR });
  void orca.ensureStarted();
  void backend.ensureStarted();
  server.httpServer?.once("close", () => {
    backend.stop();
    orca.stop();
  });
  const fallbackMock = createMockApiMiddleware(orca, backend);
  server.middlewares.use((req, res, next) => {
    const pathname = (req.url || "/").split("?")[0];
    if (backend.isBridgeChatPath(pathname)) {
      if (!backend.status().configured) {
        void fallbackMock(req, res, next);
        return;
      }
      void (async () => {
        const isUp = await backend.waitUntilReady(8000);
        if (!isUp) {
          res.writeHead(503, { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" });
          res.end(JSON.stringify({ detail: "Backend đang khởi động — vui lòng thử lại sau vài giây." }));
          return;
        }
        const authed = await backend.verifySessionCookie(req);
        if (!authed) {
          res.writeHead(401, { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" });
          res.end(JSON.stringify({ error: { code: "unauthorized", message: "chưa đăng nhập" } }));
          return;
        }
        void fallbackMock(req, res, next);
      })();
      return;
    }
    if (!backend.isLocalOnlyPath(pathname) && backend.status().configured) {
      if (backend.isReady()) {
        backend.proxyRequest(req, res);
        return;
      }
      void backend.waitUntilReady(8000).then((isUp) => {
        if (isUp) {
          backend.proxyRequest(req, res);
          return;
        }
        res.writeHead(503, { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" });
        res.end(JSON.stringify({ detail: "Backend đang khởi động — vui lòng thử lại sau vài giây." }));
      });
      return;
    }
    void fallbackMock(req, res, next);
  });
};

const apiPlugin = {
  name: "agentos-api-bridge",
  configureServer: attachBridge,
  configurePreviewServer: attachBridge,
};

export default defineConfig(({ command }) => ({
  plugins: [...(command === "build" ? i18nBuildPlugins(formatjs) : []), react(), tailwindcss(), apiPlugin],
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
      input: {
        main: path.resolve(__dirname, "index.html"),
      },
      output: {
        // Asset `.mjs` (worker pdf.js) → đuôi `.js`: nginx không map `mjs` (#1749, xem buildAssetNames.ts).
        assetFileNames,
        manualChunks(id) {
          if (id.includes("/src/i18n/viMessages.ts")) {
            return "i18n-vi";
          }
          if (!id.includes("node_modules")) return undefined;
          if (id.includes("/node_modules/firebase/") || id.includes("/node_modules/@firebase/")) {
            return "firebase-vendor";
          }
          if (id.includes("/node_modules/three/")) {
            return "three-vendor";
          }
          if (
            id.includes("/node_modules/jspdf/") ||
            id.includes("/node_modules/fflate/") ||
            id.includes("/node_modules/canvg/")
          ) {
            return "pdf-vendor";
          }
          if (
            id.includes("/node_modules/react/") ||
            id.includes("/node_modules/react-dom/") ||
            id.includes("/node_modules/react-router-dom/") ||
            id.includes("/node_modules/react-router/") ||
            id.includes("/node_modules/@remix-run/") ||
            id.includes("/node_modules/scheduler/")
          ) {
            return "react-vendor";
          }
          if (id.includes("/node_modules/@tanstack/")) {
            return "query";
          }
          if (id.includes("/node_modules/@formatjs/")) {
            return "i18n-vendor";
          }
          return undefined;
        },
      },
    },
  },
  test: {
    environment: "./src/test/jsdomNodeWeb.ts",
    alias: [{ find: /^mammoth$/, replacement: path.resolve(__dirname, "node_modules/mammoth/mammoth.browser.js") }],
    include: ["src/**/*.{test,spec}.{ts,tsx}"],
    setupFiles: ["./src/test/setup.ts"],
    testTimeout: 15_000,
    css: false,
  },
  server: {
    host: "0.0.0.0",
    port: 3000,
    allowedHosts: true,
    ...(proxyTarget
      ? {
          proxy: {
            "/api": {
              target: proxyTarget,
              changeOrigin: true,
              rewrite: (p) => p.replace(/^\/api/, ""),
            },
          },
        }
      : {}),
  },
  preview: {
    host: "0.0.0.0",
    port: 3000,
    allowedHosts: true,
  },
}));
