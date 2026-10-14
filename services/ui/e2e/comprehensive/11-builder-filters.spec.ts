import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Builder retirement — FilterRulesTable (/builder/:templateId).
 *
 * The FilterRulesTable (the transform-step filter-rule editor inside the visual
 * node-graph builder's AgentConfigPanel) was RETIRED with the rest of the
 * builder. App.tsx:93-95 now redirects `/builder/:templateId` to the AI-native
 * `/teams` flow; there is no canvas, no transform node, and no AgentConfigPanel,
 * so the FilterRulesTable cannot render. The previous render/headers/add-row/
 * dropdown/validation assertions tested a removed UI, so this spec asserts the
 * redirect instead. Workflow authoring now lives under `/teams` (see
 * 09-team-creation-real.spec.ts and 25-ai-native-workflow.spec.ts).
 */

const WORKFLOW_ID = 'finance.tax_reconciliation.v2';

test.describe('Builder FilterRulesTable /builder/:templateId (retired → /teams)', () => {
  test('/builder/:templateId redirects to /teams (no filter-rules editor)', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForURL('**/teams', { timeout: 15_000 });
    expect(page.url()).toContain('/teams');
    expect(page.url()).not.toContain('/builder');
    // The retired builder canvas (host of FilterRulesTable) must not render.
    await expect(page.locator('.react-flow')).toHaveCount(0);
  });
});
