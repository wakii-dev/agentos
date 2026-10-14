import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Builder retirement — CopilotPanel (/builder/:templateId).
 *
 * The CopilotPanel (the in-builder AI assistant that drafted/suggested node-graph
 * config and the AgentConfigPanel "Gợi ý config" button) was RETIRED with the
 * visual builder. App.tsx:93-95 now redirects `/builder/:templateId` to the
 * AI-native `/teams` flow; the copilot panel is no longer rendered. The previous
 * panel-visibility / suggest-API / draft-render / error-toast assertions tested a
 * removed UI, so this spec asserts the redirect instead. AI-assisted authoring
 * now lives in the `/teams` flow (see 25-ai-native-workflow.spec.ts).
 */

const WORKFLOW_ID = 'finance.tax_reconciliation.v2';

test.describe('Builder CopilotPanel /builder/:templateId (retired → /teams)', () => {
  test('/builder/:templateId redirects to /teams (no copilot panel)', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForURL('**/teams', { timeout: 15_000 });
    expect(page.url()).toContain('/teams');
    expect(page.url()).not.toContain('/builder');
    // The retired copilot panel must not render.
    await expect(page.getByTestId('copilot-panel')).toHaveCount(0);
  });
});
