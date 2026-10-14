import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Builder retirement — /builder/:templateId canvas.
 *
 * The ReactFlow visual canvas (nodes, edges, zoom, minimap, auto-layout) was
 * RETIRED with the rest of the node-graph builder. App.tsx:93-95 now redirects
 * `/builder/:templateId` to the AI-native `/teams` flow; the canvas is no longer
 * rendered. The previous canvas/node/edge/control assertions tested a removed
 * UI, so this spec asserts the redirect instead.
 */

const WORKFLOW_ID = 'finance.tax_reconciliation.v2';

test.describe('Builder Canvas /builder/:templateId (retired → /teams)', () => {
  test('/builder/:templateId redirects to /teams', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForURL('**/teams', { timeout: 15_000 });
    expect(page.url()).toContain('/teams');
    expect(page.url()).not.toContain('/builder');
  });
});
