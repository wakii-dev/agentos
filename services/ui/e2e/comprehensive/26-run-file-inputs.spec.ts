import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Regression — RunNew must render FILE inputs (and every declared param) for a
 * GENERIC workflow, not just session-gated tax workflows.
 *
 * Bug: an upload-source fetch agent declares a `file[]` input, but RunNew filtered
 * file inputs out of the params step and only rendered them in the
 * `requiresSessions && !liveMode` branch. So a generic workflow with a required
 * file input showed "no parameters needed", the run started without the file, and
 * the run then failed with a missing-input error. Two fixes:
 *   (a) backend `build_workflow_definition` / read-time fallback now derive the
 *       run-level inputs (free `${refs}`) so the workflow declares them; and
 *   (b) RunNew renders file inputs inline in the params step + blocks Start until
 *       every required input (incl. uploads) is provided.
 *
 * `contract_review.s4.v1` is a stable builtin: contract_file (file, required) +
 * contract_type (enum, required) + counterparty (string), no required_sessions.
 */
test.describe('Run New — file + param inputs render for generic workflows', () => {
  test.use({ storageState: 'e2e/.auth/finance.lead.json' });

  test('generic workflow run form shows the file upload + enum + string (not "no params")', async ({ page }) => {
    await page.goto('/templates/contract_review.s4.v1/run');
    await page.waitForLoadState('domcontentloaded');

    // The wizard + params step render.
    await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

    // The file upload (FileDrop → a hidden input[type=file]) is present in the
    // params step — this is the input that used to be dropped entirely.
    await expect
      .poll(() => page.locator('input[type="file"]').count(), { timeout: 10_000 })
      .toBeGreaterThanOrEqual(1);

    // …alongside the enum (contract_type) and string (counterparty) inputs.
    await expect(page.locator('#inp-contract_type')).toBeVisible({ timeout: 10_000 });
    await expect(page.locator('#inp-counterparty')).toBeVisible({ timeout: 10_000 });

    // The "no parameters needed" message must NOT appear (the bug's symptom).
    await expect(
      page.getByText(/không có tham số|no additional parameters/i),
    ).toHaveCount(0);
  });
});
