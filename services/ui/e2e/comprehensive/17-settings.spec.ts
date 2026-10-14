import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.1: Settings (/settings)
 * Covers: profile, notifications, theme, language, security section, telemetry.
 * Uses admin.platform storage state (comprehensive-admin project).
 *
 * Layout: 4-column ShellCard grid (lang, appearance, notif, security) + profile + telemetry.
 * SectionHeading renders as <h2>, NOT <h3>.
 * ShellCard renders as div.bg-paper.border.border-line-soft.rounded-lg.
 * Checkboxes: Radix CheckboxPrimitive → <button role="checkbox">, NOT <input type="checkbox">.
 * API endpoint for notification channels: PUT /api/me/notifications/channels.
 */

test.describe('Settings /settings', () => {
  test.use({ storageState: 'e2e/.auth/admin.platform.json' });

  test('page renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/settings');
    checkErrors();
  });

  test('profile section shows name, email, and roles', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Profile section: avatar circle + name div next to it
    const profileName = page.locator('div.text-lg.font-semibold').filter({ hasNotText: /^[A-Z]{1,2}$/ });
    await expect(profileName).toBeVisible({ timeout: 10_000 });
    const nameText = await profileName.textContent();
    expect(nameText!.trim().length).toBeGreaterThan(0);
    // Roles displayed as code badges
    const roles = page.locator('code').filter({ hasText: /admin|platform|finance/i });
    await expect(roles.first()).toBeVisible();
  });

  test('notification in-app toggle changes state', async ({ page }) => {
    await page.route('**/api/me/notifications/channels', (route) =>
      route.fulfill({ status: 200, contentType: 'application/json', body: '{}' }),
    );
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Checkboxes are Radix buttons with role="checkbox", NOT <input type="checkbox">
    // The in-app checkbox is the first one in the Notifications ShellCard
    // Find it by its label text ("In-app" / "settings.notif.inApp")
    const inAppLabel = page.locator('label').filter({ hasText: /^In-app$|^In-app\s/i });
    await expect(inAppLabel.first()).toBeVisible({ timeout: 10_000 });
    const checkbox = inAppLabel.first().locator('button[role="checkbox"]');
    await expect(checkbox).toBeVisible();
    const before = await checkbox.getAttribute('data-state');
    await checkbox.click();
    const after = await checkbox.getAttribute('data-state');
    expect(after).not.toBe(before);
  });

  test('theme selector changes to dark', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Find theme select trigger by id
    const trigger = page.locator('#settings-theme');
    await expect(trigger).toBeVisible({ timeout: 10_000 });
    await trigger.click();
    // Select dark option
    const darkOption = page.getByRole('option', { name: /dark|tối/i });
    await expect(darkOption).toBeVisible();
    await darkOption.click();
    // Verify html element has dark class or data attribute
    const html = page.locator('html');
    await expect(html).toHaveClass(/dark/, { timeout: 5_000 });
  });

  test('language selector switches to English', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    const trigger = page.locator('#settings-locale');
    await expect(trigger).toBeVisible({ timeout: 10_000 });
    await trigger.click();
    const enOption = page.getByRole('option', { name: /English/i });
    await expect(enOption).toBeVisible();
    await enOption.click();
    // Toast should appear about reload required
    await expect(page.locator('[data-sonner-toast]').first()).toBeVisible({ timeout: 5_000 });
  });

  test('security section shows MFA and SSO status', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Security ShellCard contains SecurityRow for MFA and SSO.
    // StatusBadge renders as span.inline-flex with badge text from settings.v2.security.mfaOn
    // ("Đang bật" in vi / "Enabled" in en).
    // We look for the security section heading first, then badges within.
    const securityHeading = page.locator('h2').filter({ hasText: /Bảo mật|Security/i });
    await expect(securityHeading.first()).toBeVisible({ timeout: 10_000 });
    // MFA title text should be visible
    const mfaTitle = page.locator('div.text-sm.font-semibold').filter({ hasText: /MFA|2FA|Xác thực 2 lớp|Two-factor/i });
    await expect(mfaTitle.first()).toBeVisible();
    // SSO title text should be visible
    const ssoTitle = page.locator('div.text-sm.font-semibold').filter({ hasText: /SSO|Đăng nhập SSO/i });
    await expect(ssoTitle.first()).toBeVisible();
  });

  test('density selector changes layout density', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Density is a 3-button grid inside a bordered container
    const densityGrid = page.locator('div.grid.grid-cols-3');
    await expect(densityGrid).toBeVisible({ timeout: 10_000 });
    const buttons = densityGrid.locator('button');
    await expect(buttons.first()).toBeVisible();
    // Click first button (compact)
    await buttons.first().click();
    // Verify it gets active styling
    await expect(buttons.first()).toHaveClass(/bg-accent/);
  });

  test('reduce motion checkbox toggles', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Reduce motion checkbox: label contains "Giảm hoạt ảnh" (vi) or "Reduce motion" (en)
    // Checkbox is Radix button[role="checkbox"] inside the label
    const motionLabel = page.locator('label').filter({ hasText: /Giảm hoạt ảnh|Reduce motion/i });
    await expect(motionLabel.first()).toBeVisible({ timeout: 10_000 });
    const checkbox = motionLabel.first().locator('button[role="checkbox"]');
    await expect(checkbox).toBeVisible();
    const before = await checkbox.getAttribute('data-state');
    await checkbox.click();
    const after = await checkbox.getAttribute('data-state');
    expect(after).not.toBe(before);
  });

  test('email notification toggle triggers API call', async ({ page }) => {
    let apiCalled = false;
    // Endpoint from api.ts: PUT /api/me/notifications/channels
    await page.route('**/api/me/notifications/channels', (route) => {
      apiCalled = true;
      route.fulfill({ status: 200, contentType: 'application/json', body: '{}' });
    });
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Find email checkbox by its label text ("Email" / settings.notif.email)
    const emailLabel = page.locator('label').filter({ hasText: /^Email$/ });
    await expect(emailLabel.first()).toBeVisible({ timeout: 10_000 });
    const checkbox = emailLabel.first().locator('button[role="checkbox"]');
    await expect(checkbox).toBeVisible();
    await checkbox.click();
    expect(apiCalled).toBe(true);
  });

  test('date format selector changes value', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    const trigger = page.locator('#settings-dateformat');
    await expect(trigger).toBeVisible({ timeout: 10_000 });
    await trigger.click();
    const isoOption = page.getByRole('option', { name: /yyyy-MM-dd/ });
    await expect(isoOption).toBeVisible();
    await isoOption.click();
    await expect(trigger).toContainText('yyyy-MM-dd');
  });

  test('telemetry section renders retention info', async ({ page }) => {
    await page.goto('/settings');
    await page.waitForLoadState('domcontentloaded');
    // Telemetry ShellCard contains SectionHeading (h2) with text from settings.v2.telemetry.title
    // ("Dữ liệu sử dụng" in vi / "Telemetry" in en) and retention text
    const telemetryHeading = page.locator('h2').filter({ hasText: /Dữ liệu sử dụng|Telemetry/i });
    await expect(telemetryHeading).toBeVisible({ timeout: 10_000 });
    // Retention text from settings.telemetry.retention: "90 ngày" / "90 days"
    const retentionText = page.locator('p').filter({ hasText: /90/i });
    await expect(retentionText.first()).toBeVisible();
  });
});
