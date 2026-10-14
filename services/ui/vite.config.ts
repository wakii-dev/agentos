import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { VitePWA } from "vite-plugin-pwa";
import path from "path";

// T4 — S15 PWA Service Worker upgrade flow.
//
// Why `registerType: 'prompt'`?  The previous `autoUpdate` mode silently
// activated new service workers (skipWaiting + clientsClaim baked in) and
// reloaded clients without UX coordination.  S13/S15 dossier R2 flagged this
// as a stale-cache / mid-session reload risk for approvers.  Switching to
// `prompt` hands control to the React layer (`virtual:pwa-register/react`):
// the UpdateBanner surfaces "Phiên bản mới đã sẵn sàng" and only then calls
// `updateServiceWorker()` which triggers SW skipWaiting + controllerchange
// reload.  Workbox skipWaiting/clientsClaim are therefore left to the
// plugin defaults for `prompt` mode (false) — JS controls activation.
//
// Tech freshness (Context7, 2026-05-21):
//   - vite-plugin-pwa @ 1.3.0 (latest stable, npm view confirmed)
//   - workbox-* @ 7.4.1 (latest stable, bundled by plugin)
//   - useRegisterSW from `virtual:pwa-register/react` is the documented
//     prompt-for-update API.  No deprecated calls used.
//
// VITE_PWA_ENABLED gate:
//   - The VitePWA plugin is ALWAYS loaded so the `virtual:pwa-register/react`
//     module always resolves at build time (otherwise our shim's static
//     import would fail).
//   - When VITE_PWA_ENABLED=false we set `selfDestroying: true` so any
//     previously registered SW is unregistered + caches cleared on next visit
//     (clean opt-out path).
//   - Default: ON in production, OFF in dev (avoids HMR / cache churn).

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const pwaEnabled =
    env.VITE_PWA_ENABLED === undefined
      ? mode === "production"
      : env.VITE_PWA_ENABLED !== "false";

  return {
    plugins: [
      react(),
      tailwindcss(),
      VitePWA({
        registerType: "prompt",
        injectRegister: pwaEnabled ? "auto" : false,
        selfDestroying: !pwaEnabled,
        manifest: false, // use public/manifest.webmanifest directly
        workbox: {
          globPatterns: ["**/*.{js,css,html,ico,png,svg,woff2}"],
          // config.js is the RUNTIME endpoint config, regenerated from env at container
          // start. Precaching it would make the SW serve the stale build-time (empty)
          // copy and ignore the per-deploy values — so exclude it from the precache.
          globIgnores: ["config.js"],
          cleanupOutdatedCaches: true,
          // skipWaiting/clientsClaim are JS-controlled via the UpdateBanner
          // + useRegisterSW hook — keep these false so a new SW stays in
          // `waiting` state until the user accepts.
          clientsClaim: false,
          skipWaiting: false,
          runtimeCaching: [
            {
              urlPattern: /^\/api\/.*/i,
              handler: "NetworkFirst",
              options: {
                cacheName: "api-cache",
                expiration: { maxEntries: 50, maxAgeSeconds: 60 * 60 },
                cacheableResponse: { statuses: [0, 200] },
              },
            },
            {
              urlPattern: /\.(?:png|jpg|jpeg|svg|gif|webp|ico)$/i,
              handler: "CacheFirst",
              options: {
                cacheName: "images-cache",
                expiration: { maxEntries: 60, maxAgeSeconds: 60 * 60 * 24 * 30 },
                cacheableResponse: { statuses: [0, 200] },
              },
            },
            {
              urlPattern: /\.(?:woff2?|ttf|otf|eot)$/i,
              handler: "CacheFirst",
              options: {
                cacheName: "fonts-cache",
                expiration: { maxEntries: 10, maxAgeSeconds: 60 * 60 * 24 * 365 },
                cacheableResponse: { statuses: [0, 200] },
              },
            },
          ],
        },
      }),
    ],
    build: {
      rollupOptions: {
        output: {
          manualChunks: {
            'react-vendor': ['react', 'react-dom', 'react-router-dom'],
            'intl': ['react-intl'],
            'xyflow': ['@xyflow/react', '@dagrejs/dagre'],
            'motion': ['framer-motion'],
          },
        },
      },
    },
    resolve: {
      alias: {
        "@": path.resolve(__dirname, "./src"),
      },
    },
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: "./src/__tests__/setup.ts",
      // Vitest owns unit/component tests under src/. Playwright owns e2e/.
      include: ["src/**/*.{test,spec}.{ts,tsx}"],
      exclude: ["e2e/**", "node_modules/**"],
      coverage: {
        provider: "v8",
        all: true,
        // Vitest unit-coverage measures the SOURCE it owns (src/). Playwright e2e/ files,
        // config, type decls, the bootstrap entry and the test harness itself are NOT
        // unit-test targets (e2e/ is covered by the Playwright jobs) — counting them at
        // 0% wrongly deflated the metric. Scope to src/ source so the % reflects real
        // unit coverage. Threshold stays 70%.
        include: ["src/**/*.{ts,tsx}"],
        exclude: [
          "src/**/*.{test,spec}.{ts,tsx}",
          "src/__tests__/**",
          "src/**/*.d.ts",
          "src/main.tsx",
          "src/vite-env.d.ts",
        ],
        thresholds: { lines: 70, functions: 70, branches: 70 },
      },
    },
    server: {
      port: 5173,
      proxy: {
        "/api": { target: "http://localhost:8080", changeOrigin: true, rewrite: (p) => p.replace(/^\/api/, "") },
      },
    },
  };
});
