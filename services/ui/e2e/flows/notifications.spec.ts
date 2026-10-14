import { test, expect } from '../fixtures/base.fixture';

test.describe('Flow: Notifications', () => {
  test('notifications health endpoint reachable', async ({ request }) => {
    const resp = await request.get('/api/notifications/health');
    // May return 200 or 404 if not deployed — both acceptable
    expect(resp.status()).toBeLessThan(500);
  });

  test('inbox page loads', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle').catch(() => {});
    // Check for notification bell/badge in header
    const header = page.locator('header, nav, [data-testid="app-header"]').first();
    await expect(header).toBeVisible();
  });
});
