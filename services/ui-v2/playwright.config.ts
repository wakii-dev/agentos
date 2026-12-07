import { defineConfig, devices } from "@playwright/test";
import { hostResolverArgs } from "./e2e/helpers/target";

/**
 * E2E cho UI-V2 — lane KB "Hỏi đáp quy định" (spec kb-policy-chatbot T-9).
 *
 * Chạy trên CLUSTER THẬT (dev EKS, qua `scripts/e2e-local.sh`), KHÔNG mock: `rules.md §5.2` cấm E2E qua
 * `uvicorn`/`vitest` đơn lẻ vì bỏ qua ingress + SSE + Temporal + MinIO + auth —
 * đúng kiểu false-pass đã để lọt lỗi route `/api/*`. Mặc định trỏ vào
 * port-forward của `svc/agentos-ui-v2`:
 *
 *     kubectl port-forward -n agentos svc/agentos-ui-v2 8088:80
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
// Through the REAL entry point (rules §5.8). E2E_DIAL=public (default): the public host by real
// DNS, no args. E2E_DIAL=nginx: pin the public host → the local ingress port-forward for Chromium
// only (E2E_HOST_RESOLVER_RULES, set by scripts/e2e-local.sh). One resolver: e2e/helpers/target.ts.
const INGRESS_PIN = hostResolverArgs();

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
    launchOptions: { args: INGRESS_PIN },
  },
  projects: [
    { name: "kb-auth", testMatch: /auth\.setup\.ts/ },
    {
      name: "kb",
      testMatch: /kb\.spec\.ts/,
      dependencies: ["kb-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // KbAdmin 11 tabs + KB quality wave 2, ported from v2 (spec kb-v2-port
      // T-17 / T-21). REAL MODEL for the quality lane; the HR roles
      // (hr.operator / hr.lead / hr.approver) log in themselves in beforeEach.
      name: "kb-admin",
      testMatch: /kb-(admin-wave-4|quality-wave-2|learning-loop)\.spec\.ts/,
      dependencies: ["kb-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
    // approval-policy-admin T-6: 2 thẻ Tự duyệt / Nhật ký tự duyệt qua ingress thật.
    {
      name: "admin-auto-approval",
      testMatch: /admin-auto-approval\.spec\.ts/,
      dependencies: ["kb-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
    // 3 vai HR của chuỗi duyệt đăng nhập MỘT lần (giới hạn 10 lần/phút/tài khoản của core).
    { name: "kb-uat-auth", testMatch: /kb-uat-hr\.setup\.ts/ },
    {
      // Bộ nghiệm thu nghiệp vụ KB, phần tự động hoá được (spec kb-faq-admin-restore T-13 ·
      // `docs/guides/kb-uat-pack.html`). REAL MODEL; 3 vai HR dùng phiên của `kb-uat-auth`.
      // Lane `kb_uat` trong `scripts/e2e-local.sh` đặt `E2E_KB_UAT_OCR` theo cụm.
      name: "kb-uat",
      testMatch: /kb-uat.*\.spec\.ts/,
      dependencies: ["kb-uat-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // Vòng đời Văn bản & FAQ, chuỗi 2 cấp (spec kb-doc-faq-lifecycle T-10): UC1–UC13 với
      // Cấp 1 / Cấp 2 thật của 2 phòng ban (nhóm kb/<phòng-ban>/<cấp>, ADR-0097) + admin chỉ
      // xem. Vai HR dùng phiên `kb-uat-auth`, finance.lead / admin.platform dùng `kb-auth`.
      // Chạy tay job ngày qua Temporal của kind ⇒ lane `kb_lifecycle` trong e2e-local.sh.
      name: "kb-lifecycle",
      testMatch: /kb-lifecycle(-v2)?\.spec\.ts/,
      dependencies: ["kb-auth", "kb-uat-auth"],
      timeout: 900_000,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // v2 parity screens (spec v3-v2-parity R-7) — same login states as kb.
      name: "parity",
      testMatch: /(parity|shell-layout)\.spec\.ts/,
      dependencies: ["kb-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
    // Scanner self-test of lane `i18n-en` — offline (`page.setContent`), no login, no cluster.
    { name: "i18n-en-selftest", testMatch: /i18n-en\.selftest\.ts/, use: { ...devices["Desktop Chrome"] } },
    {
      // Portal in English (spec ui-i18n-en R-1 · R-6, T-11): switch in Settings → every sidebar
      // page + tab of finance.lead and admin.platform has 0 Vietnamese letters outside
      // `data-i18n="user-content"`; back to vi at the end. Lane `i18n_en` in e2e-local.sh.
      name: "i18n-en",
      testMatch: /i18n-en\.spec\.ts/,
      dependencies: ["kb-auth", "i18n-en-selftest"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // Dạy việc (spec v3-teach-byot O-1 · O-2 · O-3 · O-7) — hội thoại dạy việc
      // chạy MODEL THẬT của cụm nên một bước có thể mất vài phút; timeout của
      // từng `expect` được nới tại chỗ trong spec, còn `timeout` chung ở trên
      // (240s) là quá ngắn cho một lượt dựng đội ⇒ nới riêng cho project này.
      name: "teach",
      testMatch: /teach\.spec\.ts/,
      dependencies: ["kb-auth"],
      timeout: 900_000,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // "Kết nối hệ thống" admin (spec mcp-enablement R-12) — reversible edits on
      // tenant fptshop. Lane `mcp_admin` in `scripts/e2e-local.sh`.
      name: "mcp-admin",
      testMatch: /mcp-admin\.spec\.ts/,
      dependencies: ["kb-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // Dạy việc "Onboarding nhân sự mới" (spec mcp-enablement T-8) — UI half of lane
      // `mcp_onboarding` (the driver `scripts/e2e/mcp_onboarding_e2e.py` runs first).
      // Deterministic: the analysis is the lane's fixture double, no model turn.
      name: "mcp-onboarding",
      testMatch: /mcp-onboarding\.spec\.ts/,
      dependencies: ["kb-auth"],
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // Dạy quy trình có bước ghi thao tác (spec teach-recorded-workflow-e2e T-11) — nửa Portal
      // của lane `teach_recorded`: driver `scripts/e2e/teach_recorded_e2e.py` gọi project này
      // SAU khi dạy + chạy xong, truyền env E2E_TR_*; bỏ qua khi chạy riêng. Tự đăng nhập.
      name: "teach-recorded",
      testMatch: /teach-recorded\.spec\.ts/,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // Dạy từng bước v3 (spec teach-compose-v2 T-25 · R-26 · R-28) — vòng dạy + dạy tiếp ở
      // browser context mới + thẻ bài thi sau khi mở lại. Driver dựng phiên rồi gọi theo pha
      // (env E2E_TL_*); bỏ qua khi chạy riêng. Tự đăng nhập.
      name: "teach-lesson",
      testMatch: /teach-lesson\.spec\.ts/,
      use: { ...devices["Desktop Chrome"] },
    },
    {
      // Xác nhận gửi biểu mẫu trên máy (spec mcp-enablement R-13 · T-15). Invoked BY the
      // `mcp_onboarding` driver while the simulated machine is paused before the submit,
      // driven by env (E2E_WC_*); skipped when run on its own. Logs in as the machine's
      // owner through /login itself, so no kb-auth dependency.
      name: "mcp-write-confirm",
      testMatch: /mcp-write-confirm\.spec\.ts/,
      use: { ...devices["Desktop Chrome"] },
    },
    // "Kết nối của tôi" → gắn từng bước → phát hành (spec mcp-enabler T-7). Lane
    // `mcp_credentials` in `scripts/e2e-local.sh` seeds the unpublished workflow first.
    { name: "mcp-credentials", testMatch: /mcp-credentials\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },
    // Capability registry review screen (capability-registry T-4b). Lane `capability_review`.
    { name: "capability-review", testMatch: /capability-review\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },
    // Admin "Định tuyến ý định" (TD-1964): save effectful_margin → audit row, reversible. Lane `intent_settings`.
    { name: "intent-settings", testMatch: /intent-settings\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },
    // Admin "Bảng tra cứu" (factory S1e TD-1976): edit a pack table → new version + audit + flagged workflows. Lane `reference_tables`.
    { name: "reference-tables", testMatch: /reference-tables\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },
    { name: "factory-admin", testMatch: /factory-admin\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },
    // lane `external` (spec mcp-external-gateway T-12): "Kết nối" hãng ngoài trên Portal, do scripts/e2e/external_e2e.py gọi
    { name: "external", testMatch: /vendor-connect\.spec\.ts/, dependencies: ["kb-auth"], use: { ...devices["Desktop Chrome"] } },
    // Đăng nhập Portal qua BFF trên realm CI (GitLab #1594): nút SSO + kc_idp_hint, mật khẩu,
    // refresh qua TTL, đăng xuất; phần cần tài khoản SSO công ty SKIP kèm lý do (#1596). Lane `sso`.
    { name: "sso", testMatch: /sso\.spec\.ts/, use: { ...devices["Desktop Chrome"] } },
    { name: "team-guide-sample", testMatch: /team-guide-sample\.spec\.ts/, use: { ...devices["Desktop Chrome"] } },
    // SR-10.1 qua Jira/Confluence của aegis (spec mcp-aegis-jira-confluence R-8a · R-13d): đúng các bước
    // mục SR-10.1 của hướng dẫn kiểm thử; mock aegis trên kind. Tự đăng nhập (2 vai).
    { name: "aegis-access-grant", testMatch: /aegis-access-grant\.spec\.ts/, use: { ...devices["Desktop Chrome"] } },
    // HR-07a file import eContract + PPX (spec hr-07a-econtract-import-prep R-1 · R-10 · R-13): 6 tệp lưu
    // sẵn + tải danh sách ký → chạy → Bị loại / Cảnh báo → 5 file tải được. UI half of lane `hr_07a`
    // (the Cowork driver scripts/e2e/hr_07a_cowork_e2e.py runs first). Tự đăng nhập (E2E_HR07A_USER).
    { name: "hr-07a", testMatch: /hr-07a-econtract-import\.spec\.ts/, timeout: 900_000, use: { ...devices["Desktop Chrome"] } },
    // HR-07a FPT Shop (spec hr-07-fptshop T-9): 7 tệp lưu sẵn + danh sách ký → Bị loại / Cảnh báo → 8 file,
    // một file mỗi form eContract (AD-15). Lane `hr_07a_fptshop`. Tự đăng nhập (E2E_HR07A_FPTSHOP_USER).
    { name: "hr-07a-fptshop", testMatch: /hr-07a-fptshop\.spec\.ts/, timeout: 900_000, use: { ...devices["Desktop Chrome"] } },
    // HR-07b nhắc ký HĐLĐ (spec hr-07b-econtract-signing-reminder T-12): HR chủ phiên eContract chạy
    // gửi thử qua form → succeeded, 7 bảng, không tin lỗi gửi. Tự đăng nhập SSO (E2E_HR07B_SSO).
    { name: "hr-07b", testMatch: /hr-07b-econtract-signing-reminder\.spec\.ts/, timeout: 900_000, use: { ...devices["Desktop Chrome"] } },
  ],
});
