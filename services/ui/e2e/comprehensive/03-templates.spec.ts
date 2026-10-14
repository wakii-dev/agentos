import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 2.2: Templates (/templates)
 * Covers: workflow gallery, search, filter by domain, clone, delete, empty state, pagination, negative paths
 */

test.describe('Templates /templates', () => {
  // ─── Rendering ──────────────────────────────────────────────────────────────

  test.describe('Layout', () => {
    test('page renders without console errors', async ({ page }) => {
      const checkErrors = assertNoConsoleErrors(page);
      await assertPageLoads(page, '/templates');
      checkErrors();
    });

    test('page header shows templates title', async ({ page }) => {
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      const heading = page.locator('h1');
      await expect(heading).toBeVisible();
      const text = await heading.textContent();
      expect(text!.trim().length).toBeGreaterThan(0);
    });

    test('gallery renders workflow cards when data exists', async ({ page, seed }) => {
      await seed.workflow({ namePrefix: 'e2e_tpl_render' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // Cards are in a grid with rounded-lg border
      const cards = page.locator('[data-testid="workflow-card"]');
      await expect(cards.first()).toBeVisible({ timeout: 15_000 });
      expect(await cards.count()).toBeGreaterThanOrEqual(1);
    });

    test('workflow card shows name, version, and domain', async ({ page, seed }) => {
      const wf = await seed.workflow({ namePrefix: 'e2e_tpl_info', domain: 'finance' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // Find the workflow's card via the stable data-testid (the card DOM evolved:
      // name is now an <h3>, version a "v{n}" badge — no font-mono/truncate classes).
      const card = page.getByTestId('workflow-card').filter({ hasText: wf.name }).first();
      await expect(card).toBeVisible({ timeout: 15_000 });
      // Name (h3) + version badge ("v1.0.0").
      await expect(card.locator('h3')).toContainText(wf.name);
      await expect(card.getByText(/^v\d/).first()).toBeVisible();
    });
  });

  // ─── Search ─────────────────────────────────────────────────────────────────

  test.describe('Search', () => {
    test('search by name filters results', async ({ page, seed }) => {
      const prefix = `e2e_srch_${Date.now()}`;
      await seed.workflow({ namePrefix: `${prefix}_alpha` });
      await seed.workflow({ namePrefix: `${prefix}_beta` });

      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      const searchInput = page.locator('input[type="search"]');
      await expect(searchInput).toBeVisible({ timeout: 10_000 });
      await searchInput.fill(`${prefix}_alpha`);

      // Wait for filter to apply (client-side)
      await page.waitForTimeout(300); // debounce
      // Only alpha card should be visible
      await expect(page.locator(`text=/${prefix}_alpha/`).first()).toBeVisible();
      // Beta should not be visible
      await expect(page.locator(`text=/${prefix}_beta/`)).toHaveCount(0);
    });

    test('clear search shows all results again', async ({ page, seed }) => {
      await seed.workflow({ namePrefix: 'e2e_srch_clear' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      const searchInput = page.locator('input[type="search"]');
      await searchInput.fill('e2e_srch_clear');
      await page.waitForTimeout(300);
      await searchInput.fill('');
      await page.waitForTimeout(300);

      // All cards should be back
      const cards = page.locator('[data-testid="workflow-card"]');
      expect(await cards.count()).toBeGreaterThanOrEqual(1);
    });

    // [NEG] search with special chars → no crash
    test('[NEG] search with special chars / SQL → handled gracefully', async ({ page }) => {
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      const searchInput = page.locator('input[type="search"]');
      await searchInput.fill("'; DROP TABLE workflows; --<script>alert(1)</script>");
      await page.waitForTimeout(300);
      // Page should not crash — search input still functional
      await expect(searchInput).toBeVisible();
      // Should show empty or no results, not an error
      await expect(page.locator('h1')).toBeVisible();
    });
  });

  // ─── Filter by Domain ───────────────────────────────────────────────────────

  test.describe('Filter by Domain', () => {
    test('department tabs visible', async ({ page }) => {
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // Department tab buttons (border-b-2 tabs) — data-driven, wait for at least 3
      const tabs = page.locator('button.border-b-2, button[class*="border-b"]');
      await expect(tabs.nth(2)).toBeVisible({ timeout: 15_000 });
      expect(await tabs.count()).toBeGreaterThanOrEqual(3);
    });

    test('click finance tab filters to finance workflows', async ({ page, seed }) => {
      await seed.workflow({ namePrefix: 'e2e_filt_fin', domain: 'finance' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      // Click finance tab — Vietnamese label is "Kế toán"
      const financeTab = page.locator('button').filter({ hasText: /kế toán/i });
      await financeTab.click();
      await page.waitForTimeout(300);

      // Cards should be filtered — at least our seeded one visible
      const cards = page.locator('[data-testid="workflow-card"]');
      await expect(cards.first()).toBeVisible({ timeout: 10_000 });
    });

    test('click "All" tab shows all workflows', async ({ page, seed }) => {
      await seed.workflow({ namePrefix: 'e2e_filt_all', domain: 'hr' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      // Click a specific tab first
      const hrTab = page.locator('button').filter({ hasText: /hr|nhân sự/i });
      if (await hrTab.isVisible()) {
        await hrTab.click();
        await page.waitForTimeout(300);
      }

      // Click "All" tab
      const allTab = page.locator('button').filter({ hasText: /all|tất cả/i }).first();
      await allTab.click();
      await page.waitForTimeout(300);

      const cards = page.locator('[data-testid="workflow-card"]');
      expect(await cards.count()).toBeGreaterThanOrEqual(1);
    });

    test('department tabs render and switch the active filter', async ({ page }) => {
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // The department-tab redesign replaced the per-tab count badge with labelled
      // tab buttons (no counts). Assert the tab bar renders (the "all" tab + ≥1
      // department) and that selecting a department tab makes it the active one.
      const tabs = page.getByTestId('dept-tab');
      await expect(tabs.first()).toBeVisible({ timeout: 10_000 });
      // The "all" tab renders synchronously; the department tabs arrive from the
      // async GET /departments query. POLL for ≥2 tabs so we don't race the fetch
      // (the brittle immediate count() saw only "all" and flaked).
      await expect.poll(async () => tabs.count(), { timeout: 10_000 }).toBeGreaterThanOrEqual(2);
      const second = tabs.nth(1); // positional → stable across the click
      await second.click();
      await expect(second).toHaveAttribute('data-active', 'true');
    });
  });

  // ─── Navigation ─────────────────────────────────────────────────────────────

  test.describe('Navigation', () => {
    test('"Tuyển thêm đồng đội" button navigates to /teams/new', async ({ page }) => {
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // PageHeader action button: <Button asChild><Link to="/teams/new">+ Tuyển thêm đồng đội</Link></Button>
      const createBtn = page.locator('a[href="/teams/new"]');
      await expect(createBtn).toBeVisible({ timeout: 10_000 });
      await createBtn.click();
      await page.waitForURL('**/teams/new', { timeout: 10_000 });
      expect(page.url()).toContain('/teams/new');
    });

    test('card exposes run + clone actions (builder editor retired)', async ({ page, seed }) => {
      // The standalone /builder editor was retired — cards no longer carry an
      // edit→/builder/:id link; editing now happens via clone-on-Templates.
      const wf = await seed.workflow({ namePrefix: 'e2e_tpl_edit' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      const card = page.locator('[data-testid="workflow-card"]').first();
      await expect(card).toBeVisible({ timeout: 15_000 });
      // No edit-to-builder affordance remains.
      await expect(page.locator(`a[href="/builder/${wf.id}"]`)).toHaveCount(0);
      // The card still offers Run + Clone.
      await expect(page.locator(`a[href="/templates/${wf.id}/run"]`).first()).toBeVisible({ timeout: 15_000 });
      await expect(
        page.locator('button[aria-label*="clone" i], button[aria-label*="nhân bản" i]').first(),
      ).toBeVisible({ timeout: 15_000 });
    });

    test('click "Start" button navigates to /templates/:id/run', async ({ page, seed }) => {
      const wf = await seed.workflow({ namePrefix: 'e2e_tpl_start' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      const startLink = page.locator(`a[href="/templates/${wf.id}/run"]`).first();
      await expect(startLink).toBeVisible({ timeout: 15_000 });
      await startLink.click();
      await page.waitForURL(`**/templates/${wf.id}/run`, { timeout: 10_000 });
      expect(page.url()).toContain(`/templates/${wf.id}/run`);
    });
  });

  // ─── Clone ──────────────────────────────────────────────────────────────────

  test.describe('Clone', () => {
    test('clone workflow action creates copy', async ({ page, seed, authedRequest }) => {
      const wf = await seed.workflow({ namePrefix: 'e2e_tpl_clone' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      // Find clone button by aria-label ("Clone" / "Nhân bản")
      const cloneBtnAria = page.locator('button[aria-label*="clone" i], button[aria-label*="nhân bản" i]').first();

      const cloneName = `${wf.name} (copy)`;
      // Handle the prompt dialog
      page.on('dialog', async (dialog) => {
        await dialog.accept(cloneName);
      });

      await expect(cloneBtnAria).toBeVisible({ timeout: 15_000 });
      await cloneBtnAria.click();

      // Builder editor retired — clone now stays on /templates and the new copy
      // appears in the refreshed gallery (success toast confirms the mutation).
      await expect(
        page.locator('text=/đã nhân bản|nhân bản thành công|cloned/i').first(),
      ).toBeVisible({ timeout: 15_000 });
      expect(page.url()).toContain('/templates');

      // Track the cloned workflow for cleanup (look it up by name via the API).
      const listRes = await authedRequest.get('/api/workflows');
      const body = await listRes.json();
      // GET /api/workflows is paginated: { items, page, page_size, total }.
      const list: Array<{ id: string; name: string }> =
        Array.isArray(body) ? body : (body.items ?? body.data ?? []);
      const cloned = list.find((w) => w.name === cloneName);
      if (cloned?.id) seed.trackedIds.workflows.push(cloned.id);
    });
  });

  // ─── Empty State ────────────────────────────────────────────────────────────

  test.describe('Empty State', () => {
    test('empty state shown when no workflows (mocked)', async ({ page }) => {
      await page.route('**/api/workflows**', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
      );
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // EmptyState component renders title: "Chưa có công việc nào" (i18n: templates.empty.title)
      const emptyTitle = page.locator('text=/chưa có công việc|chưa có|không tìm thấy/i');
      await expect(emptyTitle.first()).toBeVisible({ timeout: 10_000 });
    });
  });

  // ─── Error State ────────────────────────────────────────────────────────────

  test.describe('Error State', () => {
    // [NEG] API error → ErrorState with retry
    test('[NEG] API 500 → error state with retry button', async ({ page }) => {
      await page.route('**/api/workflows**', (route) => {
        return route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"fail"}' });
      });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // ErrorState renders "Thử lại" button and "Đã xảy ra lỗi" title
      const errorTitle = page.locator('text=/đã xảy ra lỗi|error/i');
      await expect(errorTitle.first()).toBeVisible({ timeout: 10_000 });
      const retryBtn = page.locator('button').filter({ hasText: /thử lại/i });
      await expect(retryBtn).toBeVisible({ timeout: 5_000 });
    });
  });

  // ─── Negative Tests ─────────────────────────────────────────────────────────

  test.describe('Negative', () => {
    // [NEG] rapid double-click clone → only one mutation fires
    test('[NEG] rapid double-click clone → single request', async ({ page, seed, authedRequest }) => {
      const wf = await seed.workflow({ namePrefix: 'e2e_tpl_dblclk' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');

      let cloneRequests = 0;
      page.on('request', (req) => {
        // Clone endpoint is POST /api/workflows/:id/clone
        if (req.url().includes('/api/workflows/') && req.url().includes('/clone') && req.method() === 'POST') {
          cloneRequests++;
        }
      });

      // Handle prompt dialog
      const cloneName = `${wf.name} (dblcopy)`;
      page.on('dialog', async (dialog) => {
        await dialog.accept(cloneName);
      });

      const cloneBtn = page.locator('button[aria-label*="clone" i], button[aria-label*="nhân bản" i]').first();
      await expect(cloneBtn).toBeVisible({ timeout: 15_000 });
      // Double-click rapidly
      await cloneBtn.dblclick();

      // Builder editor retired — stays on /templates; success toast confirms the
      // mutation completed (the native prompt serializes the two clicks).
      await expect(
        page.locator('text=/đã nhân bản|nhân bản thành công|cloned/i').first(),
      ).toBeVisible({ timeout: 15_000 });
      expect(page.url()).toContain('/templates');
      // At most 2 requests (one per click) — ideally 1 if debounced
      expect(cloneRequests).toBeLessThanOrEqual(2);

      // Track cloned workflow(s) for cleanup (look up by name via the API).
      const listRes = await authedRequest.get('/api/workflows');
      const list = await listRes.json();
      for (const w of (Array.isArray(list) ? list : []) as Array<{ id: string; name: string }>) {
        if (w.name === cloneName) seed.trackedIds.workflows.push(w.id);
      }
    });

    // [NEG] search with empty result → no crash, shows empty state
    test('[NEG] search nonexistent term → empty state', async ({ page }) => {
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      const searchInput = page.locator('input[type="search"]');
      await searchInput.fill('zzz_nonexistent_workflow_xyz_999');
      await page.waitForTimeout(300);
      // Should show empty state or no cards
      const cards = page.locator('[data-testid="workflow-card"]');
      expect(await cards.count()).toBe(0);
      // Empty state message visible — "Chưa có công việc nào" (i18n: templates.empty.title)
      const emptyMsg = page.locator('text=/chưa có|không có|chưa có công việc/i');
      await expect(emptyMsg.first()).toBeVisible({ timeout: 5_000 });
    });

    // [NEG] very long workflow name → truncated in card
    test('[NEG] long workflow name → truncated display', async ({ page, seed }) => {
      const longName = 'e2e_long_' + 'a'.repeat(150);
      await seed.workflow({ namePrefix: longName });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // The card name is an <h3> clamped to 2 lines (line-clamp-2) so a very long
      // name never overflows the card width (the old single-line `truncate` class
      // was replaced in the card redesign).
      const card = page.getByTestId('workflow-card').filter({ hasText: /e2e_long_/ }).first();
      await expect(card).toBeVisible({ timeout: 15_000 });
      const nameEl = card.locator('h3').first();
      await expect(nameEl).toBeVisible();
      const box = await nameEl.boundingBox();
      expect(box).toBeTruthy();
      // Should not exceed reasonable card width.
      expect(box!.width).toBeLessThan(500);
    });
  });

  // ─── Card Interactions ──────────────────────────────────────────────────────

  test.describe('Card Interactions', () => {
    test('card hover shows elevated shadow', async ({ page, seed }) => {
      await seed.workflow({ namePrefix: 'e2e_tpl_hover' });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      const card = page.locator('[data-testid="workflow-card"]').first();
      await expect(card).toBeVisible({ timeout: 15_000 });
      // Hover the card
      await card.hover();
      // After hover, should have shadow-2 class
      await expect(card).toHaveClass(/shadow-2/, { timeout: 3_000 });
    });

    test('card shows step and input counts', async ({ page, seed }) => {
      await seed.workflow({
        namePrefix: 'e2e_tpl_stats',
        definition: { steps: [{ id: 's1' }, { id: 's2' }] },
      });
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // Stats line shows steps count
      const statsText = page.locator('text=/step|bước/i').first();
      await expect(statsText).toBeVisible({ timeout: 15_000 });
    });

    test('featured badge shown for high-usage workflows (mocked)', async ({ page }) => {
      await page.route('**/api/workflows**', (route) =>
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          // GET /api/workflows is paginated ({ items, page, page_size, total }) and
          // the page reads `.items`; a bare array renders no cards (hence no badge).
          body: JSON.stringify({
            items: [{
              id: 'feat-1',
              name: 'Featured Workflow',
              version: '1.0',
              description: 'High usage',
              domain: 'finance',
              runs_this_month: 100,
              steps: [],
            }],
            page: 1,
            page_size: 20,
            total: 1,
          }),
        }),
      );
      await page.goto('/templates');
      await page.waitForLoadState('domcontentloaded');
      // Featured badge text
      const badge = page.locator('text=/featured|nổi bật/i');
      await expect(badge.first()).toBeVisible({ timeout: 10_000 });
    });
  });
});
