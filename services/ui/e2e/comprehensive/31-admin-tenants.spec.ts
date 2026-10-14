import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Admin Tenants (/admin/tenants)
 *
 * Tenant registry screen behind <AdminGuard>. Source component:
 *   src/pages-next/admin/Tenants.tsx
 * Network surface (src/lib/api.ts):
 *   GET  /api/admin/tenants            → { tenants: TenantMeta[], count }
 *   POST /api/admin/tenants            → create
 *   PUT  /api/admin/tenants/{slug}     → update / status toggle
 *
 * Text assertions tolerate BOTH Vietnamese and English (the UI is i18n-driven
 * and the active locale on the cluster is not guaranteed):
 *   admin.tenants.title    vi "Tenant"            en "Tenants"
 *   admin.tenants.create   vi "Thêm tenant"       en "Add tenant"
 *   admin.tenants.createNew vi "Tạo tenant"       en "Create tenant"
 *   admin.tenants.empty    vi "Chưa có tenant nào." en "No tenants yet."
 *   admin.tenants.list     vi "Danh sách tenant"  en "Tenant list"
 *   error.boundary.title   vi "Đã xảy ra lỗi khi tải trang"
 *
 * The describe block self-overrides auth to the platform admin storage state
 * because the route is gated by <AdminGuard>.
 */

const ADMIN_TENANTS_API = '**/api/admin/tenants';

/** Deterministic fixture used only by the data-shape test, mirroring the
 *  TenantMeta contract (src/types/api.ts). The live cluster is seeded, but a
 *  fresh tenant may have little/no registry data — so the row-count assertion
 *  mocks this single endpoint to stay reliable. */
const MOCK_TENANTS = {
  tenants: [
    {
      slug: 'fptshop',
      display_name: 'FPT Shop',
      sub_label: 'FRT · FPT Shop',
      logo: 'FS',
      brand_color: '#f97316',
      status: 'active',
    },
    {
      slug: 'long_chau',
      display_name: 'Long Châu',
      sub_label: 'FRT · Long Châu',
      logo: 'LC',
      brand_color: '#3b82f6',
      status: 'inactive',
    },
  ],
  count: 2,
};

test.describe('Admin Tenants /admin/tenants', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  // ─── Smoke / health ─────────────────────────────────────────────────────

  test('page renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/admin/tenants');
    // Primary landmark: PageHeader renders the title in an <h1>; the page root
    // is role="main" aria-label = admin.tenants.title.
    const heading = page.locator('h1');
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });
    const text = (await heading.first().textContent())?.trim() ?? '';
    expect(text.length).toBeGreaterThan(0);
    expect(text).toMatch(/tenant/i);
    checkErrors();
  });

  // ─── Key UI present ─────────────────────────────────────────────────────

  test('shows the key UI (table or empty state) plus the create action', async ({ page }) => {
    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');

    // The create-tenant trigger is always rendered regardless of data.
    const createBtn = page.getByTestId('tenant-create-open');
    await expect(createBtn).toBeVisible({ timeout: 15_000 });

    // The body is either the tenant table (aria-label = admin.tenants.list) OR
    // the empty-state (admin.tenants.empty). Tolerate both — a fresh cluster /
    // tenant may have no registry rows.
    const table = page.getByRole('table', { name: /danh sách tenant|tenant list/i });
    const emptyState = page
      .locator('[role="status"]')
      .filter({ hasText: /chưa có tenant|no tenants yet/i });
    await expect(table.or(emptyState).first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Error boundary absent on happy path ────────────────────────────────

  test('no error boundary fallback on load', async ({ page }) => {
    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');
    // Wait for the page to settle (create trigger always renders).
    await expect(page.getByTestId('tenant-create-open')).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0);
  });

  // ─── Screen-specific content (mocked endpoint for determinism) ──────────

  test('table renders tenant rows with slug + status columns (mocked)', async ({ page }) => {
    await page.route(ADMIN_TENANTS_API, (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(MOCK_TENANTS),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');

    // Rows are keyed by slug via data-testid="tenant-row-{slug}".
    await expect(page.getByTestId('tenant-row-fptshop')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId('tenant-row-long_chau')).toBeVisible({ timeout: 10_000 });

    // Display names rendered in the tenant column.
    await expect(page.getByText('FPT Shop', { exact: false }).first()).toBeVisible({
      timeout: 10_000,
    });
    await expect(page.getByText('Long Châu', { exact: false }).first()).toBeVisible({
      timeout: 10_000,
    });

    // Status toggles exist per row (data-testid="tenant-toggle-{slug}").
    const activeToggle = page.getByTestId('tenant-toggle-fptshop');
    const inactiveToggle = page.getByTestId('tenant-toggle-long_chau');
    await expect(activeToggle).toBeVisible({ timeout: 10_000 });
    await expect(inactiveToggle).toBeVisible({ timeout: 10_000 });
    // The active tenant's switch reflects checked state.
    await expect(activeToggle).toHaveAttribute('aria-checked', 'true', { timeout: 10_000 });
    await expect(inactiveToggle).toHaveAttribute('aria-checked', 'false', { timeout: 10_000 });
  });

  // ─── Interaction: open the create dialog ────────────────────────────────

  test('create button opens the create-tenant dialog with required fields', async ({ page }) => {
    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');

    const createBtn = page.getByTestId('tenant-create-open');
    await expect(createBtn).toBeVisible({ timeout: 15_000 });
    await createBtn.click();

    // Dialog (role=dialog) with title admin.tenants.createNew.
    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 10_000 });
    await expect(dialog).toContainText(/tạo tenant|create tenant/i, { timeout: 10_000 });

    // The two required inputs are present and reachable by testid.
    await expect(page.getByTestId('tenant-slug-input')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('tenant-name-input')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('tenant-create-submit')).toBeVisible({ timeout: 10_000 });
  });

  // ─── Interaction: edit dialog opens prefilled (mocked) ──────────────────

  test('edit button opens the edit dialog prefilled with the tenant (mocked)', async ({ page }) => {
    await page.route(ADMIN_TENANTS_API, (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(MOCK_TENANTS),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');

    const editBtn = page.getByTestId('tenant-edit-fptshop');
    await expect(editBtn).toBeVisible({ timeout: 15_000 });
    await editBtn.click();

    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 10_000 });
    // Edit dialog title is admin.tenants.editTitle = "Sửa tenant · {slug}" /
    // "Edit tenant · {slug}" — assert the slug is echoed.
    await expect(dialog).toContainText(/fptshop/i, { timeout: 10_000 });

    // Name field is prefilled with the existing display_name.
    await expect(page.getByTestId('tenant-edit-name-input')).toHaveValue('FPT Shop', {
      timeout: 10_000,
    });
    await expect(page.getByTestId('tenant-edit-submit')).toBeVisible({ timeout: 10_000 });
  });

  // ─── Negative: API error → error state with retry ───────────────────────

  test('[NEG] API error shows the error state', async ({ page }) => {
    await page.route(ADMIN_TENANTS_API, (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: JSON.stringify({ error: 'Internal' }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');

    // ErrorState renders role="alert" with a Retry button (common.retry).
    const retry = page.getByRole('button', { name: /thử lại|retry/i });
    await expect(retry.first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Negative: empty registry → empty state (mocked) ────────────────────

  test('[NEG] empty registry shows the empty state', async ({ page }) => {
    await page.route(ADMIN_TENANTS_API, (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ tenants: [], count: 0 }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');

    const emptyState = page
      .locator('[role="status"]')
      .filter({ hasText: /chưa có tenant|no tenants yet/i });
    await expect(emptyState.first()).toBeVisible({ timeout: 15_000 });
    // No table when empty.
    await expect(page.getByRole('table', { name: /danh sách tenant|tenant list/i })).toHaveCount(0);
  });

  // ─── Negative: non-admin blocked ────────────────────────────────────────

  test('[NEG] non-admin user is blocked from /admin/tenants', async ({ browser }) => {
    const context = await browser.newContext({
      storageState: 'e2e/.auth/finance.lead.json',
      ignoreHTTPSErrors: true,
    });
    const page = await context.newPage();
    await page.goto('/admin/tenants');
    await page.waitForLoadState('domcontentloaded');

    const url = page.url();
    const redirected = !url.includes('/admin/tenants');
    const forbidden = page.getByText(/403|forbidden|không có quyền|access denied/i);
    const hasForbidden = (await forbidden.count()) > 0;
    // AdminGuard either redirects away or renders a forbidden notice; the
    // create-tenant trigger must NOT be reachable for a non-admin.
    const createReachable = (await page.getByTestId('tenant-create-open').count()) > 0;
    expect(redirected || hasForbidden || !createReachable).toBe(true);
    await context.close();
  });
});
