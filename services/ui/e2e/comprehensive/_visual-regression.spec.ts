import { test as base, expect } from '@playwright/test';

/**
 * Stage 5 — Visual Regression: Full matrix baseline + comparison.
 * 27 routes × 3 tenants × 2 themes × 4 viewports = 648 screenshots.
 *
 * Baselines stored in e2e/screenshots/baseline-comprehensive/{slug}-{tenant}-{theme}-{viewport}.png.
 * Run with project `visual-regression` which sets snapshotPathTemplate.
 * - Create baselines: npx playwright test --project=visual-regression --update-snapshots
 * - Check regression: npx playwright test --project=visual-regression
 * - Threshold: 1% pixel diff (maxDiffPixelRatio: 0.01)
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

const MARKETPLACE_ROUTES = [
  { slug: 'marketplace', path: '/marketplace' },
  { slug: 'marketplace-detail', path: '/marketplace/sample-listing' },
  { slug: 'marketplace-publisher', path: '/marketplace/publisher' },
  { slug: 'marketplace-installs', path: '/marketplace/installs' },
] as const;

const ONBOARDING_ROUTES = [
  { slug: 'onboarding', path: '/onboarding' },
  { slug: 'onboarding-review', path: '/onboarding/review' },
] as const;

const ADMIN_ROUTES = [
  { slug: 'admin-users', path: '/admin/users' },
  { slug: 'admin-runners', path: '/admin/runners' },
  { slug: 'admin-policies', path: '/admin/policies' },
  { slug: 'admin-departments', path: '/admin/departments' },
  { slug: 'admin-domain-packs', path: '/admin/domain-packs' },
] as const;

const DIAGNOSTIC_ROUTES = [
  { slug: 'diagnostic', path: '/diagnostic' },
] as const;

// All finance.lead routes
const FINANCE_ROUTES = [
  ...CORE_ROUTES,
  ...BUILDER_ROUTES,
  ...TEAMS_ROUTES,
  ...MARKETPLACE_ROUTES,
  ...ONBOARDING_ROUTES,
];

// All admin.platform routes
const ADMIN_ALL_ROUTES = [...ADMIN_ROUTES, ...DIAGNOSTIC_ROUTES];

async function navigateStable(page: any, routePath: string) {
  for (let attempt = 0; attempt < 2; attempt++) {
    try {
      await page.goto(routePath, { waitUntil: 'domcontentloaded', timeout: 15_000 });
      break;
    } catch (e) {
      if (attempt === 1) throw e;
      await page.waitForTimeout(1000);
    }
  }
  await page.waitForLoadState('domcontentloaded');
  await page.addStyleTag({ content: DISABLE_ANIMATIONS_CSS });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(500);
}

function defineRegressionSuite(
  routes: ReadonlyArray<{ slug: string; path: string }>,
  groupName: string,
  storageState: string | { cookies: never[]; origins: never[] },
) {
  base.describe(`Visual Regression — ${groupName}`, () => {
    base.use({ storageState: storageState as any });

    for (const tenant of TENANTS) {
      for (const theme of THEMES) {
        for (const viewport of VIEWPORTS) {
          base.describe(`${tenant}/${theme}/${viewport.name}`, () => {
            base.beforeEach(async ({ page }) => {
              await page.setViewportSize({ width: viewport.width, height: viewport.height });
              await page.addInitScript(
                ([t, th]: [string, string]) => {
                  localStorage.setItem('aops.tenant', t);
                  localStorage.setItem('aops.theme', th);
                },
                [tenant, theme] as [string, string],
              );
            });

            for (const route of routes) {
              base(`${route.slug}`, async ({ page }) => {
                await navigateStable(page, route.path);
                // Pages with dynamic content (relative timestamps, growing lists)
                // use viewport-only capture + content mask to avoid flake
                const isDynamic = ['audit', 'runs-audit', 'builder'].includes(route.slug);
                const mask: any[] = [];
                if (route.slug === 'audit' || route.slug === 'runs-audit') {
                  // Mask the entire event list — content changes between runs
                  mask.push(page.locator('[role="list"]'));
                  mask.push(page.locator('time'));
                } else if (route.slug === 'builder') {
                  mask.push(page.locator('time'));
                }
                await expect(page).toHaveScreenshot(
                  `${route.slug}-${tenant}-${theme}-${viewport.name}.png`,
                  { maxDiffPixelRatio: 0.01, fullPage: !isDynamic, mask },
                );
              });
            }
          });
        }
      }
    }
  });
}

// ─── Public (no auth) ────────────────────────────────────────────────────────
defineRegressionSuite(PUBLIC_ROUTES, 'Public', { cookies: [], origins: [] } as any);

// ─── Authenticated (finance.lead) ────────────────────────────────────────────
defineRegressionSuite(FINANCE_ROUTES, 'Authenticated (finance.lead)', 'e2e/.auth/finance.lead.json');

// ─── Admin (admin.platform) ──────────────────────────────────────────────────
defineRegressionSuite(ADMIN_ALL_ROUTES, 'Admin (admin.platform)', 'e2e/.auth/admin.platform.json');
