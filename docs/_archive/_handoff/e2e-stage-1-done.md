# E2E Stage 1 Done — Foundation

> Completed: 2026-05-23

## Files created/modified

### New files
- `services/ui/e2e/fixtures/base.fixture.ts` — test.extend<Fixtures> with 5 POM + 3 API fixtures
- `services/ui/e2e/fixtures/auth.fixture.ts` — multi-role auth (4 users → 4 storageState files)
- `services/ui/e2e/pages/base.page.ts` — BasePage class
- `services/ui/e2e/pages/dashboard.page.ts` — extends BasePage
- `services/ui/e2e/pages/runs.page.ts` — extends BasePage
- `services/ui/e2e/pages/templates.page.ts` — extends BasePage
- `services/ui/e2e/pages/approvals.page.ts` — extends BasePage
- `services/ui/e2e/pages/builder.page.ts` — extends BasePage
- `services/ui/e2e/pages/index.ts` — barrel export
- `services/ui/e2e/api/index.ts` — RunsApi, WorkflowsApi, ApprovalsApi (placeholder classes)
- `services/ui/e2e/global-setup.ts` — cluster health check + dir creation
- `services/ui/e2e/global-teardown.ts` — placeholder
- `services/ui/e2e/smoke/.gitkeep`
- `services/ui/e2e/contracts/.gitkeep`
- `services/ui/e2e/flows/.gitkeep`
- `services/ui/e2e/helpers/.gitkeep`

### Modified files
- `services/ui/playwright.config.ts` — added globalSetup/Teardown, new projects (auth-setup, smoke, contracts, flows-chromium), kept legacy projects
- `pyproject.toml` — addopts: added `-n auto --dist loadgroup`
- `services/requirements.txt` — added `pytest-xdist>=3.5`

## Context7 versions verified
- Playwright: v1.51+ (test.extend<Fixtures> pattern, globalSetup, project dependencies)
- pytest-xdist: >=3.5 (latest stable, `-n auto --dist loadgroup`)

## Auth storageState paths
- `e2e/.auth/finance.lead.json`
- `e2e/.auth/finance.approver.json`
- `e2e/.auth/finance.auditor.json`
- `e2e/.auth/admin.platform.json`

## Backward compat
- Legacy projects `setup` + `audit` preserved in config
- Existing `auth.setup.ts` unchanged
- Existing smoke/critical-flows/parity specs unchanged

## Test count
- BE: 221 (now parallel via xdist)
- FE: 133 (unchanged)
- E2E: existing specs still list correctly under legacy projects
