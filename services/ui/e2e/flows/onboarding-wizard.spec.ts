import { test, expect } from '../fixtures/base.fixture';

/**
 * Onboarding Wizard E2E tests.
 *
 * NOTE: Onboarding API is at /onboarding/* (no /api prefix).
 * Current ingress only routes /api/* to the API service, so onboarding
 * endpoints are not reachable via ingress. These tests use /api proxy
 * where possible and mark ingress-blocked tests as fixme.
 *
 * UI routes (/onboarding, /onboarding/review) depend on SPA router registration.
 */
test.describe('Flow: Onboarding Wizard', () => {
  // API tests — these work when ingress routes /onboarding/* to API
  // Currently blocked by ingress config — mark as fixme
  test.fixme('POST /onboarding/sessions creates a session', async ({ authedRequest }) => {
    const resp = await authedRequest.post('/onboarding/sessions', { data: {} });
    expect(resp.ok()).toBeTruthy();
    const data = await resp.json();
    expect(data.session_id).toBeTruthy();
  });

  test.fixme('full wizard API flow: create → analyze → suggest → skeleton → workflow → redaction → submit', async ({ authedRequest }) => {
    // 1. Create session
    const createResp = await authedRequest.post('/onboarding/sessions', { data: {} });
    expect(createResp.ok()).toBeTruthy();
    const session = await createResp.json();
    const sid = session.session_id;

    // 2. Analyze (with minimal CSV data)
    const analyzeResp = await authedRequest.post(`/onboarding/sessions/${sid}/analyze`, {
      data: { content: 'col1,col2\nval1,val2\nval3,val4', format: 'csv' },
    });
    expect(analyzeResp.status()).toBeLessThan(500);

    // 3. Suggest pack
    const suggestResp = await authedRequest.post(`/onboarding/sessions/${sid}/suggest-pack`);
    expect(suggestResp.status()).toBeLessThan(500);

    // 4. Generate skeleton
    const skelResp = await authedRequest.post(`/onboarding/sessions/${sid}/generate-skeleton`);
    expect(skelResp.status()).toBeLessThan(500);

    // 5. Generate workflow
    const wfResp = await authedRequest.post(`/onboarding/sessions/${sid}/generate-workflow`);
    expect(wfResp.status()).toBeLessThan(500);

    // 6. Suggest redaction
    const redactResp = await authedRequest.post(`/onboarding/sessions/${sid}/suggest-redaction`);
    expect(redactResp.status()).toBeLessThan(500);

    // 7. Submit for review
    const submitResp = await authedRequest.post(`/onboarding/sessions/${sid}/submit-for-review`);
    expect(submitResp.status()).toBeLessThan(500);
  });

  test.fixme('approve requires platform.admin role', async ({ authedRequest }) => {
    // finance.lead cannot approve — should get 403
    const resp = await authedRequest.post('/onboarding/sessions/nonexistent/approve');
    expect(resp.status()).toBe(403);
  });

  // UI page tests
  test('onboarding wizard page loads or redirects gracefully', async ({ page }) => {
    await page.goto('/onboarding');
    await page.waitForLoadState('domcontentloaded');
    const url = page.url();
    expect(url.includes('/onboarding') || url.includes('/dashboard')).toBeTruthy();
    const body = await page.locator('body').textContent();
    expect(body!.length).toBeGreaterThan(20);
  });

  test('review queue page loads or redirects gracefully', async ({ page }) => {
    await page.goto('/onboarding/review');
    await page.waitForLoadState('domcontentloaded');
    const body = await page.locator('body').textContent();
    expect(body!.length).toBeGreaterThan(20);
  });
});
