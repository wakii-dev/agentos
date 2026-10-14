import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Admin Domains (/admin/domains)
 *
 * AdminDomains (src/pages-next/admin/Domains.tsx) is the platform-admin domain
 * catalog + governance SoT screen. It renders:
 *   - PageHeader <h1> with admin.domains.title  ("Lĩnh vực" / "Domains")
 *   - a "New domain" button (data-testid="domain-create-open")
 *   - a table (aria-label = admin.domains.list) OR an EmptyState (role="status")
 *     when the tenant has no domains; rows have data-testid="domain-row-{slug}"
 *   - the Tenant × domain access matrix (TenantDomainMatrix) with a tenant
 *     <Select> (data-testid="matrix-tenant-select")
 *   - a Create dialog opened by the New-domain button
 *
 * Network surface (src/lib/api.ts):
 *   GET  /api/admin/domains                 -> { domains, count }   (adminListDomains)
 *   POST /api/admin/domains                 (adminCreateDomain)
 *   PUT  /api/admin/domains/{slug}          (adminUpdateDomain — status toggle / edit)
 *   GET  /api/admin/tenants                 -> { tenants, count }   (adminListTenants)
 *   GET  /api/admin/tenant-domains?tenant_id=… (adminListTenantDomains)
 *
 * Screen is behind <AdminGuard>, so the describe self-overrides auth to the
 * platform admin storage state. Text assertions tolerate BOTH vi + en via regex.
 */

// Realistic shape mirrors DomainMeta in src/types/api.ts. Used only by the
// data-dependent interaction test (table-content + status toggle), so it is
// deterministic on a fresh cluster that may have zero domains for this tenant.
const MOCK_DOMAINS = [
  {
    slug: 'finance_reconciliation',
    name: 'Đối soát tài chính',
    vertical: 'finance',
    owner_role: 'finance.manager',
    default_approver_role: 'finance.director',
    status: 'active',
    template_ids: [],
    keywords: ['đối soát', 'reconciliation'],
    updated_at: '2026-06-01T00:00:00Z',
  },
  {
    slug: 'tax_filing',
    name: 'Khai thuế',
    vertical: 'tax',
    owner_role: 'tax.manager',
    default_approver_role: 'tax.director',
    status: 'inactive',
    template_ids: [],
    keywords: ['thuế', 'tax'],
    updated_at: '2026-06-02T00:00:00Z',
  },
];

test.describe('Admin Domains /admin/domains', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  // ─── Smoke / structure (live backend, no mocks) ───────────────────────────

  test('page renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/admin/domains');
    // Primary landmark: <h1> from PageHeader (admin.domains.title).
    const heading = page.getByRole('heading', { level: 1 });
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });
    const text = await heading.first().textContent();
    expect(text!.trim().length).toBeGreaterThan(0);
    checkErrors();
  });

  test('shows the key UI: page header + create button + matrix', async ({ page }) => {
    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');

    // PageHeader title (vi "Lĩnh vực" | en "Domains").
    const heading = page.getByRole('heading', { name: /lĩnh vực|domains/i, level: 1 });
    await expect(heading.first()).toBeVisible({ timeout: 15_000 });

    // "New domain" CTA — stable testid.
    const createBtn = page.getByTestId('domain-create-open');
    await expect(createBtn).toBeVisible({ timeout: 15_000 });

    // The domain list region is either the table (aria-label admin.domains.list)
    // OR the EmptyState (role="status") on a cluster with no domains yet. Both
    // are acceptable — the screen must render one of them, not crash.
    const table = page.getByRole('table', { name: /danh sách lĩnh vực|domains/i });
    const anyTable = page.locator('table');
    const empty = page.locator('[role="status"]').filter({ hasText: /chưa có lĩnh vực|no domains/i });
    await expect(table.or(anyTable).or(empty).first()).toBeVisible({ timeout: 15_000 });

    // Tenant × domain access matrix always renders (it shows even with 0 domains).
    const matrixSelect = page.getByTestId('matrix-tenant-select');
    await expect(matrixSelect).toBeVisible({ timeout: 15_000 });
  });

  test('no error boundary fallback', async ({ page }) => {
    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');
    // Wait for real content so we are past the loading skeleton before asserting.
    await expect(page.getByTestId('domain-create-open')).toBeVisible({ timeout: 15_000 });
    // On the happy path neither the route ErrorBoundary nor an in-page ErrorState
    // renders, so the shared error copy must be absent.
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── Create dialog (live; opening is data-independent) ─────────────────────

  test('create button opens the create-domain dialog', async ({ page }) => {
    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');

    const createBtn = page.getByTestId('domain-create-open');
    await expect(createBtn).toBeVisible({ timeout: 15_000 });
    await createBtn.click();

    const dialog = page.getByRole('dialog');
    await expect(dialog).toBeVisible({ timeout: 10_000 });
    // The dialog hosts the create form with the slug + name inputs.
    await expect(page.getByTestId('domain-slug-input')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('domain-name-input')).toBeVisible({ timeout: 10_000 });
  });

  // ─── Tenant × domain matrix (live; the <Select> is always present) ─────────

  test('tenant matrix select opens and lists tenants', async ({ page }) => {
    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');

    const matrixSelect = page.getByTestId('matrix-tenant-select');
    await expect(matrixSelect).toBeVisible({ timeout: 15_000 });
    await matrixSelect.click();
    // Radix Select renders options as role="option". The seeded cluster has
    // tenants (fptshop / long_chau); assert at least one is selectable.
    const options = page.getByRole('option');
    await expect(options.first()).toBeVisible({ timeout: 10_000 });
    expect(await options.count()).toBeGreaterThanOrEqual(1);
  });

  // ─── Data-dependent interaction (mocked so it is deterministic) ────────────

  test('table renders domain rows with name, slug + status toggle (mocked)', async ({ page }) => {
    await page.route('**/api/admin/domains', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ domains: MOCK_DOMAINS, count: MOCK_DOMAINS.length }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');

    // Both mocked rows present by their stable testids.
    await expect(page.getByTestId('domain-row-finance_reconciliation')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId('domain-row-tax_filing')).toBeVisible({ timeout: 10_000 });

    // Slug column shows the raw slug; name column shows the display name.
    await expect(page.getByText('finance_reconciliation')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText('Đối soát tài chính')).toBeVisible({ timeout: 10_000 });

    // Status toggle exists per row and reflects status: active row is checked,
    // inactive row is not.
    const activeToggle = page.getByTestId('domain-toggle-finance_reconciliation');
    const inactiveToggle = page.getByTestId('domain-toggle-tax_filing');
    await expect(activeToggle).toBeVisible({ timeout: 10_000 });
    await expect(inactiveToggle).toBeVisible({ timeout: 10_000 });
    await expect(activeToggle).toBeChecked({ timeout: 10_000 });
    await expect(inactiveToggle).not.toBeChecked({ timeout: 10_000 });

    // Per-row governance + edit actions are present.
    await expect(page.getByTestId('domain-nist-finance_reconciliation')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('domain-redaction-finance_reconciliation')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('domain-edit-finance_reconciliation')).toBeVisible({ timeout: 10_000 });
  });

  test('status toggle fires PUT /admin/domains/{slug} (mocked)', async ({ page }) => {
    let putCalled = false;
    await page.route('**/api/admin/domains', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ domains: MOCK_DOMAINS, count: MOCK_DOMAINS.length }),
        });
      } else {
        route.continue();
      }
    });
    await page.route('**/api/admin/domains/*', (route) => {
      if (route.request().method() === 'PUT') {
        putCalled = true;
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ ...MOCK_DOMAINS[1], status: 'active' }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');

    const inactiveToggle = page.getByTestId('domain-toggle-tax_filing');
    await expect(inactiveToggle).toBeVisible({ timeout: 15_000 });
    await inactiveToggle.click();
    await expect.poll(() => putCalled, { timeout: 10_000 }).toBe(true);
  });

  test('empty state renders when no domains (mocked)', async ({ page }) => {
    await page.route('**/api/admin/domains', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ domains: [], count: 0 }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');

    // EmptyState (role="status") with admin.domains.empty copy.
    const empty = page.locator('[role="status"]').filter({ hasText: /chưa có lĩnh vực|no domains/i });
    await expect(empty.first()).toBeVisible({ timeout: 15_000 });
    // The table must NOT be present in the empty branch.
    await expect(page.getByRole('table', { name: /danh sách lĩnh vực|domains/i })).toHaveCount(0, { timeout: 5_000 });
    // Create button is still available so the admin can add the first domain.
    await expect(page.getByTestId('domain-create-open')).toBeVisible({ timeout: 10_000 });
  });

  // ─── Negative paths ───────────────────────────────────────────────────────

  test('[NEG] non-admin user cannot access /admin/domains', async ({ browser }) => {
    const context = await browser.newContext({
      storageState: 'e2e/.auth/finance.lead.json',
      ignoreHTTPSErrors: true,
    });
    const page = await context.newPage();
    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');
    const url = page.url();
    const forbidden = page.locator('text=/403|forbidden|không có quyền|access denied/i');
    const redirected = !url.includes('/admin/domains');
    const hasForbidden = (await forbidden.count()) > 0;
    // The create CTA must NOT be reachable for a non-admin.
    const ctaVisible = await page
      .getByTestId('domain-create-open')
      .isVisible()
      .catch(() => false);
    expect(redirected || hasForbidden || !ctaVisible).toBe(true);
    await context.close();
  });

  test('[NEG] API error shows error state (mocked 500)', async ({ page }) => {
    await page.route('**/api/admin/domains', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Internal"}' });
      } else {
        route.continue();
      }
    });
    await page.goto('/admin/domains');
    await page.waitForLoadState('domcontentloaded');
    // ErrorState renders role="alert" with the common error title + a Retry button.
    const errorState = page.locator('[role="alert"]').filter({ hasText: /đã xảy ra lỗi|an error occurred|lỗi|error/i });
    const retry = page.getByRole('button', { name: /thử lại|retry/i });
    await expect(errorState.or(retry).first()).toBeVisible({ timeout: 15_000 });
  });
});
