import { defineConfig } from "vite";

// `devUrl` in tauri.conf.json points here, so the port is fixed and failing is
// better than silently moving to 1421 (the host would then show a blank window).
export default defineConfig({
  clearScreen: false,
  server: {
    port: 1420,
    strictPort: true,
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
    // The webview only ever loads assets bundled by this build — the CSP in
    // tauri.conf.json has no remote script origin, so a CDN import would fail at
    // runtime rather than at build time. Keep everything local.
    target: "es2022",
  },
});
