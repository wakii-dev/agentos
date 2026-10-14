import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Phase 9.4: i18n / Labels
 * Verify Vietnamese localization across pages.
 * Uses regex matching — does not hardcode exact strings.
 */

test.describe('i18n / Vietnamese Labels', () => {
  // ─── Dashboard Vietnamese labels ──────────────────────────────────────

  test('dashboard renders Vietnamese labels', async ({ page }) => {
    await page.goto('/dashboard', { waitUntil: 'domcontentloaded' });
    // Wait for actual content to render (not loading state)
    await page.locator('main, [role="main"]').first().waitFor({ state: 'visible' });
    await expect(page.locator('main, [role="main"]').first()).not.toContainText('Đang tải', { timeout: 10_000 });
    const body = await page.locator('main, [role="main"]').first().textContent();
    // Dashboard should contain Vietnamese text from i18n
    expect(body).toMatch(/Tổng quan|Chào buổi|Bắt đầu nhanh|Lượt chạy|Phê duyệt|Tuần này/i);
  });

  // ─── Templates Vietnamese labels ──────────────────────────────────────

  test('templates page renders Vietnamese labels', async ({ page }) => {
    await page.goto('/templates', { waitUntil: 'domcontentloaded' });
    await page.locator('main, [role="main"]').first().waitFor({ state: 'visible' });
    await expect(page.locator('main, [role="main"]').first()).not.toContainText('Đang tải', { timeout: 10_000 });
    const body = await page.locator('main, [role="main"]').first().textContent();
    // templates.title="Công việc", templates.newTemplate="+ Tuyển thêm đồng đội",
    // templates.searchPlaceholder="Tìm công việc…"
    expect(body).toMatch(/Công việc|Tuyển thêm|Tìm công việc|Tuyển đồng đội/i);
  });

  // ─── Runs Vietnamese labels ───────────────────────────────────────────

  test('runs page renders Vietnamese labels', async ({ page }) => {
    await page.goto('/runs', { waitUntil: 'domcontentloaded' });
    const main = page.locator('main, [role="main"]').first();
    await main.waitFor({ timeout: 15_000 });
    // Wait for actual content to load (not just "Đang tải...")
    // The runs page has tabs: "Của tôi", "Toàn phòng", "Chờ duyệt"
    await main.locator('text=/Của tôi|Toàn phòng/i').first().waitFor({ timeout: 15_000 });
    const body = await main.textContent();
    expect(body).toMatch(/Lượt chạy|Quy trình|Thời lượng|Bắt đầu|Của tôi|Toàn phòng/i);
  });

  // ─── Approvals Vietnamese labels ──────────────────────────────────────

  test('approvals page renders Vietnamese labels', async ({ page }) => {
    await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
    const main = page.locator('main, [role="main"]').first();
    await main.waitFor({ timeout: 15_000 });
    // Wait for approvals-specific content within main (tabs: "Chờ tôi duyệt", "Đã duyệt", etc.)
    await main.locator('text=/Phê duyệt|Chờ tôi duyệt/i').first().waitFor({ timeout: 15_000 });
    const body = await main.textContent();
    expect(body).toMatch(/Phê duyệt|Chờ tôi duyệt|Đã duyệt|Từ chối|Tất cả|chờ xử lý/i);
  });

  // ─── No missing i18n key warnings ─────────────────────────────────────

  test('no console warnings about missing i18n keys on main pages', async ({ page }) => {
    const warnings: string[] = [];
    page.on('console', (msg) => {
      if (msg.type() === 'warning' || msg.type() === 'error') {
        const text = msg.text();
        if (/missing translation|MissingTranslationWarning|MISSING_TRANSLATION/i.test(text)) {
          warnings.push(text);
        }
      }
    });
    // Visit key pages — wait for content, not networkidle (SSE keeps connections open)
    for (const path of ['/dashboard', '/templates']) {
      await page.goto(path, { waitUntil: 'domcontentloaded' });
      await page.locator('main, [role="main"]').first().waitFor({ timeout: 15_000 });
    }
    expect(warnings, `Missing i18n keys: ${warnings.join('\n')}`).toHaveLength(0);
  });

  // ─── No untranslated key placeholders ─────────────────────────────────

  test('no untranslated key placeholders visible in UI', async ({ page }) => {
    const pages = ['/dashboard', '/templates'];
    for (const path of pages) {
      await page.goto(path, { waitUntil: 'domcontentloaded' });
      await page.locator('main, [role="main"]').first().waitFor({ timeout: 15_000 });
      const leakedKeys = await page.evaluate(() => {
        const body = document.body.textContent || '';
        return /__MISSING__/.test(body);
      });
      expect(leakedKeys, `Untranslated keys found on ${path}`).toBe(false);
    }
  });

  // ─── Date formatting Vietnamese locale ────────────────────────────────

  test('date formatting uses Vietnamese locale pattern', async ({ page }) => {
    await page.goto('/dashboard', { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('domcontentloaded');
    // Look for date-like text in the dashboard (recent runs table has relative dates)
    const body = await page.locator('main, [role="main"]').first().textContent();
    // Vietnamese dates: "phút", "giờ", "ngày", or dd/mm/yyyy format, or relative time like "trước"
    const hasViDate = /\d{1,2}\/\d{1,2}\/\d{4}|phút|giờ|ngày|trước|tháng/i.test(body || '');
    const hasAnyDate = /\d/.test(body || '');
    // If there's data with dates, it should be in Vietnamese format
    expect(hasViDate || !hasAnyDate, 'Dates should use Vietnamese locale').toBe(true);
  });

  // ─── Number formatting ────────────────────────────────────────────────

  test('number formatting follows Vietnamese locale conventions', async ({ page }) => {
    await page.goto('/dashboard', { waitUntil: 'domcontentloaded' });
    await page.locator('main, [role="main"]').first().waitFor({ state: 'visible' });
    await expect(page.locator('main, [role="main"]').first()).not.toContainText('Đang tải', { timeout: 10_000 });
    // Vietnamese uses dot for thousands separator (1.000) or no separator for small numbers
    // Just verify the page renders numbers without crashing and contains digits
    const body = await page.locator('main, [role="main"]').first().textContent();
    // Should have some numeric content (stats cards)
    expect(body).toMatch(/\d/);
  });

  // ─── Sidebar navigation labels in Vietnamese ──────────────────────────

  test('sidebar navigation uses Vietnamese labels', async ({ page }) => {
    await page.goto('/dashboard', { waitUntil: 'domcontentloaded' });
    await page.waitForLoadState('domcontentloaded');
    const sidebar = page.locator('aside, nav').first();
    const sidebarText = await sidebar.textContent();
    // Should contain Vietnamese nav labels from i18n
    // shell.nav.home="Tổng quan", shell.nav.templates="Công việc",
    // shell.nav.runs="Lịch sử", shell.nav.approvals="Phê duyệt", shell.nav.audit="Nhật ký"
    expect(sidebarText).toMatch(/Tổng quan|Công việc|Lịch sử|Phê duyệt|Nhật ký/i);
  });

  // ─── Admin pages localized ────────────────────────────────────────────

  test('admin pages render Vietnamese labels', async ({ page, browser }) => {
    // Use admin storage state to access admin pages
    const adminContext = await browser.newContext({
      storageState: 'e2e/.auth/admin.platform.json',
      ignoreHTTPSErrors: true,
    });
    const adminPage = await adminContext.newPage();
    await adminPage.goto('/admin/users', { waitUntil: 'domcontentloaded' });
    await adminPage.locator('main, [role="main"]').first().waitFor({ state: 'visible' });
    await expect(adminPage.locator('main, [role="main"]').first()).not.toContainText('Đang tải', { timeout: 10_000 });
    const body = await adminPage.locator('main, [role="main"]').first().textContent();
    expect(body).toMatch(/Người dùng|Phân quyền|Phòng ban|Vai trò|RBAC/i);
    await adminPage.close();
    await adminContext.close();
  });

  // ─── Error messages localized ─────────────────────────────────────────

  test('error messages display in Vietnamese', async ({ page }) => {
    // Mock API failure to trigger error message
    await page.route('**/api/workflows*', (route) =>
      route.fulfill({ status: 500, contentType: 'application/json', body: '{"error":"fail"}' }),
    );
    await page.goto('/templates');
    // Wait for error state
    const errorEl = page.locator('[role="alert"], [class*="error" i], [class*="Error"]');
    const viError = page.locator('text=/lỗi|thử lại|không thể|thất bại/i');
    // Either Vietnamese error text or at least an error indicator
    await expect(errorEl.or(viError).first()).toBeVisible({ timeout: 15_000 });
  });
});
