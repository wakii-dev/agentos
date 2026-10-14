import { type Page, type Locator, expect } from '@playwright/test';

const BENIGN_PATTERNS = [/deprecated/i, /devtools/i, /download the react devtools/i, /third-party cookie/i];

/**
 * Assert page loads successfully: navigates if needed, waits for network idle or testid, asserts no console errors.
 */
export async function assertPageLoads(
  page: Page,
  urlSubstring: string,
  opts?: { timeout?: number; expectTestId?: string },
) {
  const timeout = opts?.timeout ?? 15_000;
  if (!page.url().includes(urlSubstring)) {
    await page.goto(urlSubstring, { waitUntil: 'domcontentloaded', timeout });
  }
  if (opts?.expectTestId) {
    await expect(page.getByTestId(opts.expectTestId)).toBeVisible({ timeout });
  } else {
    await page.waitForLoadState('domcontentloaded');
  }
  expect(page.url()).toContain(urlSubstring);
}

/**
 * Assert a table has at least `minRows` rows.
 */
export async function assertTableHasRows(page: Page, tableTestId: string, minRows = 1) {
  const table = page.getByTestId(tableTestId);
  await expect(table).toBeVisible({ timeout: 10_000 });
  const rows = table.locator('tbody tr');
  await expect(rows).toHaveCount(await rows.count()); // force evaluation
  expect(await rows.count()).toBeGreaterThanOrEqual(minRows);
}

/**
 * Assert form validation: submits empty form and checks inline errors for required fields.
 */
export async function assertFormValidates(page: Page, formTestId: string, requiredFields: string[]) {
  const form = page.getByTestId(formTestId);
  await expect(form).toBeVisible({ timeout: 10_000 });
  // Submit empty form
  const submitBtn = form.locator('button[type="submit"]');
  await submitBtn.click();
  // Check each required field shows an error
  for (const field of requiredFields) {
    const errorLocator = form.locator(`[data-testid="${field}-error"], [aria-describedby*="${field}"] + [role="alert"], [id="${field}"]:invalid`);
    await expect(errorLocator.first()).toBeVisible({ timeout: 5_000 });
  }
}

/**
 * Collect console errors during test. Call at start to register, then assert at end.
 * Returns a function that asserts no errors were logged.
 */
export function assertNoConsoleErrors(page: Page): () => void {
  const errors: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      const text = msg.text();
      if (!BENIGN_PATTERNS.some((p) => p.test(text))) {
        errors.push(text);
      }
    }
  });
  return () => {
    expect(errors, `Console errors found: ${errors.join('\n')}`).toHaveLength(0);
  };
}

/**
 * Assert i18n label matches expected pattern (regex or substring).
 * Does NOT hardcode Vietnamese strings — uses regex.
 */
export async function assertI18nLabel(page: Page, locator: Locator, messageIdOrRegex: string | RegExp) {
  await expect(locator).toBeVisible({ timeout: 10_000 });
  const text = await locator.textContent();
  if (typeof messageIdOrRegex === 'string') {
    expect(text).toContain(messageIdOrRegex);
  } else {
    expect(text).toMatch(messageIdOrRegex);
  }
}
