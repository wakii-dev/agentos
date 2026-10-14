import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Builder retirement — /builder/:templateId node interaction.
 *
 * Node selection + AgentConfigPanel (the field-type editor for the visual
 * builder) was RETIRED with the node-graph builder. App.tsx:93-95 now redirects
 * `/builder/:templateId` to the AI-native `/teams` flow; there is no canvas, no
 * selectable nodes, and no AgentConfigPanel. The previous node/panel/field-type
 * assertions tested a removed UI, so this spec asserts the redirect instead.
 */

const WORKFLOW_ID = 'finance.tax_reconciliation.v2';

test.describe('Builder Nodes /builder/:templateId (retired → /teams)', () => {
  test('/builder/:templateId redirects to /teams (no canvas/nodes)', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForURL('**/teams', { timeout: 15_000 });
    expect(page.url()).toContain('/teams');
    // The retired canvas must not render.
    await expect(page.locator('.react-flow')).toHaveCount(0);
  });
});
