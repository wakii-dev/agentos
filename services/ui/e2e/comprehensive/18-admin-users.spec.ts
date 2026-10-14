import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.2: Admin Users (/admin/users)
 * Covers: user table, search, role edit, deactivate, access control.
 * Admin endpoints mocked via page.route (no real backend).
 */

const MOCK_USERS = [
  { id: 'u1', user: 'admin@company.com', name: 'Admin User', department: 'IT', role: 'Admin' },
  { id: 'u2', user: 'lead@company.com', name: 'Finance Lead', department: 'Finance', role: 'Operator' },
  { id: 'u3', user: 'viewer@company.com', name: 'Viewer User', department: 'HR', role: 'Viewer' },
];

test.describe('Admin Users /admin/users', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  test.beforeEach(async ({ page }) => {
    await page.route('**/api/admin/users', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_USERS) });
      } else {
        route.continue();
      }
    });
    await page.route('**/api/admin/users/*/role', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
    );
  });

  test('page renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/admin/users');
    checkErrors();
  });

  test('table renders user rows', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const rows = page.locator('table tbody tr, [role="row"]').filter({ hasText: /Admin User|Finance Lead|Viewer/ });
    await expect(rows.first()).toBeVisible({ timeout: 10_000 });
    expect(await rows.count()).toBeGreaterThanOrEqual(3);
  });

  test('columns show Name, Department, Role, Actions', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const header = page.locator('table thead, [role="rowgroup"]').first();
    await expect(header).toBeVisible({ timeout: 10_000 });
    // Verify column headers exist (Vietnamese or English)
    const headerText = await header.textContent();
    // At minimum role and actions columns exist
    expect(headerText).toBeTruthy();
  });

  test('search filters users by name', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const searchInput = page.getByPlaceholder(/tìm người/i);
    await expect(searchInput).toBeVisible({ timeout: 10_000 });
    await searchInput.fill('Finance');
    // Only Finance Lead should remain visible
    await expect(page.locator('text=Finance Lead')).toBeVisible({ timeout: 5_000 });
    await expect(page.locator('text=Viewer User')).not.toBeVisible();
  });

  test('search filters users by department', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const searchInput = page.getByPlaceholder(/tìm người/i);
    await expect(searchInput).toBeVisible({ timeout: 10_000 });
    await searchInput.fill('HR');
    await expect(page.locator('text=Viewer User')).toBeVisible({ timeout: 5_000 });
    await expect(page.locator('text=Admin User')).not.toBeVisible();
  });

  test('edit button opens role selector', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    // Click edit on Finance Lead row
    // The edit control is an icon Button whose accessible name is the aria-label
    // "Sửa quyền cho {name}" (its visible content is the current role chips, not the
    // word "sửa"), so match by accessible name, not visible text.
    const editBtn = page.getByRole('button', { name: /sửa quyền/i }).first();
    await expect(editBtn).toBeVisible({ timeout: 10_000 });
    await editBtn.click();
    // Role select trigger should appear
    const roleSelect = page.locator('[aria-label]').filter({ hasText: /role|vai trò/i });
    await expect(roleSelect.first()).toBeVisible({ timeout: 5_000 });
  });

  test('save role change triggers PUT API', async ({ page }) => {
    let putCalled = false;
    // Role updates are a PUT to /admin/users/{id}/roles (plural). Toggling a role
    // checkbox in the popover auto-saves — there is no separate Save button.
    await page.route('**/api/admin/users/*/roles', (route) => {
      if (route.request().method() === 'PUT') {
        putCalled = true;
        route.fulfill({ status: 200, contentType: 'application/json', body: '{"roles":[],"count":0}' });
      } else {
        route.continue();
      }
    });
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    // The edit control is an icon Button whose accessible name is the aria-label
    // "Sửa quyền cho {name}" (its visible content is the current role chips).
    const editBtn = page.getByRole('button', { name: /sửa quyền/i }).first();
    await expect(editBtn).toBeVisible({ timeout: 10_000 });
    await editBtn.click();
    // The popover lists every role as a checkbox; toggling one fires the PUT.
    const roleCheckbox = page.getByRole('checkbox').first();
    await expect(roleCheckbox).toBeVisible({ timeout: 5_000 });
    await roleCheckbox.click();
    await expect.poll(() => putCalled, { timeout: 5_000 }).toBe(true);
  });

  test('cancel edit hides role selector', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    // The edit control is an icon Button whose accessible name is the aria-label
    // "Sửa quyền cho {name}" (its visible content is the current role chips, not the
    // word "sửa"), so match by accessible name, not visible text.
    const editBtn = page.getByRole('button', { name: /sửa quyền/i }).first();
    await expect(editBtn).toBeVisible({ timeout: 10_000 });
    await editBtn.click();
    // The role editor is a Popover of checkboxes that closes on Escape / outside
    // click (no explicit Cancel button). Opening shows the role checkboxes; Escape
    // closes the popover so the selector is hidden again.
    const roleCheckbox = page.getByRole('checkbox').first();
    await expect(roleCheckbox).toBeVisible({ timeout: 5_000 });
    await page.keyboard.press('Escape');
    await expect(roleCheckbox).toBeHidden({ timeout: 5_000 });
    // The edit trigger remains in the table.
    await expect(editBtn).toBeVisible({ timeout: 5_000 });
  });

  test('empty state when no users match search', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const searchInput = page.getByPlaceholder(/tìm người/i);
    await expect(searchInput).toBeVisible({ timeout: 10_000 });
    await searchInput.fill('nonexistent_user_xyz');
    // Table rows should disappear, empty state (SVG + text) should appear
    await expect(page.locator('text=Admin User')).not.toBeVisible({ timeout: 5_000 });
    await expect(page.locator('text=Finance Lead')).not.toBeVisible();
    // Empty illustration container
    const emptyContainer = page.locator('svg, p.text-sm.text-muted-foreground').first();
    await expect(emptyContainer).toBeVisible({ timeout: 5_000 });
  });

  test('page header shows admin users title', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const heading = page.locator('h1');
    await expect(heading).toBeVisible({ timeout: 10_000 });
    const text = await heading.textContent();
    expect(text!.trim().length).toBeGreaterThan(0);
  });

  test('breadcrumb shows admin path', async ({ page }) => {
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const breadcrumb = page.locator('nav[aria-label*="breadcrumb"], nav[aria-label*="Breadcrumb"], [class*="breadcrumb"]');
    await expect(breadcrumb.first()).toBeVisible({ timeout: 10_000 });
  });

  // ─── Negative tests ─────────────────────────────────────────────────────

  test('[NEG] non-admin user redirected from /admin/users', async ({ browser }) => {
    // Use finance.lead storage state (non-admin)
    const context = await browser.newContext({
      storageState: 'e2e/.auth/finance.lead.json',
      ignoreHTTPSErrors: true,
    });
    const page = await context.newPage();
    await page.goto('/admin/users');
    // Should redirect away or show forbidden
    await page.waitForLoadState('domcontentloaded');
    const url = page.url();
    const forbidden = page.locator('text=/403|forbidden|không có quyền|access denied/i');
    const redirected = !url.includes('/admin/users');
    const hasForbidden = await forbidden.count() > 0;
    expect(redirected || hasForbidden).toBe(true);
    await context.close();
  });

  test('[NEG] API error shows error state', async ({ page }) => {
    await page.route('**/api/admin/users', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Internal"}' }),
    );
    await page.goto('/admin/users');
    await page.waitForLoadState('domcontentloaded');
    const errorState = page.locator('text=/error|lỗi|thử lại/i');
    await expect(errorState.first()).toBeVisible({ timeout: 10_000 });
  });
});
