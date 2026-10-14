import { test, expect } from '../fixtures/base.fixture';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { selectDepartment } from '../helpers/team-creation-helpers';

/**
 * E2E Flow: AI-Native Team Creation — Happy Path
 *
 * Exercises the full 6-phase wizard: Recruit → Propose → Orchestrate → Train → Trial → Activate.
 * Requires backend running with LLM_MOCK=1 for deterministic AI responses.
 *
 * Uses route mocking to ensure deterministic responses regardless of backend state.
 */

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const FIXTURE_DIR = path.resolve(__dirname, '../fixtures/team-creation');
const FINANCE_DOC = path.join(FIXTURE_DIR, 'finance-ewallet-recon.docx');

/** Mock responses for deterministic testing */
const MOCK_ANALYSIS = {
  session_id: 'e2e-session-001',
  analysis: {
    confidence: 0.85,
    requirements: ['Fetch e-wallet transactions', 'Reconcile against ledger', 'Generate discrepancy report'],
    domain: 'finance',
    suggested_agents: ['data_fetcher', 'reconciler', 'reporter'],
  },
};

const MOCK_PROPOSE = {
  agents: [
    { id: 'agent-1', name: 'Data Fetcher', archetype: 'data_transfer', mission: 'Fetch e-wallet transaction data', config_draft: {} },
    { id: 'agent-2', name: 'Reconciler', archetype: 'validator', mission: 'Compare transactions against ledger', config_draft: {} },
    { id: 'agent-3', name: 'Reporter', archetype: 'reporter', mission: 'Generate discrepancy report', config_draft: {} },
  ],
  new_types_needed: [],
  orchestration: {
    nodes: [
      { id: 'n1', agent_id: 'agent-1', label: 'Data Fetcher' },
      { id: 'n2', agent_id: 'agent-2', label: 'Reconciler' },
      { id: 'n3', agent_id: 'agent-3', label: 'Reporter' },
    ],
    edges: [{ source: 'n1', target: 'n2' }, { source: 'n2', target: 'n3' }],
  },
};

const MOCK_DIRECTIVE = {
  directive_id: 'dir-001',
  interpretation: 'Add a validation step after the fetch operation',
  operations: [],
  changes: [{ type: 'add_agent', description: 'Insert Validator agent between Fetcher and Reconciler' }],
  preview_graph: MOCK_PROPOSE.orchestration,
  validation_errors: [],
  suggestions: ['add retry policy', 'set timeout to 30s'],
  clarification_needed: null,
};

// Directive-approve / undo client methods read data.current_graph.
const MOCK_GRAPH = MOCK_PROPOSE.orchestration;

const MOCK_TRIAL = {
  results: [
    { agent_name: 'Data Fetcher', status: 'pass', duration_ms: 1200, output_summary: 'Fetched 150 records' },
    { agent_name: 'Reconciler', status: 'pass', duration_ms: 800, output_summary: 'All records matched' },
    { agent_name: 'Reporter', status: 'pass', duration_ms: 400, output_summary: 'Report generated' },
  ],
};

const MOCK_ACTIVATE = { workflow_id: 'wf-e2e-001', status: 'activated', next_run: '2026-05-25T07:00:00Z' };

// The team API client wraps every endpoint in the `{ ok, data }` envelope and
// unwraps res.data (SoT redesign) — mocks must match. JSON-only helper; a tiny
// delay keeps the loading button mounted so the "Tiếp" click lands before the
// phase section unmounts (instant mocks otherwise detach mid-click).
const env = (data: unknown) => JSON.stringify({ ok: true, data });
async function slowJson(route: import('@playwright/test').Route, body: string, ms = 250) {
  await new Promise((r) => setTimeout(r, ms));
  await route.fulfill({ status: 200, contentType: 'application/json', body });
}

test.describe('Flow: AI-Native Team Creation', () => {
  test.beforeEach(async ({ page }) => {
    // Mock all team creation API endpoints for deterministic behavior
    await page.route('**/api/v1/teams/from-requirement', (route) => slowJson(route, env(MOCK_ANALYSIS)));
    // Bare `/v1/teams/{id}` meta route (PATCH=liveness probe, GET=rehydrate, DELETE).
    // Unmocked, the liveness PATCH 404s on the mock session id → SESSION_GONE resets
    // the wizard to phase 1. Single-segment match only (never `/teams/*/propose`).
    await page.route('**/api/v1/teams/*', (route) => {
      const m = route.request().method();
      if (m === 'PATCH') return slowJson(route, env({ ok: true }), 0);
      if (m === 'DELETE') return slowJson(route, env({ session_id: 'mock', deleted: true }), 0);
      if (m === 'GET') return slowJson(route, env({ session_id: 'mock', name: 'E2E', phase: 'recruit', status: 'draft', analysis: null, team_proposal: null, current_graph: null, activation: null }), 0);
      return route.fallback();
    });
    await page.route('**/api/v1/teams/*/propose', (route) => slowJson(route, env(MOCK_PROPOSE)));
    await page.route('**/api/v1/teams/*/directive', (route) => {
      if (route.request().method() === 'POST') {
        return slowJson(route, env(MOCK_DIRECTIVE));
      }
      return route.fallback();
    });
    await page.route('**/api/v1/teams/*/directive/approve', (route) =>
      slowJson(route, env({ applied: true, current_graph: MOCK_GRAPH })),
    );
    await page.route('**/api/v1/teams/*/directive/undo', (route) =>
      slowJson(route, env({ reverted: true, current_graph: MOCK_GRAPH })),
    );
    await page.route('**/api/v1/teams/*/trial', (route) => slowJson(route, env(MOCK_TRIAL)));
    await page.route('**/api/v1/teams/*/activate', (route) => slowJson(route, env(MOCK_ACTIVATE)));
    // Mock SSE stream (return empty to avoid hanging)
    await page.route('**/api/v1/teams/*/stream', (route) =>
      route.fulfill({ status: 200, contentType: 'text/event-stream', body: 'data: {"type":"connected"}\n\n' }),
    );
  });

  test('full 6-phase happy path — finance e-wallet reconciliation', async ({ page }) => {
    // Navigate to team creation page
    await page.goto('/teams/new');
    await expect(page.locator('h1')).toBeVisible({ timeout: 10_000 });

    // ── Phase 1: RECRUIT — Upload document ──
    const uploadZone = page.getByTestId('phase-1-upload');
    await expect(uploadZone).toBeVisible();

    // Team name is now required before analysis (gates the Analyze button).
    await page.getByTestId('tc-team-name').fill('E2E flow team');

    // Upload fixture file via file chooser
    const fileInput = page.locator('input[type="file"]');
    await fileInput.setInputFiles(FINANCE_DOC);

    // Click analyze/submit
    const submitBtn = page.locator('button').filter({ hasText: /submit|phân tích|analyze/i });
    await submitBtn.click();

    // Wait for confidence badge
    const badge = page.getByTestId('confidence-badge');
    await expect(badge).toBeVisible({ timeout: 10_000 });
    await expect(badge).toContainText('85%');

    // ── Phase 2: PROPOSE — Click continue to see agents ──
    const continueBtn = page.locator('button').filter({ hasText: /next|tiếp|continue/i }).first();
    await continueBtn.click();

    const agentsGrid = page.getByTestId('phase-2-agents');
    await expect(agentsGrid).toBeVisible({ timeout: 5_000 });
    // Should show 3 agent rows (the SoT UI renders each proposed agent as a direct
    // child <div role="button">, not a shadcn Card — match direct children).
    const cards = agentsGrid.locator('> div');
    await expect(cards).toHaveCount(3);

    // ── Phase 3: ORCHESTRATE + TRAIN — graph AND directive panel co-located ──
    // The SoT redesign collapsed the former separate orchestrate/train steps into
    // one phase (Điều phối): the graph and the team-directive panel both live here,
    // so there is NO extra continue click between them.
    const nextBtn2 = page.locator('button').filter({ hasText: /next|tiếp|continue/i }).first();
    await nextBtn2.click();

    const graph = page.getByTestId('phase-3-graph');
    await expect(graph).toBeVisible({ timeout: 5_000 });
    // Orchestrate diagram is now a React Flow (@xyflow/react) canvas — nodes render as
    // `.react-flow__node` (not the old `g[role="button"]`). Assert the orchestration
    // rendered a node per proposed agent. (The node-click → agent-profile-panel
    // interaction is exercised separately in 09-team-creation-real §C, which drives
    // the panel from the agent rows; React Flow node hit-testing is flaky to click
    // deterministically under fitView, so it is not re-asserted here.)
    await expect(graph.locator('.react-flow__node')).toHaveCount(3, { timeout: 5_000 });

    // Directive panel is on the SAME phase (no continue click).
    const directiveInput = page.getByTestId('directive-input');
    await expect(directiveInput).toBeVisible({ timeout: 5_000 });
    await directiveInput.fill('add validation step after fetch');
    const sendBtn = page.getByTestId('directive-submit');
    await sendBtn.click();

    // Preview should appear
    const preview = page.getByTestId('directive-preview');
    await expect(preview).toBeVisible({ timeout: 5_000 });
    // Approve
    const approveBtn = page.getByTestId('directive-approve');
    await approveBtn.click();
    // Preview disappears after approval
    await expect(preview).not.toBeVisible({ timeout: 5_000 });

    // ── Phase 4: TRIAL — Run trial ──
    const nextBtn4 = page.locator('button').filter({ hasText: /next|tiếp|continue/i }).first();
    await nextBtn4.click();

    const trialBtn = page.getByTestId('trial-run-button');
    await expect(trialBtn).toBeVisible({ timeout: 5_000 });
    await trialBtn.click();

    const results = page.getByTestId('trial-results');
    await expect(results).toBeVisible({ timeout: 10_000 });
    // Should have rows
    const rows = results.locator('tbody tr');
    await expect(rows).toHaveCount(3);

    // ── Phase 5: ACTIVATE — Fill form and submit ──
    const nextBtn5 = page.locator('button').filter({ hasText: /next|tiếp|continue/i }).first();
    await nextBtn5.click();

    const form = page.getByTestId('activate-form');
    await expect(form).toBeVisible({ timeout: 5_000 });

    await page.locator('#tc-schedule').fill('every weekday at 7am');
    // Departments field renders as a DB-driven checkbox group on a seeded backend
    // (free-text input when the catalog is empty) — handle both modes.
    await selectDepartment(page, 'accounting_longchau');
    await page.locator('#tc-supervisor').fill('Nguyen Van A');

    const activateBtn = page.getByTestId('activate-submit');
    await activateBtn.click();
    // R-22/T-22: activate-submit opens a confirm modal; confirm to fire the API.
    await expect(page.getByTestId('activate-confirm-modal')).toBeVisible({ timeout: 5_000 });
    await page.getByTestId('activate-confirm-yes').click();

    // Success state
    const success = page.getByTestId('activate-success');
    await expect(success).toBeVisible({ timeout: 10_000 });
    await expect(success).toContainText('wf-e2e-001');
  });
});
