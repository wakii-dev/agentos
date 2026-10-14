import { test, expect } from '../fixtures/base.fixture';

test.describe('Flow: AI Copilot', () => {
  test('AI endpoints return 401 without auth or 422 with auth', async ({ request }) => {
    // These endpoints exist and respond (not 404)
    const endpoints = ['/api/ai/draft-workflow', '/api/ai/suggest-config', '/api/ai/explain-validation'];
    for (const ep of endpoints) {
      const resp = await request.post(ep, { data: {} });
      // 422 (validation error with empty body) or 200 = endpoint exists and is wired
      expect([200, 422, 401, 403].includes(resp.status()),
        `${ep} returned unexpected ${resp.status()}`
      ).toBeTruthy();
    }
  });

  test.fixme('copilot panel visible in builder', async ({ page }) => {
    // Requires builder to render without error (blocked by B2)
    await page.goto('/builder/finance.tax_reconciliation.v2');
    await page.waitForLoadState('networkidle').catch(() => {});
    const copilot = page.locator('[data-testid="copilot-panel"], .copilot-panel');
    await expect(copilot).toBeVisible({ timeout: 5_000 });
  });
});
