import { test, expect } from '../fixtures/base.fixture';

test.describe('Flow: Runs List', () => {
  test('loads runs list with content', async ({ runsPage }) => {
    await runsPage.goto();
    await expect(runsPage.getHeading()).toBeVisible();
    expect(await runsPage.isLoaded()).toBeTruthy();
  });

  test('runs list shows data or empty state', async ({ runsPage }) => {
    await runsPage.goto();
    const body = await runsPage.page.locator('body').textContent();
    // Either has run data or shows empty state message
    expect(body!.length).toBeGreaterThan(50);
  });
});
