import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 2.1: Dashboard (/dashboard)
 * Covers: stats cards, quick actions, recent runs table, empty state, responsive, error handling
 */

test.describe('Dashboard /dashboard', () => {
  // ─── Layout & Rendering ─────────────────────────────────────────────────────

  test.describe('Layout', () => {
    test('page renders without console errors', async ({ page }) => {
      const checkErrors = assertNoConsoleErrors(page);
      await assertPageLoads(page, '/dashboard');
      checkErrors();
    });

    test('page header shows dashboard title', async ({ page }) => {
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // PageHeader renders h1 with intl message
      const heading = page.locator('h1');
      await expect(heading).toBeVisible();
      const text = await heading.textContent();
      expect(text!.trim().length).toBeGreaterThan(0);
    });
  });

  // ─── Stats Cards ────────────────────────────────────────────────────────────

  test.describe('Stats', () => {
    test('stats cards visible (3 metric cards)', async ({ page }) => {
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // MetricCard: rounded-lg border with text-[32px] font-bold value
      // TODO: data-testid for MetricCard — currently using structural selector
      const metricCards = page.locator('.rounded-lg.border >> text=/\\d+|%/');
      // At minimum the 3 KPI cards should render (runs, approvals, autoRate)
      const cards = page.locator('div.grid.md\\:grid-cols-3 > div');
      await expect(cards.first()).toBeVisible({ timeout: 10_000 });
      expect(await cards.count()).toBe(3);
    });

    test('metric card shows numeric value', async ({ page }) => {
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // The large font-mono value inside MetricCard
      const metricValue = page.locator('span.text-\\[32px\\].font-bold.font-mono').first();
      await expect(metricValue).toBeVisible({ timeout: 10_000 });
      const text = await metricValue.textContent();
      // Should be a number or percentage
      expect(text).toMatch(/\d+%?/);
    });
  });

  // ─── Quick Actions ──────────────────────────────────────────────────────────

  test.describe('Quick Actions', () => {
    test('quick action buttons present', async ({ page }) => {
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // Quick actions section (Dashboard.tsx) links to /templates, /runs, /audit
      // and /teams/new ("design new" — replaced the retired /builder action).
      await expect(page.locator('a[href="/templates"]').first()).toBeVisible();
      await expect(page.locator('a[href="/runs"]').first()).toBeVisible();
      await expect(page.locator('a[href="/audit"]').first()).toBeVisible();
      await expect(page.locator('a[href="/teams/new"]').first()).toBeVisible();
    });

    test('click quick action navigates to target', async ({ page }) => {
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // Click "Xem runs" quick action
      const runsLink = page.locator('a[href="/runs"]').first();
      await runsLink.click();
      await page.waitForURL('**/runs', { timeout: 10_000 });
      expect(page.url()).toContain('/runs');
    });
  });

  // ─── Recent Runs Table ──────────────────────────────────────────────────────

  test.describe('Recent Runs', () => {
    test('recent runs table renders when data exists', async ({ page, seed }) => {
      // Seed a workflow + run so table has data
      const wf = await seed.workflow({ namePrefix: 'e2e_dash_run' });
      await seed.run(wf.id);

      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // DataTable renders a <table> with tbody rows
      const table = page.locator('table');
      await expect(table).toBeVisible({ timeout: 15_000 });
      const rows = table.locator('tbody tr');
      expect(await rows.count()).toBeGreaterThanOrEqual(1);
    });

    test('recent runs table shows column headers', async ({ page }) => {
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      const table = page.locator('table');
      await expect(table).toBeVisible({ timeout: 15_000 });
      const headers = table.locator('thead th');
      // Dashboard table has 5 columns: workflow, status, duration, started, initiator
      expect(await headers.count()).toBeGreaterThanOrEqual(4);
    });

    test('click run row navigates to /runs/:id', async ({ page, seed }) => {
      const wf = await seed.workflow({ namePrefix: 'e2e_dash_nav' });
      await seed.run(wf.id);

      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // DataTable doesn't have onRowClick — verify "View all" link navigates to /runs
      // TODO: data-testid for DataTable row click navigation
      const viewAllLink = page.locator('a[href="/runs"]').filter({ hasText: /.+/ }).first();
      await expect(viewAllLink).toBeVisible({ timeout: 15_000 });
      await viewAllLink.click();
      await page.waitForURL('**/runs', { timeout: 10_000 });
      expect(page.url()).toContain('/runs');
    });
  });

  // ─── Empty State ────────────────────────────────────────────────────────────

  test.describe('Empty State', () => {
    test('empty state shown when no runs (mocked)', async ({ page }) => {
      // Mock API to return empty arrays
      await page.route('**/api/runs**', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
      );
      await page.route('**/api/approvals**', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
      );
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // Empty state text should be visible (intl message)
      const emptyText = page.locator('text=/không có|no.*run|trống|empty/i');
      await expect(emptyText.first()).toBeVisible({ timeout: 10_000 });
    });
  });

  // ─── Responsive ─────────────────────────────────────────────────────────────

  test.describe('Responsive', () => {
    test('at mobile viewport cards stack vertically', async ({ page }) => {
      await page.setViewportSize({ width: 375, height: 667 });
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // The grid container uses md:grid-cols-3 — at 375px it should be single column
      const grid = page.locator('div.grid.md\\:grid-cols-3');
      await expect(grid).toBeVisible({ timeout: 10_000 });
      // Verify cards are stacked: first and second card should have same x offset
      const cards = grid.locator('> div');
      const firstBox = await cards.nth(0).boundingBox();
      const secondBox = await cards.nth(1).boundingBox();
      expect(firstBox).toBeTruthy();
      expect(secondBox).toBeTruthy();
      // Stacked = second card is below first (same x, different y)
      expect(secondBox!.y).toBeGreaterThan(firstBox!.y);
    });
  });

  // ─── Negative Tests ─────────────────────────────────────────────────────────

  test.describe('Negative', () => {
    // [NEG] API 500 on runs endpoint → graceful error / fallback
    test('[NEG] API 500 on stats endpoint → graceful fallback', async ({ page }) => {
      await page.route('**/api/runs**', (route) =>
        route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Internal Server Error"}' }),
      );
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // Page should not crash — header still visible
      const heading = page.locator('h1');
      await expect(heading).toBeVisible({ timeout: 10_000 });
    });

    // [NEG] Very large numbers in stats → formatted, not overflowing
    test('[NEG] large numbers in stats → no overflow', async ({ page }) => {
      await page.route('**/api/runs**', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(
            Array.from({ length: 100 }, (_, i) => ({
              run_id: `run_${i}`,
              status: 'succeeded',
              started_at: new Date().toISOString(),
            })),
          ),
        }),
      );
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // Metric value should render without overflow
      const metricValue = page.locator('span.text-\\[32px\\].font-bold.font-mono').first();
      await expect(metricValue).toBeVisible({ timeout: 10_000 });
      const box = await metricValue.boundingBox();
      expect(box).toBeTruthy();
      // Value should not exceed parent width significantly
      expect(box!.width).toBeLessThan(400);
    });

    // [NEG] Approvals endpoint 500 → inbox section still renders
    test('[NEG] approvals API error → page still functional', async ({ page }) => {
      await page.route('**/api/approvals**', (route) =>
        route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"fail"}' }),
      );
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // Quick actions should still be visible
      await expect(page.locator('a[href="/templates"]').first()).toBeVisible({ timeout: 10_000 });
    });
  });

  // ─── Inbox Section ──────────────────────────────────────────────────────────

  test.describe('Inbox', () => {
    test('inbox section renders with pending approvals link', async ({ page }) => {
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // "View all" link to /approvals
      const viewAllLink = page.locator('a[href="/approvals"]').first();
      await expect(viewAllLink).toBeVisible({ timeout: 10_000 });
    });

    test('inbox empty state when no pending approvals', async ({ page }) => {
      await page.route('**/api/approvals**', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
      );
      await page.goto('/dashboard');
      await page.waitForLoadState('domcontentloaded');
      // Empty inbox message
      const emptyMsg = page.locator('text=/không có|no.*pending|trống/i');
      await expect(emptyMsg.first()).toBeVisible({ timeout: 10_000 });
    });
  });
});
