import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Insights — Goals & roadmap (/insights/goals)
 *
 * Screen source: src/pages-next/insights/Goals.tsx
 * - PageHeader (h1) title  → goal.title  ("Mục tiêu & lộ trình" / "Goals & roadmap")
 * - Three MetricCard KPIs   → goal.kpi.onTrack / atRisk / offTrack
 * - Objective cards grid OR EmptyState (role="status" <h3>, goal.empty) when no data
 * - "New objective" button  → goal.create ("Mục tiêu mới" / "New objective")
 *     (rendered only when canWrite — the finance.lead lane user HAS finance.tax_lead,
 *      which is in WRITE_ROLES, so the button reliably renders for this lane)
 *
 * Network surface (api.ts, BASE = "/api"):
 *   GET   /api/goals               → listGoals      (ObjectivesResult)
 *   GET   /api/goals/metrics       → goalMetrics    (TrackableMetricsResult)
 *   GET   /api/goals/{id}/series   → goalSeries     (ObjectiveSeriesResult)
 *   POST  /api/goals               → createGoal
 *
 * The screen is reachable by the lane-default finance.lead user, so storageState
 * is NOT overridden. Text assertions tolerate BOTH vi + en via regex.
 */

// goal.title — "Mục tiêu & lộ trình" (vi) / "Goals & roadmap" (en)
const TITLE_RE = /mục tiêu .*lộ trình|goals?\s*&?\s*roadmap|goals/i;
// goal.kpi.onTrack — "Đúng hướng" (vi) / "On track" (en)
const ON_TRACK_RE = /đúng hướng|on track/i;
// goal.kpi.atRisk — "Có rủi ro" (vi) / "At risk" (en)
const AT_RISK_RE = /có rủi ro|at risk/i;
// goal.kpi.offTrack — "Lệch hướng" (vi) / "Off track" (en)
const OFF_TRACK_RE = /lệch hướng|off track/i;
// goal.create / goal.form.title — "Mục tiêu mới" / "New objective"
const NEW_OBJECTIVE_RE = /mục tiêu mới|new objective/i;
// goal.empty — empty-state title
const EMPTY_RE = /chưa có mục tiêu|no objectives yet/i;
// goal.field.metric — "Chỉ số" / "Metric"
const METRIC_LABEL_RE = /chỉ số|metric/i;
// common.cancel — "Hủy" / "Cancel"
const CANCEL_RE = /^(hủy|cancel)$/i;

/** Realistic ObjectivesResult body (mirrors src/types/insights.ts). */
const MOCK_GOALS = {
  workspace: 'fptshop',
  domain: null,
  objectives: [
    {
      objective_id: 'obj_e2e_1',
      workspace: 'fptshop',
      domain: 'finance',
      title: 'E2E — cut escalation rate',
      metric_key: 'escalation_rate',
      direction: 'decrease',
      baseline_value: 42,
      baseline_at: '2026-01-01T00:00:00Z',
      target_value: 20,
      horizon_date: '2026-12-31T00:00:00Z',
      bottleneck_ref: null,
      created_by: 'finance.lead',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-02-01T00:00:00Z',
      status: 'at_risk',
      realized_value: 33,
      trackable: true,
      progress_pct: 41,
      expected_value: 30,
    },
    {
      objective_id: 'obj_e2e_2',
      workspace: 'fptshop',
      domain: 'finance',
      title: 'E2E — raise auto-approval rate',
      metric_key: 'auto_rate',
      direction: 'increase',
      baseline_value: 55,
      baseline_at: '2026-01-01T00:00:00Z',
      target_value: 90,
      horizon_date: '2026-12-31T00:00:00Z',
      bottleneck_ref: null,
      created_by: 'finance.lead',
      created_at: '2026-01-01T00:00:00Z',
      updated_at: '2026-02-01T00:00:00Z',
      status: 'on_track',
      realized_value: 80,
      trackable: true,
      progress_pct: 71,
      expected_value: 75,
    },
  ],
};

test.describe('Insights — Goals /insights/goals', () => {
  test('renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/insights/goals');
    // Primary landmark: PageHeader <h1> with the goals title.
    const heading = page.getByRole('heading', { level: 1 }).filter({ hasText: TITLE_RE });
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });
    checkErrors();
  });

  test('shows the key UI', async ({ page }) => {
    await page.goto('/insights/goals');
    await page.waitForLoadState('domcontentloaded');

    // The h1 title is always present once the page mounts.
    const heading = page.getByRole('heading', { level: 1 }).filter({ hasText: TITLE_RE });
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });

    // The three KPI MetricCards are always rendered (zero-valued on a fresh tenant).
    await expect(page.getByText(ON_TRACK_RE).first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(AT_RISK_RE).first()).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(OFF_TRACK_RE).first()).toBeVisible({ timeout: 10_000 });

    // Below the KPIs: either the objective cards grid OR the empty state — tolerate both
    // so the spec passes on a tenant with little/no seeded goal data.
    const objectiveHeading = page.getByRole('heading', { level: 3 });
    const emptyState = page.getByText(EMPTY_RE);
    await expect(objectiveHeading.or(emptyState).first()).toBeVisible({ timeout: 15_000 });
  });

  test('no error boundary', async ({ page }) => {
    await page.goto('/insights/goals');
    await page.waitForLoadState('domcontentloaded');
    // Confirm the page itself mounted before asserting the negative.
    const heading = page.getByRole('heading', { level: 1 }).filter({ hasText: TITLE_RE });
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0);
  });

  test('opens the New-objective create form', async ({ page }) => {
    // This screen-specific interaction is deterministic for the finance.lead lane
    // (its finance.tax_lead role grants write), so the create toggle is present.
    await page.goto('/insights/goals');
    await page.waitForLoadState('domcontentloaded');

    const newBtn = page.getByRole('button', { name: NEW_OBJECTIVE_RE });
    await expect(newBtn.first()).toBeVisible({ timeout: 15_000 });
    await newBtn.first().click();

    // The ObjectiveForm <section> renders its own "New objective" heading + a Metric
    // field label + a Cancel button. Assert the form surfaced.
    await expect(page.getByText(METRIC_LABEL_RE).first()).toBeVisible({ timeout: 10_000 });
    const cancelBtn = page.getByRole('button', { name: CANCEL_RE });
    await expect(cancelBtn.first()).toBeVisible({ timeout: 10_000 });

    // Cancel collapses the form again.
    await cancelBtn.first().click();
    await expect(cancelBtn).toHaveCount(0, { timeout: 10_000 });
  });

  test('renders objective cards with progress + status (mocked data)', async ({ page }) => {
    // Mock JUST the goals list so the card layout is asserted deterministically
    // regardless of what the live tenant has seeded (mirrors 18-admin-users.spec.ts).
    await page.route('**/api/goals', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(MOCK_GOALS),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/insights/goals');
    await page.waitForLoadState('domcontentloaded');

    // Both objective cards render their <h3> titles.
    await expect(
      page.getByRole('heading', { level: 3, name: /cut escalation rate/i }),
    ).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByRole('heading', { level: 3, name: /raise auto-approval rate/i }),
    ).toBeVisible({ timeout: 10_000 });

    // Each card exposes a trajectory disclosure toggle — one per objective (2).
    // Match the SHARED word ("quỹ đạo"/"trajectory") present in both the Show and
    // Hide labels, so the locator keeps pointing at the same button after the label
    // flips on click (a name-only "show trajectory" filter would re-resolve to the
    // other, still-collapsed card after the first toggles open).
    const trajectoryToggles = page.getByRole('button', { name: /quỹ đạo|trajectory/i });
    await expect(trajectoryToggles).toHaveCount(2, { timeout: 10_000 });

    // Toggle the first card's trajectory open — its aria-expanded flips false→true.
    const firstToggle = trajectoryToggles.first();
    await expect(firstToggle).toHaveAttribute('aria-expanded', 'false', { timeout: 10_000 });
    await firstToggle.click();
    await expect(firstToggle).toHaveAttribute('aria-expanded', 'true', { timeout: 10_000 });
  });
});
