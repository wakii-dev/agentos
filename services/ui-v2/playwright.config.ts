import { defineConfig, devices } from "@playwright/test";

/**
 * E2E cho UI-V2 — lane KB "Hỏi đáp quy định" (spec kb-policy-chatbot T-9).
 *
 * Chạy trên CLUSTER THẬT (kind), KHÔNG mock: `rules.md §5.2` cấm E2E qua
 * `uvicorn`/`vitest` đơn lẻ vì bỏ qua ingress + SSE + Temporal + MinIO + auth —
 * đúng kiểu false-pass đã để lọt lỗi route `/api/*`. Mặc định trỏ vào
 * port-forward của `svc/agentops-ui-v2`:
 *
 *     kubectl port-forward -n ho-agentops svc/agentops-ui-v2 8088:80
 *     PLAYWRIGHT_BASE_URL=http://localhost:8088 npm run e2e:kb
 *
 * KHÔNG nằm trong `npm test` (vitest): lane này cần cluster sống, nên nó là một
 * script riêng (`e2e:kb`) để CI/dev không bị fail khi không có cluster.
 *
 * Mỗi lượt hỏi là một lượt LLM thật (T1 FAQ hoặc T2 cascade) nên timeout nới
 * rộng như các lane real-LLM của v1 (`services/ui/playwright.config.ts`).
 */
const BASE_URL = process.env.PLAYWRIGHT_BASE_URL || "http://localhost:8088";
const CI = !!process.env.CI;

export default defineConfig({
  testDir: "./e2e",
  // Một hội thoại/văn bản dùng chung kho KB của tenant ⇒ chạy tuần tự để các
  // scenario không giẫm phạm vi (scope) đang ghim của nhau.
  fullyParallel: false,
  workers: 1,
  forbidOnly: CI,
  retries: CI ? 1 : 0,
  reporter: CI ? [["list"], ["html", { open: "never" }]] : [["list"]],
  // Upload → ingest → sinh FAQ qua cổng mất ~25–30s; hỏi đáp có lượt LLM thật.
  timeout: 240_000,
  expect: { timeout: 20_000 },
  use: {
    baseURL: BASE_URL,
    viewport: { width: 1440, height: 900 },
    ignoreHTTPSErrors: true,
    actionTimeout: 20_000,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    video: "off",
  },
  projects: [
    { name: "kb-auth", testMatch: /auth\.setup\.ts/ },
    {
      name: "kb",
      testMatch: /kb\.spec\.ts/,
      dependencies: ["kb-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
