import { test, expect } from '../fixtures/base.fixture';

test.describe('Flow: Audit Trail', () => {
  test('audit page loads with content', async ({ page }) => {
    await page.goto('/audit');
    await page.waitForLoadState('domcontentloaded');
    await page.waitForTimeout(1500);
    expect(page.url()).toContain('/audit');
    const body = await page.locator('body').textContent();
    expect(body!.length).toBeGreaterThan(50);
  });

  test('runs API returns entries (audit data source)', async ({ authedRequest }) => {
    const resp = await authedRequest.get('/api/runs');
    expect(resp.ok()).toBeTruthy();
    const data = await resp.json();
    expect(Array.isArray(data) || data.items !== undefined).toBeTruthy();
  });
});
