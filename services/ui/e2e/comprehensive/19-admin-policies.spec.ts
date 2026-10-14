import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.3: Admin Policies (/admin/policies)
 * Covers: policy form, save, validation.
 * Admin endpoints mocked via page.route.
 */

const MOCK_POLICY = {
  id: 'pol-1',
  auto_approve_below: 5000000,
  escalation_threshold: 50000000,
  max_approvers: 3,
};

test.describe('Admin Policies /admin/policies', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  test.beforeEach(async ({ page }) => {
    await page.route('**/api/admin/policies', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([MOCK_POLICY]) });
      } else if (route.request().method() === 'POST') {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_POLICY) });
      } else {
        route.continue();
      }
    });
  });

  test('page renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/admin/policies');
    checkErrors();
  });

  test('policy form renders with threshold fields', async ({ page }) => {
    await page.goto('/admin/policies');
    await page.waitForLoadState('domcontentloaded');
    const autoApprove = page.locator('#auto-approve');
    await expect(autoApprove).toBeVisible({ timeout: 10_000 });
    const escalation = page.locator('#escalation');
    await expect(escalation).toBeVisible();
    const maxApprovers = page.locator('#max-approvers');
    await expect(maxApprovers).toBeVisible();
  });

  test('form pre-fills with existing policy values', async ({ page }) => {
    await page.goto('/admin/policies');
    await page.waitForLoadState('domcontentloaded');
    const autoApprove = page.locator('#auto-approve');
    await expect(autoApprove).toBeVisible({ timeout: 10_000 });
    // Wait for value to be populated from query
    await expect(autoApprove).toHaveValue('5000000', { timeout: 5_000 });
  });

  test('save button triggers POST API and shows toast', async ({ page }) => {
    let postCalled = false;
    await page.route('**/api/admin/policies', (route) => {
      if (route.request().method() === 'POST') {
        postCalled = true;
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_POLICY) });
      } else {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([MOCK_POLICY]) });
      }
    });
    await page.goto('/admin/policies');
    await page.waitForLoadState('domcontentloaded');
    const autoApprove = page.locator('#auto-approve');
    await expect(autoApprove).toBeVisible({ timeout: 10_000 });
    await autoApprove.fill('10000000');
    const saveBtn = page.locator('button[type="submit"]');
    await expect(saveBtn).toBeVisible();
    await saveBtn.click();
    expect(postCalled).toBe(true);
    // Toast success
    await expect(page.locator('[data-sonner-toast]').first()).toBeVisible({ timeout: 5_000 });
  });

  test('edit escalation threshold value', async ({ page }) => {
    await page.goto('/admin/policies');
    await page.waitForLoadState('domcontentloaded');
    const escalation = page.locator('#escalation');
    await expect(escalation).toBeVisible({ timeout: 10_000 });
    await escalation.fill('100000000');
    await expect(escalation).toHaveValue('100000000');
  });

  test('page header and breadcrumb render', async ({ page }) => {
    await page.goto('/admin/policies');
    await page.waitForLoadState('domcontentloaded');
    const heading = page.locator('h1');
    await expect(heading).toBeVisible({ timeout: 10_000 });
    const breadcrumb = page.locator('nav[aria-label*="breadcrumb"], nav[aria-label*="Breadcrumb"], [class*="breadcrumb"]');
    await expect(breadcrumb.first()).toBeVisible();
  });

  test('[NEG] API error shows error state', async ({ page }) => {
    await page.route('**/api/admin/policies', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"fail"}' }),
    );
    await page.goto('/admin/policies');
    await page.waitForLoadState('domcontentloaded');
    const errorState = page.locator('text=/error|lỗi|thử lại/i');
    await expect(errorState.first()).toBeVisible({ timeout: 10_000 });
  });

  test('[NEG] save with empty fields still submits (number inputs default to 0)', async ({ page }) => {
    let postBody: any = null;
    await page.route('**/api/admin/policies', (route) => {
      if (route.request().method() === 'POST') {
        postBody = route.request().postDataJSON();
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_POLICY) });
      } else {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify([MOCK_POLICY]) });
      }
    });
    await page.goto('/admin/policies');
    await page.waitForLoadState('domcontentloaded');
    const autoApprove = page.locator('#auto-approve');
    await expect(autoApprove).toBeVisible({ timeout: 10_000 });
    await autoApprove.fill('');
    const saveBtn = page.locator('button[type="submit"]');
    await saveBtn.click();
    // Form submits with NaN or 0 — API still called
    expect(postBody).not.toBeNull();
  });
});
