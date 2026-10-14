import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.4: Admin Departments (/admin/departments)
 * Covers: department list, create, search, validation.
 * Admin endpoints mocked via page.route.
 */

// Shape mirrors the Department SoT row (name/slug/domain) the admin page renders.
const MOCK_DEPARTMENTS = [
  { id: 'd1', name: 'Tài chính', slug: 'finance', domain: 'finance' },
  { id: 'd2', name: 'Nhân sự', slug: 'hr', domain: 'hr' },
  { id: 'd3', name: 'Công nghệ', slug: 'it', domain: 'general' },
];

test.describe('Admin Departments /admin/departments', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  test.beforeEach(async ({ page }) => {
    await page.route('**/api/admin/departments', (route) => {
      if (route.request().method() === 'GET') {
        // GET /admin/departments returns the SoT envelope { departments, count }
        // (api.adminListDepartments unwraps res.departments — a bare array yields []).
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ departments: MOCK_DEPARTMENTS, count: MOCK_DEPARTMENTS.length }),
        });
      } else if (route.request().method() === 'POST') {
        const body = route.request().postDataJSON();
        route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({ id: 'd-new', ...body }),
        });
      } else {
        route.continue();
      }
    });
  });

  test('page renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/admin/departments');
    checkErrors();
  });

  test('department table renders rows', async ({ page }) => {
    await page.goto('/admin/departments');
    await page.waitForLoadState('domcontentloaded');
    const rows = page.locator('table tbody tr, [role="row"]').filter({ hasText: /Tài chính|Nhân sự|Công nghệ/ });
    await expect(rows.first()).toBeVisible({ timeout: 10_000 });
    expect(await rows.count()).toBeGreaterThanOrEqual(3);
  });

  test('create button opens dialog form', async ({ page }) => {
    await page.goto('/admin/departments');
    await page.waitForLoadState('domcontentloaded');
    const createBtn = page.locator('button').filter({ hasText: /create|tạo/i });
    await expect(createBtn).toBeVisible({ timeout: 10_000 });
    await createBtn.click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 5_000 });
    // Form fields
    await expect(dialog.locator('input').first()).toBeVisible();
  });

  test('create department with valid data triggers POST', async ({ page }) => {
    let postCalled = false;
    await page.route('**/api/admin/departments', (route) => {
      if (route.request().method() === 'POST') {
        postCalled = true;
        route.fulfill({
          status: 201,
          contentType: 'application/json',
          body: JSON.stringify({ id: 'd-new', name: 'Test Dept', code: 'TST' }),
        });
      } else {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_DEPARTMENTS) });
      }
    });
    await page.goto('/admin/departments');
    await page.waitForLoadState('domcontentloaded');
    const createBtn = page.locator('button').filter({ hasText: /create|tạo/i });
    await createBtn.click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 5_000 });
    // Fill name and code
    const inputs = dialog.locator('input');
    await inputs.nth(0).fill('Test Department');
    await inputs.nth(1).fill('TST');
    // Submit
    const submitBtn = dialog.locator('button[type="submit"]');
    await submitBtn.click();
    expect(postCalled).toBe(true);
    // Toast
    await expect(page.locator('[data-sonner-toast]').first()).toBeVisible({ timeout: 5_000 });
  });

  test('search filters departments', async ({ page }) => {
    await page.goto('/admin/departments');
    await page.waitForLoadState('domcontentloaded');
    const searchInput = page.getByPlaceholder(/tìm phòng/i);
    await expect(searchInput).toBeVisible({ timeout: 10_000 });
    await searchInput.fill('Nhân sự');
    await expect(page.locator('text=Nhân sự')).toBeVisible({ timeout: 5_000 });
    await expect(page.locator('text=Tài chính')).not.toBeVisible();
  });

  test('[NEG] create with empty fields shows error toast', async ({ page }) => {
    await page.goto('/admin/departments');
    await page.waitForLoadState('domcontentloaded');
    const createBtn = page.locator('button').filter({ hasText: /create|tạo/i });
    await createBtn.click();
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 5_000 });
    // Submit without filling
    const submitBtn = dialog.locator('button[type="submit"]');
    await submitBtn.click();
    // HTML5 validation or toast error — form has required attribute
    // Check that dialog is still open (form didn't submit)
    await expect(dialog).toBeVisible();
  });

  test('[NEG] API error shows error state', async ({ page }) => {
    await page.route('**/api/admin/departments', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"fail"}' }),
    );
    await page.goto('/admin/departments');
    await page.waitForLoadState('domcontentloaded');
    const errorState = page.locator('text=/error|lỗi|thử lại/i');
    await expect(errorState.first()).toBeVisible({ timeout: 10_000 });
  });

  test('page header and breadcrumb render', async ({ page }) => {
    await page.goto('/admin/departments');
    await page.waitForLoadState('domcontentloaded');
    const heading = page.locator('h1');
    await expect(heading).toBeVisible({ timeout: 10_000 });
    const breadcrumb = page.locator('nav[aria-label*="breadcrumb"], nav[aria-label*="Breadcrumb"], [class*="breadcrumb"]');
    await expect(breadcrumb.first()).toBeVisible();
  });
});
