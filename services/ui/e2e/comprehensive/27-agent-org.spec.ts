import { test, expect } from './fixtures/comprehensive.fixture';

/**
 * "Nhân sự Agent" — org-chart (/agents/org). Spec docs/specs/agent-org-chart.html.
 * Verifies the Phòng → Tổ → Nhân viên tree renders (a scrollable HTML/CSS hierarchy —
 * the prior xyflow+dagre fit-all graph shrank to scale ~0.3 and read as a blank
 * canvas), shows departments/teams/personas, the role persona heads each Tổ, and
 * search filters.
 */
test.describe('Agent org-chart /agents/org', () => {
  test('renders the department → team diagram (personas collapsed) and expands on click', async ({ page }) => {
    await page.goto('/agents/org');
    const canvas = page.getByTestId('org-canvas');
    await expect(canvas).toBeVisible({ timeout: 15_000 });
    // Default view = Phòng → Tổ (personas collapsed so the tree stays readable).
    await expect(page.getByTestId('org-dept-node').first()).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId('org-team-node').first()).toBeVisible();
    const depts = await page.getByTestId('org-dept-node').count();
    const teams = await page.getByTestId('org-team-node').count();
    expect(depts).toBeGreaterThanOrEqual(5);
    expect(teams).toBeGreaterThanOrEqual(8);
    // Personas are NOT rendered until a Tổ is expanded.
    expect(await page.getByTestId('org-persona-node').count()).toBe(0);

    // Regression guard 1 — cards are WITHIN the canvas (not off-screen: `toBeVisible`
    // passes for a negative-x bounding box). Regression guard 2 — cards render at a
    // READABLE size, not microscopic specks (the old fit-all xyflow graph shrank the
    // tree to scale ~0.3 → 68px cards with ~4px text → looked blank). Both guards on
    // the department row.
    const canvasBox = await page.getByTestId('org-canvas').boundingBox();
    let onScreen = 0; let readable = 0;
    for (let i = 0; i < depts; i++) {
      const bb = await page.getByTestId('org-dept-node').nth(i).boundingBox();
      if (!bb || !canvasBox) continue;
      if (bb.x >= canvasBox.x - 8 && bb.x + bb.width <= canvasBox.x + canvasBox.width + 8) onScreen++;
      if (bb.width >= 45) readable++; // a 230px node must render ≥45px wide (zoom ≥0.2, not the 18px/0.07 blank)
    }
    expect(onScreen, 'department nodes framed inside the canvas').toBeGreaterThanOrEqual(depts - 1);
    expect(readable, 'department nodes render at a readable size (not microscopic)').toBeGreaterThanOrEqual(depts - 1);

    // "Hiện nhân viên" toggle reveals every Tổ's staff (persona nodes appear).
    await page.getByTestId('org-toggle-staff').click();
    await expect(page.getByTestId('org-persona-node').first()).toBeVisible({ timeout: 10_000 });
  });

  test('shows bilingual level words (Phòng/Tổ) and the ★ role persona', async ({ page }) => {
    await page.goto('/agents/org');
    await expect(page.getByTestId('org-canvas')).toBeVisible({ timeout: 15_000 });
    const dept = page.getByTestId('org-dept-node').first();
    await expect(dept).toBeVisible({ timeout: 15_000 });
    // A department node carries the level word "Phòng" (vi default).
    await expect(dept).toContainText(/Phòng/);
    // A team node names its archetype + its ★ role persona ("An …").
    const team = page.getByTestId('org-team-node').first();
    await expect(team).toContainText(/Tổ/);
    await expect(team).toContainText(/An /);
  });

  test('search narrows the diagram', async ({ page }) => {
    await page.goto('/agents/org');
    await expect(page.getByTestId('org-canvas')).toBeVisible({ timeout: 15_000 });
    await expect(page.getByTestId('org-team-node').first()).toBeVisible({ timeout: 15_000 });
    const before = await page.getByTestId('org-team-node').count();
    await page.getByTestId('org-search').fill('Đối soát');
    // After filtering to the reconcile Tổ, fewer teams remain (and at least one).
    await expect.poll(async () => page.getByTestId('org-team-node').count(), { timeout: 10_000 })
      .toBeLessThan(before);
    await expect(page.getByTestId('org-team-node').first()).toBeVisible();
  });

  test('[NEG] search with no match shows empty state, no crash', async ({ page }) => {
    await page.goto('/agents/org');
    await expect(page.getByTestId('org-canvas')).toBeVisible({ timeout: 15_000 });
    await page.getByTestId('org-search').fill('zzz_no_such_persona_xyz');
    await expect(page.getByTestId('org-canvas')).toContainText(/Không có kết quả|No results/, { timeout: 10_000 });
  });
});
