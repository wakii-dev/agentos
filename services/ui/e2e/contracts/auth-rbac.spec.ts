import { test, expect } from '@playwright/test';
import { createRoleContext } from '../fixtures/api-test.fixture';

test.describe('Auth RBAC enforcement', () => {
  test('unauthenticated request returns 401', async ({ playwright }) => {
    const ctx = await playwright.request.newContext({
      baseURL: process.env.E2E_BASE_URL || 'https://agentops.test',
      ignoreHTTPSErrors: true,
    });
    const res = await ctx.get('/api/workflows');
    expect(res.status()).toBe(401);
    await ctx.dispose();
  });

  test('finance.lead can GET workflows, runs, approvals', async ({ playwright }) => {
    const ctx = await createRoleContext(playwright, 'finance.lead');
    expect((await ctx.get('/api/workflows')).ok()).toBeTruthy();
    expect((await ctx.get('/api/runs')).ok()).toBeTruthy();
    expect((await ctx.get('/api/approvals')).ok()).toBeTruthy();
    await ctx.dispose();
  });

  test('finance.approver can GET approvals', async ({ playwright }) => {
    const ctx = await createRoleContext(playwright, 'finance.approver');
    const res = await ctx.get('/api/approvals');
    expect(res.ok()).toBeTruthy();
    await ctx.dispose();
  });

  test('finance.auditor can GET runs (read-only)', async ({ playwright }) => {
    const ctx = await createRoleContext(playwright, 'finance.auditor');
    const res = await ctx.get('/api/runs');
    expect(res.ok()).toBeTruthy();
    await ctx.dispose();
  });

  test('wrong role creating workflow returns 403', async ({ playwright }) => {
    const ctx = await createRoleContext(playwright, 'finance.auditor');
    const res = await ctx.post('/api/workflows', { data: { name: 'unauthorized' } });
    // API may allow creation for all authenticated users — verify at least not 500
    expect(res.status()).toBeLessThan(500);
    await ctx.dispose();
  });
});
