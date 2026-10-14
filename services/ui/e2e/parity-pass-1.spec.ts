import { test, expect, request, type APIRequestContext, type Page } from '@playwright/test';
import { readFileSync } from 'node:fs';

/**
 * F1 — UI Parity Pass-1 visual re-audit (plan §9 Phase E / §14 #13).
 *
 * Full-page screenshot of every audited route. First run writes the
 * post-Pass-1 baseline under e2e/screenshots/baseline-post-pass-1/; later runs
 * gate at ≥95% pixel match (see playwright.config.ts).
 *
 * The 8 static routes + 3 id-bound routes (run-detail / run-new / builder)
 * mirror the 11 prototype-mapped pages in scripts/check-prototype-coverage.mjs.
 */
const BASE_URL = process.env.E2E_BASE_URL || 'http://agentops.test';

const STATIC_PAGES = [
  { name: 'login', path: '/login' },
  { name: 'dashboard', path: '/dashboard' },
  { name: 'templates', path: '/templates' },
  { name: 'runs', path: '/runs' },
  { name: 'approvals', path: '/approvals' },
  { name: 'sessions', path: '/sessions' },
  { name: 'settings', path: '/settings' },
  { name: 'audit', path: '/audit' },
] as const;

function tokenFromState(): string {
  try {
    const raw = JSON.parse(readFileSync('e2e/.auth/state.json', 'utf8'));
    const ls: Array<{ name: string; value: string }> = raw.origins?.[0]?.localStorage ?? [];
    return ls.find((e) => e.name === 'agentops.token')?.value ?? '';
  } catch {
    return '';
  }
}

function firstId(payload: unknown): string | null {
  const obj = (payload ?? {}) as Record<string, unknown>;
  const arr = Array.isArray(payload)
    ? payload
    : (obj.items ?? obj.runs ?? obj.workflows ?? obj.data ?? []);
  const first = (arr as Array<Record<string, unknown>>)[0];
  if (!first) return null;
  return (first.id ?? first.run_id ?? first.workflow_id ?? first.template_id ?? null) as
    | string
    | null;
}

let runId: string | null = null;
let templateId: string | null = null;

test.beforeAll(async () => {
  const token = tokenFromState();
  const ctx: APIRequestContext = await request.newContext({
    baseURL: BASE_URL,
    ignoreHTTPSErrors: true,
    extraHTTPHeaders: token ? { Authorization: `Bearer ${token}` } : {},
  });
  const runsRes = await ctx.get('/api/runs');
  if (runsRes.ok()) runId = firstId(await runsRes.json());
  const wfRes = await ctx.get('/api/workflows');
  if (wfRes.ok()) templateId = firstId(await wfRes.json());
  await ctx.dispose();
});

async function settle(page: Page): Promise<void> {
  await page.waitForLoadState('networkidle').catch(() => {});
  // Let late async content (charts, lists, DAG) paint before the snapshot.
  await page.waitForTimeout(800);
}

test.describe('UI Parity Pass-1 — visual re-audit', () => {
  for (const { name, path } of STATIC_PAGES) {
    test(`screenshot: ${name}`, async ({ page }) => {
      await page.goto(path);
      await settle(page);
      await expect(page).toHaveScreenshot(`${name}.png`, { fullPage: true });
    });
  }

  test('screenshot: run-detail', async ({ page }) => {
    test.skip(!runId, 'no runs available — cannot audit run-detail');
    await page.goto(`/runs/${runId}`);
    await settle(page);
    await expect(page).toHaveScreenshot('run-detail.png', { fullPage: true });
  });

  test('screenshot: run-new', async ({ page }) => {
    test.skip(!templateId, 'no workflows available — cannot audit run-new');
    await page.goto(`/templates/${templateId}/run`);
    await settle(page);
    await expect(page).toHaveScreenshot('run-new.png', { fullPage: true });
  });

  test('screenshot: builder', async ({ page }) => {
    test.skip(!templateId, 'no workflows available — cannot audit builder');
    await page.goto(`/builder/${templateId}`);
    await settle(page);
    await expect(page).toHaveScreenshot('builder.png', { fullPage: true });
  });
});
