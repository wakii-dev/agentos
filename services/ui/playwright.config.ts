import { defineConfig, devices } from '@playwright/test';

/**
 * F1 — Playwright UI re-audit (UI Parity Pass-1, plan §9 Phase E / §14 #13).
 *
 * Captures full-page screenshots of every audited route against the running
 * local cluster (default http://agentops.test) and stores the post-Pass-1
 * baseline under `e2e/screenshots/baseline-post-pass-1/`. The first run creates
 * the baseline (rebaseline); subsequent runs gate at ≥95% pixel match.
 *
 * Override the target with E2E_BASE_URL (e.g. a port-forward / ingress host).
 */
const BASE_URL = process.env.E2E_BASE_URL || 'https://agentops.test';
const CI = !!process.env.CI;

// Global suite timeout: kill entire run if it exceeds this (default 20min local, 25min CI)
const GLOBAL_TIMEOUT = Number(process.env.E2E_GLOBAL_TIMEOUT) || (CI ? 25 * 60_000 : 20 * 60_000);

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  globalTeardown: './e2e/global-teardown.ts',
  globalTimeout: GLOBAL_TIMEOUT,
  fullyParallel: true,
  workers: CI ? 4 : 2,
  forbidOnly: CI,
  retries: CI ? 2 : 0,
  reporter: CI
    ? [['html', { open: 'never' }], ['junit', { outputFile: 'e2e/results/junit.xml' }], ['./e2e/heartbeat-reporter.ts']]
    : [['list'], ['./e2e/heartbeat-reporter.ts']],
  timeout: 60_000,
  // V2 baseline dir — old baselines archived to baseline-pre-v2/.
  // Rebake by running: npx playwright test --update-snapshots
  snapshotPathTemplate: 'e2e/screenshots/baseline-v2/{arg}{ext}',
  use: {
    baseURL: BASE_URL,
    viewport: { width: 1440, height: 900 },
    ignoreHTTPSErrors: true,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    video: 'retain-on-failure',
    launchOptions: {
      args: ['--ignore-certificate-errors'],
    },
  },
  expect: {
    toHaveScreenshot: {
      // ≥99% pixel match (Stage 5 visual-parity-100 gate).
      maxDiffPixelRatio: 0.01,
      animations: 'disabled',
    },
  },
  projects: [
    // --- Legacy projects (backward compat) ---
    { name: 'setup', testMatch: /auth\.setup\.ts/ },
    {
      name: 'audit',
      dependencies: ['setup'],
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/.auth/state.json' },
    },

    // --- New E2E foundation projects ---
    { name: 'auth-setup', testMatch: /auth\.fixture\.ts/ },
    {
      name: 'smoke',
      testDir: './e2e/smoke',
      dependencies: ['auth-setup'],
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/.auth/finance.lead.json' },
    },
    {
      name: 'contracts',
      testDir: './e2e/contracts',
      dependencies: ['auth-setup'],
      use: { storageState: 'e2e/.auth/finance.lead.json' },
    },
    {
      name: 'flows-chromium',
      testDir: './e2e/flows',
      // team-creation flow is real-LLM → runs in the `llm` lane instead.
      testIgnore: /team-creation/,
      dependencies: ['auth-setup'],
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/.auth/finance.lead.json' },
    },

    // --- Comprehensive E2E projects ---
    {
      name: 'comprehensive',
      testDir: './e2e/comprehensive',
      // Real-LLM specs (09-team-creation-real, 25-ai-native-workflow, 26-intake-visual:
      // drives /teams/new → Claude analyze) run in the separate `llm` lane — slow/flaky
      // under load. enable-intake-admin needs ADMIN auth (this lane is finance.lead) and
      // is covered by the `comprehensive-admin` lane. Excluding both keeps this fast UI
      // lane deterministic + reliably green.
      testIgnore: /_visual-regression|09-team-creation-real|25-ai-native-workflow|26-intake-visual|enable-intake-admin/,
      dependencies: ['auth-setup'],
      retries: CI ? 2 : 1,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 10_000,
      },
    },
    {
      // Real-LLM lane — slow (Claude analyze/propose) + flaky under load. Run
      // separately with a high per-test timeout + extra retries; NOT part of the
      // deterministic fast suite. Spans the comprehensive + flows LLM specs.
      name: 'llm',
      testDir: './e2e',
      testMatch: /(comprehensive\/(09-team-creation-real|25-ai-native-workflow|26-intake-visual)|flows\/team-creation)\.spec\.ts/,
      dependencies: ['auth-setup'],
      retries: 2,
      timeout: 300_000,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 15_000,
      },
    },
    {
      // Phase-3 usecases — the DETERMINISTIC golden journey (run a seeded one-click
      // team → succeeded → verify golden). NO LLM, NO upload — reliably green.
      name: 'usecases',
      testDir: './e2e/usecases',
      testMatch: /\.run\.spec\.ts$/,
      dependencies: ['auth-setup'],
      retries: CI ? 2 : 0,
      timeout: 180_000,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 15_000,
      },
    },
    {
      // Phase-3 usecases — the teams/new CREATION journey (real LLM builder). Slow
      // + LLM-dependent; run separately with a high timeout, like the `llm` lane.
      name: 'usecases-llm',
      testDir: './e2e/usecases',
      testMatch: /\.create\.spec\.ts$/,
      dependencies: ['auth-setup'],
      retries: 1,
      timeout: 360_000,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 15_000,
      },
    },
    {
      // UC10 FAF001 create→run E2E: the full structured-intake runnable journey
      // (teams/new → analyse → propose → intake sample dry-run on the REAL FAF001
      // files → build → activate → RUN the activated team → verify the đối-soát
      // report). Real LLM analyse/propose + a 35MB sample dry-run + a real run, so
      // it needs a generous budget like the other real-LLM lanes. finance.lead
      // storageState (AGENTOPS_DEV_AUTH=0 rejects dev tokens). Matches only
      // *.create-run.spec.ts (NOT *.create.spec.ts / *.run.spec.ts).
      name: 'usecases-createrun',
      testDir: './e2e/usecases',
      testMatch: /create-run\.spec\.ts$/,
      dependencies: ['auth-setup'],
      retries: 0,
      timeout: 900_000,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 20_000,
      },
    },
    {
      // teams/new fetch-source dropdown end-to-end. Reaches the propose phase via
      // the real LLM builder (slow), then exercises the DETERMINISTIC source
      // dropdown + source-aware detail panel + proceed gate. High timeout like the
      // `usecases-llm` lane; matches only fetch-source-switch.spec.ts.
      name: 'fetch-source',
      testDir: './e2e/usecases',
      testMatch: /fetch-source-switch\.spec\.ts$/,
      dependencies: ['auth-setup'],
      retries: 1,
      // The real LLM build (analyse+propose, up to ~4 min) PLUS several deterministic
      // source switches (each a PATCH + team reload) needs a generous budget.
      timeout: 600_000,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 15_000,
      },
    },
    {
      // teams/new — ONE shared op-chain editor across Đề xuất + Đặc tả (plan
      // opchain-shared-editor; invariant teams-wizard-architecture INV-2). Reaches the
      // propose phase via the real LLM builder (slow), then asserts the shared
      // OpChainEditorCore renders on the proposal card AND the spec tab (friendly-first).
      // High timeout like the `fetch-source` lane; matches only the consistency spec.
      name: 'opchain-consistency',
      testDir: './e2e/usecases',
      testMatch: /teams-opchain-consistency\.spec\.ts$/,
      dependencies: ['auth-setup'],
      retries: 1,
      timeout: 600_000,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 15_000,
      },
    },
    {
      // teams/new ZIP sample-upload auto-extraction (spec teams-new-zip-sample-upload).
      // API-driven (logs in + creates a session itself, no LLM/UI pipeline), so it is
      // fast + deterministic — no auth-setup dependency, no storageState needed.
      name: 'zip-upload',
      testDir: './e2e/usecases',
      testMatch: /zip-sample-upload\.spec\.ts$/,
      retries: CI ? 2 : 0,
      timeout: 120_000,
      use: { ...devices['Desktop Chrome'] },
    },
    {
      name: 'comprehensive-admin',
      testDir: './e2e/comprehensive',
      testMatch: /admin|settings/,
      testIgnore: /_visual-regression/,
      dependencies: ['auth-setup'],
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/admin.platform.json',
        actionTimeout: 10_000,
      },
    },
    {
      name: 'comprehensive-mobile',
      testDir: './e2e/comprehensive',
      testMatch: /responsive/,
      dependencies: ['auth-setup'],
      use: {
        ...devices['iPhone 12'],
        storageState: 'e2e/.auth/finance.lead.json',
      },
    },
    {
      name: 'comprehensive-firefox',
      testDir: './e2e/comprehensive',
      testMatch: /01-auth|02-dashboard|03-templates|05-runs/,
      dependencies: ['auth-setup'],
      use: {
        ...devices['Desktop Firefox'],
        storageState: 'e2e/.auth/finance.lead.json',
      },
    },
    {
      name: 'comprehensive-webkit',
      testDir: './e2e/comprehensive',
      testMatch: /01-auth|02-dashboard|03-templates|05-runs/,
      dependencies: ['auth-setup'],
      use: {
        ...devices['Desktop Safari'],
        storageState: 'e2e/.auth/finance.lead.json',
        // Self-signed cert on agentops.test — must be set AFTER spreading devices preset
        ignoreHTTPSErrors: true,
      },
    },
    {
      name: 'visual-regression',
      testDir: './e2e/comprehensive',
      testMatch: /_visual-regression/,
      dependencies: ['auth-setup'],
      timeout: 30_000,
      snapshotPathTemplate: 'e2e/screenshots/baseline-comprehensive/{arg}{ext}',
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 10_000,
      },
    },

    // --- Visual Parity Capture (Stage 0) ---
    {
      name: 'parity-capture',
      testDir: './e2e/comprehensive',
      testMatch: /_visual-parity-capture/,
      dependencies: ['auth-setup'],
      timeout: 30_000,
      workers: 2,
      retries: 0,
      use: {
        ...devices['Desktop Chrome'],
        storageState: 'e2e/.auth/finance.lead.json',
        actionTimeout: 15_000,
      },
    },
  ],
});
