import { test, expect } from '@playwright/test';

/**
 * M-P0-07 — Verify mobile sidebar focus trap keeps Tab focus inside <aside>.
 * Viewport: 375×667 (iPhone SE). Auth via storageState from auth.setup.ts.
 */

test.use({ viewport: { width: 375, height: 667 } });

test('mobile sidebar traps Tab focus within aside', async ({ page }) => {
  await page.goto('/dashboard');
  await page.waitForLoadState('domcontentloaded');

  // Open mobile menu
  const menuBtn = page.locator('button[aria-label="Open menu"], button[aria-label="Mở menu"]');
  await menuBtn.click();

  // Wait for aside to be visible (translate-x-0)
  const aside = page.locator('aside[aria-label="Main navigation"], aside[aria-label="Điều hướng chính"]');
  await expect(aside).toBeVisible();

  // Tab 20 times and verify focus stays inside aside
  for (let i = 0; i < 20; i++) {
    await page.keyboard.press('Tab');
    const isInside = await page.evaluate(() => {
      const el = document.activeElement;
      const sidebar = document.querySelector(
        'aside[aria-label="Main navigation"], aside[aria-label="Điều hướng chính"]',
      );
      return sidebar?.contains(el) ?? false;
    });
    expect(isInside, `Tab press ${i + 1}: focus escaped aside`).toBe(true);
  }
});
