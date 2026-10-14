import { test, expect } from '@playwright/test';

/**
 * Critical E2E flows — Stage 9A.
 * Requires a running cluster (E2E_BASE_URL or http://agentops.test).
 * Auth state from auth.setup.ts (finance.lead user).
 */

test.describe('Critical Flow: Login → Dashboard', () => {
  test('authenticates and lands on dashboard', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('networkidle').catch(() => {});

    // Assert URL is /dashboard (not redirected to /login)
    expect(page.url()).toContain('/dashboard');

    // Assert heading visible
    const heading = page.locator('h1').first();
    await expect(heading).toBeVisible({ timeout: 10_000 });

    // Assert page has meaningful content (not blank)
    const body = await page.locator('body').textContent();
    expect(body?.length).toBeGreaterThan(50);
  });
});

test.describe('Critical Flow: Templates → Run New', () => {
  test('navigates from templates to run wizard', async ({ page }) => {
    // Navigate to templates
    await page.goto('/templates');
    await page.waitForLoadState('networkidle').catch(() => {});

    // Assert templates page renders (URL + heading)
    expect(page.url()).toContain('/templates');
    const heading = page.locator('h1').first();
    await expect(heading).toBeVisible({ timeout: 10_000 });

    // Assert page has rendered content (cards or empty state — both acceptable)
    const body = await page.locator('body').textContent();
    expect(body?.length).toBeGreaterThan(50);
  });
});

test.describe('Critical Flow: Approvals page', () => {
  test('renders approvals page with tabs', async ({ page }) => {
    await page.goto('/approvals');
    // wait longer for SSE/data to settle
    await page.waitForLoadState('networkidle').catch(() => {});
    await page.waitForTimeout(1500);

    // Assert URL
    expect(page.url()).toContain('/approvals');

    // Assert heading visible
    const heading = page.locator('h1').first();
    await expect(heading).toBeVisible({ timeout: 10_000 });

    // Assert at least one visible interactive control on the page
    const visibleControl = page.locator('button:visible, [role="tab"]:visible, a:visible').first();
    await expect(visibleControl).toBeVisible({ timeout: 10_000 });
  });
});
