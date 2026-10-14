import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Admin Settings — per-tenant Feature Flags (/admin/settings)
 *
 * Source under test: src/pages-next/admin/Settings.tsx (default export AdminSettings).
 * Behind <AdminGuard>, so this suite self-overrides auth to the platform-admin
 * storage state.
 *
 * Network surface (src/lib/api.ts):
 *   - GET  /api/admin/tenants                       -> { tenants: TenantMeta[], count }
 *   - GET  /api/admin/tenant-flags?tenant_id=<slug> -> { tenant_id, flags: TenantFlag[] }
 *   - PUT  /api/admin/tenant-flags                  -> TenantFlag
 *
 * The flag REGISTRY is code-defined on the backend (services/runtime/admin_flags.py
 * FEATURE_FLAGS), so the live cluster reliably returns a non-empty flag list for any
 * registered tenant — we can assert live content. Flag rows are rendered with stable
 * testids: flag-row-<key>, flag-toggle-<key>, flag-source-<key>, plus flag-risk-<key>
 * / flag-warning-<key> (live_action) and flag-security-<key> (security_sensitive).
 *
 * Mutating interactions (confirmation gate on security-sensitive / live_action flags,
 * the PUT, error/empty states) are exercised against MOCKED endpoints so the suite is
 * deterministic and never flips a real tenant's config.
 *
 * Text assertions tolerate BOTH Vietnamese and English via regex (i18n: vi.json/en.json).
 */

// ─── Realistic mock data mirroring services/runtime/admin_flags.py FEATURE_FLAGS ───
// `label`/`description` are i18n message ids; the component resolves them via intl,
// so these MUST be real keys present in src/i18n/{vi,en}.json or formatMessage warns.
const MOCK_TENANTS = [
  { slug: 'fptshop', display_name: 'FPT Shop', sub_label: '', logo: '', brand_color: '#e30613', status: 'active' },
  { slug: 'long_chau', display_name: 'Long Châu', sub_label: '', logo: '', brand_color: '#0a7d3e', status: 'active' },
];

const MOCK_FLAGS = [
  {
    key: 'validation.strict_output_schema',
    label: 'admin.flags.strict_output_schema',
    description: 'admin.flags.strict_output_schema.desc',
    enabled: false,
    source: 'default',
  },
  {
    key: 'redaction.enabled',
    label: 'admin.flags.redaction_enabled',
    description: 'admin.flags.redaction_enabled.desc',
    enabled: true,
    source: 'env',
    security_sensitive: true,
  },
  {
    key: 'frtai.resubmit_live',
    label: 'admin.flags.frtai_resubmit_live',
    description: 'admin.flags.frtai_resubmit_live.desc',
    enabled: false,
    source: 'tenant',
    risk: 'live_action',
  },
];

/** Stamp the GET routes for tenants + flags with the supplied flag list. */
async function mockFlags(page: import('@playwright/test').Page, flags: unknown[] = MOCK_FLAGS) {
  await page.route('**/api/admin/tenants', (route) => {
    if (route.request().method() === 'GET') {
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ tenants: MOCK_TENANTS, count: MOCK_TENANTS.length }),
      });
    } else {
      route.continue();
    }
  });
  await page.route('**/api/admin/tenant-flags**', (route) => {
    if (route.request().method() === 'GET') {
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ tenant_id: 'fptshop', flags }),
      });
    } else {
      route.continue();
    }
  });
}

test.describe('Admin Settings /admin/settings', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  // ─── 1. Smoke: renders without console errors ───────────────────────────
  test('renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/admin/settings');
    // Primary landmark: PageHeader renders an <h1>; the page root is role="main".
    const heading = page.getByRole('heading', { level: 1 });
    await expect(heading).toBeVisible({ timeout: 15_000 });
    // Title is "Cờ tính năng" (vi) / "Feature flags" (en).
    await expect(heading).toHaveText(/cờ tính năng|feature flags/i, { timeout: 10_000 });
    checkErrors();
  });

  // ─── 2. Shows the key UI (tenant selector + flag list or empty state) ────
  test('shows the key UI', async ({ page }) => {
    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');

    // The cross-tenant target selector is the anchor control of this screen.
    const tenantSelect = page.getByTestId('flag-tenant-select');
    await expect(tenantSelect).toBeVisible({ timeout: 15_000 });

    // Once a tenant is auto-selected, EITHER flag rows OR the empty-state appears.
    // (Live backend seeds the registry, so rows are expected — but tolerate empty.)
    const anyFlagRow = page.locator('[data-testid^="flag-row-"]');
    const emptyState = page
      .locator('[role="status"]')
      .filter({ hasText: /chưa có cờ tính năng|no feature flags/i });
    await expect(anyFlagRow.first().or(emptyState.first())).toBeVisible({ timeout: 15_000 });
  });

  // ─── 3. No error boundary ───────────────────────────────────────────────
  test('no error boundary', async ({ page }) => {
    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');
    // Anchor on a real element so we don't assert "absence" before the page paints.
    await expect(page.getByTestId('flag-tenant-select')).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0);
  });

  // ─── 4a. Live content: a tenant flag row renders with a source badge ─────
  // Registry flags are code-defined, so the live list is non-empty; assert the
  // structure (row + its source badge + a toggle switch) without depending on
  // WHICH specific flags are seeded.
  test('flag rows render with source badge and toggle', async ({ page }) => {
    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');
    await expect(page.getByTestId('flag-tenant-select')).toBeVisible({ timeout: 15_000 });

    const rows = page.locator('[data-testid^="flag-row-"]');
    const emptyState = page
      .locator('[role="status"]')
      .filter({ hasText: /chưa có cờ tính năng|no feature flags/i });
    await expect(rows.first().or(emptyState.first())).toBeVisible({ timeout: 15_000 });

    // If the cluster seeded flags (the normal case), assert the row anatomy.
    if (await rows.count() > 0) {
      const firstRow = rows.first();
      await expect(firstRow.locator('[data-testid^="flag-source-"]')).toBeVisible({ timeout: 10_000 });
      // The Switch renders role="switch" (radix). It carries the toggle testid.
      const toggle = firstRow.locator('[data-testid^="flag-toggle-"]');
      await expect(toggle).toBeVisible({ timeout: 10_000 });
    }
  });

  // ─── 4b. Tenant selector lists more than one tenant (cross-tenant admin) ─
  // Multi-tenant cluster seeds at least fptshop + long_chau; tolerate single-tenant.
  test('tenant selector lets admin pick a target tenant', async ({ page }) => {
    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');
    const tenantSelect = page.getByTestId('flag-tenant-select');
    await expect(tenantSelect).toBeVisible({ timeout: 15_000 });

    // It is a radix Select trigger (role="combobox"); opening it lists tenants.
    await tenantSelect.click();
    const options = page.getByRole('option');
    await expect(options.first()).toBeVisible({ timeout: 10_000 });
    expect(await options.count()).toBeGreaterThanOrEqual(1);
    // Close without mutating: pick the first option (re-selects current tenant).
    await options.first().click();
  });

  // ─── 5. [MOCK] security-sensitive flag shows confirmation before saving ──
  // Deterministic via mocked endpoints — exercises the P3 confirmation gate and
  // the resulting PUT, without touching a real tenant's config.
  test('[MOCK] toggling a security-sensitive flag requires confirmation', async ({ page }) => {
    let putCalled = false;
    let putBody: Record<string, unknown> | null = null;
    await mockFlags(page);
    await page.route('**/api/admin/tenant-flags', (route) => {
      if (route.request().method() === 'PUT') {
        putCalled = true;
        try {
          putBody = route.request().postDataJSON();
        } catch {
          putBody = null;
        }
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            key: 'redaction.enabled',
            label: 'admin.flags.redaction_enabled',
            description: 'admin.flags.redaction_enabled.desc',
            enabled: false,
            source: 'tenant',
            security_sensitive: true,
          }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');

    const secRow = page.getByTestId('flag-row-redaction.enabled');
    await expect(secRow).toBeVisible({ timeout: 15_000 });
    // The security-sensitive badge is present on this row.
    await expect(secRow.locator('[data-testid="flag-security-redaction.enabled"]')).toBeVisible({
      timeout: 10_000,
    });

    // Flipping it (it starts enabled) must NOT save immediately — a confirm bar appears.
    await page.getByTestId('flag-toggle-redaction.enabled').click();
    // Scope to copy UNIQUE to the weaken-confirm bar ("LÀM YẾU"/"WEAKENS"). NOTE: do
    // NOT match "nhạy cảm bảo mật"/"security-sensitive" — that is also the always-present
    // security badge text on this row, so the assertion would pass even if the confirm
    // gate never fired (false-confidence). The Confirm button below proves the bar (not
    // the badge) rendered.
    const confirmBar = secRow.getByText(/làm yếu|weakens/i);
    await expect(confirmBar.first()).toBeVisible({ timeout: 5_000 });
    // The confirm action only exists inside the gate bar — its presence is the real proof.
    await expect(secRow.getByRole('button', { name: /xác nhận|confirm/i })).toBeVisible({ timeout: 5_000 });
    // No PUT yet — the gate is holding.
    expect(putCalled).toBe(false);

    // Confirm fires the PUT with the right payload.
    await secRow.getByRole('button', { name: /xác nhận|confirm/i }).click();
    await expect.poll(() => putCalled, { timeout: 5_000 }).toBe(true);
    expect(putBody).toMatchObject({ flag_key: 'redaction.enabled', enabled: false });
  });

  // ─── 6. [MOCK] cancelling the confirmation does NOT save ─────────────────
  test('[MOCK] cancelling the confirmation aborts the change', async ({ page }) => {
    let putCalled = false;
    await mockFlags(page);
    await page.route('**/api/admin/tenant-flags', (route) => {
      if (route.request().method() === 'PUT') {
        putCalled = true;
        route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');

    const secRow = page.getByTestId('flag-row-redaction.enabled');
    await expect(secRow).toBeVisible({ timeout: 15_000 });
    await page.getByTestId('flag-toggle-redaction.enabled').click();
    const cancelBtn = secRow.getByRole('button', { name: /hủy|cancel/i });
    await expect(cancelBtn).toBeVisible({ timeout: 5_000 });
    await cancelBtn.click();

    // Confirm bar gone, no PUT issued.
    await expect(secRow.getByRole('button', { name: /xác nhận|confirm/i })).toHaveCount(0, {
      timeout: 5_000,
    });
    expect(putCalled).toBe(false);
  });

  // ─── 7. [MOCK] live_action flag shows the destructive warning + risk badge ─
  test('[MOCK] live-action flag surfaces a destructive warning', async ({ page }) => {
    await mockFlags(page);
    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');

    const liveRow = page.getByTestId('flag-row-frtai.resubmit_live');
    await expect(liveRow).toBeVisible({ timeout: 15_000 });
    // Risk badge ("Hành động thật" / "Live action").
    await expect(liveRow.locator('[data-testid="flag-risk-frtai.resubmit_live"]')).toBeVisible({
      timeout: 10_000,
    });
    // Inline warning copy is present.
    await expect(liveRow.locator('[data-testid="flag-warning-frtai.resubmit_live"]')).toBeVisible({
      timeout: 10_000,
    });
  });

  // ─── 8. [MOCK] non-security flag saves immediately (no confirmation gate) ─
  test('[MOCK] a low-risk flag saves immediately without confirmation', async ({ page }) => {
    let putCalled = false;
    await mockFlags(page);
    await page.route('**/api/admin/tenant-flags', (route) => {
      if (route.request().method() === 'PUT') {
        putCalled = true;
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({
            key: 'validation.strict_output_schema',
            label: 'admin.flags.strict_output_schema',
            description: 'admin.flags.strict_output_schema.desc',
            enabled: true,
            source: 'tenant',
          }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');

    const row = page.getByTestId('flag-row-validation.strict_output_schema');
    await expect(row).toBeVisible({ timeout: 15_000 });
    await page.getByTestId('flag-toggle-validation.strict_output_schema').click();
    // No confirmation bar — straight to PUT.
    await expect.poll(() => putCalled, { timeout: 5_000 }).toBe(true);
  });

  // ─── 9. [MOCK] empty state when the tenant has no flags ──────────────────
  test('[MOCK] empty state when no flags are registered', async ({ page }) => {
    await mockFlags(page, []);
    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');

    await expect(page.getByTestId('flag-tenant-select')).toBeVisible({ timeout: 15_000 });
    const emptyState = page
      .locator('[role="status"]')
      .filter({ hasText: /chưa có cờ tính năng|no feature flags/i });
    await expect(emptyState.first()).toBeVisible({ timeout: 10_000 });
    await expect(page.locator('[data-testid^="flag-row-"]')).toHaveCount(0);
  });

  // ─── 10. [NEG] flags API error shows a retryable error state ─────────────
  test('[NEG] flags API error shows error state', async ({ page }) => {
    // Tenants OK so the selector mounts and triggers the flags fetch.
    await page.route('**/api/admin/tenants', (route) =>
      route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({ tenants: MOCK_TENANTS, count: MOCK_TENANTS.length }),
      }),
    );
    await page.route('**/api/admin/tenant-flags**', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Internal"}' }),
    );

    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');
    // ErrorState renders role="alert" with a Retry button ("Thử lại" / "Retry").
    const retry = page.getByRole('button', { name: /thử lại|retry/i });
    await expect(retry.first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── 11. [NEG] non-admin user is kept out of /admin/settings ─────────────
  test('[NEG] non-admin user redirected from /admin/settings', async ({ browser }) => {
    const context = await browser.newContext({
      storageState: 'e2e/.auth/finance.lead.json',
      ignoreHTTPSErrors: true,
    });
    const page = await context.newPage();
    await page.goto('/admin/settings');
    await page.waitForLoadState('domcontentloaded');
    const url = page.url();
    const forbidden = page.locator('text=/403|forbidden|không có quyền|access denied/i');
    const redirected = !url.includes('/admin/settings');
    const hasForbidden = (await forbidden.count()) > 0;
    expect(redirected || hasForbidden).toBe(true);
    await context.close();
  });
});
