import { defineConfig } from "@playwright/test";
import { glArgs, glLane } from "./e2e/helpers/glLane";

// Smoke lane for the prototype: boots the Vite dev server and drives the real page. No backend
// needed — Demo Mode only. WebGL runs on the machine's GPU through ANGLE (D3D11 on Windows);
// LE_E2E_GL=swiftshader selects software WebGL for a runner with no GPU (e2e/helpers/glLane.ts).
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  retries: 0,
  globalSetup: "./e2e/helpers/glLane.setup.ts",
  use: {
    baseURL: "http://127.0.0.1:5290",
    viewport: { width: 1440, height: 900 },
    launchOptions: { args: glArgs(glLane()) },
  },
  webServer: {
    command: "npm run dev -- --host 127.0.0.1 --port 5290",
    url: "http://127.0.0.1:5290",
    reuseExistingServer: true,
    timeout: 60_000,
  },
});
