/**
 * E2E — teams/new fetch-source dropdown is wired END-TO-END.
 *
 * Regression guard for the "blind fix" bug: switching a fetch agent's source via the
 * dropdown PERSISTED but the UI never reacted — the agent detail (Hồ sơ / Đặc tả)
 * didn't change, the "Dạy đồng đội" (teach) button didn't appear/disappear per type,
 * and the user "không đi tiếp được" (couldn't proceed).
 *
 * This spec drives the REAL teams/new creation flow to the propose phase (real LLM
 * builder → a team with at least one fetch agent), then exercises the DETERMINISTIC
 * (non-LLM) source dropdown + asserts the end-to-end behaviour:
 *   (a) source=recording → the teach button (agent-teach-btn) is visible in the panel;
 *   (b) switch to upload → the teach button is GONE and the upload note shows;
 *   (c) the proceed/"Tiếp" button is BLOCKED while a recording agent is untaught,
 *       and ALLOWED once every fetch agent is upload.
 *
 * LLM-dependent + slow (analyse/propose call Claude) → runs in the `fetch-source`
 * project (high timeout, like the `usecases-llm` lane). The source switch itself is
 * the non-LLM dropdown path, so the asserted behaviour is deterministic.
 */
import { test, expect } from '../fixtures/base.fixture';
import { driveToPropose } from './_usecase-harness';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
// usecase5 (web export) is an explicit "pull data from a web portal" task → the LLM
// builder reliably composes an agent carrying a `fetch` operation.
const REQ_DOC = path.resolve(__dirname, '../../../../docs/specs/usecase-requirements/usecase5-web_export.docx');

interface FetchAgent { id: string; opId: string; taught: boolean }

/**
 * Read the persisted team proposal from the API and return every fetch agent with
 * the id of its FIRST fetch operation (matches fetchSource()'s "first fetch op"
 * rule + the dropdown's `fetch-source-{agentId}-{opId}` testid). Deterministic —
 * no reliance on the LLM-composed agent names.
 */
async function fetchAgents(
  authedRequest: { get: (url: string) => Promise<{ json: () => Promise<any> }> },
  sessionId: string,
): Promise<FetchAgent[]> {
  const res = await authedRequest.get(`/api/v1/teams/${sessionId}`);
  const body = await res.json();
  const agents: any[] = body?.data?.team_proposal?.agents ?? [];
  const out: FetchAgent[] = [];
  for (const a of agents) {
    // Any agent CARRYING a fetch op is testable — the dropdown + the panel affordance
    // key off the fetch OP's source, not the archetype label (which the LLM varies).
    const ops: any[] = a?.agent_spec?.operations ?? [];
    const fetchOp = ops.find((op) => op?.kind === 'fetch');
    if (fetchOp?.id) {
      // A real (non-pending) recording_id means this agent was already taught — the
      // proceed-gate would NOT block on it, so prefer an untaught agent for the gate
      // assertion (avoids cross-run state on shared agent ids).
      const rid = a?.config_draft?.recording_id;
      const taught = typeof rid === 'string' && rid.length > 0 && !rid.startsWith('rec_pending_');
      out.push({ id: a.id, opId: fetchOp.id, taught });
    }
  }
  return out;
}

/** Set a fetch op's source via the on-card dropdown, waiting for the PATCH + the
 *  team-reload round-trip so the cards + panel reflect the new spec. */
async function setSource(
  page: import('@playwright/test').Page,
  agent: FetchAgent,
  source: 'recording' | 'upload' | 'api' | 'live',
): Promise<void> {
  // The dropdown lives inside the card's collapsible "Thao tác" <details>. Open it
  // (idempotent — clicking an already-open summary keeps it open via re-toggle, so
  // only open when closed) so the <select> is interactable.
  const details = page.getByTestId(`agent-operations-${agent.id}`);
  await expect(details).toBeVisible({ timeout: 15_000 });
  const isOpen = await details.evaluate((el) => (el as HTMLDetailsElement).open);
  if (!isOpen) await details.locator('summary').click();

  const select = page.getByTestId(`fetch-source-${agent.id}-${agent.opId}`);
  await expect(select).toBeVisible({ timeout: 10_000 });

  // The picker NO-OPs when the value is already the target (no PATCH fired) — so only
  // wait for the persist round-trip when the source will actually change.
  const current = await select.inputValue();
  if (current === source) return;

  // The dropdown PATCHes the op then reloads the team; wait for the persist call so
  // the subsequent panel render reflects the new source.
  const patch = page.waitForResponse(
    (r) => r.url().includes(`/operations/${agent.opId}/fetch-source`) && r.request().method() === 'PATCH',
    { timeout: 30_000 },
  );
  // The reloadTeam GET /v1/teams fires right after the PATCH; wait for it so the
  // cards/panel reflect the new spec. (NOT networkidle — the teams/new page holds a
  // persistent SSE stream, so networkidle never settles and would hang to the test
  // timeout.)
  const reload = page.waitForResponse(
    (r) => r.url().includes(`/v1/teams/`) && r.request().method() === 'GET',
    { timeout: 15_000 },
  ).catch(() => {});
  await select.selectOption(source);
  await patch;
  await reload;
  await page.waitForTimeout(500); // brief settle for the React re-render
}

/** Open the agent detail panel for a given card (click the card, NOT the dropdown). */
async function openPanel(
  page: import('@playwright/test').Page,
  agent: FetchAgent,
): Promise<void> {
  // Reach the card via its operations <details> ancestor (the card is the clickable
  // role="button" wrapper). Click the agent NAME area, away from the dropdown.
  const card = page.getByTestId(`agent-operations-${agent.id}`)
    .locator('xpath=ancestor::div[@role="button"][1]');
  await expect(card).toBeVisible({ timeout: 10_000 });
  // Click the numbered avatar bullet (top-left of the card) — never overlaps the
  // operations dropdown, which stops propagation anyway.
  await card.locator('span').first().click();
  await expect(page.getByTestId('agent-profile-panel')).toBeVisible({ timeout: 10_000 });
}

async function closePanel(page: import('@playwright/test').Page): Promise<void> {
  await page.keyboard.press('Escape');
  await expect(page.getByTestId('agent-profile-panel')).toBeHidden({ timeout: 10_000 });
}

test.describe('teams/new — fetch-source dropdown drives the UI end-to-end', () => {
  test('source switch updates the agent detail + teach button + proceed gate', async ({ page, authedRequest }) => {
    const sessionId = await driveToPropose(page, {
      usecase: 'fetch-source',
      teamName: 'E2E — Fetch source switch',
      requirementDoc: REQ_DOC,
    });

    const agents = await fetchAgents(authedRequest, sessionId);
    expect(agents.length, 'the LLM builder proposed at least one fetch agent').toBeGreaterThanOrEqual(1);
    // Prefer an UNTAUGHT fetch agent so the proceed-gate assertion (step c) is
    // deterministic regardless of cross-run recording state on shared agent ids.
    const target = agents.find((a) => !a.taught) ?? agents[0];

    // ── (a) source = recording → the teach button is visible in the detail panel ──
    await setSource(page, target, 'recording');
    await openPanel(page, target);
    await expect(
      page.getByTestId(`agent-source-label-${target.id}`),
      'the panel shows the current source label (detail reflects the dropdown)',
    ).toBeVisible({ timeout: 10_000 });
    await expect(
      page.getByTestId(`agent-teach-btn-${target.id}`),
      'recording source → the "Dạy đồng đội" teach button is shown',
    ).toBeVisible({ timeout: 10_000 });
    // No upload note while in recording mode.
    await expect(page.getByTestId(`agent-upload-note-${target.id}`)).toBeHidden();
    await closePanel(page);

    // ── (b) switch to upload → teach button GONE + the upload note shows ──────────
    await setSource(page, target, 'upload');
    await openPanel(page, target);
    await expect(
      page.getByTestId(`agent-source-label-${target.id}`),
      'the panel re-rendered with the new source',
    ).toBeVisible({ timeout: 10_000 });
    await expect(
      page.getByTestId(`agent-teach-btn-${target.id}`),
      'upload source → the teach button is GONE',
    ).toBeHidden({ timeout: 10_000 });
    await expect(
      page.getByTestId(`agent-upload-note-${target.id}`),
      'upload source → the "tải tệp lên khi chạy" note is shown',
    ).toBeVisible({ timeout: 10_000 });
    await closePanel(page);

    // ── (c) proceed gate: BLOCKED while a recording agent is untaught ─────────────
    // Put the target back to recording (untaught) → "Tiếp" must NOT advance.
    await setSource(page, target, 'recording');
    await page.getByTestId('propose-next').click();
    // A blocking toast appears and the wizard stays on the propose phase.
    await expect(page.getByTestId('phase-2-agents'), 'gate blocks: still on propose').toBeVisible({ timeout: 5_000 });
    await expect(page.getByTestId('phase-3-graph'), 'gate blocks: did NOT reach orchestrate').toBeHidden();
    // The "Cần dạy" badge is shown for the recording-source fetch agent.
    await expect(page.getByTestId('agent-needs-teaching-badge').first()).toBeVisible({ timeout: 5_000 });

    // ── (c2) proceed gate: ALLOWED once EVERY fetch agent is upload ───────────────
    for (const a of agents) {
      await setSource(page, a, 'upload');
    }
    await page.getByTestId('propose-next').click();
    await expect(
      page.getByTestId('phase-3-graph'),
      'all fetch agents on upload → the wizard advances to orchestrate',
    ).toBeVisible({ timeout: 15_000 });
  });
});
