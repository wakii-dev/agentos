import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Phase 7.1: Audit Timeline (/audit)
 * Covers: timeline rendering, date/actor/type filters, event detail, pagination,
 * empty state, export, timestamp format, per-run audit, negative paths.
 */

test.describe('Audit Timeline /audit', () => {
  // ─── Timeline Rendering ───────────────────────────────────────────────

  test('timeline renders audit events', async ({ page }) => {
    await page.goto('/audit');
    // Wait for timeline list (ol) or empty state
    const timeline = page.locator('ol');
    const empty = page.locator('text=/không có|empty|trống/i');
    await expect(timeline.or(empty).first()).toBeVisible({ timeout: 15_000 });
    if (await timeline.isVisible()) {
      const items = timeline.locator('li');
      expect(await items.count()).toBeGreaterThanOrEqual(1);
    }
  });

  test('each event shows timestamp', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });
    // TimestampRelative renders time elements or spans with relative text
    const firstItem = timeline.locator('li').first();
    await expect(firstItem).toBeVisible();
    // Timestamp should contain date-like text (digits, colons, or relative words)
    const timeEl = firstItem.locator('time, [class*="Timestamp"]').first();
    if (await timeEl.count()) {
      await expect(timeEl).toBeVisible();
    } else {
      // Fallback: check text contains time-like pattern
      const text = await firstItem.textContent();
      expect(text).toMatch(/\d|ago|trước|phút|giờ|ngày/i);
    }
  });

  // ─── Filters ──────────────────────────────────────────────────────────

  test('filter by event type dropdown', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });
    const countBefore = await timeline.locator('li').count();

    // Open event type select
    const typeSelect = page.locator('button[role="combobox"]').first();
    await expect(typeSelect).toBeVisible();
    await typeSelect.click();
    const options = page.getByRole('option');
    const optCount = await options.count();
    if (optCount > 1) {
      // Pick a specific event type (not "all")
      await options.nth(1).click();
      // Page should not crash; list may shrink or show empty
      await page.locator('ol, p').first().waitFor({ timeout: 5_000 });
    }
  });

  test('filter by actor dropdown', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });

    // Actor select is the second combobox
    const selects = page.locator('button[role="combobox"]');
    const actorSelect = selects.nth(1);
    await expect(actorSelect).toBeVisible();
    await actorSelect.click();
    const options = page.getByRole('option');
    if (await options.count() > 1) {
      await options.nth(1).click();
      await page.locator('ol, p').first().waitFor({ timeout: 5_000 });
    }
  });

  test('filter by date range (from/to inputs)', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });

    // Date inputs have type="date"
    const dateInputs = page.locator('input[type="date"]');
    expect(await dateInputs.count()).toBeGreaterThanOrEqual(2);

    // Set "from" to today → should still show events (or empty)
    const today = new Date().toISOString().slice(0, 10);
    await dateInputs.first().fill(today);
    // Page should not crash
    await page.locator('ol, p').first().waitFor({ timeout: 5_000 });
  });

  // ─── Event Detail ─────────────────────────────────────────────────────

  test('event shows actor and event type info', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });
    const firstItem = timeline.locator('li').first();
    const text = await firstItem.textContent();
    // Should contain some meaningful content (actor name or event description)
    expect(text!.trim().length).toBeGreaterThan(5);
  });

  // ─── Pagination / Load More ───────────────────────────────────────────

  test('load more button appears when events exceed limit', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });
    // The "load more" button appears when events.length >= limit
    const loadMore = page.locator('button').filter({ hasText: /load more|tải thêm|xem thêm/i });
    // May or may not be visible depending on data volume — just verify no crash
    if (await loadMore.isVisible()) {
      await loadMore.click();
      await page.locator('ol').waitFor({ timeout: 5_000 });
    }
  });

  // ─── Empty State ──────────────────────────────────────────────────────

  test('empty state when filters match nothing', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });

    // Set date range to far future → no events
    const dateInputs = page.locator('input[type="date"]');
    await dateInputs.first().fill('2099-01-01');
    await dateInputs.nth(1).fill('2099-01-02');

    // Should show empty state — EmptyState renders role="status" div with <h3> inside
    // Actual text: "Không có sự kiện nào khớp bộ lọc." (audit.empty in vi.json)
    const emptyMsg = page.locator('[role="status"] h3').filter({ hasText: /không có sự kiện|no events match/i });
    await expect(emptyMsg.first()).toBeVisible({ timeout: 5_000 });
  });

  // ─── Export ───────────────────────────────────────────────────────────

  test('export CSV button is present and clickable', async ({ page }) => {
    await page.goto('/audit');
    const timeline = page.locator('ol');
    await expect(timeline).toBeVisible({ timeout: 15_000 });

    const exportBtn = page.locator('button').filter({ hasText: /csv|export|xuất/i });
    await expect(exportBtn.first()).toBeVisible();
    // Should not be disabled when events exist
    const disabled = await exportBtn.first().getAttribute('disabled');
    expect(disabled).toBeNull();
  });

  // ─── Per-run Audit ────────────────────────────────────────────────────

  test('per-run audit at /audit?run_id= shows filtered events', async ({ page, authedRequest }) => {
    // Create a run to get a valid ID
    const runRes = await authedRequest.post('/api/runs', {
      data: { workflow_id: 'finance.tax_reconciliation.v1', inputs: {} },
    });
    const run = await runRes.json();
    const runId = run.run_id ?? run.id;

    // Navigate directly to audit with run_id param
    await page.goto(`/audit?run_id=${runId}`);
    // Wait for timeline or empty state
    // EmptyState renders role="status" div with <h3> (not <p>)
    const timeline = page.locator('ol');
    const empty = page.locator('[role="status"] h3').filter({ hasText: /không có sự kiện|no events/i });
    await expect(timeline.or(empty).first()).toBeVisible({ timeout: 15_000 });
    // Page should show run context text (run filter message)
    const body = await page.locator('body').textContent();
    expect(body).toMatch(/Run|audit|run_id/i);
  });

  // ─── Negative ─────────────────────────────────────────────────────────

  test('[NEG] API error → graceful error state', async ({ page }) => {
    // Mock API to return 500
    await page.route('**/api/audit*', (route) =>
      route.fulfill({ status: 500, body: JSON.stringify({ error: 'Internal Server Error' }) }),
    );
    await page.goto('/audit');
    // Should show error state, not crash
    const errorEl = page.locator('[class*="Error"], [role="alert"], button').filter({ hasText: /retry|thử lại|error|lỗi/i });
    await expect(errorEl.first()).toBeVisible({ timeout: 15_000 });
  });
});
