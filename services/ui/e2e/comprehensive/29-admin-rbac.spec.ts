import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Admin RBAC (/admin/rbac)
 *
 * The RBAC matrix maps each permission_key to the roles allowed to use it.
 * Role identities are code-defined (VALID_ROLES); only the permission->roles
 * mapping is editable here. Every write is audited + versioned server-side and
 * platform.admin is an un-removable floor on admin-class permissions.
 *
 * Screen: src/pages-next/admin/Rbac.tsx — behind <AdminGuard>, so this describe
 * block self-overrides auth with the platform-admin storage state.
 *
 * Network surface (BASE = /api):
 *   GET /api/admin/rbac-permissions      -> { permissions: RbacPermission[], count }
 *   GET /api/admin/roles                 -> { roles: string[], count }
 *   PUT /api/admin/rbac-permissions/{key} body { roles } -> RbacPermission
 *
 * Text assertions tolerate BOTH Vietnamese and English via regex (i18n driven).
 * Live content is preferred; the interaction test mocks JUST the two GET
 * endpoints so the edit-dialog flow is deterministic even on a fresh cluster.
 */

// Realistic seed mirroring the RbacPermission shape (src/types/api.ts).
const MOCK_ROLES = [
  'platform.admin',
  'finance.operator',
  'finance.approver',
  'finance.auditor',
];

const MOCK_PERMISSIONS = [
  {
    permission_key: 'workflow.activate',
    label: 'Activate workflows',
    roles: ['platform.admin', 'finance.operator'],
    default_roles: ['platform.admin', 'finance.operator'],
    admin_floor: false,
    source: 'default',
    version: 1,
    updated_by: null,
    updated_at: null,
  },
  {
    permission_key: 'admin.rbac.write',
    label: 'Edit the RBAC matrix',
    roles: ['platform.admin'],
    default_roles: ['platform.admin'],
    admin_floor: true,
    source: 'db',
    version: 2,
    updated_by: 'admin@company.com',
    updated_at: '2026-06-15T00:00:00Z',
  },
];

test.describe('Admin RBAC /admin/rbac', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  // ─── 1. Renders without console errors ──────────────────────────────────

  test('renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/admin/rbac');
    // role="main" carries the localized aria-label (admin.rbac.title):
    // "Ma trận quyền RBAC" (vi) / "RBAC permission matrix" (en).
    const main = page.getByRole('main', { name: /ma trận quyền rbac|rbac permission matrix/i });
    await expect(main).toBeVisible({ timeout: 15_000 });
    checkErrors();
  });

  // ─── 2. Shows the key UI ────────────────────────────────────────────────

  test('shows the key UI (heading + table or empty/error state)', async ({ page }) => {
    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');

    // Primary heading (PageHeader -> h1) carries admin.rbac.title.
    const heading = page.getByRole('heading', {
      name: /ma trận quyền rbac|rbac permission matrix/i,
    });
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });

    // The permissions table OR a tolerated non-data state must be visible.
    // The live tenant may have permissions seeded (table) or not (empty), and
    // a backend hiccup surfaces ErrorState — assert at least one is present.
    const table = page.getByRole('table', { name: /danh sách quyền rbac|rbac permissions/i });
    const emptyState = page
      .locator('[role="status"] h3')
      .filter({ hasText: /chưa đăng ký quyền|no permissions registered/i });
    const errorState = page.locator('[role="alert"]');

    await expect(table.or(emptyState).or(errorState).first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── 3. No error boundary ───────────────────────────────────────────────

  test('no error boundary', async ({ page }) => {
    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');
    // Ensure the page actually mounted before asserting the absence of the
    // error-boundary fallback (avoids a falsely-green assertion on a blank DOM).
    await expect(
      page.getByRole('heading', { name: /ma trận quyền rbac|rbac permission matrix/i }).first(),
    ).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0);
  });

  // ─── 4. Screen-specific interaction: open the edit-roles dialog ─────────
  // Mock JUST the two GET endpoints so the matrix + role picker are deterministic.

  test('table renders permission rows with key, roles and source columns', async ({ page }) => {
    await page.route('**/api/admin/rbac-permissions', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ permissions: MOCK_PERMISSIONS, count: MOCK_PERMISSIONS.length }),
        });
      } else {
        route.continue();
      }
    });
    await page.route('**/api/admin/roles', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ roles: MOCK_ROLES, count: MOCK_ROLES.length }),
      }),
    );

    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');

    // Each row carries data-testid="rbac-row-<key>".
    const row = page.getByTestId('rbac-row-workflow.activate');
    await expect(row).toBeVisible({ timeout: 15_000 });
    // The permission_key is rendered verbatim in the first cell.
    await expect(row.getByText('workflow.activate', { exact: true })).toBeVisible({ timeout: 10_000 });
    // Allowed-roles cell renders role chips (Badge); at least one role shows.
    await expect(row.getByText('finance.operator', { exact: true })).toBeVisible({ timeout: 10_000 });

    // Column headers exist in either language.
    const table = page.getByRole('table', { name: /danh sách quyền rbac|rbac permissions/i });
    const headerText = await table.locator('thead').textContent();
    expect(headerText ?? '').toMatch(/quyền|permission/i);
    expect(headerText ?? '').toMatch(/vai trò|allowed roles/i);
    expect(headerText ?? '').toMatch(/nguồn|source/i);
  });

  test('edit button opens the role-picker dialog with role checkboxes', async ({ page }) => {
    await page.route('**/api/admin/rbac-permissions', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ permissions: MOCK_PERMISSIONS, count: MOCK_PERMISSIONS.length }),
        });
      } else {
        route.continue();
      }
    });
    await page.route('**/api/admin/roles', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ roles: MOCK_ROLES, count: MOCK_ROLES.length }),
      }),
    );

    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');

    const editBtn = page.getByTestId('rbac-edit-workflow.activate');
    await expect(editBtn).toBeVisible({ timeout: 15_000 });
    await editBtn.click();

    // Dialog opens (Radix Dialog -> role="dialog"). Scope to THIS edit dialog by its
    // title — the app also mounts other role="dialog" surfaces (command palette, chat
    // sidebar), so a bare getByRole('dialog') is ambiguous (and never goes hidden).
    const dialog = page.getByRole('dialog').filter({ hasText: /sửa vai trò cho|edit roles for/i });
    await expect(dialog).toBeVisible({ timeout: 10_000 });

    // Every role from /admin/roles is offered as a checkbox row.
    const roleCheckbox = page.getByTestId('rbac-role-cb-finance.operator');
    await expect(roleCheckbox).toBeVisible({ timeout: 10_000 });

    // The Save action is present.
    await expect(page.getByTestId('rbac-save')).toBeVisible({ timeout: 10_000 });

    // Cancel (common.cancel) closes the dialog (Radix unmounts it → count 0).
    await dialog.getByRole('button', { name: /hủy|cancel/i }).click();
    await expect(dialog).toHaveCount(0, { timeout: 10_000 });
  });

  test('admin-floor permission locks platform.admin in the picker', async ({ page }) => {
    await page.route('**/api/admin/rbac-permissions', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ permissions: MOCK_PERMISSIONS, count: MOCK_PERMISSIONS.length }),
        });
      } else {
        route.continue();
      }
    });
    await page.route('**/api/admin/roles', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ roles: MOCK_ROLES, count: MOCK_ROLES.length }),
      }),
    );

    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');

    // admin.rbac.write has admin_floor=true.
    const editBtn = page.getByTestId('rbac-edit-admin.rbac.write');
    await expect(editBtn).toBeVisible({ timeout: 15_000 });
    await editBtn.click();

    const dialog = page.getByRole('dialog').filter({ hasText: /sửa vai trò cho|edit roles for/i });
    await expect(dialog).toBeVisible({ timeout: 10_000 });

    // The admin-floor note is surfaced.
    await expect(page.getByTestId('rbac-admin-floor-note')).toBeVisible({ timeout: 10_000 });

    // platform.admin checkbox is rendered but disabled (cannot be unchecked).
    const floorCheckbox = page.getByTestId('rbac-role-cb-platform.admin');
    await expect(floorCheckbox).toBeVisible({ timeout: 10_000 });
    await expect(floorCheckbox).toBeDisabled();
  });

  // ─── Negative paths ─────────────────────────────────────────────────────

  test('[NEG] empty state when no permissions are registered', async ({ page }) => {
    await page.route('**/api/admin/rbac-permissions', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ permissions: [], count: 0 }),
        });
      } else {
        route.continue();
      }
    });
    await page.route('**/api/admin/roles', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ roles: MOCK_ROLES, count: MOCK_ROLES.length }),
      }),
    );

    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');

    const emptyState = page
      .locator('[role="status"] h3')
      .filter({ hasText: /chưa đăng ký quyền|no permissions registered/i });
    await expect(emptyState).toBeVisible({ timeout: 15_000 });
  });

  test('[NEG] API error shows error state with retry', async ({ page }) => {
    await page.route('**/api/admin/rbac-permissions', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"detail":"Internal"}' }),
    );
    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');

    // ErrorState renders role="alert" with a Retry button (common.retry).
    const errorState = page.getByRole('alert');
    await expect(errorState.first()).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByRole('button', { name: /thử lại|retry/i }),
    ).toBeVisible({ timeout: 10_000 });
  });

  test('[NEG] non-admin user is redirected away from /admin/rbac', async ({ browser }) => {
    const context = await browser.newContext({
      storageState: 'e2e/.auth/finance.lead.json',
      ignoreHTTPSErrors: true,
    });
    const page = await context.newPage();
    await page.goto('/admin/rbac');
    await page.waitForLoadState('domcontentloaded');

    const url = page.url();
    const redirected = !url.includes('/admin/rbac');
    const forbidden = await page
      .getByText(/403|forbidden|không có quyền|access denied/i)
      .count();
    expect(redirected || forbidden > 0).toBe(true);

    await context.close();
  });
});
