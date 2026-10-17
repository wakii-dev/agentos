/// <reference types="vitest" />
import path from "node:path";
import { fileURLToPath } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

/** The ONE frontend tree (rules §3.7): components + design tokens come from
 * services/ui-v2, so the portal and Cowork share one look, not two copies. */
const UI_V2_SRC = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../../services/ui-v2/src");

// `vitest/config` re-exports Vite's `defineConfig` and adds the `test` block, so
// the bundle and the unit lane stay described by ONE file (a second
// vitest.config.ts is the classic place for the two to drift).
//
// `devUrl` in tauri.conf.json points at port 1420, so the port is fixed and
// failing is better than silently moving to 1421 (the host would then show a
// blank window).

/**
 * Cluster ingress the plain-web bundle talks to.
 *
 * Dialled on the loopback with an explicit `Host` header rather than by name:
 * the bootstrap deliberately does not touch `/etc/hosts` (README), so
 * `agentos.test` does not resolve on a fresh machine — the repo's own curl
 * commands use `--resolve agentos.test:8443:127.0.0.1` for the same reason. The
 * ingress routes on the `Host` header, which is why `changeOrigin` must stay
 * off: it would rewrite the header to `127.0.0.1` and the ingress would 404.
 */
const CORE_ORIGIN = process.env.COWORK_CORE_ORIGIN ?? "https://127.0.0.1:8443";
const CORE_HOST = process.env.COWORK_CORE_HOST ?? "agentos.test";

/**
 * Proxy `/api` to the cluster so the browser bundle is SAME-ORIGIN.
 *
 * Why a proxy and not a cross-origin fetch: the core allows a fixed list of CORS
 * origins, and a dev/preview port is not on it. Proxying keeps the request
 * same-origin, so the E2E lane exercises the real ingress (plan §5.6/§5.8)
 * without anyone widening CORS in the core for a test. `secure: false` is for
 * the sandbox's self-signed certificate — the same single exception the host
 * makes for `agentos.test`.
 */
const proxy = {
  "/api": {
    target: CORE_ORIGIN,
    changeOrigin: false,
    secure: false,
    headers: { Host: CORE_HOST },
  },
};

export default defineConfig({
  clearScreen: false,
  plugins: [react(), tailwindcss()],
  // Shared ui-v2 components must use THIS bundle's React (a second copy from
  // services/ui-v2/node_modules breaks every hook: "reading useState of null").
  resolve: {
    alias: { "@": UI_V2_SRC },
    dedupe: ["react", "react-dom", "lucide-react", "clsx", "tailwind-merge"],
  },
  server: {
    port: 1420,
    strictPort: true,
    proxy,
  },
  preview: {
    // Bound explicitly to 127.0.0.1: Vite's default `localhost` resolves to ::1
    // on this machine, and the Playwright lane dials 127.0.0.1. Pinning the
    // literal keeps the two from disagreeing (and keeps it loopback-only).
    host: "127.0.0.1",
    port: 1421,
    strictPort: true,
    proxy,
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    // The webview only ever loads assets bundled by this build — the CSP in
    // tauri.conf.json has no remote script origin, so a CDN import would fail at
    // runtime rather than at build time. Keep everything local.
    target: "es2022",
  },
  test: {
    // cards.ts / form.ts build real DOM nodes, so the unit lane needs a DOM.
    environment: "jsdom",
    include: ["src/**/*.test.ts", "src/**/*.test.tsx"],
    // The Playwright lane (e2e/) needs a live cluster; it is a separate script.
    exclude: ["e2e/**", "node_modules/**", "dist/**"],
    restoreMocks: true,
  },
});
