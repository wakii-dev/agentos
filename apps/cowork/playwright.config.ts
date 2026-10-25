import { defineConfig, devices } from "@playwright/test";

/**
 * E2E for the Cowork webview — Golden 2 ("Xin nghỉ phép") from the chat up.
 *
 * Runs the **real Cowork bundle** against the **real kind cluster**: `vite
 * preview` serves `dist/`, and `/api` is proxied to `https://agentos.test:8443`
 * (see vite.config.ts), so the turn goes through the ingress, the intent
 * gateway, the guard, Temporal and the approval barrier. `rules.md §5.2` forbids
 * calling this E2E when it bypasses the ingress — a `TestClient` run would pass
 * while the `/api` strip, SSE or auth were broken.
 *
 * Not part of `npm test` (vitest): this lane needs a live cluster, so it is its
 * own script (`npm run e2e`) and a developer without the cluster is not blocked.
 *
 * Login is the dev `POST /auth/login` path (plan AD-3): Keycloak has no
 * browser-reachable ingress yet (plan OQ-2), so PKCE cannot be driven from a
 * browser. The PKCE flow itself is covered by the host's unit tests.
 *
 *     cd apps/cowork && npm run build && npx playwright test
 */
const BASE_URL = process.env.PLAYWRIGHT_BASE_URL ?? "http://127.0.0.1:1421";
const CI = !!process.env.CI;

export default defineConfig({
  testDir: "./e2e",
  // One conversation at a time: the scenarios share the tenant's workflow and
  // the approval inbox, so parallel runs would decide each other's rows.
  fullyParallel: false,
  workers: 1,
  forbidOnly: CI,
  retries: 0,
  reporter: CI ? [["list"], ["html", { open: "never" }]] : [["list"]],
  // A turn is a real LLM call plus retrieval; the run adds MCP calls and a
  // Temporal barrier.
  timeout: 240_000,
  expect: { timeout: 30_000 },
  use: {
    baseURL: BASE_URL,
    viewport: { width: 1280, height: 900 },
    // The sandbox ingress is self-signed; the proxy already relaxes it, this
    // covers any direct navigation.
    ignoreHTTPSErrors: true,
    actionTimeout: 20_000,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    video: "off",
  },
  // `preview` serves the built bundle, which is the same code the Tauri host
  // loads from `frontendDist` — so this lane tests the shipped webview, not a
  // dev-only variant.
  webServer: {
    command: "npx vite preview --port 1421 --strictPort",
    url: BASE_URL,
    reuseExistingServer: !CI,
    timeout: 120_000,
  },
  projects: [
    {
      name: "cowork",
      testMatch: /golden2\.spec\.ts/,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // R-1 (cowork-chat-sessions): the window never scrolls. The core is faked
      // at `/api` (page.route), so this lane needs no cluster.
      name: "layout",
      testMatch: /layout\.spec\.ts/,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // R-5 – R-7 (cowork-chat-sessions): stored conversations, sidebar, "Việc
      // của tôi". Same faked `/api` boundary as `layout`, no cluster.
      name: "sessions",
      testMatch: /sessions\.spec\.ts/,
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
