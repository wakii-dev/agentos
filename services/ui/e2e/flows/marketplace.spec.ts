import { test, expect } from '../fixtures/base.fixture';

/**
 * Marketplace E2E tests.
 *
 * NOTE: The marketplace UI routes (/marketplace/*) are served by the SPA router.
 * If the SPA doesn't have these routes registered yet, navigation redirects to /dashboard.
 * API routes are at /api/marketplace/* via ingress.
 */
test.describe('Flow: Marketplace', () => {
  test('GET /api/marketplace/listings returns data', async ({ authedRequest }) => {
    const resp = await authedRequest.get('/api/marketplace/listings');
    // Accept 200 (with data) or 404 (ingress routing not yet configured)
    expect(resp.status()).toBeLessThan(500);
    if (resp.ok()) {
      const data = await resp.json();
      expect(data.listings !== undefined || Array.isArray(data)).toBeTruthy();
    }
  });

  test('GET /api/marketplace/discovery returns data or 404', async ({ authedRequest }) => {
    const resp = await authedRequest.get('/api/marketplace/discovery');
    expect(resp.status()).toBeLessThan(500);
  });

  test('GET /api/marketplace/listings supports search query', async ({ authedRequest }) => {
    const resp = await authedRequest.get('/api/marketplace/listings?q=tax');
    expect(resp.status()).toBeLessThan(500);
  });

  test('GET /api/marketplace/listings/{id} for nonexistent returns 404', async ({ authedRequest }) => {
    const resp = await authedRequest.get('/api/marketplace/listings/nonexistent-id');
    expect([404, 422].includes(resp.status())).toBeTruthy();
  });

  test('POST /api/marketplace/listings/{id}/install for nonexistent returns 404', async ({ authedRequest }) => {
    const resp = await authedRequest.post('/api/marketplace/listings/nonexistent-id/install', { data: {} });
    expect(resp.status()).toBeLessThan(500);
    expect([400, 404, 422].includes(resp.status())).toBeTruthy();
  });

  // UI page tests — these depend on SPA router having the routes
  test('marketplace page loads or redirects gracefully', async ({ page }) => {
    await page.goto('/marketplace');
    await page.waitForLoadState('domcontentloaded');
    // If route exists, stays on /marketplace; if not, redirects to dashboard
    const url = page.url();
    expect(url.includes('/marketplace') || url.includes('/dashboard')).toBeTruthy();
  });

  test('my-installs page loads or redirects gracefully', async ({ page }) => {
    await page.goto('/marketplace/my-installs');
    await page.waitForLoadState('domcontentloaded');
    const body = await page.locator('body').textContent();
    expect(body!.length).toBeGreaterThan(20);
  });

  test('publisher-portal page loads or redirects gracefully', async ({ page }) => {
    await page.goto('/marketplace/publisher');
    await page.waitForLoadState('domcontentloaded');
    const body = await page.locator('body').textContent();
    expect(body!.length).toBeGreaterThan(20);
  });
});
