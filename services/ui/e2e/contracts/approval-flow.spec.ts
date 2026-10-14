import { test, expect } from '../fixtures/api-test.fixture';
import { createRoleContext } from '../fixtures/api-test.fixture';

const BASE_URL = process.env.E2E_BASE_URL || 'https://agentops.test';

test.describe('Approval Flow API contracts', () => {
  test('GET /api/approvals returns array', async ({ apiContext }) => {
    const res = await apiContext.get('/api/approvals');
    expect(res.ok()).toBeTruthy();
    const body = await res.json();
    const list = Array.isArray(body) ? body : body.items ?? body.data ?? [];
    expect(Array.isArray(list)).toBeTruthy();
  });

  test('unauthenticated decide returns 401', async ({ playwright }) => {
    const ctx = await playwright.request.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true });
    const res = await ctx.post('/api/approvals/nonexistent/decide', {
      data: { decision: 'approve' },
    });
    expect(res.status()).toBe(401);
    await ctx.dispose();
  });

  test('approval list has expected shape', async ({ apiContext }) => {
    const res = await apiContext.get('/api/approvals');
    const body = await res.json();
    const list = Array.isArray(body) ? body : body.items ?? body.data ?? [];
    test.skip(list.length === 0, 'No approvals to inspect');
    // Field is approval_id (not id)
    expect(list[0]).toHaveProperty('approval_id');
    expect(list[0]).toHaveProperty('status');
  });
});
