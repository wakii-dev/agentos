import { test, expect } from '@playwright/test';

const ROUTES = [
  { path: '/dashboard', name: 'Dashboard' },
  { path: '/runs', name: 'Runs' },
  { path: '/workflows', name: 'Workflows (catalog)' },
  { path: '/agents', name: 'Agents' },
  { path: '/agents/org', name: 'Agent org-chart' },
  { path: '/approvals', name: 'Approvals' },
  { path: '/sessions', name: 'Sessions' },
  { path: '/audit', name: 'Audit' },
  { path: '/teams', name: 'Teams' },
  { path: '/settings', name: 'Settings' },
  { path: '/tasks', name: 'Human tasks' },
  { path: '/value', name: 'Value dashboard' },
  { path: '/insights/bottlenecks', name: 'Bottlenecks' },
  { path: '/insights/goals', name: 'Goals' },
  { path: '/agent-type-proposals', name: 'Agent-type proposals' },
];

test.describe('Smoke: All screens render', () => {
  for (const route of ROUTES) {
    test(`${route.name} (${route.path})`, async ({ page }) => {
      const start = Date.now();
      await page.goto(route.path);
      await page.waitForLoadState('domcontentloaded');
      await page.waitForTimeout(2000); // settle time for SSE/XHR

      // Not redirected to login
      expect(page.url()).toContain(route.path);

      // Page has content
      const body = await page.locator('body').textContent();
      expect(body!.length).toBeGreaterThan(50);

      // Response time < 10s (local kind cluster is slower; CI threshold is 3s)
      const elapsed = Date.now() - start;
      expect(elapsed, `${route.name} took ${elapsed}ms`).toBeLessThan(10_000);
    });
  }
});

test.describe('Smoke: Health endpoints', () => {
  test('GET /api/healthz returns 200', async ({ request }) => {
    const resp = await request.get('/api/healthz');
    expect(resp.ok()).toBeTruthy();
  });

  test('GET /api/health returns 200', async ({ request }) => {
    const resp = await request.get('/api/health');
    expect(resp.ok()).toBeTruthy();
  });
});

test.describe('Smoke: API reachability', () => {
  const ENDPOINTS = ['/api/workflows', '/api/runs', '/api/approvals', '/api/agents', '/api/marketplace/listings'];
  for (const ep of ENDPOINTS) {
    test(`GET ${ep} reachable`, async ({ request }) => {
      const resp = await request.get(ep);
      expect(resp.status()).toBeLessThan(500);
    });
  }
});
