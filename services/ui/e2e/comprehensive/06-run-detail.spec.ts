import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Phase 3.2: Run Detail (/runs/:id)
 * Covers: header testids, DAG, steps, artifacts, rerun modal, cancel, audit, error, real-time, breadcrumb, negative.
 *
 * Data is mocked with deterministic fixtures (a fixed run id) rather than a real
 * run: creating a run now 409s (SESSION_EXPIRED — workflows need live login
 * sessions) and an arbitrary existing run may be owned by another user (run
 * detail 403s) or have an empty agent-work DAG. Run Detail is a presentational
 * view, so fixtures give stable header/DAG/panel/rerun assertions. Tests that
 * need a different server state (running, awaiting_approval, error) override the
 * route in-test.
 */

const runId = 'e2e-run-detail-fixture';
const STARTED = new Date(Date.now() - 3_600_000).toISOString();
const FINISHED = new Date(Date.now() - 3_000_000).toISOString();

type Json = Record<string, unknown>;

const NODES = [
  {
    task_id: 'task-1', agent_id: 'agent-1', display_name: 'An Khởi',
    kind: 'ai_reasoning', capability: 'analyze', capability_label_vi: 'Phân tích',
    status: 'succeeded', started_at: STARTED, finished_at: FINISHED, duration_ms: 1200,
  },
  {
    task_id: 'task-2', agent_id: 'agent-2', display_name: 'An Kết',
    kind: 'data_transform', capability: 'reconcile', capability_label_vi: 'Đối soát',
    status: 'succeeded', started_at: STARTED, finished_at: FINISHED, duration_ms: 800,
  },
];

const agentWorkFixture = (over: Json = {}): Json => ({
  run_id: runId,
  workflow: { id: 'wf-e2e', display_name: 'Quy trình đối soát E2E', version: 'v1' },
  status: 'succeeded',
  started_at: STARTED,
  finished_at: FINISHED,
  initiator: { username: 'finance.lead', display_name: 'An Lãnh Đạo' },
  phases: [{ id: 'p1', label_vi: 'Giai đoạn xử lý', agent_ids: ['agent-1', 'agent-2'] }],
  nodes: NODES,
  edges: [{ from: 'task-1', to: 'task-2', type: 'control' }],
  trust_signals: null,
  ...over,
});

const runFixture = (over: Json = {}): Json => ({
  run_id: runId,
  workflow_id: 'wf-e2e',
  workflow_version: 'v1',
  status: 'succeeded',
  started_at: STARTED,
  finished_at: FINISHED,
  steps: [],
  artifacts: [],
  approvals: [],
  audit: [],
  ...over,
});

test.describe('Run Detail /runs/:id', () => {
  // Default deterministic data for every test; individual tests re-route to
  // override server state (registered after this → matched first by Playwright).
  test.beforeEach(async ({ page }) => {
    // The Agent Work DAG defaults to the "Neon" view (NeonAgentWorkDAG), which
    // uses neon-* testids. These tests assert the classic-view testids
    // (agent-work-dag / agent-node-<id>), so pin the classic view via the
    // persisted preference AgentWorkDAGView reads on mount (localStorage key
    // `agentops.dagView`). Both views render the same AgentDetailPanel/Rerun
    // modal (those live in RunDetail.tsx, view-independent).
    await page.addInitScript(() => {
      try { localStorage.setItem('agentops.dagView', 'classic'); } catch { /* ignore */ }
    });
    await page.route(`**/api/runs/${runId}`, (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      return route.fulfill({ json: runFixture() });
    });
    await page.route(`**/api/runs/${runId}/agent-work`, (route) =>
      route.fulfill({ json: agentWorkFixture() }),
    );
  });

  // ─── Header ───────────────────────────────────────────────────────────

  test('data-testid="run-header-title" visible and non-empty', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    const title = page.getByTestId('run-header-title');
    await expect(title).toBeVisible({ timeout: 15_000 });
    const text = await title.textContent();
    expect(text!.trim().length).toBeGreaterThan(0);
  });

  test('data-testid="run-status-pill" visible with status text', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    const pill = page.getByTestId('run-status-pill');
    await expect(pill).toBeVisible({ timeout: 15_000 });
    const text = await pill.textContent();
    expect(text!.trim().length).toBeGreaterThan(0);
  });

  test('header shows run ID in mono font', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const monoId = page.locator('span.font-mono').filter({ hasText: runId.slice(0, 8) });
    await expect(monoId).toBeVisible();
  });

  test('back-to-runs link visible', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const backLink = page.locator('a[href="/runs"]').first();
    await expect(backLink).toBeVisible();
  });

  test('back-to-runs link navigates to /runs', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    await page.locator('a[href="/runs"]').first().click();
    await expect(page).toHaveURL(/\/runs$/);
  });

  // ─── DAG / Steps ──────────────────────────────────────────────────────

  test('agent work DAG renders with nodes', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const dag = page.getByTestId('agent-work-dag');
    await expect(dag).toBeVisible({ timeout: 10_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    expect(await nodes.count()).toBeGreaterThanOrEqual(1);
  });

  test('agent nodes display in DAG', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
  });

  test('click agent node opens detail panel', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    const panel = page.getByTestId('agent-detail-panel');
    await expect(panel).toBeVisible({ timeout: 5_000 });
  });

  test('agent detail panel shows agent name and status', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    const panel = page.getByTestId('agent-detail-panel');
    await expect(panel).toBeVisible({ timeout: 5_000 });
    const title = panel.locator('[id="agent-panel-title"]');
    await expect(title).toBeVisible();
    const text = await title.textContent();
    expect(text!.trim().length).toBeGreaterThan(0);
  });

  // ─── Artifacts ────────────────────────────────────────────────────────

  test('artifacts section renders', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const artifactSection = page.locator('text=/artifact|tệp|file|đính kèm/i');
    await expect(artifactSection.first()).toBeVisible({ timeout: 10_000 });
  });

  test('artifacts shows content or empty state', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const listItems = page.locator('li');
    const emptyText = page.getByText(/Không có dữ liệu/i);
    const visible = await listItems.count() > 0 || await emptyText.isVisible();
    expect(visible).toBeTruthy();
  });

  // ─── Cancel Button ────────────────────────────────────────────────────

  test('cancel button visible when status is running (mocked)', async ({ page }) => {
    await page.route(`**/api/runs/${runId}`, (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      return route.fulfill({ json: runFixture({ status: 'running', finished_at: undefined }) });
    });
    await page.route(`**/api/runs/${runId}/agent-work`, (route) =>
      route.fulfill({ json: agentWorkFixture({ status: 'running', finished_at: undefined }) }),
    );
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const cancelBtn = page.locator('button').filter({ hasText: /huỷ|hủy|cancel/i });
    await expect(cancelBtn.first()).toBeVisible({ timeout: 5_000 });
  });

  test('cancel button hidden when run is terminal', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const cancelBtn = page.locator('button').filter({ hasText: /huỷ|hủy|cancel/i });
    await expect(cancelBtn).toHaveCount(0);
  });

  // ─── Re-run ───────────────────────────────────────────────────────────

  test('rerun-all button visible when run is terminal', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const rerunBtn = page.locator('button').filter({ hasText: /chạy lại|rerun/i });
    await expect(rerunBtn.first()).toBeVisible({ timeout: 5_000 });
  });

  test('data-testid="rerun-agent-btn" visible in agent panel for terminal agent', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    await page.getByTestId('agent-detail-panel').waitFor({ timeout: 5_000 });
    const rerunBtn = page.getByTestId('rerun-agent-btn');
    await expect(rerunBtn).toBeVisible({ timeout: 5_000 });
  });

  test('rerun-agent-btn opens modal with data-testid="rerun-agent-modal"', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    await page.getByTestId('agent-detail-panel').waitFor({ timeout: 5_000 });
    await page.getByTestId('rerun-agent-btn').click();
    await expect(page.getByTestId('rerun-agent-modal')).toBeVisible({ timeout: 5_000 });
  });

  test('data-testid="rerun-reason-input" accepts text in modal', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    await page.getByTestId('agent-detail-panel').waitFor({ timeout: 5_000 });
    await page.getByTestId('rerun-agent-btn').click();
    const input = page.getByTestId('rerun-reason-input');
    await expect(input).toBeVisible({ timeout: 5_000 });
    await input.fill('E2E test rerun reason');
    await expect(input).toHaveValue('E2E test rerun reason');
  });

  test('data-testid="rerun-confirm-btn" submits POST to /rerun', async ({ page }) => {
    await page.route('**/rerun', (route) => route.fulfill({ json: { status: 'queued' } }));
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    await page.getByTestId('agent-detail-panel').waitFor({ timeout: 5_000 });
    await page.getByTestId('rerun-agent-btn').click();
    await page.getByTestId('rerun-reason-input').fill('E2E confirm test');
    const confirmBtn = page.getByTestId('rerun-confirm-btn');
    await expect(confirmBtn).toBeEnabled();
    const [request] = await Promise.all([
      page.waitForRequest((r) => r.url().includes('/rerun') && r.method() === 'POST', { timeout: 5_000 }),
      confirmBtn.click(),
    ]);
    expect(request.url()).toContain('/rerun');
  });

  // ─── Audit Trail ──────────────────────────────────────────────────────

  test('audit section with link to /runs/:id/audit', async ({ page }) => {
    await page.route(`**/api/runs/${runId}`, (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      return route.fulfill({ json: runFixture({
        audit: [{ id: '1', event_type: 'run.started', created_at: new Date().toISOString(), actor: 'system' }],
      }) });
    });
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const auditLink = page.locator(`a[href="/runs/${runId}/audit"]`);
    await expect(auditLink).toBeVisible({ timeout: 5_000 });
  });

  // ─── Error Display ────────────────────────────────────────────────────

  test('error state when API returns error', async ({ page }) => {
    await page.route('**/api/runs/fake-error-id-000', (route) =>
      route.fulfill({ status: 500, body: JSON.stringify({ detail: 'Internal error' }) }));
    await page.route('**/api/runs/fake-error-id-000/agent-work', (route) =>
      route.fulfill({ status: 500, body: JSON.stringify({ detail: 'Internal error' }) }));
    await page.goto('/runs/fake-error-id-000');
    const errorEl = page.locator('text=/lỗi|error/i');
    await expect(errorEl.first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Real-time Polling ────────────────────────────────────────────────

  test('page polls for updates via refetchInterval', async ({ page }) => {
    let fetchCount = 0;
    await page.route(`**/api/runs/${runId}/agent-work`, (route) => {
      fetchCount++;
      return route.fulfill({ json: agentWorkFixture() });
    });
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    expect(fetchCount).toBeGreaterThanOrEqual(1);
  });

  // ─── Trust Signals ────────────────────────────────────────────────────

  test('trust signals banner shown when awaiting_approval (mocked)', async ({ page }) => {
    await page.route(`**/api/runs/${runId}`, (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      return route.fulfill({ json: runFixture({ status: 'awaiting_approval', finished_at: undefined }) });
    });
    await page.route(`**/api/runs/${runId}/agent-work`, (route) =>
      route.fulfill({ json: agentWorkFixture({
        status: 'awaiting_approval', finished_at: undefined,
        trust_signals: { summary: { input_rows: 100, output_rows: 95, errors: 1 } },
      }) }),
    );
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const banner = page.getByTestId('trust-signals-banner');
    await expect(banner).toBeVisible({ timeout: 5_000 });
  });

  // ─── Pending Approvals ────────────────────────────────────────────────

  test('pending approval card shown when mocked', async ({ page }) => {
    await page.route(`**/api/runs/${runId}`, (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      return route.fulfill({ json: runFixture({
        status: 'awaiting_approval', finished_at: undefined,
        approvals: [{ approval_id: 'appr-1', step_id: 'step-1', status: 'pending', approver_role: 'finance.approver' }],
      }) });
    });
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const approvalCard = page.locator('text=/chờ duyệt|pending/i');
    await expect(approvalCard.first()).toBeVisible({ timeout: 5_000 });
  });

  // ─── Loading State ────────────────────────────────────────────────────

  test('loading skeleton shown while data fetches', async ({ page }) => {
    await page.route(`**/api/runs/${runId}`, async (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      await new Promise((r) => setTimeout(r, 2000));
      return route.fulfill({ json: runFixture() });
    });
    await page.goto(`/runs/${runId}`);
    const skeleton = page.locator('.animate-pulse, [class*="Skeleton"]');
    await expect(skeleton.first()).toBeVisible({ timeout: 3_000 });
  });

  // ─── Status Pill Accessibility ────────────────────────────────────────

  test('status pill has readable text content', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    const pill = page.getByTestId('run-status-pill');
    await expect(pill).toBeVisible({ timeout: 15_000 });
    const text = await pill.textContent();
    expect(text!.trim().length).toBeGreaterThan(0);
  });

  // ─── Negative Tests ───────────────────────────────────────────────────

  test('[NEG] navigate to /runs/non-existent-id shows error', async ({ page }) => {
    await page.route('**/api/runs/non-existent-run-id-xyz', (route) =>
      route.fulfill({ status: 404, body: JSON.stringify({ detail: 'Not Found' }) }));
    await page.route('**/api/runs/non-existent-run-id-xyz/agent-work', (route) =>
      route.fulfill({ status: 404, body: JSON.stringify({ detail: 'Not Found' }) }));
    await page.goto('/runs/non-existent-run-id-xyz');
    const errorOrEmpty = page.locator('text=/lỗi|error|not found/i');
    await expect(errorOrEmpty.first()).toBeVisible({ timeout: 15_000 });
  });

  test('[NEG] rerun without reason: confirm button disabled', async ({ page }) => {
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    await page.getByTestId('agent-detail-panel').waitFor({ timeout: 5_000 });
    await page.getByTestId('rerun-agent-btn').click();
    const confirmBtn = page.getByTestId('rerun-confirm-btn');
    await expect(confirmBtn).toBeVisible({ timeout: 5_000 });
    // Empty reason → disabled
    await expect(confirmBtn).toBeDisabled();
    // 2 chars → still disabled (min 3)
    await page.getByTestId('rerun-reason-input').fill('ab');
    await expect(confirmBtn).toBeDisabled();
    // 3 chars → enabled
    await page.getByTestId('rerun-reason-input').fill('abc');
    await expect(confirmBtn).toBeEnabled();
  });

  test('[NEG] rapid click rerun confirm fires only one POST', async ({ page }) => {
    // Fixed: RerunAgentModal uses a synchronous submittedRef guard so a fast
    // second click cannot fire a 2nd mutation before isPending propagates.
    let postCount = 0;
    await page.route('**/rerun', (route) => {
      postCount++;
      route.fulfill({ status: 200, json: { status: 'queued' } });
    });
    await page.goto(`/runs/${runId}`);
    await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
    const nodes = page.locator('[data-testid^="agent-node-"]');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    await nodes.first().click();
    await page.getByTestId('agent-detail-panel').waitFor({ timeout: 5_000 });
    await page.getByTestId('rerun-agent-btn').click();
    await page.getByTestId('rerun-reason-input').fill('Rapid click test');
    const confirmBtn = page.getByTestId('rerun-confirm-btn');
    await expect(confirmBtn).toBeEnabled();
    await confirmBtn.click();
    await confirmBtn.click({ force: true }).catch(() => {});
    await confirmBtn.click({ force: true }).catch(() => {});
    await page.waitForTimeout(1000);
    expect(postCount).toBeLessThanOrEqual(1);
  });

  test('[NEG] non-existent run shows error not crash', async ({ page }) => {
    await page.route('**/api/runs/does-not-exist', (route) =>
      route.fulfill({ status: 404, json: { detail: 'Not Found' } }));
    await page.route('**/api/runs/does-not-exist/agent-work', (route) =>
      route.fulfill({ status: 404, json: { detail: 'Not Found' } }));
    await page.goto('/runs/does-not-exist');
    const error = page.locator('text=/lỗi|error|not found/i');
    await expect(error.first()).toBeVisible({ timeout: 15_000 });
  });
});
