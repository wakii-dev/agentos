# E2E Automation Test — Execution Prompt

> Auto-generated from plan: `docs/plans/e2e-automation-test-plan.md`
> Stages: 5 | Total deliverables: 23

## TASK

Xây dựng bộ E2E automation test toàn diện (API contracts + UI flows + smoke + performance) dùng Playwright unified architecture, phục vụ regression test lâu dài cho AgentOps Platform.

## WORKING DIR

`${WORKSPACE_ROOT}`

## CONTEXT (≤ 5 dòng)

- Hệ thống: FastAPI backend (Python) + React/Vite frontend (TypeScript) + k8s local (kind)
- Auth: Keycloak (4 roles: finance.lead, finance.approver, finance.auditor, admin.platform)
- Đã có: Playwright smoke test cơ bản (`services/ui/e2e/smoke-all-screens.spec.ts`), 221 BE unit tests, 133 FE unit tests
- Target: Playwright unified (API + UI), Page Object Model, multi-role auth, sharding, CI gates
- Known bugs B1 (Approvals pageerror) + B2 (Builder pageerror) cần fix trước Phase 2

## CONSTRAINTS

- Playwright v1.51+ (latest stable) — verify qua Context7 trước khi code
- `test.extend<Fixtures>` pattern cho custom fixtures (official Playwright pattern)
- Page Object Model cho mọi page interaction
- `APIRequestContext` cho API tests — KHÔNG dùng httpx/supertest riêng
- Multi-role auth fixtures (4 roles)
- Sharding support (`--shard`) cho CI parallel
- `globalSetup` / `globalTeardown` cho test data management
- pytest-xdist cho BE unit parallel
- Giữ nguyên existing tests — chỉ enhance, không break
- Test data isolation: mỗi test tạo/cleanup data riêng
- Target times: Smoke < 2 min, Contracts < 3 min, Full E2E < 12 min

## EXECUTION — 5-STAGE CHAIN

> ⚠️ Đây là orchestrator prompt. Không implement trực tiếp.
> Chạy từng stage tuần tự. Mỗi stage = 1 sub-agent DAG blocking.

---

### Stage 1: Foundation — Fixtures + POM + Config + pytest-xdist

**Sub-agents**: 2 parallel
- Agent 1 (FE test architect): D1–D4 — Playwright fixtures, POM base, multi-role auth, updated config
- Agent 2 (BE test architect): D5–D6 — pytest-xdist setup, globalSetup/Teardown

**Context7 validation** (mỗi agent tự chạy trước khi code):
- `resolve-library-id("Playwright")` → `query-docs("/microsoft/playwright.dev", "test.extend fixtures page object model custom fixtures global setup teardown sharding")`
- `resolve-library-id("pytest")` → `query-docs("/websites/pytest_en_stable", "pytest-xdist parallel distributed testing configuration")`
- Verify Playwright v1.51+ API, pytest-xdist latest
- Ghi kết quả vào SDD

**SDD**: Ghi design decisions vào `docs/design/e2e-automation-test-sdd.html` (song song với code)

**Deliverables**:
- D1: `services/ui/e2e/fixtures/base.fixture.ts` — extended `test` + `expect` exports
- D2: `services/ui/e2e/fixtures/auth.fixture.ts` — multi-role auth (4 users), saves storageState per role
- D3: `services/ui/e2e/pages/base.page.ts` — BasePage class (nav, toast, loading state helpers)
- D4: `services/ui/playwright.config.ts` — updated: multi-project (auth-setup → smoke → contracts → flows), sharding, globalSetup/Teardown, video/trace on failure
- D5: `pyproject.toml` — add pytest-xdist config (`addopts = "-n auto"`)
- D6: `services/ui/e2e/global-setup.ts` + `global-teardown.ts` — cluster health check + seed data + cleanup

**Key files to read** (agent tự đọc):
- `services/ui/e2e/auth.setup.ts` (existing auth pattern)
- `services/ui/e2e/smoke-all-screens.spec.ts` (existing test patterns)
- `services/ui/playwright.config.ts` (existing config)
- `pyproject.toml` (existing pytest config)
- `services/api/auth.py` (auth mechanism — make_dev_token)
- `infra/keycloak/realm-export.json` (roles/users)

**Exit gate**:
- [ ] `cd services/ui && npx playwright test --project=auth-setup` — passes, creates 4 storageState files
- [ ] `cd services/ui && npx playwright test --project=smoke` — existing smoke tests still pass
- [ ] `pytest services/tests/ -n auto -q --maxfail=3` — parallel execution works, all pass
- [ ] Files exist: `e2e/fixtures/base.fixture.ts`, `e2e/fixtures/auth.fixture.ts`, `e2e/pages/base.page.ts`, `e2e/global-setup.ts`, `e2e/global-teardown.ts`
- [ ] Scope completeness: mọi D1–D6 = ✅

**Handoff**: Ghi vào `docs/_handoff/e2e-stage-1-done.md`:
- Files created/modified (list paths)
- Playwright version verified (from Context7)
- pytest-xdist version verified
- Auth storageState paths for each role
- Test count after stage

---

### Stage 2: API Contract Tests (P0) + API Object Models

**Reads**: `docs/_handoff/e2e-stage-1-done.md`
**Assumes done**: Fixtures, POM base, multi-role auth, updated config, pytest-xdist

**Sub-agents**: 2 parallel
- Agent 1 (API test engineer): D7–D9 — API object models + auth-rbac + workflow-crud contracts
- Agent 2 (API test engineer): D10–D12 — run-lifecycle + file-upload + approval-flow contracts

**Context7 validation**:
- `query-docs("/microsoft/playwright.dev", "API testing APIRequestContext request fixture POST GET assertions status")` — verify API testing patterns
- Verify `request` fixture usage, response assertions

**Deliverables**:
- D7: `services/ui/e2e/api/auth.api.ts` + `workflows.api.ts` + `runs.api.ts` + `approvals.api.ts` — API Object Models
- D8: `services/ui/e2e/contracts/auth-rbac.spec.ts` — 4 roles × CRUD permissions matrix
- D9: `services/ui/e2e/contracts/workflow-crud.spec.ts` — create → list → get → update → delete
- D10: `services/ui/e2e/contracts/run-lifecycle.spec.ts` — create → poll → terminal state
- D11: `services/ui/e2e/contracts/file-upload.spec.ts` — upload → MinIO → download with token
- D12: `services/ui/e2e/contracts/approval-flow.spec.ts` — submit → pending → approve/reject

**Key files to read**:
- `services/api/app.py` (all API endpoints — routes, request/response shapes)
- `services/api/auth.py` (RBAC roles, permissions)
- `services/tests/uat/conftest.py` (existing UAT patterns — reuse approach)
- `services/tests/test_endpoint_auth.py` (existing auth test patterns)
- `docs/conventions/api-contract.md` (API conventions)

**Exit gate**:
- [ ] `cd services/ui && npx playwright test --project=contracts` — all 5 contract specs pass
- [ ] Each contract test covers: happy path + error case (4xx) + auth denied case
- [ ] API Object Models export typed methods matching actual API responses
- [ ] Scope completeness: D7–D12 = ✅

**Handoff**: `docs/_handoff/e2e-stage-2-done.md`

---

### Stage 3: E2E UI Flows (P0) + Page Objects

**Reads**: `docs/_handoff/e2e-stage-2-done.md`
**Assumes done**: Fixtures, auth, config, API object models, contract tests

**Sub-agents**: 2 parallel
- Agent 1 (E2E test engineer): D13–D15 — Dashboard + Runs + Templates page objects + flow tests
- Agent 2 (E2E test engineer): D16–D18 — Approvals + Builder page objects + flow tests

**Context7 validation**:
- `query-docs("/microsoft/playwright.dev", "page object model locator assertions waitForLoadState networkidle toHaveURL")` — verify POM + assertion patterns

**Prerequisites**: Fix B1 (Approvals pageerror) + B2 (Builder pageerror) TRƯỚC stage này. Nếu chưa fix → mark tests as `test.fixme()` với ticket reference.

**Deliverables**:
- D13: `services/ui/e2e/pages/dashboard.page.ts` + `runs.page.ts` + `templates.page.ts` — Page Objects
- D14: `services/ui/e2e/flows/run-lifecycle.spec.ts` — Templates → Select → Upload → Start → Poll → Complete (mixed API+UI)
- D15: `services/ui/e2e/flows/runs-list.spec.ts` — List → Filter → Click detail → View steps + artifacts
- D16: `services/ui/e2e/pages/approvals.page.ts` + `builder.page.ts` — Page Objects
- D17: `services/ui/e2e/flows/approval-flow.spec.ts` — Multi-role: trigger → approver sees → approve → run continues
- D18: `services/ui/e2e/flows/builder-publish.spec.ts` — Open → Edit step → Save → Validate → Publish

**Key files to read**:
- `services/ui/src/pages-next/` (all page components — understand DOM structure for selectors)
- `services/ui/src/lib/api.ts` (FE API layer — understand data flow)
- `services/ui/e2e/smoke-all-screens.spec.ts` (existing patterns, known issues)
- `services/ui/e2e/critical-flows.spec.ts` (existing flow patterns)

**Exit gate**:
- [ ] `cd services/ui && npx playwright test --project=flows-chromium` — P0 flows pass (or fixme for known bugs)
- [ ] Each flow test: API setup → UI navigation → UI assertions → cleanup
- [ ] Multi-role test (D17): uses 2 different storageStates (lead + approver)
- [ ] Page Objects have typed locators, no raw selectors in spec files
- [ ] Scope completeness: D13–D18 = ✅

**Handoff**: `docs/_handoff/e2e-stage-3-done.md`

---

### Stage 4: CI Integration + Smoke Enhancement + Performance Gate

**Reads**: `docs/_handoff/e2e-stage-3-done.md`
**Assumes done**: All fixtures, POM, API models, contracts, flows

**Sub-agents**: 2 parallel
- Agent 1 (DevOps/CI engineer): D19–D20 — GitLab CI stages (smoke gate on MR, full nightly, sharding)
- Agent 2 (Test engineer): D21–D22 — Smoke enhancement + k6 performance gate config

**Context7 validation**:
- Verify GitLab CI `parallel:` + Playwright `--shard` integration
- Verify k6 threshold configuration syntax

**Deliverables**:
- D19: `.gitlab-ci.yml` — add `e2e-smoke` (every MR), `e2e-full` (nightly + tag, sharded), `perf-gate` (weekly + tag)
- D20: `services/ui/e2e/helpers/` — `wait-for-run.ts` (poll helper), `test-data.ts` (generators), `assertions.ts` (custom matchers)
- D21: `services/ui/e2e/smoke/all-screens.spec.ts` — enhance existing: add health check, WebSocket handshake, SSE connect, response time < 3s
- D22: `scripts/load-test/k6-ci-gate.js` — CI-friendly k6 script with `thresholds` (p95 < 500ms, error_rate < 1%)

**Key files to read**:
- `.gitlab-ci.yml` (existing CI config — add stages without breaking)
- `scripts/load-test/k6-baseline.js` (existing k6 patterns)
- `services/ui/e2e/smoke-all-screens.spec.ts` (enhance, not replace)

**Exit gate**:
- [ ] `.gitlab-ci.yml` valid YAML, includes `e2e-smoke`, `e2e-full`, `perf-gate` stages
- [ ] `cd services/ui && npx playwright test --project=smoke` — enhanced smoke passes < 2 min
- [ ] `k6 run scripts/load-test/k6-ci-gate.js --duration 10s` — runs without error
- [ ] Helpers importable from flow tests
- [ ] Scope completeness: D19–D22 = ✅

**Handoff**: `docs/_handoff/e2e-stage-4-done.md`

---

### Stage 5: P1 Flows + Senior Review + Security Scan

**Reads**: `docs/_handoff/e2e-stage-4-done.md`
**Assumes done**: All P0 infrastructure + tests + CI

**Sub-agents**: 2 parallel + 1 senior reviewer
- Agent 1 (E2E test engineer): D23 — P1 flow tests (audit, notifications, AI copilot)
- Agent 2 (Documentation): SDD finalization
- Agent 3 (Senior reviewer): Full review + tech freshness + security scan

**Deliverables**:
- D23: `services/ui/e2e/flows/audit-trail.spec.ts` + `notifications.spec.ts` + `ai-copilot.spec.ts`

**Key files to read**:
- All files created in stages 1–4
- `docs/plans/e2e-automation-test-plan.md` (verify scope coverage)

**Senior Review** (bắt buộc — spawn riêng 1 sub-agent):
```
TASK: Senior review + patch + scope completeness + technology freshness
ROLE: Senior architect / code reviewer
FILES TO REVIEW: [all files created across stages 1–5]
PLAN DOCUMENT: docs/plans/e2e-automation-test-plan.md
SDD: docs/design/e2e-automation-test-sdd.html
WORKING DIR: ${WORKSPACE_ROOT}
REQUIREMENTS:
1. Read PLAN DOCUMENT — list every deliverable (D1–D23)
2. Read all test files, fixtures, page objects, config changes
3. For each deliverable: verify code exists, is importable, test passes
4. Check: POM pattern consistent, no raw selectors in specs, fixtures properly typed
5. Check: API Object Models match actual API responses (read app.py routes)
6. Check: Multi-role tests actually use different auth states
7. Check: CI config valid, sharding works, artifacts configured
8. Fix issues directly. Tag severity [P0]–[P3]
9. Context7: verify Playwright version (v1.51+?), pytest-xdist version, k6 version
10. Run tests after fixes. Loop until 0 P0–P1
11. Report: scope checklist (D1–D23 ✅/❌), tech freshness table, issues+fixes, test results
DO NOT: Add features beyond plan scope, refactor existing non-test code
```

**Security Scan** (bắt buộc trước commit):
- Scan toàn bộ diff (all stages) cho secrets/PII/credentials
- Đặc biệt check: auth fixtures (passwords in code?), API URLs, tokens
- [BLOCK] → không commit. [WARN] → confirm. [INFO] → proceed

**Exit gate**:
- [ ] `cd services/ui && npx playwright test` — ALL projects pass (smoke + contracts + flows)
- [ ] `pytest services/tests/ -n auto -q` — all BE tests pass parallel
- [ ] Senior review: APPROVED (0 P0–P1, scope 100% D1–D23)
- [ ] Tech freshness: Playwright v1.51+, no deprecated APIs
- [ ] Security scan: CLEAN
- [ ] SDD complete at `docs/design/e2e-automation-test-sdd.html`
- [ ] Total test count: ≥ 5 contract specs + ≥ 5 flow specs + enhanced smoke

**Handoff**: `docs/_handoff/e2e-stage-5-done.md`

---

## ORCHESTRATOR INSTRUCTIONS

1. **Đọc lại plan document** (`docs/plans/e2e-automation-test-plan.md`) trước khi bắt đầu (W6)
2. Chạy Stage 1 bằng `subagent` tool (blocking mode)
   - Sub-agent prompt PHẢI include: "Dùng Context7 (resolve-library-id + query-docs) verify Playwright + pytest-xdist trước khi code"
3. Verify exit gate (chạy test commands) + scope completeness check (W3)
4. PASS → ghi handoff file → proceed Stage 2
5. FAIL → fix trong context, re-verify, KHÔNG skip
6. Lặp cho đến hết stages
7. Stage 5: senior review sub-agent (W4) + security scan (W5) trước commit
8. Final verify: D1–D23 all ✅

## ERROR RECOVERY

- Sub-agent fail / partial output → đọc output, identify missing items, re-run stage với scope thu hẹp
- Context approaching limit → ghi progress vào handoff file, báo user resume point
- Test fail sau stage → fix trong stage đó trước khi proceed
- Context7 unavailable → proceed with Playwright v1.51.0, flag in SDD as "unverified"
- Known bugs B1/B2 not fixed → use `test.fixme()` with ticket reference, don't block
- Senior review finds P0/P1 → fix immediately, rerun tests, rerun review (loop)

## FINAL EXIT CRITERIA

From plan document — source of truth:

- [ ] Smoke chạy < 2 min, all routes render, no API failures
- [ ] 5 P0 API contract tests automated & green
- [ ] 5 P0 E2E flow tests automated & green (or fixme for known bugs)
- [ ] 3 P1 E2E flow tests automated
- [ ] CI config: smoke on every MR, full nightly, perf weekly
- [ ] BE tests parallel via pytest-xdist
- [ ] Page Object Model for all tested pages
- [ ] Multi-role auth fixtures (4 roles)
- [ ] Sharding support in config

**Workflow gates (bắt buộc):**
- [ ] SDD exists at `docs/design/e2e-automation-test-sdd.html` — complete
- [ ] Context7 tech freshness verified — Playwright v1.51+, no deprecated APIs
- [ ] Senior review verdict: APPROVED (0 P0–P1, scope 100%)
- [ ] Security scan: CLEAN (no [BLOCK] findings)
- [ ] All tests pass after senior review patches
