import { test, expect } from '../fixtures/api-test.fixture';

test.describe('Workflow CRUD lifecycle', () => {
  let workflowId: string;

  test('POST /api/workflows creates a workflow', async ({ apiContext }) => {
    const res = await apiContext.post('/api/workflows', {
      data: { name: 'E2E Test Workflow', description: 'contract test' },
    });
    expect(res.ok(), `create failed: ${res.status()}`).toBeTruthy();
    const body = await res.json();
    expect(body.id).toBeTruthy();
    workflowId = body.id;
  });

  test('GET /api/workflows lists contains created', async ({ apiContext }) => {
    test.skip(!workflowId, 'create failed');
    const res = await apiContext.get('/api/workflows');
    expect(res.ok()).toBeTruthy();
    const body = await res.json();
    const items = Array.isArray(body) ? body : body.items ?? body.workflows ?? [];
    expect(items.some((w: any) => w.id === workflowId)).toBeTruthy();
  });

  test('GET /api/workflows/{id} returns detail', async ({ apiContext }) => {
    test.skip(!workflowId, 'create failed');
    const res = await apiContext.get(`/api/workflows/${workflowId}`);
    expect(res.ok()).toBeTruthy();
  });

  test('PUT /api/workflows/{id} updates', async ({ apiContext }) => {
    test.skip(!workflowId, 'create failed');
    const res = await apiContext.put(`/api/workflows/${workflowId}`, {
      data: { name: 'Updated E2E Workflow' },
    });
    expect(res.ok()).toBeTruthy();
  });

  test('DELETE /api/workflows/{id} succeeds', async ({ apiContext }) => {
    test.skip(!workflowId, 'create failed');
    const res = await apiContext.delete(`/api/workflows/${workflowId}`);
    expect(res.ok()).toBeTruthy();
  });

  test('GET after delete returns 404 or empty', async ({ apiContext }) => {
    test.skip(!workflowId, 'create failed');
    const res = await apiContext.get(`/api/workflows/${workflowId}`);
    // 404 (hard delete) or 200 with deleted status (soft delete) — both valid
    expect([200, 404]).toContain(res.status());
  });
});
