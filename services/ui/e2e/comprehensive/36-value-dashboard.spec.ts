import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Value & ROI Dashboard (/value)
 *
 * Source of truth: src/pages-next/ValueDashboard.tsx + src/i18n/{vi,en}.json.
 * Reachable by the default lane role (finance.lead) — no storageState override.
 *
 * Network surface (all under /api, base = VITE_API_BASE || "/api"):
 *   GET  /api/metrics/value/summary      → KPI cards + not-configured banner
 *   GET  /api/metrics/value/trend        → trend area chart (metric/bucket selects)
 *   GET  /api/metrics/value/breakdown    → breakdown DataTable (group_by toggle)
 *   GET  /api/metrics/value/definitions  → "How computed?" expander (enabled on open)
 *   PUT  /api/metrics/value/assumptions  → assumptions form (write-roles only)
 *
 * All text assertions tolerate BOTH Vietnamese and English via regex.
 * Headings are React-Intl messages; vi/en values come straight from the i18n files.
 */

// Primary landmark — PageHeader <h1> renders value.title.
const TITLE_RE = /Value\s*&\s*ROI|Giá trị\s*&\s*ROI/i;
// Section headings (value.trend.title / value.breakdown.title).
const TREND_RE = /Trend|Xu hướng/i;
const BREAKDOWN_RE = /Breakdown|Phân tích chi tiết/i;
// Group-by toggle buttons (value.groupBy.*).
const BY_FLOW_RE = /By flow|Theo công việc/i;
const BY_DOMAIN_RE = /By domain|Theo lĩnh vực/i;
// "How are these computed?" expander (value.how.title).
const HOW_RE = /How are these computed\?|Các chỉ số này được tính thế nào\?/i;

/** Realistic breakdown payload mirroring ValueBreakdown from types/value-metrics.ts. */
const MOCK_BREAKDOWN = {
  tenant_id: 'fptshop',
  group_by: 'workflow_id',
  groups: [
    {
      group: 'Đối soát ALEPAY',
      automation_rate: 0.82,
      escalation_rate: 0.11,
      cycle_time_p50_seconds: 42.5,
      net_value_usd: 1234.56,
      cost_usd: 12.34,
    },
    {
      group: 'Đối soát thuế GTGT',
      automation_rate: 0.64,
      escalation_rate: 0.2,
      cycle_time_p50_seconds: 88.1,
      net_value_usd: 789.01,
      cost_usd: 9.87,
    },
    {
      group: 'Tổng hợp công nợ',
      automation_rate: 0.95,
      escalation_rate: 0.03,
      cycle_time_p50_seconds: 15.0,
      net_value_usd: 4567.89,
      cost_usd: 3.21,
    },
  ],
};

test.describe('Value & ROI Dashboard /value', () => {
  // ─── 1. Renders without console errors ────────────────────────────────────
  test('renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/value');
    // Primary landmark heading is visible (vi OR en).
    const heading = page.locator('h1').filter({ hasText: TITLE_RE });
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });
    checkErrors();
  });

  // ─── 2. Shows the key UI ──────────────────────────────────────────────────
  test('shows the key UI (KPI cards, trend, breakdown)', async ({ page }) => {
    await page.goto('/value');
    await page.waitForLoadState('domcontentloaded');

    // Page title landmark.
    await expect(page.locator('h1').filter({ hasText: TITLE_RE }).first()).toBeVisible({
      timeout: 15_000,
    });

    // Trend section heading (always rendered, regardless of data).
    await expect(page.getByRole('heading', { name: TREND_RE }).first()).toBeVisible({
      timeout: 15_000,
    });

    // Breakdown section heading (always rendered).
    await expect(page.getByRole('heading', { name: BREAKDOWN_RE }).first()).toBeVisible({
      timeout: 15_000,
    });

    // Trend metric + bucket selects are always present (aria-labelled).
    const metricSelect = page.getByLabel(/Metric|Chỉ số/i);
    await expect(metricSelect.first()).toBeVisible({ timeout: 15_000 });

    // Group-by toggle buttons are always present (data-independent).
    await expect(page.getByRole('button', { name: BY_FLOW_RE }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(page.getByRole('button', { name: BY_DOMAIN_RE }).first()).toBeVisible({
      timeout: 15_000,
    });
  });

  // ─── 3. No error boundary ─────────────────────────────────────────────────
  test('no error boundary', async ({ page }) => {
    await page.goto('/value');
    await page.waitForLoadState('domcontentloaded');
    // Title must be visible so we know the page actually mounted (not a blank fallback).
    await expect(page.locator('h1').filter({ hasText: TITLE_RE }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── 4a. Interaction: trailing-window switch keeps the page healthy ────────
  test('window toggle (7d → 90d) refetches without breaking the page', async ({ page }) => {
    await page.goto('/value');
    await page.waitForLoadState('domcontentloaded');
    await expect(page.locator('h1').filter({ hasText: TITLE_RE }).first()).toBeVisible({
      timeout: 15_000,
    });

    // Window presets are WINDOW_DAYS = [7, 30, 90] → value.window.days "{d}d" / "{d} ngày".
    const win90 = page.getByRole('button', { name: /^\s*90\s*(d|ngày)\s*$/i });
    await expect(win90.first()).toBeVisible({ timeout: 15_000 });
    await win90.first().click();

    // Page stays mounted + healthy after the refetch (no error boundary, title persists).
    await expect(page.locator('h1').filter({ hasText: TITLE_RE }).first()).toBeVisible({
      timeout: 15_000,
    });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── 4b. Interaction: group-by toggle re-queries breakdown ────────────────
  test('breakdown group-by toggle (By flow → By domain) issues a domain query', async ({
    page,
  }) => {
    // Capture the breakdown request that the toggle triggers so we assert the
    // wiring (group_by=domain) deterministically — no dependence on live rows.
    let domainQueried = false;
    await page.route('**/api/metrics/value/breakdown**', (route) => {
      const url = route.request().url();
      if (/group_by=domain/.test(url)) domainQueried = true;
      const body = /group_by=domain/.test(url)
        ? JSON.stringify({ ...MOCK_BREAKDOWN, group_by: 'domain' })
        : JSON.stringify(MOCK_BREAKDOWN);
      route.fulfill({ status: 200, contentType: 'application/json', body });
    });

    await page.goto('/value');
    await page.waitForLoadState('domcontentloaded');
    await expect(page.locator('h1').filter({ hasText: TITLE_RE }).first()).toBeVisible({
      timeout: 15_000,
    });

    const byDomain = page.getByRole('button', { name: BY_DOMAIN_RE }).first();
    await expect(byDomain).toBeVisible({ timeout: 15_000 });
    await byDomain.click();

    await expect.poll(() => domainQueried, { timeout: 10_000 }).toBe(true);
    // Page remains healthy after the toggle.
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── 4c. Interaction: mocked breakdown renders rows in the DataTable ──────
  test('breakdown table renders rows when data is present (mocked)', async ({ page }) => {
    await page.route('**/api/metrics/value/breakdown**', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify(MOCK_BREAKDOWN),
      }),
    );

    await page.goto('/value');
    await page.waitForLoadState('domcontentloaded');

    // The breakdown DataTable renders a <table> when groups are non-empty.
    const table = page.locator('table');
    await expect(table.first()).toBeVisible({ timeout: 15_000 });

    // Rows from MOCK_BREAKDOWN should be present (match by group name).
    const aleRow = page.getByText(/Đối soát ALEPAY/);
    await expect(aleRow.first()).toBeVisible({ timeout: 15_000 });

    // Body rows — at least the three mocked groups.
    const rows = page.locator('table tbody tr');
    expect(await rows.count()).toBeGreaterThanOrEqual(3);
  });

  // ─── 4d. Interaction: "How computed?" expander loads definitions ─────────
  test('"how computed?" expander opens and stays healthy', async ({ page }) => {
    await page.goto('/value');
    await page.waitForLoadState('domcontentloaded');

    const expander = page.getByRole('button', { name: HOW_RE });
    await expect(expander.first()).toBeVisible({ timeout: 15_000 });
    // Collapsed by default (aria-expanded=false).
    await expect(expander.first()).toHaveAttribute('aria-expanded', 'false', {
      timeout: 10_000,
    });
    await expander.first().click();
    // After click it is expanded — definitions query is enabled at this point.
    await expect(expander.first()).toHaveAttribute('aria-expanded', 'true', {
      timeout: 10_000,
    });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── 5. Negative: summary API error → graceful error state ───────────────
  test('[NEG] summary API error shows error state (no crash)', async ({ page }) => {
    await page.route('**/api/metrics/value/summary**', (route) =>
      route.fulfill({
        status: 500,
        contentType: 'application/json',
        body: '{"error":"Internal Server Error"}',
      }),
    );
    await page.goto('/value');
    await page.waitForLoadState('domcontentloaded');

    // ValueDashboard renders <ErrorState> (role="alert" + retry) when summaryQ.isError.
    const errorState = page.locator('[role="alert"]').filter({
      hasText: /something went wrong|đã xảy ra lỗi|error|lỗi/i,
    });
    const retryBtn = page.getByRole('button', { name: /retry|thử lại/i });
    await expect(errorState.or(retryBtn).first()).toBeVisible({ timeout: 15_000 });
  });
});
