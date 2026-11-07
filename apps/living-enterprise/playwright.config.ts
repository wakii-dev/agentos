import { defineConfig } from "@playwright/test";

// Smoke lane for the prototype: boots the Vite dev server and drives the real page (WebGL via
// SwiftShader in headless Chromium). No backend needed — Demo Mode only.
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  retries: 0,
  use: {
    baseURL: "http://127.0.0.1:5290",
    viewport: { width: 1440, height: 900 },
    launchOptions: { args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] },
  },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 5290",
    url: "http://127.0.0.1:5290",
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
