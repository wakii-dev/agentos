import { test, expect } from '../fixtures/base.fixture';

test.describe('Flow: Builder', () => {
  test('builder entry page loads', async ({ builderPage }) => {
    await builderPage.goto();
    await expect(builderPage.getHeading()).toBeVisible();
    expect(await builderPage.isLoaded()).toBeTruthy();
  });

  // Known bug B2: Builder pageerror on render
  test.fixme('builder with template renders steps', async ({ builderPage }) => {
    await builderPage.goto('finance.tax_reconciliation.v2');
    await expect(builderPage.getStepNodes().first()).toBeVisible({ timeout: 10_000 });
  });
});
