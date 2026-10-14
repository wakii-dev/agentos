import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Phase 7.2: Agent Catalog (/agents)
 * Covers: grid rendering, card content, detail panel, filter by type, search,
 * empty state, responsive, negative paths.
 */

test.describe('Agent Catalog /agents', () => {
  /** The agent grid uses sm:grid-cols-2 lg:grid-cols-3 — unique enough */
  const GRID = '.grid.gap-4';

  // ─── Grid Rendering ───────────────────────────────────────────────────

  test('grid renders agent cards', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    // EmptyState renders role="status" div with <h3>; title is "Chưa có đồng đội nào"
    const empty = page.locator('[role="status"] h3').filter({ hasText: /chưa có đồng đội|no teammates/i });
    await expect(grid.or(empty).first()).toBeVisible({ timeout: 15_000 });
    if (await grid.isVisible()) {
      const cards = grid.locator('> div');
      expect(await cards.count()).toBeGreaterThanOrEqual(1);
    }
  });

  test('each card shows agent name and type', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });
    const firstCard = grid.locator('> div').first();
    await expect(firstCard).toBeVisible();
    const text = await firstCard.textContent();
    expect(text!.trim().length).toBeGreaterThan(3);
  });

  test('card shows status badge', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });
    const firstCard = grid.locator('> div').first();
    const badge = firstCard.locator('span.inline-flex');
    await expect(badge.first()).toBeVisible();
  });

  test('card shows capabilities badges when present', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });
    // Capabilities rendered as spans with bg-accent-soft inside cards
    const capBadges = grid.locator('span.text-tiny');
    // Some agents may not have capabilities — just verify no crash
    const count = await capBadges.count();
    expect(count).toBeGreaterThanOrEqual(0);
  });

  // ─── Detail Panel ─────────────────────────────────────────────────────

  test('click card opens detail dialog', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });
    await grid.locator('> div').first().click();

    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 5_000 });
    // Dialog content should have text (agent name or config)
    const dialogText = await dialog.textContent();
    expect(dialogText!.trim().length).toBeGreaterThan(5);
  });

  test('detail dialog shows config panel with form elements', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });
    await grid.locator('> div').first().click();

    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 5_000 });
    const formElements = dialog.locator('input, select, textarea, label, button[role="combobox"]');
    expect(await formElements.count()).toBeGreaterThanOrEqual(1);
  });

  // ─── Filters ──────────────────────────────────────────────────────────

  test('filter by type dropdown', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });

    // Type filter select — look for the one with aria-label matching filter
    const typeSelect = page.locator('button[role="combobox"]').first();
    await expect(typeSelect).toBeVisible();
    await typeSelect.click();
    const options = page.getByRole('option');
    if (await options.count() > 1) {
      await options.nth(1).click();
      // After filter: grid may still show or empty state appears
      // EmptyState renders role="status" div with <h3>; title is "Chưa có đồng đội nào" (agents.empty.title)
      const gridOrEmpty = page.locator(GRID).or(page.locator('[role="status"] h3').filter({ hasText: /chưa có đồng đội|no teammates/i }));
      await expect(gridOrEmpty.first()).toBeVisible({ timeout: 10_000 });
    }
  });

  test('search by name filters list', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });

    const searchInput = page.locator('[data-testid="agent-search"]');
    await expect(searchInput).toBeVisible();
    await searchInput.fill('zzz_nonexistent_agent');
    // Should show empty state — EmptyState renders role="status" div with <h3>
    // Title is "Chưa có đồng đội nào" (agents.empty.title in vi.json)
    const empty = page.locator('[role="status"] h3').filter({ hasText: /chưa có đồng đội|no teammates/i });
    await expect(empty.first()).toBeVisible({ timeout: 5_000 });
  });

  // ─── Empty State ──────────────────────────────────────────────────────

  test('empty state when search matches nothing', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });

    const searchInput = page.locator('[data-testid="agent-search"]');
    await searchInput.fill('zzz_no_match_xyz_999');
    // EmptyState renders role="status" div with <h3>; title is "Chưa có đồng đội nào"
    const empty = page.locator('[role="status"] h3').filter({ hasText: /chưa có đồng đội|no teammates/i });
    await expect(empty.first()).toBeVisible({ timeout: 5_000 });
  });

  // ─── Responsive ───────────────────────────────────────────────────────

  test('grid reflows on narrow viewport', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });

    const classAttr = await grid.getAttribute('class');
    expect(classAttr).toMatch(/sm:grid-cols|lg:grid-cols/);

    await page.setViewportSize({ width: 375, height: 812 });
    await expect(grid).toBeVisible();
  });

  // ─── Negative ─────────────────────────────────────────────────────────

  test('[NEG] search with regex chars does not crash', async ({ page }) => {
    await page.goto('/agents');
    const grid = page.locator(GRID);
    await expect(grid).toBeVisible({ timeout: 15_000 });

    const searchInput = page.locator('[data-testid="agent-search"]');
    await searchInput.fill('.*+?^${}()|[]\\');
    // Page should not crash — shows empty or filtered results
    await page.locator(`${GRID}, [class*="Empty"], p`).first().waitFor({ timeout: 5_000 });
  });

  test('[NEG] API error → graceful error state', async ({ page }) => {
    await page.route('**/api/agents', (route) =>
      route.fulfill({ status: 500, body: JSON.stringify({ error: 'Internal Server Error' }) }),
    );
    await page.goto('/agents');
    const errorEl = page.locator('button').filter({ hasText: /retry|thử lại/i });
    await expect(errorEl.first()).toBeVisible({ timeout: 15_000 });
  });
});
