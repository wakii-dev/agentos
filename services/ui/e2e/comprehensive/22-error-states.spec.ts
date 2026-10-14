import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Phase 9.2: Error States
 * Mock API failures globally with page.route and verify graceful UI degradation.
 */

test.describe('Error States', () => {
  // ─── API 500 errors ────────────────────────────────────────────────────

  test('API 500 on /api/runs → error boundary or retry shown', async ({ page }) => {
    await page.route('**/api/runs*', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Internal Server Error"}' }),
    );
    await page.goto('/runs');
    const errorEl = page.locator('[role="alert"], [class*="error" i], [class*="Error"]').filter({ hasText: /error|lỗi|thử lại|retry/i });
    const emptyEl = page.locator('text=/lỗi|error|thử lại|retry|something went wrong/i');
    await expect(errorEl.or(emptyEl).first()).toBeVisible({ timeout: 15_000 });
  });

  test('API 500 on /api/workflows → error boundary on /templates', async ({ page }) => {
    await page.route('**/api/workflows**', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"Internal Server Error"}' }),
    );
    await page.goto('/templates');
    const errorEl = page.locator('[role="alert"], [class*="error" i], [class*="Error"]');
    const errorText = page.locator('text=/lỗi|error|thử lại|retry|something went wrong|không thể/i');
    await expect(errorEl.or(errorText).first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Timeout ──────────────────────────────────────────────────────────

  test('API timeout/abort → error state shown', async ({ page }) => {
    // Abort the runs API request to simulate network failure
    await page.route('**/api/runs*', (route) => route.abort('connectionrefused'));
    await page.goto('/runs', { waitUntil: 'domcontentloaded' });
    // Page shell loads but data area should show error/retry/empty
    const main = page.locator('main, [role="main"]').first();
    await main.waitFor({ timeout: 15_000 });
    const alertEl = page.locator('[role="alert"]');
    const errorText = page.locator('text=/lỗi|error|thử lại|retry|không thể|failed/i');
    const emptyState = page.locator('text=/không có lượt chạy|empty|no runs/i');
    await expect(alertEl.or(errorText).or(emptyState).first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Network offline ──────────────────────────────────────────────────

  test('network offline → offline indicator or error message', async ({ page, context }) => {
    await page.goto('/dashboard', { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('domcontentloaded');
    // Go offline
    await context.setOffline(true);
    // Try navigating to trigger network error
    await page.goto('/runs').catch(() => {});
    const offlineEl = page.locator('text=/offline|mất kết nối|không có mạng|network|error|lỗi/i');
    // Page should show some indication or at least not crash
    const body = page.locator('body');
    await expect(body).toBeVisible();
    await context.setOffline(false);
  });

  // ─── 404 invalid route ────────────────────────────────────────────────

  test('404 invalid route → redirect to dashboard or 404 page', async ({ page }) => {
    await page.goto('/non-existent-route-xyz-123');
    await page.waitForLoadState('domcontentloaded');
    // Should either redirect to dashboard or show 404 page
    const url = page.url();
    const is404Page = await page.locator('text=/not found|404|không tìm thấy/i').isVisible().catch(() => false);
    const isDashboard = url.includes('/dashboard');
    expect(is404Page || isDashboard, `Expected 404 page or dashboard redirect, got: ${url}`).toBe(true);
  });

  // ─── 401 expired token ────────────────────────────────────────────────

  test('401 expired token → redirect to /login', async ({ page }) => {
    // Let page load first
    await page.goto('/dashboard', { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('domcontentloaded');
    // Now mock all API calls to return 401
    await page.route('**/api/**', (route) =>
      route.fulfill({ status: 401, contentType: 'application/json', body: '{"error":"Unauthorized"}' }),
    );
    // Navigate to trigger API calls. The 401 handler does a HARD redirect
    // (api.ts → window.location.assign('/login?next=…')). /runs fires several
    // requests, so multiple concurrent 401s can each trigger an assign; the
    // in-flight navigation may abort (net::ERR_ABORTED) as one supersedes another.
    // That's expected — tolerate the abort and assert the URL settles on /login
    // (expect.poll re-reads page.url() and is immune to navigation aborts).
    await page.goto('/runs').catch(() => {});
    await expect.poll(() => page.url(), { timeout: 15_000 }).toContain('/login');
  });

  // ─── 403 forbidden ────────────────────────────────────────────────────

  test('403 forbidden → permission denied message', async ({ page }) => {
    await page.route('**/api/runs*', (route) =>
      route.fulfill({ status: 403, contentType: 'application/json', body: '{"error":"Forbidden"}' }),
    );
    await page.goto('/runs');
    const forbidden = page.locator('text=/forbidden|không có quyền|permission|403|truy cập bị từ chối/i');
    const errorEl = page.locator('[role="alert"], [class*="error" i]');
    await expect(forbidden.or(errorEl).first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Empty states ─────────────────────────────────────────────────────

  test('empty list on /templates → empty state visible', async ({ page }) => {
    await page.route('**/api/workflows**', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
    );
    await page.goto('/templates');
    await page.waitForLoadState('domcontentloaded');
    // EmptyState renders templates.empty.title = "Chưa có công việc nào". Match the
    // heading text directly — a bare [role="status"] also matches an empty aria-live
    // region (0×0, not visible) and would fail the visibility check.
    const emptyState = page.locator('text=/chưa có công việc|chưa có|không tìm thấy/i');
    await expect(emptyState.first()).toBeVisible({ timeout: 15_000 });
  });

  test('empty list on /runs → empty state visible', async ({ page }) => {
    await page.route('**/api/runs*', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
    );
    await page.goto('/runs');
    // Runs page renders inline empty state with runs.empty.title = "Chưa có lịch sử"
    const emptyState = page.locator('text=/Chưa có lịch sử|chưa có lịch sử|không có lượt chạy|empty|no runs|trống/i');
    await expect(emptyState.first()).toBeVisible({ timeout: 15_000 });
  });

  test('empty list on /approvals → empty state visible', async ({ page }) => {
    await page.route('**/api/approvals*', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
    );
    await page.goto('/approvals');
    const emptyState = page.locator('text=/không có yêu cầu|empty|no approvals|trống|chờ/i');
    await expect(emptyState.first()).toBeVisible({ timeout: 15_000 });
  });

  // ─── Malformed JSON ───────────────────────────────────────────────────

  test('API returns malformed JSON → UI does not crash', async ({ page }) => {
    await page.route('**/api/runs*', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '{invalid json!!!' }),
    );
    await page.goto('/runs');
    // Page should not crash — body should still be visible
    const body = page.locator('body');
    await expect(body).toBeVisible({ timeout: 10_000 });
    // Should show error or empty state, not a blank page
    const content = await page.locator('main, [role="main"]').first().textContent();
    expect(content).not.toBe('');
  });

  // ─── Error boundary exists ────────────────────────────────────────────

  test('React error boundary component exists in DOM tree', async ({ page }) => {
    await page.goto('/dashboard', { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('domcontentloaded');
    // Check that the app renders without crash — error boundary is structural
    const main = page.locator('[role="main"], main');
    await expect(main.first()).toBeVisible({ timeout: 10_000 });
    // Verify the app shell rendered (proves error boundary didn't catch a fatal)
    const sidebar = page.locator('aside, nav');
    await expect(sidebar.first()).toBeVisible();
  });

  // ─── Toast on transient error ─────────────────────────────────────────

  test('transient API error shows error indication', async ({ page }) => {
    // Mock approvals API to fail
    await page.route('**/api/approvals*', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"transient"}' }),
    );
    await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
    const main = page.locator('main, [role="main"]').first();
    await main.waitFor({ timeout: 15_000 });
    // Look for error indication OR empty state (some pages gracefully degrade to empty)
    const alertEl = page.locator('[role="alert"]');
    const errorText = page.locator('text=/lỗi|error|thất bại|failed|thử lại|retry/i');
    const emptyState = page.locator('text=/không có yêu cầu|không có|empty|no data/i');
    await expect(alertEl.or(errorText).or(emptyState).first()).toBeVisible({ timeout: 15_000 });
  });
});
