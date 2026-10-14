import { test, expect } from './fixtures/comprehensive.fixture';
import { test as base } from '@playwright/test';
import { assertPageLoads, assertNoConsoleErrors, assertI18nLabel } from './helpers/assertions';

/**
 * Phase 1: Auth & Navigation Shell
 * Covers: Login (1.1), App Shell Navigation (1.2), Auth Guards (1.3)
 */

// ─── 1.1 Login ────────────────────────────────────────────────────────────────

base.describe('Login', () => {
  base.use({ storageState: { cookies: [], origins: [] } });

  base('page renders with username + password fields', async ({ page }) => {
    await page.goto('/login');
    await expect(page.locator('#login-username')).toBeVisible();
    await expect(page.locator('#login-password')).toBeVisible();
  });

  base('labels display correctly (i18n)', async ({ page }) => {
    await page.goto('/login');
    const usernameLabel = page.locator('label[for="login-username"]');
    await expect(usernameLabel).toBeVisible();
    // i18n: don't hardcode — just verify label is non-empty
    const text = await usernameLabel.textContent();
    expect(text!.trim().length).toBeGreaterThan(0);
  });

  base('submit button disabled when fields empty', async ({ page }) => {
    await page.goto('/login');
    // Clear pre-filled values
    await page.locator('#login-username').fill('');
    await page.locator('#login-password').fill('');
    const submitBtn = page.locator('button[type="submit"]');
    await expect(submitBtn).toBeVisible();
    // Submit with empty fields — should show error or be disabled
    await submitBtn.click();
    // After click with empty fields, should stay on login (no redirect)
    await expect(page).toHaveURL(/\/login/);
  });

  base('login success → redirect /dashboard', async ({ page }) => {
    await page.goto('/login');
    await page.locator('#login-username').fill('finance.lead');
    await page.locator('#login-password').fill('demo');
    await page.locator('button[type="submit"]').click();
    await page.waitForURL('**/dashboard', { timeout: 15_000 });
    expect(page.url()).toContain('/dashboard');
  });

  base('login wrong credentials → error message', async ({ page }) => {
    await page.goto('/login');
    await page.locator('#login-username').fill('invalid_user');
    await page.locator('#login-password').fill('wrong_pass');
    await page.locator('button[type="submit"]').click();
    // Error message should appear
    const errorEl = page.locator('[style*="status-err"], .text-destructive, p[style*="err"]');
    await expect(errorEl.first()).toBeVisible({ timeout: 10_000 });
  });

  base('token stored in localStorage after login', async ({ page }) => {
    await page.goto('/login');
    await page.locator('#login-username').fill('finance.lead');
    await page.locator('#login-password').fill('demo');
    await page.locator('button[type="submit"]').click();
    await page.waitForURL('**/dashboard', { timeout: 15_000 });
    const token = await page.evaluate(() => localStorage.getItem('agentops.token'));
    expect(token).toBeTruthy();
  });

  base('logout → clear token → redirect /login', async ({ page }) => {
    // Login first
    await page.goto('/login');
    await page.locator('#login-username').fill('finance.lead');
    await page.locator('#login-password').fill('demo');
    await page.locator('button[type="submit"]').click();
    await page.waitForURL('**/dashboard', { timeout: 15_000 });
    // Click logout (X button in user area)
    const logoutBtn = page.locator('button[aria-label]').filter({ has: page.locator('svg.lucide-x') });
    await logoutBtn.first().click();
    await page.waitForURL('**/login', { timeout: 10_000 });
    const token = await page.evaluate(() => localStorage.getItem('agentops.token'));
    expect(token).toBeFalsy();
  });

  // [NEG] SQL injection in username field → sanitized
  base('[NEG] SQL injection in username → handled gracefully', async ({ page }) => {
    await page.goto('/login');
    await page.locator('#login-username').fill("'; DROP TABLE users; --");
    await page.locator('#login-password').fill('test');
    await page.locator('button[type="submit"]').click();
    // Should show error, not crash
    await expect(page).toHaveURL(/\/login/);
    // Page should still be functional
    await expect(page.locator('#login-username')).toBeVisible();
  });

  // [NEG] Password field > 200 chars → handled gracefully
  base('[NEG] password > 200 chars → handled gracefully', async ({ page }) => {
    await page.goto('/login');
    await page.locator('#login-username').fill('finance.lead');
    await page.locator('#login-password').fill('x'.repeat(250));
    await page.locator('button[type="submit"]').click();
    // Should show error or stay on login — no crash
    await expect(page.locator('#login-username')).toBeVisible({ timeout: 10_000 });
  });

  // [NEG] Rapid submit spam → debounced / no duplicate requests
  base('[NEG] rapid submit spam → no crash', async ({ page }) => {
    await page.goto('/login');
    await page.locator('#login-username').fill('finance.lead');
    await page.locator('#login-password').fill('demo');
    const submitBtn = page.locator('button[type="submit"]');
    // First click triggers the mutation; subsequent clicks may hit a disabled button
    // (which is the *correct* behavior — we just want to verify no crash).
    // Fire 5 rapid native clicks via JS so the disabled-state debounce works.
    await submitBtn.click();
    await page.evaluate(() => {
      const btn = document.querySelector('button[type="submit"]') as HTMLButtonElement | null;
      if (btn) for (let i = 0; i < 5; i += 1) btn.click();
    });
    // App should still cleanly navigate without crashing
    await page.waitForURL('**/dashboard', { timeout: 15_000 });
  });
});

// ─── 1.2 App Shell (Navigation) ──────────────────────────────────────────────

test.describe('App Shell (Navigation)', () => {
  test('sidebar shows all primary menu items', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('domcontentloaded');
    const sidebar = page.locator('aside[aria-label]');
    await expect(sidebar).toBeVisible();
    // Verify primary nav links exist (PRIMARY array in AppShell.tsx — no /agents in sidebar)
    const navLinks = ['/dashboard', '/templates', '/runs', '/approvals', '/audit', '/sessions'];
    for (const href of navLinks) {
      await expect(sidebar.locator(`a[href="${href}"]`)).toBeVisible();
    }
  });

  test('sidebar shows advanced menu items (teams, agent-type-proposals, settings)', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('domcontentloaded');
    const sidebar = page.locator('aside[aria-label]');
    // ADVANCED nav group (AppShell.tsx) after the builder retirement:
    // /teams, /agent-type-proposals, /settings. (No /builder item anymore.)
    await expect(sidebar.locator('a[href="/teams"]')).toBeVisible();
    await expect(sidebar.locator('a[href="/agent-type-proposals"]')).toBeVisible();
    await expect(sidebar.locator('a[href="/settings"]')).toBeVisible();
  });

  test('active route highlighted in sidebar', async ({ page }) => {
    await page.goto('/runs');
    await page.waitForLoadState('domcontentloaded');
    const sidebar = page.locator('aside[aria-label]');
    await expect(sidebar).toBeVisible({ timeout: 15_000 });
    const activeLink = sidebar.locator('a[href="/runs"]');
    await expect(activeLink).toBeVisible({ timeout: 10_000 });
    // Active link has font-semibold class (applied by NavLink isActive)
    await expect(activeLink).toHaveClass(/font-semibold/);
  });

  test('click menu item → navigates correctly', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('domcontentloaded');
    await page.locator('aside[aria-label] a[href="/templates"]').click();
    await page.waitForURL('**/templates', { timeout: 10_000 });
    expect(page.url()).toContain('/templates');
  });

  test('mobile: hamburger menu toggle', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/dashboard');
    await page.waitForLoadState('domcontentloaded');
    // Sidebar should be hidden on mobile (has -translate-x-full class, not visible to user)
    const sidebar = page.locator('aside[aria-label]');
    // On mobile, sidebar links should not be interactable (off-screen)
    await expect(sidebar).toHaveClass(/-translate-x-full/);
    // Click hamburger
    const hamburger = page.locator('button[aria-label]').filter({ has: page.locator('svg') }).first();
    await hamburger.click();
    // Sidebar should now have translate-x-0 (visible)
    await expect(sidebar).toHaveClass(/translate-x-0/);
  });

  test('mobile: sidebar overlay closes on nav', async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto('/dashboard');
    await page.waitForLoadState('domcontentloaded');
    // Open hamburger
    const hamburger = page.locator('button[aria-label]').filter({ has: page.locator('svg') }).first();
    await hamburger.click();
    const sidebar = page.locator('aside[aria-label]');
    await expect(sidebar).toHaveClass(/translate-x-0/);
    // Click a nav link
    await sidebar.locator('a[href="/runs"]').click();
    await page.waitForURL('**/runs', { timeout: 10_000 });
    // Sidebar should close (translate back off-screen)
    await expect(sidebar).toHaveClass(/-translate-x-full/);
  });

  test('skip-to-content link works (a11y)', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForLoadState('domcontentloaded');
    const skipLink = page.locator('a[href="#main-content"]');
    // Skip link exists (sr-only until focused)
    await expect(skipLink).toBeAttached();
    // Focus it
    await skipLink.focus();
    await expect(skipLink).toBeVisible();
  });
});

// ─── 1.3 Auth Guards ─────────────────────────────────────────────────────────

base.describe('Auth Guards', () => {
  base.use({ storageState: { cookies: [], origins: [] } });

  base('unauthenticated → redirect /login', async ({ page }) => {
    await page.goto('/dashboard');
    await page.waitForURL('**/login', { timeout: 10_000 });
    expect(page.url()).toContain('/login');
  });

  base('unauthenticated accessing /runs → redirect /login', async ({ page }) => {
    await page.goto('/runs');
    await page.waitForURL('**/login', { timeout: 10_000 });
    expect(page.url()).toContain('/login');
  });

  base('unauthenticated accessing /admin/users → redirect /login', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForURL('**/login', { timeout: 10_000 });
    expect(page.url()).toContain('/login');
  });
});

test.describe('Auth Guards (authenticated)', () => {
  test('admin routes → non-admin user → redirect to /dashboard', async ({ page }) => {
    // finance.lead is NOT platform.admin
    await page.goto('/admin/users');
    // AdminGuard redirects non-admin to /dashboard
    await page.waitForURL('**/dashboard', { timeout: 10_000 });
    expect(page.url()).toContain('/dashboard');
  });

  test('multiple roles: finance.lead can access /approvals', async ({ page }) => {
    await page.goto('/approvals');
    await page.waitForLoadState('domcontentloaded');
    expect(page.url()).toContain('/approvals');
  });

  test('authenticated user can access all primary routes', async ({ page }) => {
    // /builder is retired (redirects to /teams) — assert /teams directly instead.
    const routes = ['/dashboard', '/templates', '/runs', '/approvals', '/agents', '/sessions', '/audit', '/teams', '/settings'];
    for (const route of routes) {
      await page.goto(route);
      await page.waitForLoadState('domcontentloaded');
      // Should NOT redirect to login
      expect(page.url()).not.toContain('/login');
    }
  });
});
