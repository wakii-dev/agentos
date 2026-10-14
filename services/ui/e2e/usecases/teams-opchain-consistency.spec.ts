/**
 * E2E — ONE shared "Các bước xử lý" editor (OpChainEditorCore) across the teams/new
 * wizard (plan docs/plans/opchain-shared-editor-2026-06-21.html; invariant
 * .kiro/steering/rules.md §3.5 (INV-2).
 *
 * The refactor (A0–A2) made Phân tích (intake), Đề xuất (proposal card) and Đặc tả
 * (agent spec form) all render the SAME `OpChainEditorCore` via thin Containers. This
 * spec PROVES it on the REAL UI against the REAL API: drive teams/new to the propose
 * phase (real LLM builder), then assert the shared core surface (testid `op-chain-editor`
 * + per-op `op-row-*` / `op-summary-*` cards) renders BOTH on the Đề xuất proposal card
 * AND on the Đặc tả spec tab — and that on Đặc tả the op-chain is the PRIMARY surface
 * (it precedes the `agent-spec-advanced` technical disclosure: friendly-first).
 *
 * LLM-dependent + slow (Claude analyse/propose) → runs in the `opchain-consistency`
 * project (high timeout, finance.lead). The shared-core assertions themselves are
 * deterministic once a team is proposed. Screenshots are kept under
 * e2e/artifacts/phase3/opchain-consistency/ for human re-verification.
 */
import { test, expect } from '../fixtures/base.fixture';
import { driveToPropose, shotDirFor, screen } from './_usecase-harness';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
// usecase5 (web export) reliably makes the LLM builder compose a multi-agent team
// carrying operations[] — the same doc the fetch-source lane uses.
const REQ_DOC = path.resolve(__dirname, '../../../../docs/specs/usecase-requirements/usecase5-web_export.docx');

test.describe('teams/new — ONE shared op-chain editor (Đề xuất + Đặc tả)', () => {
  test('the same OpChainEditorCore renders on the proposal card AND the spec tab (friendly-first)', async ({ page, authedRequest }) => {
    const dir = shotDirFor('opchain-consistency');

    // ── Drive to the PROPOSE phase (real LLM builder) ────────────────────────────
    const sessionId = await driveToPropose(page, {
      usecase: 'opchain-consistency',
      teamName: 'E2E — OpChain shared editor',
      requirementDoc: REQ_DOC,
    });

    // Pick (deterministically, via the API) an agent that carries operations[].
    const body = await (await authedRequest.get(`/api/v1/teams/${sessionId}`)).json();
    const agents: Array<{ id: string; agent_spec?: { operations?: unknown[] } }> =
      body?.data?.team_proposal?.agents ?? [];
    expect(agents.length, 'the LLM builder proposed agents').toBeGreaterThanOrEqual(1);
    const withOps = agents.find((a) => (a.agent_spec?.operations?.length ?? 0) > 0) ?? agents[0];
    expect(withOps?.id, 'an agent carrying operations[]').toBeTruthy();

    // ── SCREEN 1 — Đề xuất: the proposal card op-chain uses the shared core ───────
    const details = page.getByTestId(`agent-operations-${withOps.id}`);
    await expect(details).toBeVisible({ timeout: 15_000 });
    if (!(await details.evaluate((el) => (el as HTMLDetailsElement).open))) {
      await details.locator('summary').click();
    }
    // The shared OpChainEditorCore section renders (the SAME testid the intake editor uses).
    const proposeCore = details.getByTestId('op-chain-editor');
    await expect(proposeCore, 'Đề xuất renders the shared OpChainEditorCore').toBeVisible({ timeout: 10_000 });
    // At least one op card — an editable picker row (op-row-*) OR a read-only summary (op-summary-*).
    await expect(
      details.locator('[data-testid^="op-row-"], [data-testid^="op-summary-"]').first(),
      'Đề xuất shows at least one shared-core op card',
    ).toBeVisible({ timeout: 10_000 });
    await screen(page, dir, 1, 'propose-card-shared-core');

    // ── SCREEN 2 — Đặc tả: open the agent profile → spec tab → friendly-first ─────
    const card = details.locator('xpath=ancestor::div[@role="button"][1]');
    await expect(card).toBeVisible({ timeout: 10_000 });
    await card.locator('span').first().click(); // numbered avatar — never overlaps the dropdown
    await expect(page.getByTestId('agent-profile-panel')).toBeVisible({ timeout: 10_000 });
    await page.getByTestId('agent-spec-tab').click();
    const specForm = page.getByTestId('agent-spec-form');
    await expect(specForm, 'the Đặc tả spec form renders').toBeVisible({ timeout: 15_000 });

    // The op-chain core is present on the spec tab — the SAME shared surface.
    const specCore = specForm.getByTestId('op-chain-editor');
    await expect(specCore, 'Đặc tả renders the shared OpChainEditorCore').toBeVisible({ timeout: 10_000 });
    await expect(specForm.getByTestId('agent-spec-advanced'), 'the technical advanced disclosure exists').toBeVisible();

    // Friendly-first: the op-chain core PRECEDES the technical advanced disclosure in DOM order.
    const order = await specForm.evaluate((el) => {
      const core = el.querySelector('[data-testid="op-chain-editor"]');
      const adv = el.querySelector('[data-testid="agent-spec-advanced"]');
      if (!core || !adv) return 'missing';
      // DOCUMENT_POSITION_FOLLOWING (4): adv follows core → core is first (primary).
      return core.compareDocumentPosition(adv) & 4 ? 'core-first' : 'adv-first';
    });
    expect(order, 'Đặc tả is friendly-first (op-chain core precedes the technical advanced block)').toBe('core-first');
    await screen(page, dir, 2, 'spec-tab-shared-core-primary');

    // The technical inputs live INSIDE the advanced disclosure (not the primary surface).
    const inputsInAdvanced = await specForm.evaluate((el) => {
      const adv = el.querySelector('[data-testid="agent-spec-advanced"]');
      // an input-name-* OR the inputs section heading must be inside advanced
      return !!adv && !!adv.querySelector('[data-testid^="input-name-"], [data-testid^="output-name-"], [data-testid^="operation-row-"], [data-testid="add-operation"]');
    });
    expect(inputsInAdvanced, 'technical fields (inputs/outputs/raw ops) are inside agent-spec-advanced').toBe(true);
  });
});
