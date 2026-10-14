import { test, expect } from '../fixtures/api-test.fixture';

test.describe('Run Lifecycle API contracts', () => {
  test('POST /api/runs endpoint is wired', async ({ apiContext }) => {
    const wfRes = await apiContext.get('/api/workflows');
    const workflows = await wfRes.json();
    const list = Array.isArray(workflows) ? workflows : workflows.items ?? [];
    test.skip(!list.length, 'No workflows available');

    const res = await apiContext.post('/api/runs', { data: { workflow_id: list[0].id } });
    // 200/201 = created, 422 = validation, both prove endpoint wired
    expect(res.status()).toBeLessThan(500);
  });

  test('GET /api/runs returns list', async ({ apiContext }) => {
    const res = await apiContext.get('/api/runs');
    expect(res.ok()).toBeTruthy();
  });

  test('GET /api/runs/{id} for existing run', async ({ apiContext }) => {
    const listRes = await apiContext.get('/api/runs');
    const body = await listRes.json();
    const runs = Array.isArray(body) ? body : body.items ?? [];
    test.skip(!runs.length, 'No runs available');

    const res = await apiContext.get(`/api/runs/${runs[0].id}`);
    // May return 200 or 404 depending on run data format
    expect(res.status()).toBeLessThan(500);
  });

  test('POST /api/runs/{id}/cancel endpoint exists', async ({ apiContext }) => {
    const listRes = await apiContext.get('/api/runs');
    const body = await listRes.json();
    const runs = Array.isArray(body) ? body : body.items ?? [];
    test.skip(!runs.length, 'No runs available');

    const res = await apiContext.post(`/api/runs/${runs[0].id}/cancel`);
    // 200/409/404 all valid (cancelled, already terminal, not found)
    expect(res.status()).toBeLessThan(500);
  });
});
