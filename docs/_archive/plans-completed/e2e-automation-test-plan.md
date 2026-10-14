# 📋 Kế hoạch E2E Automation Test — AgentOps Platform (v2 — Modern Architecture)

> **Author**: Quality Leader
> **Created**: 2026-05-23
> **Status**: Draft — chờ review & approve
> **Architecture verified**: Context7 (Playwright v1.51+ docs, pytest latest)

---

## 1. Hiện trạng (As-Is)

| Layer | Đã có | Gaps |
|-------|-------|------|
| **Unit BE** | 221 tests (pytest) — sequential | Chưa parallel (`pytest-xdist`) |
| **Unit FE** | 133 tests (Vitest) | OK |
| **E2E FE** | Playwright smoke (16 routes + 10 API contracts) | Không POM, 1 role, không sharding |
| **API testing** | Không có riêng | Chưa tận dụng Playwright `APIRequestContext` |
| **CI pipeline** | `be-checks`, `fe-checks` | Không E2E gate, không nightly |
| **Performance** | k6 scripts (có) | Chưa CI gate |

---

## 2. Kiến trúc mới: Playwright Unified (2025 Best Practice)

### Nguyên tắc kiến trúc

1. **Một tool duy nhất** cho E2E + API contract: **Playwright** (không tách pytest+httpx cho API)
2. **Page Object Model** + `test.extend<Fixtures>` (official pattern từ Playwright docs)
3. **Multi-role auth** — 4 roles test song song, không hardcode 1 user
4. **Sharding** — CI chạy parallel `--shard=1/4`
5. **API + UI mixed tests** — cùng 1 test: API setup data → UI verify
6. **Global setup/teardown** — seed data + cluster health check

### Tại sao không tách pytest + httpx cho API integration?

| Cách cũ (pytest + httpx) | Cách mới (Playwright unified) |
|--------------------------|-------------------------------|
| 2 tools maintain | 1 tool |
| Auth riêng (make_dev_token) | Shared auth state với UI tests |
| Không thể mix API + UI | Cùng test: API create → UI verify |
| CI config riêng | 1 pipeline config |
| Không có trace/report | Playwright trace + HTML report |

---

## 3. Cấu trúc thư mục

```
services/ui/e2e/
├── playwright.config.ts           # Multi-project + sharding
├── global-setup.ts                # Seed DB, verify cluster health
├── global-teardown.ts             # Cleanup test data
│
├── fixtures/                      # test.extend<Fixtures> — core
│   ├── base.fixture.ts           # Export extended `test` + `expect`
│   ├── auth.fixture.ts           # Multi-role: lead, approver, admin, auditor
│   └── seed.fixture.ts           # API-based data setup/teardown per test
│
├── pages/                         # Page Object Models
│   ├── base.page.ts              # Common: nav, toast, loading state
│   ├── dashboard.page.ts
│   ├── runs.page.ts
│   ├── builder.page.ts
│   ├── approvals.page.ts
│   ├── templates.page.ts
│   ├── audit.page.ts
│   ├── sessions.page.ts
│   └── admin.page.ts
│
├── api/                           # API Object Models (Playwright APIRequestContext)
│   ├── auth.api.ts
│   ├── runs.api.ts
│   ├── workflows.api.ts
│   ├── approvals.api.ts
│   ├── agents.api.ts
│   ├── notifications.api.ts
│   └── ai.api.ts
│
├── smoke/                         # Suite C — fast gate (< 2 min)
│   └── all-screens.spec.ts       # Existing (enhanced)
│
├── contracts/                     # Suite A — API contract tests (no browser)
│   ├── auth-rbac.spec.ts
│   ├── workflow-crud.spec.ts
│   ├── run-lifecycle.spec.ts
│   ├── file-upload.spec.ts
│   ├── approval-flow.spec.ts
│   ├── sse-streams.spec.ts
│   ├── notifications.spec.ts
│   ├── ai-endpoints.spec.ts
│   ├── multi-agent.spec.ts
│   ├── policy-engine.spec.ts
│   └── audit-trail.spec.ts
│
├── flows/                         # Suite B — full E2E user journeys
│   ├── run-lifecycle.spec.ts     # Templates → Upload → Run → Complete
│   ├── approval-flow.spec.ts    # Multi-role: trigger → approve → continue
│   ├── builder-publish.spec.ts  # Edit → Save → Validate → Publish
│   ├── ai-copilot.spec.ts       # Builder → Suggest → Panel
│   ├── audit-trail.spec.ts      # Actions → Audit page → Filter → Verify
│   ├── notifications.spec.ts    # Trigger → Badge → List
│   ├── admin-crud.spec.ts       # Users/Policies/Runners management
│   ├── sessions.spec.ts         # Start → WebSocket → Stop
│   └── error-recovery.spec.ts   # Invalid input → Error → Retry → Success
│
└── helpers/                       # Utilities
    ├── wait-for-run.ts           # Poll run status until terminal
    ├── test-data.ts              # Generators for unique test data
    └── assertions.ts             # Custom expect matchers
```

---

## 4. Core Patterns (Code Examples)

### 4.1 Custom Fixtures (`test.extend<Fixtures>`)

```typescript
// e2e/fixtures/base.fixture.ts
import { test as base, expect } from '@playwright/test';
import { DashboardPage } from '../pages/dashboard.page';
import { RunsPage } from '../pages/runs.page';
import { RunsApi } from '../api/runs.api';
import { WorkflowsApi } from '../api/workflows.api';

type Fixtures = {
  dashboardPage: DashboardPage;
  runsPage: RunsPage;
  runsApi: RunsApi;
  workflowsApi: WorkflowsApi;
};

export const test = base.extend<Fixtures>({
  dashboardPage: async ({ page }, use) => {
    await use(new DashboardPage(page));
  },
  runsPage: async ({ page }, use) => {
    await use(new RunsPage(page));
  },
  runsApi: async ({ request }, use) => {
    await use(new RunsApi(request));
  },
  workflowsApi: async ({ request }, use) => {
    await use(new WorkflowsApi(request));
  },
});

export { expect };
```

### 4.2 Page Object Model

```typescript
// e2e/pages/runs.page.ts
import { Page, Locator } from '@playwright/test';

export class RunsPage {
  readonly heading: Locator;
  readonly runList: Locator;
  readonly filterInput: Locator;
  readonly newRunButton: Locator;

  constructor(private page: Page) {
    this.heading = page.locator('h1');
    this.runList = page.locator('[data-testid="run-list"]');
    this.filterInput = page.locator('[data-testid="filter-input"]');
    this.newRunButton = page.locator('[data-testid="new-run-btn"]');
  }

  async goto() { await this.page.goto('/runs'); }
  async filter(text: string) { await this.filterInput.fill(text); }
  async clickRun(index: number) { await this.runList.locator('tr').nth(index).click(); }
  async startNewRun() { await this.newRunButton.click(); }
}
```

### 4.3 API Object Model (Playwright `APIRequestContext`)

```typescript
// e2e/api/runs.api.ts
import { APIRequestContext, expect } from '@playwright/test';

export class RunsApi {
  constructor(private request: APIRequestContext) {}

  async create(templateId: string) {
    const resp = await this.request.post('/api/runs', {
      data: { template_id: templateId },
    });
    expect(resp.ok()).toBeTruthy();
    return resp.json();
  }

  async get(runId: string) {
    const resp = await this.request.get(`/api/runs/${runId}`);
    expect(resp.ok()).toBeTruthy();
    return resp.json();
  }

  async waitForComplete(runId: string, timeout = 30_000) {
    const start = Date.now();
    while (Date.now() - start < timeout) {
      const run = await this.get(runId);
      if (['completed', 'failed', 'cancelled'].includes(run.status)) return run;
      await new Promise(r => setTimeout(r, 1000));
    }
    throw new Error(`Run ${runId} did not complete within ${timeout}ms`);
  }
}
```

### 4.4 Mixed API + UI Test

```typescript
// e2e/flows/run-lifecycle.spec.ts
import { test, expect } from '../fixtures/base.fixture';

test.describe('Run Lifecycle: create → execute → verify in UI', () => {
  test('full run lifecycle', async ({ runsApi, workflowsApi, runsPage }) => {
    // API: create a run
    const templates = await workflowsApi.list();
    const run = await runsApi.create(templates[0].id);

    // API: wait for completion
    const completed = await runsApi.waitForComplete(run.id);
    expect(completed.status).toBe('completed');

    // UI: verify in runs list
    await runsPage.goto();
    await expect(runsPage.runList).toContainText(run.id.slice(0, 8));
  });
});
```

### 4.5 Multi-role Auth

```typescript
// e2e/fixtures/auth.fixture.ts
import { test as base } from '@playwright/test';

export const test = base.extend<{}, { authStates: Record<string, string> }>({
  authStates: [async ({ browser }, use) => {
    const states: Record<string, string> = {};
    for (const [user, pass] of [
      ['finance.lead', 'demo'],
      ['finance.approver', 'demo'],
      ['finance.auditor', 'demo'],
      ['admin.platform', 'demo'],
    ]) {
      const ctx = await browser.newContext();
      const page = await ctx.newPage();
      // Login via Keycloak
      await page.goto('/');
      await page.fill('#username', user);
      await page.fill('#password', pass);
      await page.click('#kc-login');
      await page.waitForURL('**/dashboard');
      const path = `e2e/.auth/${user}.json`;
      await ctx.storageState({ path });
      states[user] = path;
      await ctx.close();
    }
    await use(states);
  }, { scope: 'worker' }],
});
```

---

## 5. Playwright Config (Modern)

```typescript
// playwright.config.ts (updated)
import { defineConfig, devices } from '@playwright/test';

const BASE_URL = process.env.E2E_BASE_URL || 'https://agentops.test';

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  globalTeardown: './e2e/global-teardown.ts',
  fullyParallel: true,
  workers: process.env.CI ? 4 : 2,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 2 : 0,
  reporter: process.env.CI
    ? [['html', { open: 'never' }], ['junit', { outputFile: 'test-results/results.xml' }]]
    : [['list']],
  timeout: 60_000,

  use: {
    baseURL: BASE_URL,
    ignoreHTTPSErrors: true,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
    video: 'retain-on-failure',
  },

  projects: [
    // Phase 0: Auth setup (all roles)
    { name: 'auth-setup', testMatch: /auth\.setup\.ts/ },

    // Phase 1: Smoke — fast gate, every MR
    {
      name: 'smoke',
      testDir: './e2e/smoke',
      dependencies: ['auth-setup'],
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/.auth/finance.lead.json' },
    },

    // Phase 2: API contracts — no browser, fast
    {
      name: 'contracts',
      testDir: './e2e/contracts',
      dependencies: ['auth-setup'],
      use: { storageState: 'e2e/.auth/finance.lead.json' },
    },

    // Phase 3: Full E2E flows — Chromium
    {
      name: 'flows-chromium',
      testDir: './e2e/flows',
      dependencies: ['auth-setup'],
      use: { ...devices['Desktop Chrome'], storageState: 'e2e/.auth/finance.lead.json' },
    },

    // Phase 3: Full E2E flows — Firefox (nightly only)
    {
      name: 'flows-firefox',
      testDir: './e2e/flows',
      dependencies: ['auth-setup'],
      use: { ...devices['Desktop Firefox'], storageState: 'e2e/.auth/finance.lead.json' },
    },
  ],
});
```

---

## 6. CI/CD Integration

```yaml
# .gitlab-ci.yml additions

e2e-smoke:
  stage: e2e
  image: mcr.microsoft.com/playwright:v1.51.0-jammy
  script:
    - cd services/ui && npm ci
    - npx playwright test --project=smoke --project=contracts
  artifacts:
    when: always
    paths: [services/ui/test-results/]
    reports:
      junit: services/ui/test-results/results.xml
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"

e2e-full:
  stage: e2e
  image: mcr.microsoft.com/playwright:v1.51.0-jammy
  parallel: 4  # GitLab parallel + Playwright sharding
  script:
    - cd services/ui && npm ci
    - npx playwright test --shard=$CI_NODE_INDEX/$CI_NODE_TOTAL
  artifacts:
    when: always
    paths: [services/ui/test-results/]
    reports:
      junit: services/ui/test-results/results.xml
  rules:
    - if: $CI_PIPELINE_SOURCE == "schedule"  # nightly
    - if: $CI_COMMIT_TAG                      # release

perf-gate:
  stage: e2e
  image: grafana/k6:latest
  script:
    - k6 run scripts/load-test/k6-baseline.js
        --out json=perf-results.json
        --threshold 'http_req_duration{p(95)}<500'
  artifacts:
    paths: [perf-results.json]
  rules:
    - if: $CI_PIPELINE_SOURCE == "schedule"
    - if: $CI_COMMIT_TAG
```

---

## 7. BE Unit Tests — Parallel Upgrade

```bash
# Hiện tại: sequential (~45s cho 221 tests)
pytest services/tests/ -q

# Upgrade: parallel với pytest-xdist
pip install pytest-xdist
pytest services/tests/ -n auto -q  # auto-detect CPU cores → ~15s
```

Thêm vào `pyproject.toml`:
```toml
[tool.pytest.ini_options]
addopts = "-n auto --dist loadgroup"
```

---

## 8. Test Suites Summary

| Suite | Tool | Scope | Trigger | Target Time |
|-------|------|-------|---------|-------------|
| **Unit BE** | pytest + xdist | 221+ tests, parallel | Every MR | < 15s |
| **Unit FE** | Vitest | 133+ tests | Every MR | < 10s |
| **Smoke** | Playwright | 16 routes + health | Every MR | < 2 min |
| **Contracts** | Playwright API | 11 API flows | Every MR | < 3 min |
| **Flows** | Playwright UI | 9 user journeys | Nightly + release | < 12 min |
| **Flows (Firefox)** | Playwright UI | Cross-browser | Nightly | < 15 min |
| **Performance** | k6 | Latency + load | Weekly + release | < 10 min |

---

## 9. Execution Roadmap

| Phase | Timeline | Deliverables | Exit Criteria |
|-------|----------|-------------|---------------|
| **Phase 1** | Tuần 1 | Fixtures + POM foundation + Smoke CI gate + pytest-xdist | Smoke on every MR, BE tests parallel |
| **Phase 2** | Tuần 2-3 | Contracts (A1-A5) + Flows (B1-B5) — P0 | 5 contract + 5 flow tests green |
| **Phase 3** | Tuần 4-5 | Contracts (A6-A9) + Flows (B6-B8) + Nightly + Sharding | Nightly stable 3 ngày liên tiếp |
| **Phase 4** | Tuần 6 | Perf gate + Firefox cross-browser + Dashboard | Full pipeline operational |
| **Phase 5** | Ongoing | P2/P3 flows + Maintenance + Flaky quarantine | < 5% flaky rate |

---

## 10. Prerequisites (fix trước khi bắt đầu Phase 2)

| Bug | Impact | Action |
|-----|--------|--------|
| B1 — Approvals pageerror | Blocks approval flow E2E | Fix `Approvals.v2.tsx` — JSON.stringify payload_json |
| B2 — Builder pageerror | Blocks builder flow E2E | Investigate + fix Builder.v2.tsx render |

---

## 11. Success Metrics (sau 6 tuần)

- [ ] Smoke chạy 100% MRs, block merge nếu fail
- [ ] 5 P0 contract + 5 P0 flow tests automated & green
- [ ] Nightly regression chạy hàng đêm, alert on failure
- [ ] BE tests parallel (45s → 15s)
- [ ] Flaky rate < 5%
- [ ] ≥ 3 regression bugs caught by automation trước khi đến user
