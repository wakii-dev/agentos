import { test, expect } from '../fixtures/base.fixture';

test.describe('Flow: Approval', () => {
  // Known bug B1: payload_json rendered as React child
  test.fixme('approvals page loads for finance.lead', async ({ approvalsPage }) => {
    await approvalsPage.goto();
    await expect(approvalsPage.getHeading()).toBeVisible();
    expect(await approvalsPage.isLoaded()).toBeTruthy();
  });

  test('approval list returns data via API', async ({ authedRequest }) => {
    const resp = await authedRequest.get('/api/approvals');
    expect(resp.ok()).toBeTruthy();
    const data = await resp.json();
    expect(Array.isArray(data)).toBeTruthy();
  });
});
