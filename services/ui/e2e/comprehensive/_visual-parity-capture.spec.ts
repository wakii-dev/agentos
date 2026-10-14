import { test as base, type Page } from '@playwright/test';
import * as path from 'path';
import * as fs from 'fs';
import { fileURLToPath } from 'url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

/**
 * Stage 0 — Visual Parity Capture Matrix
 * 27 routes × 3 tenants × 2 themes × 4 viewports = 648 screenshots.
 * Capture-only (no comparison). Tagged @parity-capture.
 */

const DISABLE_ANIMATIONS_CSS = `
  *, *::before, *::after {
    animation-duration: 0s !important;
    animation-delay: 0s !important;
    transition-duration: 0s !important;
    transition-delay: 0s !important;
    scroll-behavior: auto !important;
  }
`;

const TENANTS = ['frt', 'fptshop', 'longchau'] as const;
const THEMES = ['light', 'dark'] as const;
const VIEWPORTS = [
  { name: 'mobile', width: 320, height: 568 },
  { name: 'tablet', width: 768, height: 1024 },
  { name: 'desktop', width: 1280, height: 800 },
  { name: 'wide', width: 1920, height: 1080 },
] as const;

// Routes grouped by auth requirement
const PUBLIC_ROUTES = [
  { slug: 'login', path: '/login' },
] as const;

const CORE_ROUTES = [
  { slug: 'dashboard', path: '/dashboard' },
  { slug: 'templates', path: '/templates' },
  { slug: 'templates-run', path: '/templates/bank.reconciliation.v1/run' },
  { slug: 'agents', path: '/agents' },
  { slug: 'runs', path: '/runs' },
  { slug: 'runs-detail', path: '/runs/run_4beb967df2d14c55' },
  { slug: 'runs-audit', path: '/runs/run_4beb967df2d14c55/audit' },
  { slug: 'audit', path: '/audit' },
  { slug: 'approvals', path: '/approvals' },
  { slug: 'sessions', path: '/sessions' },
  { slug: 'settings', path: '/settings' },
] as const;

const BUILDER_ROUTES = [
  { slug: 'builder', path: '/builder' },
  { slug: 'builder-canvas', path: '/builder/bank.reconciliation.v1' },
] as const;

const TEAMS_ROUTES = [
  { slug: 'teams-new', path: '/teams/new' },
] as const;

const ADMIN_ROUTES = [
  { slug: 'admin-users', path: '/admin/users' },
  { slug: 'admin-runners', path: '/admin/runners' },
  { slug: 'admin-policies', path: '/admin/policies' },
  { slug: 'admin-departments', path: '/admin/departments' },
] as const;

const CAPTURES_DIR = path.resolve(__dirname, '../../../../tmp/visual-audit-2026-05-25/captures');

async function captureRoute(
  page: Page,
  routePath: string,
  slug: string,
  tenant: string,
  theme: string,
  viewport: typeof VIEWPORTS[number],
) {
  const dir = path.join(CAPTURES_DIR, viewport.name, `${tenant}-${theme}`);
  fs.mkdirSync(dir, { recursive: true });
  const filePath = path.join(dir, `${slug}.png`);

  await page.setViewportSize({ width: viewport.width, height: viewport.height });

  // Navigate with retry
  let navigated = false;
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      const resp = await page.goto(routePath, { waitUntil: 'domcontentloaded', timeout: 15_000 });
      if (resp && resp.status() === 404) {
        console.log(`[SKIP-404] ${slug} at ${routePath} (tenant=${tenant}, theme=${theme}, vp=${viewport.name})`);
        return;
      }
      navigated = true;
      break;
    } catch (e) {
      if (attempt === 1) throw e;
      await page.waitForTimeout(1000);
    }
  }
  if (!navigated) return;

  await page.waitForLoadState('networkidle', { timeout: 10_000 }).catch(() => {});
  await page.addStyleTag({ content: DISABLE_ANIMATIONS_CSS });
  await page.waitForTimeout(500);

  await page.screenshot({ path: filePath, fullPage: true });
}

function defineCaptureSuite(
  routes: ReadonlyArray<{ slug: string; path: string }>,
  groupName: string,
  storageState: string | { cookies: never[]; origins: never[] },
) {
  base.describe(`@parity-capture ${groupName}`, () => {
    base.use({ storageState: storageState as any });

    for (const route of routes) {
      for (const tenant of TENANTS) {
        for (const theme of THEMES) {
          for (const viewport of VIEWPORTS) {
            base(
              `${route.slug} [${tenant}/${theme}/${viewport.name}]`,
              { tag: ['@parity-capture'] },
              async ({ page }) => {
                // Set tenant + theme BEFORE navigation via addInitScript
                await page.addInitScript(
                  ([t, th]: [string, string]) => {
                    localStorage.setItem('aops.tenant', t);
                    localStorage.setItem('aops.theme', th);
                  },
                  [tenant, theme] as [string, string],
                );
                await captureRoute(page, route.path, route.slug, tenant, theme, viewport);
              },
            );
          }
        }
      }
    }
  });
}

// ─── Public (no auth) ────────────────────────────────────────────────────────
defineCaptureSuite(PUBLIC_ROUTES, 'Public', { cookies: [], origins: [] } as any);

// ─── Core + Builder + Teams (finance.lead) ───────────────────────────────────
const FINANCE_ROUTES = [
  ...CORE_ROUTES,
  ...BUILDER_ROUTES,
  ...TEAMS_ROUTES,
];
defineCaptureSuite(FINANCE_ROUTES, 'Authenticated (finance.lead)', 'e2e/.auth/finance.lead.json');

// ─── Admin (admin.platform) ──────────────────────────────────────────────────
defineCaptureSuite([...ADMIN_ROUTES], 'Admin (admin.platform)', 'e2e/.auth/admin.platform.json');
