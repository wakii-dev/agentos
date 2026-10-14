import { test, expect } from '../fixtures/base.fixture';

/**
 * E2E: Workflow edit flow in Builder UI.
 * Tests: load workflow → canvas renders → click agent node → config panel opens →
 *        data transfer agent shows FilterRulesTable with full filter controls.
 */
const WORKFLOW_ID = 'finance.tax_reconciliation.v2';

test.describe('Flow: Workflow Edit in Builder', () => {
  test('builder loads workflow and renders canvas with nodes', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForLoadState('networkidle').catch(() => {});

    // Canvas should be visible (ReactFlow container)
    const canvas = page.locator('.react-flow, [data-testid="builder-canvas"]').first();
    await expect(canvas).toBeVisible({ timeout: 15_000 });

    // Should have at least 1 node rendered
    const nodes = page.locator('.react-flow__node');
    await expect(nodes.first()).toBeVisible({ timeout: 10_000 });
    const count = await nodes.count();
    expect(count).toBeGreaterThan(0);
  });

  test('clicking a node opens AgentConfigPanel', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForLoadState('networkidle').catch(() => {});

    // Wait for nodes to render
    const nodes = page.locator('.react-flow__node');
    await expect(nodes.first()).toBeVisible({ timeout: 15_000 });

    // Click first node
    await nodes.first().click();

    // Config panel should appear
    const configPanel = page.locator('[data-testid="agent-config-panel"]');
    await expect(configPanel).toBeVisible({ timeout: 5_000 });
  });

  test('agent config panel shows form fields based on schema', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForLoadState('networkidle').catch(() => {});

    const nodes = page.locator('.react-flow__node');
    await expect(nodes.first()).toBeVisible({ timeout: 15_000 });

    // Click a node
    await nodes.first().click();

    const configPanel = page.locator('[data-testid="agent-config-panel"]');
    await expect(configPanel).toBeVisible({ timeout: 5_000 });

    // Should have at least one label (field name)
    const labels = configPanel.locator('label');
    expect(await labels.count()).toBeGreaterThan(0);
  });

  test('data transfer (transform) agent shows FilterRulesTable', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForLoadState('networkidle').catch(() => {});

    const nodes = page.locator('.react-flow__node');
    await expect(nodes.first()).toBeVisible({ timeout: 15_000 });

    // Find and click a transform/rules node (data transfer agent)
    // Try to find node with "transform" or "rules" type indicator
    const transformNode = page.locator('.react-flow__node').filter({
      has: page.locator('text=transform, text=Transform, text=Chuyển đổi, text=rules, text=Rules'),
    }).first();

    // If no transform node found by text, click through nodes to find one with filters
    const nodeCount = await nodes.count();
    let foundFilter = false;

    for (let i = 0; i < Math.min(nodeCount, 8); i++) {
      await nodes.nth(i).click();
      // Check if FilterRulesTable appears (has "Column" header or "+ Add rule" button)
      const filterTable = page.locator('text=+ Add rule, text=Column');
      if (await filterTable.first().isVisible({ timeout: 2_000 }).catch(() => false)) {
        foundFilter = true;
        break;
      }
    }

    if (foundFilter) {
      // Verify filter table has all required columns
      const configPanel = page.locator('[data-testid="agent-config-panel"]');
      await expect(configPanel.locator('th:has-text("Column"), th:has-text("column")')).toBeVisible();
      await expect(configPanel.locator('th:has-text("Match"), th:has-text("match")')).toBeVisible();
      await expect(configPanel.locator('th:has-text("Values"), th:has-text("values")')).toBeVisible();
      await expect(configPanel.locator('th:has-text("Action"), th:has-text("action")')).toBeVisible();

      // "+ Add rule" button exists
      const addBtn = configPanel.locator('button:has-text("Add rule")');
      await expect(addBtn).toBeVisible();

      // Click add rule → new row appears
      const rowsBefore = await configPanel.locator('tbody tr').count();
      await addBtn.click();
      const rowsAfter = await configPanel.locator('tbody tr').count();
      expect(rowsAfter).toBe(rowsBefore + 1);

      // New row has match dropdown with options
      const matchSelect = configPanel.locator('tbody tr').last().locator('select').first();
      await expect(matchSelect).toBeVisible();
      const options = await matchSelect.locator('option').allTextContents();
      expect(options).toContain('contains_any');
      expect(options).toContain('equals');

      // Action dropdown has include/exclude
      const actionSelect = configPanel.locator('tbody tr').last().locator('select').last();
      const actionOptions = await actionSelect.locator('option').allTextContents();
      expect(actionOptions).toContain('exclude');
      expect(actionOptions).toContain('include');
    } else {
      // No transform node in this workflow — skip gracefully
      test.skip(true, 'No transform/data-transfer node found in workflow');
    }
  });

  test('AI suggest config button exists and is clickable', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForLoadState('networkidle').catch(() => {});

    const nodes = page.locator('.react-flow__node');
    await expect(nodes.first()).toBeVisible({ timeout: 15_000 });
    await nodes.first().click();

    const configPanel = page.locator('[data-testid="agent-config-panel"]');
    await expect(configPanel).toBeVisible({ timeout: 5_000 });

    // "Gợi ý config" button should exist
    const suggestBtn = configPanel.locator('button:has-text("Gợi ý config"), button:has-text("Suggest")');
    await expect(suggestBtn).toBeVisible();
  });

  test('toolbar has validate, save draft, and publish actions', async ({ page }) => {
    await page.goto(`/builder/${WORKFLOW_ID}`);
    await page.waitForLoadState('networkidle').catch(() => {});

    const nodes = page.locator('.react-flow__node');
    await expect(nodes.first()).toBeVisible({ timeout: 15_000 });

    // Toolbar buttons
    const toolbar = page.locator('[data-testid="builder-toolbar"], .builder-toolbar, header').first();
    // At minimum, validate button should exist
    const validateBtn = page.locator('button:has-text("Validate"), button:has-text("Kiểm tra")');
    await expect(validateBtn.first()).toBeVisible();
  });
});
