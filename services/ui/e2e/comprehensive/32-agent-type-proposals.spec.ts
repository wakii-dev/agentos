import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Agent-type Proposals (/agent-type-proposals)
 *
 * Authoring-loop review inbox. Reachable by a normal finance.lead user (the
 * route is auth-gated only — no role gate), so this suite uses the lane-default
 * finance.lead storageState (no override).
 *
 * Covered:
 *   - renders without console errors + primary heading
 *   - key UI: status tabs (pending/approved/rejected/all/propose)
 *   - no error-boundary fallback
 *   - listing tolerant of empty cluster: proposal cards OR empty-state
 *   - tab switch is wired (status-scoped query refetches per tab)
 *   - "Propose new" tab reveals the propose form + reference catalog
 *   - propose form client-side validation (id required) without a backend write
 *   - deterministic mocked-data path (proposal cards render from JSON)
 *
 * Text assertions tolerate BOTH Vietnamese and English via regex (i18n key
 * fallbacks: atp.title, atp.tab.*, atp.empty.*, atp.propose.*).
 */

const ROUTE = '/agent-type-proposals';

/** Realistic JSON mirroring AgentTypeProposal[] for the deterministic data test. */
const MOCK_PROPOSALS = [
  {
    id: 'prop_001',
    proposed_id: 'custom_fetch_agent',
    reason: 'Need a fetch agent variant for the ALEPAY reconciliation flow.',
    status: 'pending',
    proposed_by: 'reviewer@frt.vn',
    created_at: '2026-06-10T08:00:00Z',
    suggested_config_schema: { type: 'object', properties: { url: { type: 'string' } } },
  },
  {
    id: 'prop_002',
    proposed_id: 'tax_normalizer',
    reason: 'A normalizer archetype for tax-form column mapping.',
    status: 'pending',
    proposed_by: 'lead@frt.vn',
    created_at: '2026-06-11T09:30:00Z',
    suggested_config_schema: { type: 'object', properties: {} },
  },
];

test.describe('Agent-type Proposals /agent-type-proposals', () => {
  // ─── 1. Smoke: no console errors + heading ──────────────────────────────

  test('renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, ROUTE);
    await page.waitForLoadState('domcontentloaded');
    // PageHeader renders the title in an <h1> (atp.title: "Đề xuất loại agent" / "Agent type proposals").
    const heading = page.getByRole('heading', { level: 1 });
    await expect(heading).toBeVisible({ timeout: 15_000 });
    await expect(heading).toHaveText(/đề xuất loại agent|agent type proposals/i, { timeout: 10_000 });
    checkErrors();
  });

  // ─── 2. Key UI: the status tablist ──────────────────────────────────────

  test('shows the key UI', async ({ page }) => {
    await page.goto(ROUTE);
    await page.waitForLoadState('domcontentloaded');
    // Radix Tabs renders a role="tablist" with one tab per status + "Propose new".
    const tablist = page.getByRole('tablist');
    await expect(tablist.first()).toBeVisible({ timeout: 15_000 });
    // The pending tab is the default-selected one (atp.tab.pending).
    const pendingTab = page.getByRole('tab', { name: /chờ duyệt|pending/i });
    await expect(pendingTab.first()).toBeVisible({ timeout: 10_000 });
    // The authoring "Propose new" tab is always present (atp.tab.propose).
    const proposeTab = page.getByRole('tab', { name: /đề xuất mới|propose new/i });
    await expect(proposeTab.first()).toBeVisible({ timeout: 10_000 });
  });

  // ─── 3. No error-boundary fallback ──────────────────────────────────────

  test('no error boundary', async ({ page }) => {
    await page.goto(ROUTE);
    await page.waitForLoadState('domcontentloaded');
    // Heading proves the route mounted before we assert the fallback is absent.
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0, { timeout: 10_000 });
  });

  // ─── 4. Listing tolerant of an empty cluster ────────────────────────────

  test('pending list shows proposal cards or an empty-state', async ({ page }) => {
    await page.goto(ROUTE);
    await page.waitForLoadState('domcontentloaded');
    // Either real proposal cards exist, OR the EmptyState (role="status" with an
    // <h3> showing atp.empty.pending) is shown on a fresh cluster.
    const cards = page.getByTestId('proposal-card');
    const empty = page
      .locator('[role="status"] h3')
      .filter({ hasText: /không có đề xuất|no proposals|chưa có đề xuất/i });
    await expect(cards.first().or(empty.first())).toBeVisible({ timeout: 15_000 });
  });

  // ─── 5. Tab switch is wired ─────────────────────────────────────────────

  test('switching to the "all" tab keeps the screen healthy', async ({ page }) => {
    await page.goto(ROUTE);
    await page.waitForLoadState('domcontentloaded');
    await expect(page.getByRole('tablist').first()).toBeVisible({ timeout: 15_000 });

    const allTab = page.getByRole('tab', { name: /^(tất cả|all)$/i });
    await expect(allTab.first()).toBeVisible({ timeout: 10_000 });
    await allTab.first().click();

    // After the tab swap the listing settles into cards OR the all-tab empty-state;
    // an error-boundary fallback must never appear.
    const cards = page.getByTestId('proposal-card');
    const empty = page
      .locator('[role="status"] h3')
      .filter({ hasText: /chưa có đề xuất|no .*proposals/i });
    await expect(cards.first().or(empty.first())).toBeVisible({ timeout: 15_000 });
    await expect(
      page.getByText(/đã xảy ra lỗi|something went wrong|unexpected error/i),
    ).toHaveCount(0, { timeout: 5_000 });
  });

  // ─── 6. "Propose new" tab reveals the authoring form ────────────────────

  test('"Propose new" tab reveals the propose form and reference catalog', async ({ page }) => {
    await page.goto(ROUTE);
    await page.waitForLoadState('domcontentloaded');
    const proposeTab = page.getByRole('tab', { name: /đề xuất mới|propose new/i });
    await expect(proposeTab.first()).toBeVisible({ timeout: 15_000 });
    await proposeTab.first().click();

    // The propose panel + its submit button render (data-testids on the form).
    await expect(page.getByTestId('atp-propose-panel')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('atp-proposed-id')).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('atp-propose-submit')).toBeVisible({ timeout: 10_000 });
    // The read-only reference catalog renders alongside the form.
    await expect(page.getByTestId('atp-reference-panel')).toBeVisible({ timeout: 10_000 });
  });

  // ─── 7. Propose form client-side validation (no backend write) ──────────

  test('propose submit is disabled until an id is entered (no backend write)', async ({ page }) => {
    // Guard: a POST must never fire while the id is empty (validation is client-side:
    // the submit button is disabled={!trimmedId}).
    let postFired = false;
    await page.route('**/api/agent-type-proposals', (route) => {
      const req = route.request();
      if (req.method() === 'POST') {
        postFired = true;
        route.fulfill({ status: 422, contentType: 'application/json', body: '{"detail":"id required"}' });
      } else {
        route.continue();
      }
    });

    await page.goto(ROUTE);
    await page.waitForLoadState('domcontentloaded');
    const proposeTab = page.getByRole('tab', { name: /đề xuất mới|propose new/i });
    await expect(proposeTab.first()).toBeVisible({ timeout: 15_000 });
    await proposeTab.first().click();

    const idInput = page.getByTestId('atp-proposed-id');
    const submit = page.getByTestId('atp-propose-submit');
    await expect(idInput).toBeVisible({ timeout: 10_000 });
    await expect(submit).toBeVisible({ timeout: 10_000 });

    // Empty id → submit disabled, so no POST can be issued.
    await expect(submit).toBeDisabled({ timeout: 10_000 });

    // Typing a valid id enables the button (proves the guard is reactive, not static).
    await idInput.fill('e2e_probe_type');
    await expect(submit).toBeEnabled({ timeout: 10_000 });

    // Clearing it back to empty re-disables the button.
    await idInput.fill('');
    await expect(submit).toBeDisabled({ timeout: 10_000 });

    // No network write was attempted at any point.
    expect(postFired).toBe(false);
  });

  // ─── 8. Deterministic mocked-data path ──────────────────────────────────

  test('renders proposal cards from mocked listing data', async ({ page }) => {
    // Mock the status-scoped listing (GET /agent-type-proposals?status=pending and
    // the unscoped "all" variant) so the card path is exercised regardless of
    // what the live tenant happens to hold.
    await page.route('**/api/agent-type-proposals**', (route) => {
      const req = route.request();
      const isList = req.method() === 'GET' && /\/agent-type-proposals(\?|$)/.test(req.url());
      if (isList) {
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify(MOCK_PROPOSALS),
        });
      } else {
        route.continue();
      }
    });

    await page.goto(ROUTE);
    await page.waitForLoadState('domcontentloaded');

    const cards = page.getByTestId('proposal-card');
    await expect(cards.first()).toBeVisible({ timeout: 15_000 });
    expect(await cards.count()).toBeGreaterThanOrEqual(2);
    // The proposed_id of the first mock appears on its card.
    await expect(page.getByText(/custom_fetch_agent/).first()).toBeVisible({ timeout: 10_000 });
    // Pending cards expose the Approve / Reject affordances.
    await expect(page.getByTestId('atp-approve').first()).toBeVisible({ timeout: 10_000 });
    await expect(page.getByTestId('atp-reject-open').first()).toBeVisible({ timeout: 10_000 });
  });
});
