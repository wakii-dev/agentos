import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * Builder retirement — /builder entry.
 *
 * The visual node-graph builder (BuilderEntry workflow table + canvas) was
 * RETIRED in favour of the AI-native /teams flow. App.tsx:93-95 now redirects
 * `/builder` and `/builder/:templateId` to `/teams`; only the recording-studio
 * sub-routes under `/builder/agents/*` remain.
 *
 * The previous workflow-table / canvas / node assertions tested a UI that no
 * longer exists. This spec asserts the retirement: navigating to the legacy
 * builder entry redirects to /teams.
 */

test.describe('Builder Entry /builder (retired → /teams)', () => {
  test('/builder redirects to /teams', async ({ page }) => {
    await page.goto('/builder');
    await page.waitForURL('**/teams', { timeout: 15_000 });
    expect(page.url()).toContain('/teams');
    expect(page.url()).not.toContain('/builder');
  });
});
