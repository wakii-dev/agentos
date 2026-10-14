# Comprehensive UI E2E Test — Execution Prompt

> Auto-generated from plan: `docs/plans/comprehensive-ui-e2e-test-plan.md`
> Stages: 6 | Total deliverables: 24 spec files + fixtures + config

## TASK
Implement comprehensive Playwright E2E test suite covering all 20 UI routes, ~305 test cases, including negative paths, visual regression, and multi-browser smoke. Tests are screen-by-screen, verifying every button, field, label, and interaction.

## WORKING DIR
`<repo-root>` (resolved at runtime)

## CONTEXT (≤ 5 dòng)
- Playwright already configured at `services/ui/playwright.config.ts` with projects: smoke, contracts, flows-chromium
- Existing e2e at `services/ui/e2e/` — fixtures (auth, base, api-test), pages (POM), helpers
- API base: `https://agentops.test` (kind cluster, self-signed cert, `--ignore-certificate-errors` in launch args)
- Auth states pre-seeded: `e2e/.auth/{finance.lead,finance.approver,finance.auditor,admin.platform}.json`
- Bug B2 (Builder crash) fixed; Bug B1 (Approvals payload_json) still open — mark affected tests `test.fixme`

## CONSTRAINTS
- Use existing fixture pattern (`test.extend<Fixtures>`) from `e2e/fixtures/base.fixture.ts`
- Use `waitForResponse` / `waitForSelector` — NEVER `waitForTimeout` for assertions
- Each spec file creates own test data via API (`test.beforeAll`) and cleans up (`test.afterAll`)
- Unique data prefix: `e2e_<timestamp>_<4char>` to avoid collision
- All selectors prefer `data-testid` > `aria-label` > CSS class (in that order)
- Negative tests marked with `[NEG]` comment for traceability
- Vietnamese i18n: assert against `intl` message IDs, not hardcoded strings (use regex or `toContainText`)
- `retries: 2` for comprehensive project on CI
- No new npm dependencies — use Playwright built-in only

## EXECUTION — 6-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Foundation + Auth + Navigation
**Sub-agents**: 1
- Agent A (QA Engineer): Setup comprehensive project config, shared fixtures/helpers, Phase 1 tests (auth, navigation, guards)

**Deliverables**:
- D1: `services/ui/e2e/comprehensive/fixtures/seed.ts` — test data factory (seedWorkflow, seedRun, cleanup)
- D2: `services/ui/e2e/comprehensive/fixtures/comprehensive.fixture.ts` — extended fixtures with seed helpers
- D3: `services/ui/e2e/comprehensive/helpers/assertions.ts` — reusable assertions (pageLoads, tableHasRows, formValidates)
- D4: `services/ui/e2e/comprehensive/01-auth-navigation.spec.ts` — ~23 tests (login, logout, guards, sidebar, breadcrumb, mobile nav)
- D5: `services/ui/playwright.config.ts` — add comprehensive/comprehensive-admin/comprehensive-mobile/firefox/webkit projects

**Key files to read**:
- `services/ui/e2e/fixtures/base.fixture.ts`
- `services/ui/e2e/fixtures/auth.fixture.ts`
- `services/ui/playwright.config.ts`
- `services/ui/src/App.tsx` (routes)
- `services/ui/src/components/AppShell.tsx` (navigation)

**Exit gate**:
- [ ] `npx playwright test --project=comprehensive --grep "Phase 1"` → all pass
- [ ] `services/ui/e2e/comprehensive/fixtures/seed.ts` exports seedTestWorkflow, seedTestRun, cleanup
- [ ] Config has 5 new projects (comprehensive, comprehensive-admin, comprehensive-mobile, comprehensive-firefox, comprehensive-webkit)

**Handoff**: `docs/_handoff/comprehensive-e2e-stage-1-done.md`

---

### Stage 2: Dashboard + Templates + Run New
**Reads**: `docs/_handoff/comprehensive-e2e-stage-1-done.md`
**Assumes done**: Auth tests pass, fixtures/helpers ready, config updated

**Sub-agents**: 2 parallel
- Agent A (QA Engineer): `02-dashboard.spec.ts` + `03-templates.spec.ts` — ~38 tests
- Agent B (QA Engineer): `04-run-new.spec.ts` — ~12 tests

**Key files to read**:
- `services/ui/src/pages-next/Dashboard.v2.tsx`
- `services/ui/src/pages-next/Templates.v2.tsx`
- `services/ui/src/pages-next/RunNew.v2.tsx`
- `services/ui/e2e/comprehensive/fixtures/seed.ts`

**Exit gate**:
- [ ] `npx playwright test --project=comprehensive e2e/comprehensive/02-dashboard.spec.ts e2e/comprehensive/03-templates.spec.ts e2e/comprehensive/04-run-new.spec.ts` → all pass (or fixme for known issues)
- [ ] Negative tests present: empty name, large file, special chars
- [ ] Test data cleanup verified (no leftover `e2e_*` workflows after run)

**Handoff**: `docs/_handoff/comprehensive-e2e-stage-2-done.md`

---

### Stage 3: Runs List + Run Detail + Approvals
**Reads**: `docs/_handoff/comprehensive-e2e-stage-2-done.md`
**Assumes done**: Dashboard/Templates/RunNew tests pass, seed fixtures proven

**Sub-agents**: 2 parallel
- Agent A (QA Engineer): `05-runs-list.spec.ts` + `06-run-detail.spec.ts` — ~40 tests
- Agent B (QA Engineer): `07-approvals.spec.ts` — ~28 tests (B1-blocked tests as `test.fixme`)

**Key files to read**:
- `services/ui/src/pages-next/Runs.v2.tsx`
- `services/ui/src/pages-next/RunDetail.v2.tsx`
- `services/ui/src/pages-next/Approvals.v2.tsx`
- `services/ui/e2e/flows/run-lifecycle.spec.ts` (existing pattern)

**Exit gate**:
- [ ] `npx playwright test --project=comprehensive e2e/comprehensive/05-*.spec.ts e2e/comprehensive/06-*.spec.ts e2e/comprehensive/07-*.spec.ts` → pass (fixme for B1)
- [ ] Run Detail tests verify: `data-testid="run-header-title"`, `data-testid="run-status-pill"`, `data-testid="rerun-agent-btn"`
- [ ] Approvals: role-based visibility tested (approver vs auditor)

**Handoff**: `docs/_handoff/comprehensive-e2e-stage-3-done.md`

---

### Stage 4: Builder (Canvas + Nodes + Filters + Copilot + Toolbar)
**Reads**: `docs/_handoff/comprehensive-e2e-stage-3-done.md`
**Assumes done**: Runs/Approvals tests pass, seed can create workflows with steps

**Sub-agents**: 2 parallel
- Agent A (QA Engineer): `08-builder-entry.spec.ts` + `09-builder-canvas.spec.ts` + `10-builder-nodes.spec.ts` — ~35 tests
- Agent B (QA Engineer): `11-builder-filters.spec.ts` + `12-builder-copilot.spec.ts` + `13-builder-toolbar.spec.ts` — ~22 tests

**Key files to read**:
- `services/ui/src/pages-next/Builder.v2.tsx`
- `services/ui/src/components/builder/BuilderCanvas.tsx`
- `services/ui/src/components/builder/AgentConfigPanel.tsx`
- `services/ui/src/components/builder/FilterRulesTable.tsx`
- `services/ui/src/components/builder/BuilderToolbar.tsx`
- `services/ui/src/components/builder/CopilotPanel.tsx`
- `services/ui/src/hooks/useBuilderGraph.ts`
- `services/ui/e2e/flows/workflow-edit.spec.ts` (existing pattern)

**Exit gate**:
- [ ] `npx playwright test --project=comprehensive e2e/comprehensive/08-*.spec.ts e2e/comprehensive/09-*.spec.ts e2e/comprehensive/10-*.spec.ts e2e/comprehensive/11-*.spec.ts e2e/comprehensive/12-*.spec.ts e2e/comprehensive/13-*.spec.ts` → pass
- [ ] FilterRulesTable: all 5 match types + 2 actions verified
- [ ] AgentConfigPanel: all field types (string, number, boolean, enum, array, object) tested
- [ ] Copilot: API call + auto-fill verified
- [ ] Toolbar: validate, save draft, publish, dry run all tested

**Handoff**: `docs/_handoff/comprehensive-e2e-stage-4-done.md`

---

### Stage 5: Audit + Agents + Sessions + Settings + Admin
**Reads**: `docs/_handoff/comprehensive-e2e-stage-4-done.md`
**Assumes done**: Builder tests pass, all core flows covered

**Sub-agents**: 2 parallel
- Agent A (QA Engineer): `14-audit.spec.ts` + `15-agents.spec.ts` + `16-sessions.spec.ts` — ~30 tests
- Agent B (QA Engineer): `17-settings.spec.ts` + `18-admin-users.spec.ts` + `19-admin-policies.spec.ts` + `20-admin-departments.spec.ts` — ~35 tests (use `comprehensive-admin` project)

**Key files to read**:
- `services/ui/src/pages-next/AuditTimeline.v2.tsx`
- `services/ui/src/pages-next/AgentCatalog.v2.tsx`
- `services/ui/src/pages-next/Sessions.v2.tsx`
- `services/ui/src/pages-next/Settings.v2.tsx`
- `services/ui/src/pages-next/admin/Users.v2.tsx`
- `services/ui/src/pages-next/admin/Policies.v2.tsx`
- `services/ui/src/pages-next/admin/Departments.v2.tsx`

**Exit gate**:
- [ ] `npx playwright test --project=comprehensive --project=comprehensive-admin e2e/comprehensive/14-*.spec.ts e2e/comprehensive/15-*.spec.ts e2e/comprehensive/16-*.spec.ts e2e/comprehensive/17-*.spec.ts e2e/comprehensive/18-*.spec.ts e2e/comprehensive/19-*.spec.ts e2e/comprehensive/20-*.spec.ts` → pass
- [ ] Admin tests use `admin.platform` auth state
- [ ] Non-admin accessing admin routes → redirect verified

**Handoff**: `docs/_handoff/comprehensive-e2e-stage-5-done.md`

---

### Stage 6: Cross-cutting + Visual Regression + Senior Review
**Reads**: `docs/_handoff/comprehensive-e2e-stage-5-done.md`
**Assumes done**: All page-specific tests pass (Phases 1-8)

**Sub-agents**: 2 parallel
- Agent A (QA Engineer): `21-responsive.spec.ts` + `22-error-states.spec.ts` + `23-accessibility.spec.ts` + `24-i18n-labels.spec.ts` — ~45 tests
- Agent B (QA Engineer + Senior Review): Visual regression screenshots (20 pages) + Firefox/WebKit smoke + final review

**Key files to read**:
- `services/ui/src/components/AppShell.tsx` (responsive breakpoints)
- `services/ui/src/lib/i18n/` (message files)
- All page files (for screenshot baseline)

**Exit gate**:
- [ ] `npx playwright test --project=comprehensive e2e/comprehensive/21-*.spec.ts e2e/comprehensive/22-*.spec.ts e2e/comprehensive/23-*.spec.ts e2e/comprehensive/24-*.spec.ts` → pass
- [ ] `npx playwright test --project=comprehensive-mobile e2e/comprehensive/21-responsive.spec.ts` → pass
- [ ] `npx playwright test --project=comprehensive-firefox --project=comprehensive-webkit` → pass (critical path)
- [ ] Visual regression baselines created: `e2e/screenshots/baseline-comprehensive/` has 20 screenshots
- [ ] `npx playwright test --project=comprehensive` (FULL SUITE) → ≥ 290 pass, 0 fail, ≤ 15 fixme
- [ ] Senior review: 0 P0–P1 findings
- [ ] Flakiness check: run full suite 3× → same results

**Handoff**: `docs/_handoff/comprehensive-e2e-stage-6-done.md`

---

## ORCHESTRATOR INSTRUCTIONS

1. Chạy Stage 1 bằng `subagent` tool (blocking mode, role: kiro_default)
2. Sau khi sub-agents return → verify exit gate (chạy test/grep/build trực tiếp)
3. Nếu exit gate PASS → ghi handoff file → proceed Stage 2
4. Nếu exit gate FAIL → fix ngay trong context hiện tại, re-verify, KHÔNG skip
5. Lặp cho đến hết stages
6. Stage cuối: include senior review trong sub-agent prompt (theo workflow §5)
7. Final verify: check ALL exit criteria từ plan document gốc

## ERROR RECOVERY
- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed
- Flaky test → add `test.fixme` with comment, track in handoff, fix in next stage

## FINAL EXIT CRITERIA
(Source of truth: `docs/plans/comprehensive-ui-e2e-test-plan.md`)

- [ ] 0 failures on all registered routes
- [ ] 100% interactive elements reachable by test
- [ ] All labels verified against i18n keys
- [ ] Mobile viewport passes for all pages
- [ ] No console errors during test run
- [ ] Visual regression baseline established (20 screenshots)
- [ ] Firefox + WebKit critical path green
- [ ] Flakiness rate < 2% (measured over 3 consecutive runs)
- [ ] Total test count ≥ 290 passing
- [ ] `docs/_handoff/comprehensive-e2e-stage-6-done.md` exists with full summary

---

## POST-IMPLEMENTATION: Run, Fix, Report

> Sau khi hoàn thành Stage 6, agent PHẢI thực hiện vòng lặp fix-until-clean bên dưới.

### Bước 1: Chạy full comprehensive test
```bash
cd services/ui
npx playwright test --project=comprehensive --project=comprehensive-admin --project=comprehensive-mobile --project=comprehensive-firefox --project=comprehensive-webkit 2>&1 | tee /tmp/comprehensive-run-1.log
```

### Bước 2: Fix loop (lặp cho đến khi clean)
```
WHILE có test FAIL (không phải test.fixme):
  1. Đọc error output → xác định root cause (UI bug vs test bug vs infra)
  2. Nếu UI bug → patch source code, rebuild, redeploy (`./scripts/deploy-fast.sh ui`)
  3. Nếu test bug → patch spec file (selector sai, timing, data race)
  4. Nếu infra bug → patch config/ingress/deploy, ghi note vào report
  5. Chạy lại ONLY failed tests: `npx playwright test --project=comprehensive --last-failed`
  6. Nếu pass → chạy lại FULL suite để confirm no regression
  7. Nếu vẫn fail → lặp lại từ bước 1
  
  MAX iterations: 10. Nếu sau 10 lần vẫn fail → đánh dấu test.fixme + ghi lý do vào report.
```

### Bước 3: Chạy stability check (3 lần liên tiếp)
```bash
for i in 1 2 3; do
  npx playwright test --project=comprehensive 2>&1 | tee /tmp/comprehensive-stability-$i.log
  echo "Run $i exit code: $?"
done
```
- Nếu cả 3 lần cùng kết quả → PASS
- Nếu kết quả khác nhau → có flaky test → fix hoặc đánh dấu `test.fixme` + ghi vào report

### Bước 4: Tạo báo cáo HTML chi tiết

Tạo file `docs/reports/report-comprehensive-ui.html` với nội dung:

```html
<!-- Template — agent điền data thực tế -->
<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8">
  <title>Comprehensive UI E2E Test Report</title>
  <style>
    body { font-family: system-ui; max-width: 1200px; margin: 0 auto; padding: 2rem; }
    .pass { color: #16a34a; } .fail { color: #dc2626; } .skip { color: #ca8a04; }
    table { border-collapse: collapse; width: 100%; margin: 1rem 0; }
    th, td { border: 1px solid #e5e7eb; padding: 0.5rem; text-align: left; }
    th { background: #f9fafb; }
    .summary-card { display: inline-block; padding: 1rem 2rem; margin: 0.5rem; border-radius: 8px; }
    .summary-card.green { background: #dcfce7; } .summary-card.red { background: #fee2e2; }
    .summary-card.yellow { background: #fef9c3; }
  </style>
</head>
<body>
  <h1>📊 Comprehensive UI E2E Test Report</h1>
  <p><strong>Generated:</strong> [DATE_TIME]</p>
  <p><strong>Cluster:</strong> ho-agentops (kind local)</p>
  <p><strong>Branch:</strong> [BRANCH_NAME]</p>

  <h2>Summary</h2>
  <div>
    <div class="summary-card green"><strong>[PASS_COUNT]</strong><br>Passed</div>
    <div class="summary-card red"><strong>[FAIL_COUNT]</strong><br>Failed</div>
    <div class="summary-card yellow"><strong>[SKIP_COUNT]</strong><br>Skipped (fixme)</div>
  </div>
  <p><strong>Total duration:</strong> [DURATION]</p>
  <p><strong>Stability:</strong> [3/3 | 2/3 | 1/3] consecutive identical runs</p>
  <p><strong>Flakiness rate:</strong> [X]%</p>

  <h2>Results by Phase</h2>
  <table>
    <tr><th>Phase</th><th>Spec File</th><th>Pass</th><th>Fail</th><th>Skip</th><th>Duration</th></tr>
    <!-- Một row cho mỗi spec file -->
    <tr><td>1</td><td>01-auth-navigation.spec.ts</td><td class="pass">[N]</td><td class="fail">[N]</td><td class="skip">[N]</td><td>[Xs]</td></tr>
    <!-- ... repeat cho 24 files ... -->
  </table>

  <h2>Bugs Found & Fixed</h2>
  <table>
    <tr><th>#</th><th>Severity</th><th>Description</th><th>Root Cause</th><th>Fix</th><th>Status</th></tr>
    <!-- Mỗi bug phát hiện trong fix loop -->
    <tr><td>1</td><td>P0</td><td>[mô tả]</td><td>[root cause]</td><td>[file:line patched]</td><td>✅ Fixed</td></tr>
  </table>

  <h2>Known Issues (test.fixme)</h2>
  <table>
    <tr><th>#</th><th>Test</th><th>Reason</th><th>Blocker</th></tr>
    <!-- Mỗi test.fixme với lý do -->
  </table>

  <h2>Coverage Matrix</h2>
  <table>
    <tr><th>Route</th><th>Renders</th><th>CRUD</th><th>Validation</th><th>Negative</th><th>Mobile</th><th>a11y</th></tr>
    <tr><td>/login</td><td>✅</td><td>✅</td><td>✅</td><td>✅</td><td>✅</td><td>✅</td></tr>
    <!-- ... repeat cho 20 routes ... -->
  </table>

  <h2>Recommendations</h2>
  <ul>
    <li>[Gợi ý cải thiện dựa trên kết quả test]</li>
  </ul>

  <h2>Appendix: Fix Loop Log</h2>
  <pre>[Tóm tắt mỗi iteration: lần N → X fail → fix Y → rerun → Z fail ...]</pre>
</body>
</html>
```

Agent PHẢI điền đầy đủ data thực tế vào template trên — không để placeholder.

### Bước 5: Final handoff
- Commit report: `docs/reports/report-comprehensive-ui.html`
- Update `docs/_handoff/comprehensive-e2e-stage-6-done.md` với link tới report
- Print summary 1 dòng: `"Comprehensive UI E2E: X passed, Y failed, Z fixme. Report at docs/reports/report-comprehensive-ui.html"`
