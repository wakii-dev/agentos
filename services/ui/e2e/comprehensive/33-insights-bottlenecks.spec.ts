import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Insights — Bottleneck diagnosis (/insights/bottlenecks)
 *
 * Reachable by a normal finance.lead user (route is auth-only `Protected`, no
 * role gate) — the comprehensive lane default storageState (finance.lead) is
 * correct, so this spec does NOT override it.
 *
 * Screen surface (src/pages-next/insights/Bottlenecks.tsx):
 *   - PageHeader <h1> diag.title + domain <input> filter + 7d/30d/90d window buttons
 *   - 3 MetricCards (diag.kpi.count / diag.kpi.runs / diag.kpi.top)
 *   - 3 <section> with <h2>: wait-time chart, escalation chart, ranked DataTable
 *   - Row click → EvidenceDrawer (fixed overlay) with a "create objective" Link
 *
 * Network surface:
 *   - GET /api/diagnosis/bottlenecks            (api.diagnosisBottlenecks)
 *   - GET /api/diagnosis/bottlenecks/{ref}/evidence  (api.diagnosisEvidence)
 *
 * All text assertions tolerate BOTH Vietnamese (default i18n) and English via
 * regex — never hardcode one language.
 */

// ─── Realistic mock payloads (mirror src/types/insights.ts) ─────────────────
const MOCK_DIAGNOSIS = {
  scope: { tenant_id: 'fptshop', domain: null, window: { from: '2026-05-16', to: '2026-06-15' } },
  run_count: 42,
  weights: { wait: 0.4, escalation: 0.25, retry: 0.2, blocked: 0.15 },
  pending_sla_hours: 24,
  bottlenecks: [
    {
      kind: 'gate',
      ref: 'gate:approval.invoice',
      label: 'Invoice approval gate',
      signals: {
        p95_wait_ms: 7_200_000,
        p50_wait_ms: 3_600_000,
        max_wait_ms: 10_800_000,
        pending_n: 3,
        oldest_pending_ms: 9_000_000,
        escalation_density: 0.31,
        retry_rate: 0.12,
        blocked_blast_radius: 4,
        handoff_failure_rate: null,
      },
      sample_n: 18,
      low_confidence: false,
      composite: 0.824,
      rank: 1,
      top_reasons: ['wait'],
      dominant_error_code: null,
      evidence: [{ run_id: 'run_alpha', step_id: 'step_approve' }],
    },
    {
      kind: 'agent',
      ref: 'agent:an_doi_soat',
      label: 'An Đối Soát',
      signals: {
        p95_wait_ms: null,
        p50_wait_ms: null,
        max_wait_ms: null,
        pending_n: 0,
        oldest_pending_ms: null,
        escalation_density: 0.18,
        retry_rate: 0.22,
        blocked_blast_radius: 2,
        handoff_failure_rate: 0.05,
      },
      sample_n: 6,
      low_confidence: true,
      composite: 0.515,
      rank: 2,
      top_reasons: ['retry'],
      dominant_error_code: 'E_TIMEOUT',
      evidence: [{ run_id: 'run_beta', invocation_id: 'inv_7' }],
    },
  ],
};

const MOCK_EVIDENCE = {
  ref: 'gate:approval.invoice',
  kind: 'gate',
  label: 'Invoice approval gate',
  evidence: [
    { run_id: 'run_alpha', step_id: 'step_approve', approval_id: 'apr_1' },
    { run_id: 'run_gamma', step_id: 'step_review' },
  ],
  signals: MOCK_DIAGNOSIS.bottlenecks[0].signals,
};

/** Heading / section text — VI default ↔ EN fallback, asserted via regex. */
const RE_TITLE = /chẩn đoán điểm nghẽn|bottleneck diagnosis/i;
const RE_TABLE_TITLE = /điểm nghẽn xếp hạng|ranked bottlenecks/i;
const RE_WAIT_TITLE = /thời gian chờ của cổng|wait-time of the top gate/i;
const RE_ESC_TITLE = /mật độ leo thang|escalation density/i;
const RE_CREATE_OBJECTIVE = /tạo mục tiêu từ điểm nghẽn này|create objective from this/i;
const RE_ERROR_BOUNDARY = /đã xảy ra lỗi|something went wrong|unexpected error/i;

test.describe('Insights — Bottlenecks /insights/bottlenecks', () => {
  // ─── 1. Renders without console errors ────────────────────────────────────
  test('renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/insights/bottlenecks');
    // Primary landmark: the PageHeader <h1> (diag.title).
    await expect(
      page.getByRole('heading', { level: 1, name: RE_TITLE }),
    ).toBeVisible({ timeout: 15_000 });
    checkErrors();
  });

  // ─── 2. Shows the key UI (live-tolerant — works with empty data) ──────────
  test('shows the key UI', async ({ page }) => {
    await page.goto('/insights/bottlenecks');
    await page.waitForLoadState('domcontentloaded');

    // The ranked-bottlenecks section heading is always rendered (its body shows
    // either a table or an EmptyState depending on cluster data).
    await expect(
      page.getByRole('heading', { level: 2, name: RE_TABLE_TITLE }),
    ).toBeVisible({ timeout: 15_000 });

    // The two chart section headings are also always present.
    await expect(
      page.getByRole('heading', { level: 2, name: RE_WAIT_TITLE }),
    ).toBeVisible({ timeout: 10_000 });
    await expect(
      page.getByRole('heading', { level: 2, name: RE_ESC_TITLE }),
    ).toBeVisible({ timeout: 10_000 });

    // The domain filter input (aria-label diag.domain = "Lĩnh vực"/"Domain").
    await expect(
      page.getByRole('textbox', { name: /lĩnh vực|domain/i }),
    ).toBeVisible({ timeout: 10_000 });

    // Window-preset buttons (7d / 30d / 90d) are literal labels.
    await expect(page.getByRole('button', { name: '30d' })).toBeVisible({ timeout: 10_000 });
  });

  // ─── 3. No error boundary fallback ────────────────────────────────────────
  test('no error boundary', async ({ page }) => {
    await page.goto('/insights/bottlenecks');
    await page.waitForLoadState('domcontentloaded');
    // Heading present means the page mounted, not the AppErrorBoundary fallback.
    await expect(
      page.getByRole('heading', { level: 1, name: RE_TITLE }),
    ).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(RE_ERROR_BOUNDARY)).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── 4a. Window-preset toggle re-issues the query (live-tolerant) ─────────
  test('switching the window preset re-queries the diagnosis', async ({ page }) => {
    const requested: number[] = [];
    await page.route('**/api/diagnosis/bottlenecks**', (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      const url = new URL(route.request().url());
      const wd = url.searchParams.get('window_days');
      if (wd) requested.push(Number(wd));
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_DIAGNOSIS),
      });
    });

    await page.goto('/insights/bottlenecks');
    await page.waitForLoadState('domcontentloaded');
    await expect(
      page.getByRole('heading', { level: 1, name: RE_TITLE }),
    ).toBeVisible({ timeout: 15_000 });

    // Default window is 30 days; clicking 7d must fire a fresh GET with window_days=7.
    await page.getByRole('button', { name: '7d' }).click();
    await expect
      .poll(() => requested.includes(7), { timeout: 10_000 })
      .toBe(true);
  });

  // ─── 4b. Ranked table + evidence drawer (mocked data — deterministic) ─────
  test('ranked table renders rows and a row opens the evidence drawer', async ({ page }) => {
    await page.route('**/api/diagnosis/bottlenecks**', (route) => {
      // Let the evidence sub-route fall through to its own handler below.
      if (/\/evidence(\?|$)/.test(route.request().url())) return route.continue();
      if (route.request().method() !== 'GET') return route.continue();
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_DIAGNOSIS),
      });
    });
    await page.route('**/api/diagnosis/bottlenecks/*/evidence**', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_EVIDENCE),
      }),
    );

    await page.goto('/insights/bottlenecks');
    await page.waitForLoadState('domcontentloaded');

    // The ranked DataTable should render our two mocked bottleneck rows.
    const table = page.locator('table').filter({ hasText: /Invoice approval gate/i });
    await expect(table.first()).toBeVisible({ timeout: 15_000 });
    const rows = page.locator('table tbody tr').filter({ hasText: /Invoice approval gate|An Đối Soát/ });
    await expect(rows.first()).toBeVisible({ timeout: 10_000 });
    expect(await rows.count()).toBeGreaterThanOrEqual(2);

    // KPI card should reflect the mocked run_count (42 runs in window).
    await expect(page.getByText('42').first()).toBeVisible({ timeout: 10_000 });

    // Clicking the top row opens the EvidenceDrawer overlay with a
    // "create objective from this" link (diag.createObjective).
    await rows.first().click();
    const objLink = page.getByRole('link', { name: RE_CREATE_OBJECTIVE });
    await expect(objLink).toBeVisible({ timeout: 10_000 });
    await expect(objLink).toHaveAttribute('href', /\/insights\/goals\?from_bottleneck=/);
  });

  // ─── 4c. Empty data → table empty-state, no crash (mocked) ────────────────
  test('empty diagnosis shows an empty state, not an error', async ({ page }) => {
    await page.route('**/api/diagnosis/bottlenecks**', (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ ...MOCK_DIAGNOSIS, run_count: 0, bottlenecks: [] }),
      });
    });

    await page.goto('/insights/bottlenecks');
    await page.waitForLoadState('domcontentloaded');

    await expect(
      page.getByRole('heading', { level: 2, name: RE_TABLE_TITLE }),
    ).toBeVisible({ timeout: 15_000 });
    // EmptyState renders role="status" with an <h3> title (diag.table.empty etc.).
    await expect(page.locator('[role="status"]').first()).toBeVisible({ timeout: 10_000 });
    // And no error-boundary / error-state fallback.
    await expect(page.getByText(RE_ERROR_BOUNDARY)).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── Negative: API 500 → graceful ErrorState with retry ───────────────────
  test('[NEG] API error shows a graceful error state', async ({ page }) => {
    await page.route('**/api/diagnosis/bottlenecks**', (route) => {
      if (route.request().method() !== 'GET') return route.continue();
      route.fulfill({
        status: 500,
        contentType: 'application/json',
        body: '{"error":"Internal Server Error"}',
      });
    });

    await page.goto('/insights/bottlenecks');
    await page.waitForLoadState('domcontentloaded');

    // ErrorState (role="alert") renders a retry button (common.retry). The
    // failure is handled IN-PAGE via the page's own ErrorState — note we do NOT
    // assert absence of RE_ERROR_BOUNDARY here, because the in-page ErrorState
    // title (common.error.title = "Đã xảy ra lỗi") legitimately contains that
    // phrase; the alert role + retry button prove it's the graceful in-page
    // state and not the React error-boundary crash fallback.
    await expect(page.getByRole('alert')).toBeVisible({ timeout: 15_000 });
    const retry = page.getByRole('button', { name: /thử lại|retry/i });
    await expect(retry.first()).toBeVisible({ timeout: 10_000 });
  });
});
