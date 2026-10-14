import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Builder retirement — BuilderToolbar + AgentPicker (/builder/:templateId).
 *
 * The BuilderToolbar (validate / save-draft / dry-run / publish actions, the
 * beforeunload guard) and the AgentPicker drag-to-add palette were RETIRED with
 * the visual builder. App.tsx:93-95 now redirects `/builder/:templateId` to the
 * AI-native `/teams` flow; there is no toolbar and no agent palette. The previous
 * toolbar-button / validate / publish / drag-to-add assertions tested a removed
 * UI, so this spec asserts the redirect instead. Authoring + publish actions now
 * live in the `/teams` flow (see 09-team-creation-real.spec.ts).
 */

const WORKFLOW_ID = 'finance.tax_reconciliation.v2';

test.describe('Builder Toolbar /builder/:templateId (retired → /teams)', () => {
  test('/builder/:templateId redirects to /teams (no builder toolbar)', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForURL('**/teams', { timeout: 15_000 });
    expect(page.url()).toContain('/teams');
    expect(page.url()).not.toContain('/builder');
    // The retired builder canvas (host of the toolbar) must not render.
    await expect(page.locator('.react-flow')).toHaveCount(0);
  });
});
