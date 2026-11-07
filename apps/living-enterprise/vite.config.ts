import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import path from "path";

const here = import.meta.dirname;

// Living Enterprise — isolated executive visualization layer (apps/living-enterprise).
// Demo Mode needs no backend. Live Mode talks to the BFF of a running portal via the same
// `/bff/api/*` contract the portal uses (services/ui-v2/src/lib/http.ts); point the proxy at
// a port-forwarded BFF with VITE_BFF_PROXY (read-only endpoints only).
export default defineConfig(() => ({
  plugins: [react(), tailwindcss()],
  resolve: { alias: [{ find: "@", replacement: path.resolve(here, "./src") }] },
  build: {
    chunkSizeWarningLimit: 1500,
    rollupOptions: {
      output: {
        // Vite 8 (rolldown) accepts the function form only.
        manualChunks(id: string) {
          if (/node_modules\/(three|@react-three|postprocessing|camera-controls|maath|three-stdlib)\//.test(id)) return "three";
          if (/node_modules\/(react|react-dom|react-router|react-router-dom|scheduler)\//.test(id)) return "react-vendor";
          return undefined;
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    include: ["src/**/*.{test,spec}.{ts,tsx}"],
    css: false,
  },
  server: {
    port: 5290,
    proxy: process.env.VITE_BFF_PROXY
      ? { "/bff": { target: process.env.VITE_BFF_PROXY, changeOrigin: true } }
      : undefined,
  },
}));
