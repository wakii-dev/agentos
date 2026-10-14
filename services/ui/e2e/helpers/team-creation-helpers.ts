import { expect, type Page } from '@playwright/test';

/**
 * Phase-5 (Activate) department-scope selection helper.
 *
 * The departments field renders in TWO modes (services/ui/src/pages-next/TeamCreation.tsx):
 *   - GROUP mode  — when the DB department catalog (GET /departments) is non-empty,
 *     `#tc-departments[role="group"]` renders per-department checkboxes, each wrapped in
 *     `<label data-testid="tc-dept-{slug}">`. Selecting a department = checking its box.
 *   - INPUT mode  — when the catalog is empty/loading, the old free-text
 *     `<Input id="tc-departments">` renders; selection = filling the input.
 *
 * On a seeded cluster the catalog is non-empty → GROUP mode. Locally without seed → INPUT.
 * This helper handles both so the same spec works regardless of which UI renders.
 *
 * Seeded slugs (services/runtime/migrations/sot_closeout.py _DEPARTMENT_SEED):
 *   finance, hr, procurement, bank
 */

/** Returns true when the departments field is rendered as the checkbox group. */
async function isGroupMode(page: Page): Promise<boolean> {
  return (await page.locator('#tc-departments[role="group"]').count()) > 0;
}

/**
 * Select a department in the Phase-5 activate form, tolerant of both UI modes.
 *
 * @param slug Preferred seeded slug (e.g. 'finance'). In GROUP mode, if a checkbox with
 *             that slug exists it is checked; otherwise the FIRST checkbox in the group is
 *             checked. In INPUT mode, the slug is filled into the free-text input.
 */
export async function selectDepartment(page: Page, slug = 'finance'): Promise<void> {
  if (await isGroupMode(page)) {
    const bySlug = page.getByTestId(`tc-dept-${slug}`);
    const target = (await bySlug.count()) > 0
      ? bySlug.locator('button[role="checkbox"]')
      : page.locator('#tc-departments button[role="checkbox"]').first();
    await target.click();
    await expect(target).toHaveAttribute('data-state', 'checked', { timeout: 3_000 });
  } else {
    const input = page.locator('#tc-departments');
    await input.fill(slug);
    await input.press('Tab');
  }
}

/**
 * Assert that a department selection is reflected in the form, tolerant of both modes.
 *
 * @param slug The slug that was selected. In GROUP mode asserts the checkbox is checked
 *             (falls back to "some checkbox is checked" when the exact slug isn't seeded).
 *             In INPUT mode asserts the input value equals the slug.
 */
export async function expectDepartmentSelected(page: Page, slug = 'finance'): Promise<void> {
  if (await isGroupMode(page)) {
    const bySlug = page.getByTestId(`tc-dept-${slug}`);
    if ((await bySlug.count()) > 0) {
      await expect(bySlug.locator('button[role="checkbox"]')).toHaveAttribute('data-state', 'checked');
    } else {
      await expect(page.locator('#tc-departments button[role="checkbox"][data-state="checked"]')).toHaveCount(1);
    }
  } else {
    expect(await page.locator('#tc-departments').inputValue()).toBe(slug);
  }
}
