/**
 * Admin setup: opt the SINGLE tenant `fptshop` (the chain finance.lead authenticates
 * as — see auth.tenant_of) into the per-tenant `intake.structured` flag ("Cổng vào"),
 * via the real Admin → Settings UI (platform.admin session). This is the documented
 * operator prerequisite for the structured Intake Mapping Layer and is required to
 * drive the real ALEPAY đối-soát through the intake front door on a local cluster.
 * Scope is deliberately one tenant — not a cross-tenant change.
 */
import { test, expect } from '@playwright/test';

const TENANT = 'fptshop'; // finance.lead's chain claim → tenant boundary.

test.describe('admin — enable intake.structured for fptshop', () => {
  test(`toggle intake.structured ON for ${TENANT}`, async ({ page }) => {
    test.setTimeout(90_000);
    await page.goto('/admin/settings');

    const tenantSelect = page.getByTestId('flag-tenant-select');
    await expect(tenantSelect).toBeVisible({ timeout: 20_000 });

    // Select the fptshop tenant by its visible label (Radix Select).
    await tenantSelect.click();
    const option = page.locator('[role="option"]').filter({ hasText: new RegExp(TENANT, 'i') }).first();
    await expect(option).toBeVisible({ timeout: 10_000 });
    await option.click();

    const toggle = page.getByTestId('flag-toggle-intake.structured');
    await expect(toggle).toBeVisible({ timeout: 10_000 });
    const state = await toggle.getAttribute('aria-checked');
    if (state !== 'true') {
      await toggle.click();
      // intake.structured is NOT security-sensitive → no confirm modal.
      await expect(toggle).toHaveAttribute('aria-checked', 'true', { timeout: 10_000 });
      console.log(`ENABLED intake.structured for tenant: ${TENANT}`);
    } else {
      console.log(`already ON for tenant: ${TENANT}`);
    }
  });
});
