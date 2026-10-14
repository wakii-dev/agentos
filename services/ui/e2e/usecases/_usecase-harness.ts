/**
 * Phase-3 usecase E2E harness — drive the REAL UI as a user, screen by screen.
 *
 * Two journeys per usecase (see docs/specs/phase3-usecases-e2e-ui.html §D-3):
 *   1. runSeededUsecase  — the deterministic golden journey: open the seeded team
 *      on /templates, run it one-click (empty inputs), watch /runs/{id} reach
 *      succeeded, and verify the GOLDEN result both on the UI and via the API.
 *   2. driveTeamsNewCreation — the full teams/new creation flow (real LLM builder):
 *      upload the usecase requirement doc, analyse, propose agents, activate — the
 *      authentic "create a team" UX a user sees.
 *
 * Every screen is screenshotted into e2e/artifacts/phase3/<usecase>/NN-<name>.png
 * and KEPT (the suite never deletes them) so a human can re-verify manually.
 */
import { type Page, type APIRequestContext, expect } from '@playwright/test';
import fs from 'node:fs';
import path from 'node:path';

const ARTIFACTS_ROOT = path.resolve(
  path.dirname(new URL(import.meta.url).pathname),
  '../artifacts/phase3',
);

export function shotDirFor(usecase: string): string {
  const dir = path.join(ARTIFACTS_ROOT, usecase);
  fs.mkdirSync(dir, { recursive: true });
  return dir;
}

/** Full-page screenshot into the usecase's artifact dir, prefixed with a step number. */
export async function screen(page: Page, dir: string, n: number, name: string): Promise<void> {
  const file = path.join(dir, `${String(n).padStart(2, '0')}-${name}.png`);
  await page.screenshot({ path: file, fullPage: true });
}

/**
 * teams-unified-flow (R-11): the chat assistant auto-opens ONCE on a fresh
 * /teams/new session — its drawer makes the page background inert, so close it
 * before driving the step-1 form. Tolerant (skip if absent). There is no
 * entry-mode door to pick any more (R-01): the unified step-1 form renders
 * immediately.
 */
export async function dismissAssistantDrawer(page: Page): Promise<void> {
  const closeAssistant = page.getByRole('button', { name: /Đóng trợ lý/i });
  if (await closeAssistant.isVisible({ timeout: 3_000 }).catch(() => false)) {
    await closeAssistant.click().catch(() => {});
  }
}

export interface SeededUsecase {
  usecase: string;       // e.g. "usecase1"
  workflowId: string;    // e.g. "usecase1_price_intel"
  name: string;          // display name on /templates
  agentCount: number;    // expected number of agents/steps
}

/**
 * The deterministic golden journey: /templates → run one-click → /runs/{id} →
 * succeeded → verify. Screenshots each screen. `assertGolden(outputs)` runs the
 * usecase-specific value checks against the live run outputs fetched from the API.
 */
export async function runSeededUsecase(
  page: Page,
  authedRequest: APIRequestContext,
  uc: SeededUsecase,
  assertGolden: (outputs: Record<string, any>) => void,
): Promise<string> {
  const dir = shotDirFor(uc.usecase);

  // ── Screen 1: the templates list shows the seeded team ──────────────────────
  await page.goto('/templates');
  await expect(page.locator('h1')).toBeVisible({ timeout: 15_000 });
  // The seeded team is listed (search to make it deterministic regardless of page).
  const search = page.locator('input[type="search"]');
  if (await search.isVisible().catch(() => false)) {
    await search.fill(uc.name.split('—')[0].trim());
  }
  await expect(page.locator(`text=${uc.name}`).first()).toBeVisible({ timeout: 15_000 });
  await screen(page, dir, 1, 'templates-list');

  // ── Screen 2: the run wizard, params step (one-click — "no parameters") ──────
  await page.goto(`/templates/${uc.workflowId}/run`);
  await page.waitForLoadState('networkidle').catch(() => {});
  await screen(page, dir, 2, 'run-wizard-params');

  // The RunNew wizard is multi-step: params (none here) → confirm → Start. Advance
  // past the params step (button label "Tiếp theo" / "Next").
  await page.locator('button').filter({ hasText: /tiếp theo|next/i }).last().click();

  // ── Screen 3: the confirm step ──────────────────────────────────────────────
  await screen(page, dir, 3, 'run-confirm');

  // Start the run (empty inputs — the team is fixture-embedded). The CTA is
  // "Bắt đầu chạy" / "Start run" → onStartRun → POST /runs.
  const runBtn = page.locator('button').filter({ hasText: /bắt đầu chạy|start run/i }).last();
  const createResp = page.waitForResponse(
    (r) => r.url().includes('/runs') && r.request().method() === 'POST', { timeout: 30_000 },
  );
  await runBtn.click();
  const resp = await createResp;
  const runId: string = (await resp.json()).run_id;
  expect(runId, 'POST /runs returned a run_id').toBeTruthy();

  // ── Screen 4: the run detail, executing (DAG of the team) ────────────────────
  await page.goto(`/runs/${runId}`);
  await page.getByTestId('run-header-title').waitFor({ timeout: 15_000 });
  await screen(page, dir, 4, 'run-executing');

  // ── Poll to a terminal state on the UI status pill ──────────────────────────
  const pill = page.getByTestId('run-status-pill');
  await expect(pill).toBeVisible({ timeout: 15_000 });
  await expect(async () => {
    const txt = (await pill.textContent())?.toLowerCase() || '';
    expect(/thành công|succeeded|completed|hoàn thành/.test(txt), `status pill = "${txt}"`).toBe(true);
  }).toPass({ timeout: 90_000, intervals: [1500] });

  // ── Screen 5: the succeeded result (status + DAG) ───────────────────────────
  const dag = page.getByTestId('agent-work-dag');
  if (await dag.isVisible().catch(() => false)) {
    await expect(dag).toBeVisible();
  }
  await screen(page, dir, 5, 'run-succeeded');

  // ── Verify the GOLDEN result via the API (the deterministic correctness gate) ─
  const apiRun = await (await authedRequest.get(`/api/runs/${runId}`)).json();
  expect(apiRun.status).toMatch(/succeeded|completed/);
  const outputs = apiRun.outputs || {};
  assertGolden(outputs);

  // The Agent Work diagram must reflect the REAL per-agent status, not a phantom
  // "pending" (a succeeded run with an all-pending diagram looks failed). Assert the
  // agent-work nodes light up succeeded — guards the run_steps-overlay fix.
  const work = await (await authedRequest.get(`/api/runs/${runId}/agent-work`)).json();
  const workNodes: any[] = work.nodes || [];
  expect(workNodes.length, 'agent-work has nodes').toBe(uc.agentCount);
  const pendingCount = workNodes.filter((n) => n.status === 'pending').length;
  expect(pendingCount, `no node stuck pending on a succeeded run (got ${pendingCount}/${workNodes.length})`).toBe(0);
  expect(workNodes.every((n) => /succeeded|completed/.test(n.status)), 'every agent node succeeded').toBe(true);

  // A finished team MUST leave a downloadable result (the report artifact) so the
  // run is verifiable — guards the report-materialization fix.
  const arts = await (await authedRequest.get(`/api/runs/${runId}/artifacts`)).json();
  const artList: any[] = Array.isArray(arts) ? arts : (arts.artifacts || []);
  expect(artList.length, 'run produced at least one downloadable artifact (the report)').toBeGreaterThan(0);
  expect(artList.some((a) => /\.csv$/i.test(a.name || '')), 'a CSV report artifact is present').toBe(true);

  return runId;
}

/**
 * Drive teams/new from the upload step to the PROPOSE phase (phase-2-agents) and
 * stop there, returning the team session id (read off the ?session= URL anchor).
 * Used by the fetch-source-switch spec, which then exercises the deterministic
 * (non-LLM) source dropdown + the source-aware detail panel + the proceed gate.
 * Mirrors driveTeamsNewCreation's first two phases (the LLM-dependent ones).
 */
export async function driveToPropose(
  page: Page,
  opts: { usecase: string; teamName: string; requirementDoc: string },
): Promise<string> {
  const dir = shotDirFor(opts.usecase);

  await page.goto('/teams/new');
  // teams-unified-flow (R-01/R-11): the entry-mode fork is gone — /teams/new opens
  // directly on the unified step-1 form (no door to pick). The chat assistant
  // auto-opens once on a fresh session; close it so the background is not inert.
  await dismissAssistantDrawer(page);
  await expect(page.getByTestId('tc-team-name')).toBeVisible({ timeout: 10_000 });
  await page.getByTestId('tc-team-name').fill(opts.teamName);
  await page.locator('input[type="file"]').setInputFiles(opts.requirementDoc);

  await page.locator('button').filter({ hasText: /phân tích|analyze/i }).first().click();
  await expect(page.getByTestId('confidence-badge')).toBeVisible({ timeout: 240_000 });

  // teams-unified-flow: the classic "Tiếp"→/propose bypass is gone — after analyse the
  // IntakePanel runs the structured intake then surfaces the gated "Dựng đội" build
  // (testid intake-build). Wait for it, click it, and assert the propose phase by UI
  // state (robust to the build's exact endpoint).
  const buildBtn = page.getByTestId('intake-build');
  await expect(buildBtn).toBeVisible({ timeout: 240_000 });
  await expect(buildBtn).toBeEnabled({ timeout: 240_000 });
  await buildBtn.click();
  await expect(page.getByTestId('phase-2-agents')).toBeVisible({ timeout: 120_000 });
  await screen(page, dir, 20, 'fetchsource-phase2-agents');

  // The ?session= anchor is set on create (TeamCreation persists it to the URL).
  const sessionId = new URL(page.url()).searchParams.get('session');
  if (!sessionId) throw new Error('teams/new did not set the ?session= URL anchor');
  return sessionId;
}

/**
 * The full teams/new creation flow with the usecase's requirement doc (real LLM
 * builder). Screenshots each phase. Structural assertions only (the LLM-composed
 * team is not byte-identical to the golden — see spec Q-1), so this proves the
 * creation UX works end-to-end, not exact-team equality.
 */
export async function driveTeamsNewCreation(
  page: Page,
  opts: { usecase: string; teamName: string; requirementDoc: string },
  authedRequest?: APIRequestContext,
): Promise<void> {
  const dir = shotDirFor(opts.usecase);

  await page.goto('/teams/new');
  // teams-unified-flow (R-01/R-11): the entry-mode fork is gone — /teams/new opens
  // directly on the unified step-1 form (no door to pick). The chat assistant
  // auto-opens once on a fresh session; close it so the background is not inert.
  await dismissAssistantDrawer(page);
  await expect(page.getByTestId('tc-team-name')).toBeVisible({ timeout: 10_000 });
  await screen(page, dir, 10, 'teamsnew-phase1-upload');

  await page.getByTestId('tc-team-name').fill(opts.teamName);
  await page.locator('input[type="file"]').setInputFiles(opts.requirementDoc);
  await screen(page, dir, 11, 'teamsnew-file-attached');

  await page.locator('button').filter({ hasText: /phân tích|analyze/i }).first().click();
  await expect(page.getByTestId('confidence-badge')).toBeVisible({ timeout: 240_000 });
  await screen(page, dir, 12, 'teamsnew-phase1-analysis');

  // Phase 2 — build the team from the auto-mapped intake. teams-unified-flow replaced the
  // old classic "Tiếp"→/propose bypass with a single GATED build (no entry-mode fork): after
  // analyse the IntakePanel runs the structured intake (POST /intake) — which can take a
  // while for a real BRD — then surfaces the "Dựng đội" build button (testid intake-build,
  // gated only while building/loading). Clicking it runs the deterministic builder + the
  // R-04/R-05 contract gate and advances to the propose phase. Wait on the UI state
  // (intake-build → phase-2-agents) rather than a single endpoint so the assertion is
  // robust to the build's exact call.
  const buildBtn = page.getByTestId('intake-build');
  await expect(buildBtn).toBeVisible({ timeout: 240_000 });
  await expect(buildBtn).toBeEnabled({ timeout: 240_000 });
  await screen(page, dir, 13, 'teamsnew-intake-ready');
  await buildBtn.click();
  await expect(page.getByTestId('phase-2-agents')).toBeVisible({ timeout: 120_000 });
  const proposed = await page.getByTestId('phase-2-agents').locator('> div').count();
  expect(proposed, 'builder proposed at least 3 agents').toBeGreaterThanOrEqual(3);
  await screen(page, dir, 14, 'teamsnew-phase2-agents');

  // Phase 3 — orchestration graph. The LLM proposal is non-deterministic: for a
  // "pull export from a competitor portal" brief it sometimes proposes a browser-
  // recording (record→replay) fetch agent, which MUST be taught before the wizard can
  // advance (it has no executable data otherwise). Teaching needs an interactive
  // recording-studio session this headless e2e can't perform — so when the teach gate
  // is engaged we assert the CORRECT gated UX (a persistent reason banner + a "Dạy
  // ngay" CTA, the fix for the old silent "web đơ") and end the journey here. When the
  // proposal has no recording agent the graph renders and the full flow continues.
  const teachGate = page.getByTestId('gate-needs-teaching');
  const needsTeaching = await teachGate.isVisible().catch(() => false);
  await page.getByTestId('propose-next').click();
  if (needsTeaching) {
    await expect(teachGate).toContainText(/cần được dạy|must be trained/i);
    await expect(page.getByRole('link', { name: /dạy ngay|train now/i })).toBeVisible();
    await expect(page.getByTestId('phase-3-graph')).toHaveCount(0);
    await screen(page, dir, 14, 'teamsnew-needs-teaching');
    return;
  }
  await expect(page.getByTestId('phase-3-graph')).toBeVisible({ timeout: 15_000 });
  await screen(page, dir, 14, 'teamsnew-phase3-graph');

  // Phase 4 — trial
  await page.getByTestId('orchestrate-next').click();
  const trialBtn = page.getByTestId('trial-run-button');
  await expect(trialBtn).toBeVisible({ timeout: 10_000 });
  await trialBtn.click();
  await expect(page.getByTestId('trial-results')).toBeVisible({ timeout: 60_000 });
  await screen(page, dir, 15, 'teamsnew-phase4-trial');

  // Phase 5 — activate. The form REQUIRES a workflow name (separate from the team
  // name) + a schedule; fill both before submitting or activate-submit fails its
  // client-side validation (no confirm modal opens).
  await page.getByTestId('trial-next').click();
  await expect(page.getByTestId('activate-form')).toBeVisible({ timeout: 10_000 });
  await page.getByTestId('tc-workflow-name').fill(opts.teamName);
  await page.locator('#tc-schedule').fill('Chạy hàng ngày lúc 8h sáng');
  await screen(page, dir, 16, 'teamsnew-phase5-activate-form');

  // The two-stage publish gate (teams.publish_gate, per-tenant) blocks publishing a
  // team whose trial was only SIMULATED. An LLM-built team has upload/recording fetch
  // agents with no embedded data, so its trial is always Mode-A simulated and can
  // never produce a real (Mode-B) green — when the gate is enforced this disabled
  // Activate button is the CORRECT terminal state. We assert the honest UX (button
  // disabled + a clear, human-readable reason so the user is never left wondering why
  // "Kích hoạt" won't fire) rather than bypass the gate to force a green. When the
  // gate is OFF the flow activates end-to-end as before.
  const activateSubmit = page.getByTestId('activate-submit');
  const gateBanner = page.getByTestId('publish-gate-blocked');
  const gated = await gateBanner.isVisible().catch(() => false);
  if (gated) {
    await expect(activateSubmit).toBeDisabled();
    await expect(gateBanner).toContainText(/xuất bản|publish/i);
    await screen(page, dir, 17, 'teamsnew-publish-gate-blocked');
    return;
  }

  await activateSubmit.click();
  await expect(page.getByTestId('activate-confirm-modal')).toBeVisible({ timeout: 5_000 });
  const activateResp = page.waitForResponse((r) => r.url().includes('/activate'), { timeout: 30_000 });
  await page.getByTestId('activate-confirm-yes').click();
  await activateResp;
  const success = page.getByTestId('activate-success');
  await expect(success).toBeVisible({ timeout: 30_000 });
  await expect(success).toContainText(/wf_/);
  await screen(page, dir, 17, 'teamsnew-activated');

  // Cleanup: archive the team this journey just created. An LLM-built team has
  // upload/recording fetch agents (no embedded data), so it is NOT one-click
  // runnable — leaving it active clutters /templates and a user clicking "Chạy"
  // hits FetchNotAvailable. The demonstration lives in the screenshots + assertions
  // above; the persisted team is a disposable test artifact, so we soft-delete it
  // (the seeded golden teams are what stay one-click runnable).
  if (authedRequest) {
    const wfId = (await success.textContent())?.match(/wf_[a-z0-9]+/)?.[0];
    if (wfId) {
      await authedRequest.delete(`/api/workflows/${wfId}`).catch(() => { /* best-effort */ });
    }
  }
}
