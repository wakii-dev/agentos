# Plan: Comprehensive UI E2E Test — Toàn bộ hệ thống AgentOps

> Mục tiêu: Test từng màn hình, từng chức năng, từng button/field/label
> Phương pháp: Playwright, UI-first, screen-by-screen
> Ước lượng: ~305 test cases, chia 9 phases
> Senior QA Review: **APPROVED** (7 findings patched below)

---

## Tổng quan hệ thống UI

| # | Route | Page | Complexity | Priority |
|---|-------|------|-----------|----------|
| 1 | `/login` | Login | Low | P0 |
| 2 | `/dashboard` | Dashboard | Medium | P0 |
| 3 | `/templates` | Templates (workflow list) | Medium | P0 |
| 4 | `/templates/:id/run` | Run New (start workflow) | High | P0 |
| 5 | `/runs` | Runs List | Medium | P0 |
| 6 | `/runs/:id` | Run Detail | High | P0 |
| 7 | `/runs/:id/audit` | Audit Timeline (per-run) | Medium | P1 |
| 8 | `/audit` | Audit Timeline (global) | Medium | P1 |
| 9 | `/approvals` | Approvals | High | P0 |
| 10 | `/builder` | Builder Entry (list) | Low | P1 |
| 11 | `/builder/:templateId` | Builder Canvas (edit) | Very High | P0 |
| 12 | `/agents` | Agent Catalog | Medium | P1 |
| 13 | `/sessions` | Sessions | Low | P2 |
| 14 | `/settings` | Settings | Medium | P1 |
| 15 | `/admin/users` | Admin: Users | Medium | P1 |
| 16 | `/admin/runners` | Admin: Runners | Low | P2 |
| 17 | `/admin/policies` | Admin: Policies | Medium | P1 |
| 18 | `/admin/departments` | Admin: Departments | Low | P2 |
| 19 | `/marketplace` | Marketplace (not routed yet) | Medium | P2 |
| 20 | `/onboarding` | Onboarding Wizard (not routed yet) | High | P2 |

---

## Phase 1: Auth & Navigation Shell (Week 1, ~20 tests)

### 1.1 Login (`/login`)
- [ ] Page renders with username + password fields
- [ ] Labels hiển thị đúng (i18n)
- [ ] Submit button disabled khi fields trống
- [ ] Login thành công → redirect `/dashboard`
- [ ] Login sai credentials → error message hiện
- [ ] Token lưu vào localStorage
- [ ] Logout → clear token → redirect `/login`
- [ ] **[NEG]** SQL injection trong username field → sanitized
- [ ] **[NEG]** Password field > 200 chars → handled gracefully
- [ ] **[NEG]** Rapid submit spam → debounced / no duplicate requests

### 1.2 App Shell (Navigation)
- [ ] Sidebar hiện đủ menu items (Dashboard, Templates, Runs, Approvals, Agents, Sessions, Audit, Builder, Settings)
- [ ] Active route highlighted
- [ ] Click menu item → navigate đúng
- [ ] Mobile: hamburger menu toggle
- [ ] Mobile: sidebar overlay + focus trap
- [ ] Breadcrumb hiện đúng trên mỗi page
- [ ] Skip-to-content link hoạt động (a11y)

### 1.3 Auth Guards
- [ ] Unauthenticated → redirect `/login`
- [ ] Admin routes → non-admin user → redirect/403
- [ ] Token expired → redirect `/login` + clear state
- [ ] Multiple roles: finance.lead, finance.approver, finance.auditor, admin.platform

---

## Phase 2: Dashboard & Templates (Week 1-2, ~35 tests)

### 2.1 Dashboard (`/dashboard`)
- [ ] Page renders without error
- [ ] Stats cards hiện (runs count, pending approvals, etc.)
- [ ] Quick actions: "Tạo workflow mới", "Xem runs", etc.
- [ ] Recent runs table hiện data
- [ ] Click run row → navigate `/runs/:id`
- [ ] Empty state khi không có data
- [ ] Responsive: cards stack on mobile

### 2.2 Templates (`/templates`)
- [ ] Table hiện danh sách workflows
- [ ] Columns: Name, Domain, Status, Version, Actions
- [ ] Search/filter by name
- [ ] Filter by domain
- [ ] Filter by status (draft/active/archived)
- [ ] Click workflow name → navigate `/builder/:id`
- [ ] "Tạo mới" button → navigate `/builder/new`
- [ ] Clone workflow action
- [ ] Delete workflow action (confirm dialog)
- [ ] Pagination hoặc infinite scroll
- [ ] Empty state
- [ ] Sort by columns
- [ ] **[NEG]** Tạo workflow tên rỗng → validation error
- [ ] **[NEG]** Tạo workflow tên > 200 chars → truncated/error
- [ ] **[NEG]** Delete workflow đang có running runs → warning/block

### 2.3 Run New (`/templates/:id/run`)
- [ ] Form hiện workflow name + description
- [ ] Input fields render theo workflow inputs schema
- [ ] Required fields validation
- [ ] File upload field (nếu workflow yêu cầu)
- [ ] Date range picker
- [ ] Submit → tạo run → redirect `/runs/:id`
- [ ] Cancel → back to templates
- [ ] Loading state during submission
- [ ] **[NEG]** Submit với required fields trống → validation error inline
- [ ] **[NEG]** File upload > 50MB → error message
- [ ] **[NEG]** File upload sai format (.exe) → rejected
- [ ] **[NEG]** Special characters trong text inputs → handled (no XSS)

---

## Phase 3: Runs & Run Detail (Week 2, ~40 tests)

### 3.1 Runs List (`/runs`)
- [ ] Table hiện danh sách runs
- [ ] Columns: ID, Workflow, Status, Started, Duration
- [ ] Status pills: running/completed/failed/cancelled
- [ ] Filter by status
- [ ] Filter by workflow
- [ ] Filter by date range
- [ ] Search by run ID
- [ ] Click row → navigate `/runs/:id`
- [ ] Auto-refresh khi có running runs
- [ ] Pagination
- [ ] Empty state
- [ ] Sort by columns

### 3.2 Run Detail (`/runs/:id`)
- [ ] Header: workflow name, run ID, status pill
- [ ] `data-testid="run-header-title"` hiện đúng
- [ ] `data-testid="run-status-pill"` hiện đúng status
- [ ] Steps timeline/DAG hiện
- [ ] Each step: name, status, duration
- [ ] Click step → expand detail (inputs/outputs)
- [ ] Artifacts section: list downloadable files
- [ ] Download artifact button
- [ ] Cancel run button (khi running)
- [ ] Re-run button
- [ ] `data-testid="rerun-agent-btn"` → modal mở
- [ ] `data-testid="rerun-reason-input"` → nhập lý do
- [ ] `data-testid="rerun-confirm-btn"` → submit
- [ ] Audit trail link → `/runs/:id/audit`
- [ ] Error display khi step failed
- [ ] Real-time update (SSE/polling)

---

## Phase 4: Builder — Canvas & Nodes (Week 2-3, ~20 tests) ✅ UNBLOCKED

### 4.1 Builder Entry (`/builder`)
- [ ] Table hiện danh sách workflows
- [ ] Click workflow → navigate `/builder/:id`
- [ ] "Tạo mới" → navigate `/builder/new`

### 4.2 Builder Canvas (`/builder/:templateId`)
- [ ] ReactFlow canvas renders
- [ ] Nodes hiện đúng số lượng theo workflow steps
- [ ] Edges (connections) hiện đúng
- [ ] Drag node → position update
- [ ] Zoom in/out
- [ ] Fit view button
- [ ] MiniMap hiện
- [ ] Auto-layout button (dagre)
- [ ] **[NEG]** Load workflow không tồn tại → 404/error state
- [ ] **[NEG]** Workflow với 0 steps → empty canvas, no crash

### 4.3 Node Interaction
- [ ] Click node → select (highlight)
- [ ] Click node → AgentConfigPanel mở (right panel)
- [ ] `data-testid="agent-config-panel"` visible
- [ ] Panel hiện step type + agent name
- [ ] Panel hiện form fields theo config schema
- [ ] String field → text input
- [ ] Number field → number input (min/max)
- [ ] Boolean field → checkbox
- [ ] Enum field → select dropdown
- [ ] Array[string] field → comma-separated input
- [ ] Object field → JSON textarea
- [ ] Required fields marked with *

---

## Phase 5A: Builder — Filters & Copilot (Week 3, ~20 tests)

### 5A.1 Data Transfer Agent — FilterRulesTable
- [ ] Filter rules table hiện khi step type = transform
- [ ] Table headers: Column, Match, Values, Action
- [ ] "+ Add rule" button → new row
- [ ] Column input → text
- [ ] Match dropdown: contains_all, contains_any, equals, starts_with, regex
- [ ] Values input → comma-separated
- [ ] Action dropdown: exclude, include
- [ ] Delete row button (✕)
- [ ] Multiple rules
- [ ] **[NEG]** Add 50 rules → no performance degradation
- [ ] **[NEG]** Empty column name → validation hint

### 5A.2 AI Copilot
- [ ] `data-testid="copilot-panel"` visible
- [ ] "Gợi ý config" button trong AgentConfigPanel
- [ ] Click → API call → fields auto-fill
- [ ] Copilot chat input
- [ ] Send message → response hiện
- [ ] "Apply" suggestion → nodes/edges update
- [ ] **[NEG]** AI service unavailable (503) → graceful error toast

---

## Phase 5B: Builder — Toolbar & Integration (Week 3, ~15 tests)

### 5B.1 Toolbar Actions
- [ ] Validate button → validation errors hiện
- [ ] Save Draft button → API call → success toast
- [ ] Publish button → confirm dialog → API call
- [ ] Dry Run button → results panel hiện
- [ ] `data-testid="dry-run-result"` hiện trace
- [ ] beforeunload guard khi dirty
- [ ] **[NEG]** Publish workflow with validation errors → blocked
- [ ] **[NEG]** Save draft khi network offline → error + retry

### 5B.2 Agent Picker (Left Panel)
- [ ] List agent types (fetch, transform, reconcile, report, etc.)
- [ ] Drag agent → drop on canvas → new node
- [ ] Agent type icons/labels đúng
- [ ] **[NEG]** Drop agent outside canvas → no crash
- [ ] **[NEG]** Circular dependency (A→B→A) → validation error

---

## Phase 6: Approvals (Week 3-4, ~25 tests) ⚠️ BLOCKED by Bug B1

### 6.1 Approvals List (`/approvals`)
- [ ] Table hiện pending approvals
- [ ] Columns: Workflow, Run, Requester, Created, Actions
- [ ] Filter by status (pending/approved/rejected)
- [ ] Click row → expand detail
- [ ] Approve button → confirm dialog → API call
- [ ] Reject button → reason input → API call
- [ ] AI summary hiện (nếu có `payload.ai_summary`)
- [ ] Bulk approve/reject (nếu có)
- [ ] Empty state "Không có phê duyệt chờ"
- [ ] Role-based: finance.approver thấy approve/reject, auditor chỉ xem
- [ ] Pagination
- [ ] Real-time update khi có approval mới
- [ ] **[NEG]** Approve đã-approved item (race condition) → error message
- [ ] **[NEG]** Reject without reason → validation error
- [ ] **[NEG]** Double-click approve → no duplicate API calls

---

## Phase 7: Audit, Agents, Sessions (Week 4, ~30 tests)

### 7.1 Audit Timeline (`/audit`)
- [ ] Timeline hiện events
- [ ] Filter by date range
- [ ] Filter by user
- [ ] Filter by action type
- [ ] Event detail expand
- [ ] Pagination/infinite scroll

### 7.2 Agent Catalog (`/agents`)
- [ ] Grid/list hiện agent types
- [ ] Each card: name, description, delegation level, capabilities
- [ ] `data-testid="agent-detail-panel"` khi click
- [ ] Config schema preview
- [ ] Filter by type
- [ ] Search by name

### 7.3 Sessions (`/sessions`)
- [ ] Table hiện active sessions
- [ ] Columns: User, Started, Last Activity
- [ ] Session detail expand

---

## Phase 8: Settings & Admin (Week 4-5, ~35 tests)

### 8.1 Settings (`/settings`)
- [ ] Profile section: name, email, role
- [ ] Notification preferences
- [ ] Theme toggle (light/dark)
- [ ] Language selector
- [ ] API key management
- [ ] Save button → success toast

### 8.2 Admin: Users (`/admin/users`)
- [ ] Table hiện users
- [ ] Columns: Name, Email, Role, Status, Actions
- [ ] Add user button → form
- [ ] Edit user → role change
- [ ] Deactivate user
- [ ] Role assignment validation
- [ ] Only admin.platform can access

### 8.3 Admin: Policies (`/admin/policies`)
- [ ] Policy list
- [ ] Create policy
- [ ] Edit policy rules
- [ ] Activate/deactivate

### 8.4 Admin: Departments (`/admin/departments`)
- [ ] Department list
- [ ] Create department
- [ ] Assign users to department

### 8.5 Admin: Runners (`/admin/runners`)
- [ ] Runner list with status
- [ ] Health indicators

---

## Phase 9: Cross-cutting & Edge Cases (Week 5, ~45 tests)

### 9.1 Responsive/Mobile
- [ ] Mỗi page test ở viewport 375×667 (iPhone SE)
- [ ] Sidebar collapse/overlay
- [ ] Tables scroll horizontal
- [ ] Forms stack vertical
- [ ] Touch targets ≥ 44px

### 9.2 Error States
- [ ] API 500 → error boundary hiện
- [ ] API timeout → retry/error message
- [ ] Network offline → offline indicator
- [ ] 404 route → redirect dashboard
- [ ] Empty states cho mỗi list page

### 9.3 Accessibility (a11y)
- [ ] Keyboard navigation (Tab order)
- [ ] Focus visible indicators
- [ ] Screen reader: aria-labels đúng
- [ ] Color contrast (WCAG AA)
- [ ] Form error announcements

### 9.4 i18n / Labels
- [ ] Tất cả text hiện qua intl (không hardcode)
- [ ] Vietnamese labels đúng
- [ ] No missing translation keys (console warnings)

### 9.5 Performance
- [ ] Dashboard load < 3s
- [ ] Builder canvas render < 5s
- [ ] Table with 100+ rows không lag
- [ ] No memory leaks (long session)

### 9.6 Visual Regression
- [ ] `toHaveScreenshot()` cho mỗi page ở stable state (20 routes)
- [ ] Baseline stored in `e2e/screenshots/baseline-comprehensive/`
- [ ] Threshold: 5% pixel diff
- [ ] Rebaseline command: `npx playwright test --update-snapshots --project=comprehensive`

### 9.7 Multi-browser Smoke
- [ ] Firefox: Login → Dashboard → Templates → Runs → Builder (critical path)
- [ ] WebKit/Safari: Login → Dashboard → Templates → Runs → Builder (critical path)
- [ ] Chỉ chạy nightly, không block MR

---

## Test Data Strategy

### Nguyên tắc
1. **Mỗi spec file tự tạo data** — không dựa vào data có sẵn trong cluster
2. **Isolation** — mỗi test dùng unique prefix (`test_<timestamp>_<random>`)
3. **Cleanup** — `test.afterAll()` xóa data đã tạo (hoặc dùng soft-delete)
4. **Deterministic** — không random data ảnh hưởng assertions

### Fixtures (tạo qua API trong `test.beforeAll`)

```typescript
// e2e/comprehensive/fixtures/seed.ts
export async function seedTestWorkflow(request: APIRequestContext) {
  const name = `test_wf_${Date.now()}_${Math.random().toString(36).slice(2, 6)}`;
  const resp = await request.post('/api/workflows', {
    data: { name, description: 'E2E test workflow', domain: 'finance' }
  });
  return resp.json();
}

export async function seedTestRun(request: APIRequestContext, workflowId: string) {
  const resp = await request.post('/api/runs', { data: { workflow_id: workflowId } });
  return resp.json();
}

export async function cleanup(request: APIRequestContext, ids: { workflows: string[], runs: string[] }) {
  for (const id of ids.workflows) await request.delete(`/api/workflows/${id}`);
  // Runs auto-cleanup via cascade or TTL
}
```

### Data States cần seed

| State | Dùng cho Phase | Cách tạo |
|-------|---------------|-----------|
| Workflow (draft) | 2, 4, 5 | POST /api/workflows |
| Workflow (active, có steps) | 3, 4, 5 | POST + PUT definition |
| Run (completed) | 3 | POST /api/runs + wait |
| Run (failed) | 3 | POST with invalid input |
| Run (running) | 3 | POST, assert status |
| Approval (pending) | 6 | Trigger workflow with approval step |
| Approval (approved) | 6 | Approve via API |
| User (admin) | 8 | Pre-seeded in Keycloak |
| User (finance roles) | 1, 6 | Pre-seeded in Keycloak |

---

## Flakiness Mitigation Strategy

### 1. Wait Strategy (CRITICAL)
```typescript
// ❌ BAD — arbitrary timeout
await page.waitForTimeout(3000);

// ✅ GOOD — wait for specific condition
await page.waitForResponse(resp => resp.url().includes('/api/workflows') && resp.status() === 200);
await expect(page.locator('[data-testid="runs-table"] tbody tr')).toHaveCount(5, { timeout: 10_000 });
```

### 2. Retry Policy
```typescript
// playwright.config.ts — comprehensive project
{
  name: 'comprehensive',
  retries: CI ? 2 : 1,  // retry flaky tests
  use: { actionTimeout: 10_000 },  // per-action timeout
}
```

### 3. Network Mocking (cho error state tests)
```typescript
// Phase 9 error tests — mock API failures
await page.route('/api/workflows', route => route.fulfill({ status: 500, body: '{"detail":"Internal Server Error"}' }));
await page.goto('/templates');
await expect(page.locator('.error-boundary, [role="alert"]')).toBeVisible();
```

### 4. Parallel Safety
- Mỗi test dùng unique data (prefix strategy)
- Không share state giữa tests trong cùng file
- `test.describe.serial()` chỉ khi tests phụ thuộc nhau (e.g., create → edit → delete)

### 5. CI Stability
- Screenshot + video on failure (đã config)
- Heartbeat reporter (đã có)
- Global timeout 15 phút (đã config)
- Shard 4 workers, mỗi shard chạy 1 phase

---

## Execution Strategy

### Test Structure
```
e2e/
├── comprehensive/
│   ├── 01-auth-navigation.spec.ts
│   ├── 02-dashboard.spec.ts
│   ├── 03-templates.spec.ts
│   ├── 04-run-new.spec.ts
│   ├── 05-runs-list.spec.ts
│   ├── 06-run-detail.spec.ts
│   ├── 07-approvals.spec.ts
│   ├── 08-builder-entry.spec.ts
│   ├── 09-builder-canvas.spec.ts
│   ├── 10-builder-nodes.spec.ts
│   ├── 11-builder-filters.spec.ts
│   ├── 12-builder-copilot.spec.ts
│   ├── 13-builder-toolbar.spec.ts
│   ├── 14-audit.spec.ts
│   ├── 15-agents.spec.ts
│   ├── 16-sessions.spec.ts
│   ├── 17-settings.spec.ts
│   ├── 18-admin-users.spec.ts
│   ├── 19-admin-policies.spec.ts
│   ├── 20-admin-departments.spec.ts
│   ├── 21-responsive.spec.ts
│   ├── 22-error-states.spec.ts
│   ├── 23-accessibility.spec.ts
│   └── 24-i18n-labels.spec.ts
├── fixtures/
│   └── comprehensive.fixture.ts  (extended fixtures)
└── helpers/
    └── assertions.ts  (reusable assertions)
```

### Playwright Config Addition
```typescript
{
  name: 'comprehensive',
  testDir: './e2e/comprehensive',
  dependencies: ['auth-setup'],
  retries: CI ? 2 : 1,
  use: {
    ...devices['Desktop Chrome'],
    storageState: 'e2e/.auth/finance.lead.json',
    actionTimeout: 10_000,
  },
},
{
  name: 'comprehensive-admin',
  testDir: './e2e/comprehensive',
  testMatch: /admin|settings/,
  dependencies: ['auth-setup'],
  retries: CI ? 2 : 1,
  use: { ...devices['Desktop Chrome'], storageState: 'e2e/.auth/admin.platform.json' },
},
{
  name: 'comprehensive-mobile',
  testDir: './e2e/comprehensive',
  testMatch: /responsive/,
  dependencies: ['auth-setup'],
  use: { ...devices['iPhone 12'], storageState: 'e2e/.auth/finance.lead.json' },
},
{
  name: 'comprehensive-firefox',
  testDir: './e2e/comprehensive',
  testMatch: /01-auth|02-dashboard|03-templates|05-runs/,
  dependencies: ['auth-setup'],
  use: { ...devices['Desktop Firefox'], storageState: 'e2e/.auth/finance.lead.json' },
},
{
  name: 'comprehensive-webkit',
  testDir: './e2e/comprehensive',
  testMatch: /01-auth|02-dashboard|03-templates|05-runs/,
  dependencies: ['auth-setup'],
  use: { ...devices['Desktop Safari'], storageState: 'e2e/.auth/finance.lead.json' },
},
```

### Prerequisites
1. Thêm `data-testid` cho các elements chưa có (hiện chỉ 14 testids)
2. Đảm bảo mỗi interactive element có `aria-label`
3. Fix SPA routes cho `/marketplace`, `/onboarding` (hiện redirect dashboard)
4. Fix ingress cho `/onboarding/*` API routes

### Execution Order
| Phase | Tests | Duration | Blocker |
|-------|-------|----------|---------|
| 1. Auth & Nav | ~23 | 2 days | None |
| 2. Dashboard & Templates | ~38 | 3 days | None |
| 3. Runs & Detail | ~40 | 3 days | None |
| 4. Builder Canvas & Nodes | ~22 | 2 days | ✅ B2 fixed |
| 5A. Builder Filters & Copilot | ~20 | 2 days | None |
| 5B. Builder Toolbar & Integration | ~15 | 1.5 days | None |
| 6. Approvals | ~28 | 2.5 days | ⚠️ Bug B1 (payload_json) |
| 7. Audit/Agents/Sessions | ~30 | 3 days | None |
| 8. Settings & Admin | ~35 | 3 days | Admin auth fixture |
| 9. Cross-cutting + Visual + Multi-browser | ~54 | 5 days | None |
| **Total** | **~305** | **~27 days** | |

### CI Integration
- `e2e-comprehensive`: scheduled nightly (full suite ~20-25 min)
- `e2e-comprehensive-smoke`: on MR (Phase 1-3 only, ~5 min)
- `e2e-comprehensive-firefox`: nightly (critical path only, ~3 min)
- `e2e-comprehensive-webkit`: nightly (critical path only, ~3 min)
- Parallel sharding: 4 workers, split by phase
- Retry: 2 attempts on CI before marking failed

### Success Criteria
- 0 failures on all registered routes
- 100% interactive elements reachable by test
- All labels verified against i18n keys
- Mobile viewport passes for all pages
- No console errors during test run
- Visual regression baseline established (20 screenshots)
- Firefox + WebKit critical path green
- Flakiness rate < 2% (measured over 5 nightly runs)
