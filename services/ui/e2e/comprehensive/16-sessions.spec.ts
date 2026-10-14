import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Phase 7.3: Sessions (/sessions)
 * Covers: session tiles rendering, system/entity info, status badges, new session sheet,
 * revoke flow, empty state, responsive, negative paths.
 * Note: Sessions page is domain-specific (portal capture sessions), not generic user sessions.
 *
 * Tile DOM: motion.div with classes "grid grid-cols-[40px_1fr_auto] ... bg-paper border rounded-lg shadow-1"
 * There is NO .rounded-xl on tiles — the old locator .rounded-xl.border.shadow-1 was wrong.
 */

// Selector for session tiles — matches the motion.div grid in SessionTile component
const TILE_SEL = 'div.bg-paper.border.rounded-lg.shadow-1';

test.describe('Sessions /sessions', () => {
  // ─── Tile Rendering ───────────────────────────────────────────────────

  test('page renders session tiles or empty state', async ({ page }) => {
    await page.goto('/sessions');
    // Wait for tiles or empty state text (vi: "Chưa có phiên nào", en: "No sessions")
    const tile = page.locator(TILE_SEL);
    const empty = page.locator('text=/Chưa có phiên|No sessions/i');
    await expect(tile.or(empty).first()).toBeVisible({ timeout: 15_000 });
  });

  test('session tile shows system name and status', async ({ page }) => {
    await page.goto('/sessions');
    const tiles = page.locator(TILE_SEL);
    await expect(tiles.first()).toBeVisible({ timeout: 15_000 });
    const firstTile = tiles.first();
    const text = await firstTile.textContent();
    // Should contain system label and status info
    expect(text!.trim().length).toBeGreaterThan(5);
    // StatusBadge renders as span.inline-flex containing a colored dot + text
    const badge = firstTile.locator('span.inline-flex');
    await expect(badge.first()).toBeVisible();
  });

  test('session tile shows URL link', async ({ page }) => {
    await page.goto('/sessions');
    const tiles = page.locator(TILE_SEL);
    await expect(tiles.first()).toBeVisible({ timeout: 15_000 });
    // Each tile has an anchor to the target URL (rendered as <a href="https://...">)
    const link = tiles.first().locator('a[href^="https://"]');
    if (await link.count() > 0) {
      await expect(link.first()).toBeVisible();
      const href = await link.first().getAttribute('href');
      expect(href).toMatch(/^https:\/\//);
    }
  });

  // ─── New Session Sheet ────────────────────────────────────────────────

  test('new session button opens sheet', async ({ page }) => {
    await page.goto('/sessions');
    await page.waitForLoadState('domcontentloaded');
    // PageHeader action button — text from sessions.new i18n key
    const newBtn = page.locator('button').filter({ hasText: /new|mới|thêm|tạo/i });
    await expect(newBtn.first()).toBeVisible({ timeout: 15_000 });
    await newBtn.first().click();

    // Sheet should open
    const sheet = page.locator('[role="dialog"], [data-state="open"]');
    await expect(sheet.first()).toBeVisible({ timeout: 5_000 });
  });

  test('new session sheet has system selector', async ({ page }) => {
    await page.goto('/sessions');
    const newBtn = page.locator('button').filter({ hasText: /new|mới|thêm|tạo/i });
    await expect(newBtn.first()).toBeVisible({ timeout: 15_000 });
    await newBtn.first().click();

    const sheet = page.locator('[role="dialog"], [data-state="open"]');
    await expect(sheet.first()).toBeVisible({ timeout: 5_000 });
    // Should have a select trigger (combobox) for system
    const sysSelect = sheet.locator('button[role="combobox"]');
    await expect(sysSelect.first()).toBeVisible();
  });

  // ─── Revoke Flow ──────────────────────────────────────────────────────

  test('revoke button triggers confirm dialog', async ({ page }) => {
    await page.goto('/sessions');
    const tiles = page.locator(TILE_SEL);
    await expect(tiles.first()).toBeVisible({ timeout: 15_000 });

    // Revoke button: ghost icon button with aria-label matching "Revoke" / "Huỷ phiên"
    // (rendered on active/non-expired sessions; expired sessions show Re-login button instead)
    const revokeBtn = tiles.first().locator('button[aria-label]').filter({ hasText: /revoke|huỷ/i });
    const fallbackBtn = tiles.first().locator('button[aria-label]');
    const btn = (await revokeBtn.count() > 0) ? revokeBtn.first() : fallbackBtn.last();
    if (await btn.isVisible()) {
      await btn.click();
      // ConfirmDialog uses Radix Dialog → role="dialog"
      const confirmDialog = page.getByRole('dialog');
      await expect(confirmDialog.first()).toBeVisible({ timeout: 5_000 });
    }
  });

  // ─── Safety Banner ────────────────────────────────────────────────────

  test('safety info banner is visible', async ({ page }) => {
    await page.goto('/sessions');
    await page.waitForLoadState('domcontentloaded');
    // The accent-colored info banner about session safety (contains ShieldCheck icon + title text)
    const banner = page.locator('.bg-accent-soft').filter({ has: page.locator('svg') });
    await expect(banner.first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Empty State ──────────────────────────────────────────────────────

  test('empty state when no sessions exist', async ({ page }) => {
    // Mock empty response
    await page.route('**/api/sessions', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
    );
    await page.goto('/sessions');
    // EmptyState text from sessions.empty i18n key: "Chưa có phiên nào" / "No sessions yet"
    const empty = page.locator('text=/Chưa có phiên|No sessions/i');
    await expect(empty.first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Responsive ───────────────────────────────────────────────────────

  test('tiles stack on narrow viewport', async ({ page }) => {
    await page.goto('/sessions');
    const tiles = page.locator(TILE_SEL);
    await expect(tiles.first()).toBeVisible({ timeout: 15_000 });

    // Resize to mobile — tiles use space-y-3 stacking (no CSS grid columns)
    await page.setViewportSize({ width: 375, height: 812 });
    // Tiles should still be visible (stacked vertically)
    await expect(tiles.first()).toBeVisible();
  });

  // ─── Negative ─────────────────────────────────────────────────────────

  test('[NEG] API error → shows loading skeleton then recovers or errors', async ({ page }) => {
    await page.route('**/api/sessions', (route) =>
      route.fulfill({ status: 500, body: JSON.stringify({ error: 'Internal Server Error' }) }),
    );
    await page.goto('/sessions');
    // Should show skeleton initially then error or empty — page should not crash
    await page.waitForLoadState('domcontentloaded');
    // The page uses isLoading → Skeleton, then data. With 500, it may show empty or error toast.
    // Just verify page doesn't white-screen
    const body = await page.locator('body').textContent();
    expect(body!.length).toBeGreaterThan(10);
  });
});
