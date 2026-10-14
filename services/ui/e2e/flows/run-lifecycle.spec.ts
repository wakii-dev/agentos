import { test, expect } from '../fixtures/base.fixture';

test.describe('Flow: Run Lifecycle', () => {
  test('create run via API, verify in UI', async ({ runsApi, runsPage, request }) => {
    // 1. API: get workflows
    const wfResp = await request.get('/api/workflows');
    const workflows = await wfResp.json();
    test.skip(!workflows?.length, 'No workflows available');

    // 2. API: create run
    const createResp = await request.post('/api/runs', {
      data: { workflow_id: workflows[0].id },
    });
    expect(createResp.ok()).toBeTruthy();
    const run = await createResp.json();

    // 3. UI: navigate to runs, verify run appears
    await runsPage.goto();
    await expect(runsPage.page.locator('body')).toContainText(run.id.slice(0, 8), { timeout: 10_000 });
  });
});
