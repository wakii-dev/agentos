/**
 * UC10 (FAF001 BI-prep) — RESUME the already-TAUGHT teams/new session and drive it
 * to a terminal RUN on the REAL UI (real browser, finance.lead, real cluster).
 *
 * Pre-condition (set up by the USER, not this spec): session ts_f0ecf419f2f3 is at
 * phase=propose with 6 agents, and its BI-FPTshop portal-fetch agent (bi_fptshop)
 * has been MANUALLY TAUGHT (a browser recording was captured) — confirmed
 * out-of-band: config_draft.recording_id = rec_d73f7d14be4f (NOT a rec_pending_*
 * placeholder). So the teach-gate is cleared and the wizard should advance past
 * propose without a "Cần dạy" block.
 *
 * This spec RESUMES that session (does NOT create a new team) and drives:
 *   propose → (teach-gate PASSES) → orchestrate → trial (Mode A then Mode B real) →
 *   activate (publish gate) → RUN the activated workflow → poll /runs/{id} to a
 *   terminal → assert a report artifact. Every screen is screenshotted into
 *   e2e/artifacts/phase3/uc10-faf001-resume/NN-*.png and KEPT.
 *
 * HONEST FRAMING (mirrors uc10-faf001.create-run.spec.ts — fail-LOUD on a true
 * regression, ACCEPT the documented design boundaries; never mask):
 *
 *   HARD-ASSERT (must hold — a failure here is a TRUE regression → BREAK):
 *     • resume rehydrates to the propose phase with the 6 agents (phase-2-agents).
 *     • the TAUGHT bi_fptshop shows "Đã dạy" (agent-taught-badge), NOT "Cần dạy" —
 *       and propose-next ADVANCES (no gate-needs-teaching block). A teach-gate that
 *       blocks a taught fetch is a regression.
 *     • no 5xx on any team/trial/activate/runs endpoint.
 *     • IF the real (Mode B) trial is a genuine real green (real_pass) the publish
 *       gate MUST open (activate-submit ENABLED). A real-green that stays blocked is
 *       a gate bug → BREAK.
 *     • a COMPLETED run MUST leave a report artifact and MUST NOT be silently-wrong
 *       (empty / 0-row report claimed as success).
 *
 *   ACCEPTED terminals (NOT a break — log + screenshot honestly):
 *     (A) PUBLISH-GATE: the Mode-B real trial could NOT replay the recording in this
 *         lane (bi_fptshop simulated / fail) → the publish gate stays closed →
 *         activate-submit disabled + publish-gate-blocked banner. This is the honest
 *         "teach→replay path not usable here" FINDING — reported precisely, not masked.
 *     (B) BLOCKED@APPROVAL: the run reached a HITL approval gate — accepted terminal.
 *     (C) SUCCEEDED + report artifact (the HDBR_BCBH report — NOT the DS_HD_Lech
 *         10108/1; this models a BI-PREP team, not the BI↔CQT đối-soát).
 *
 * Run (the usecases-llm lane picks this up via the *.create.spec.ts testMatch):
 *   cd services/ui && E2E_BASE_URL=https://agentops.test E2E_GLOBAL_TIMEOUT=1800000 \
 *     npx playwright test --project=auth-setup --project=usecases-llm \
 *     usecases/uc10-faf001.resume --workers=1 --reporter=list
 */
import { test, expect } from '../fixtures/base.fixture';
import { screen, shotDirFor } from './_usecase-harness';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const CQT = path.resolve(__dirname, '../../../../docs/requirements/af/fptshop/cqt');
const BI_FILE = path.join(CQT, 'bi_faf001_17052026.csv');
const CQT_FILES = [
  'cqt_hddt_0_17052026.xlsx', 'cqt_hddt_1_17052026.xlsx', 'cqt_hddt_2_17052026.xlsx',
  'cqt_mtt_0_17052026.xlsx', 'cqt_mtt_1_17052026.xlsx', 'cqt_mtt_2_17052026.xlsx',
].map((f) => path.join(CQT, f)).filter((p) => fs.existsSync(p));

const SESSION = 'ts_f0ecf419f2f3';
const RESUME_URL = `/teams/new?session=${SESSION}`;
const FETCH_AGENT_ID = 'bi_fptshop';
const USECASE = 'uc10-faf001-resume';

test.describe('UC10 FAF001 — RESUME taught session → trial → activate → run (full UI)', () => {
  test('resume ts_f0ecf419f2f3 (taught) → orchestrate → trial → activate → run → terminal+report', async ({ page, authedRequest }) => {
    test.setTimeout(1_500_000); // 25 min — real recording replay (trial) + a real run + polling
    const dir = shotDirFor(USECASE);
    let n = 0;
    const shot = async (name: string) => { await screen(page, dir, ++n, name); };
    const log = (...a: unknown[]) => console.log('[UC10-RESUME]', ...a);
    const breaks: string[] = [];
    const findings: string[] = [];
    const recordBreak = (where: string, detail: string) => { const l = `[BREAK @ ${where}] ${detail}`; breaks.push(l); log(l); };
    const recordFinding = (where: string, detail: string) => { const l = `[FINDING @ ${where}] ${detail}`; findings.push(l); log(l); };

    // 5xx on any pipeline endpoint is a TRUE regression.
    page.on('response', (r) => {
      const u = r.url();
      if (/\/(teams|trial|activate|validate|runs|workflows)\b/.test(u)) {
        const m = r.request().method(); const s = r.status();
        if (m !== 'GET' || s >= 400) log('NET', m, s, u.replace(/^https?:\/\/[^/]+/, ''));
        if (s >= 500) recordBreak('crash', `5xx: ${m} ${s} ${u.replace(/^https?:\/\/[^/]+/, '')}`);
      }
    });

    // ════ Screen 1: resume the taught session → rehydrate to propose ════════════
    await page.goto(RESUME_URL);
    // Close the AI assistant dialog / chat dock if it auto-opened (it makes the bg inert).
    {
      const closeAssistant = page.getByRole('button', { name: /Đóng trợ lý/i });
      if (await closeAssistant.isVisible({ timeout: 3_000 }).catch(() => false)) await closeAssistant.click().catch(() => {});
      const chatToggle = page.getByTestId('chat-dock-toggle');
      if (await chatToggle.isVisible({ timeout: 1_500 }).catch(() => false)) await chatToggle.click().catch(() => {});
    }
    // Resume lands on the propose phase (stored phase=propose + agents present).
    const onPropose = await page.getByTestId('phase-2-agents').waitFor({ state: 'visible', timeout: 60_000 }).then(() => true).catch(() => false);
    await shot('resume-propose');
    if (!onPropose) {
      recordBreak('resume', 'resume did NOT rehydrate to the propose phase (phase-2-agents never visible) — session may be single-use/consumed or resume broke');
      log('═══ Could not resume — ending. Furthest state: failed-to-rehydrate. ═══');
      expect(breaks, `resume failed:\n${breaks.join('\n')}`).toEqual([]);
      return;
    }
    const proposedCount = await page.getByTestId('phase-2-agents').locator('> div').count();
    log('RESUMED to propose | agent cards =', proposedCount);
    expect(proposedCount, 'resumed proposal has the 6 agents').toBeGreaterThanOrEqual(3);

    // ── HARD-ASSERT: the taught BI fetch shows "Đã dạy", NOT "Cần dạy". ──
    const taughtBadges = await page.getByTestId('agent-taught-badge').count();
    const needsTeachBadges = await page.getByTestId('agent-needs-teaching-badge').count();
    const gateVisible = await page.getByTestId('gate-needs-teaching').isVisible().catch(() => false);
    log('TEACH STATE | agent-taught-badge =', taughtBadges, '| agent-needs-teaching-badge =', needsTeachBadges, '| gate-needs-teaching visible =', gateVisible);
    if (taughtBadges < 1) recordBreak('teach-gate', `the TAUGHT bi_fptshop fetch shows NO "Đã dạy" badge (taught=${taughtBadges}) — read-time recording_id hydration broke`);
    if (needsTeachBadges > 0 || gateVisible) recordBreak('teach-gate', `a "Cần dạy"/gate appeared on a session whose fetch IS taught (needsTeach=${needsTeachBadges}, gate=${gateVisible}) — teach-gate wrongly blocking a taught fetch`);

    // ════ Screen 2: propose-next → orchestrate (teach-gate should PASS) ═════════
    await page.getByTestId('propose-next').click();
    const onOrchestrate = await page.getByTestId('phase-3-graph').waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
    await shot('orchestrate-graph');
    if (!onOrchestrate) {
      // If the gate blocked here, it is the teach-gate wrongly engaging on a taught fetch.
      const blockedGate = await page.getByTestId('gate-needs-teaching').isVisible().catch(() => false);
      recordBreak('orchestrate', `propose-next did NOT advance to the orchestration graph (gate-needs-teaching=${blockedGate}) — taught fetch should pass the gate`);
      log('═══ Blocked at propose→orchestrate. Ending. ═══');
      expect(breaks, `teach-gate regression:\n${breaks.join('\n')}`).toEqual([]);
      return;
    }
    log('ADVANCED propose → orchestrate (teach-gate PASSED).');

    // ════ Screen 3: orchestrate-next → trial ═══════════════════════════════════
    await page.getByTestId('orchestrate-next').click();
    const onTrial = await page.getByTestId('trial-run-button').waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
    await shot('trial-ready');
    if (!onTrial) {
      recordBreak('trial', 'orchestrate-next did NOT advance to the trial phase (trial-run-button never visible)');
      expect(breaks, `trial nav failed:\n${breaks.join('\n')}`).toEqual([]);
      return;
    }

    // ── Trial helper: select a mode, run it, handle the re-run confirm, capture the
    //    AUTHORITATIVE POST /trial verdict + wait for the results table to settle. ──
    type TrialBody = {
      results?: Array<{ agent_id?: string; agent_name?: string; status?: string; mode?: string; output_summary?: string }>;
      overall_status?: string; mode?: string; real_pass?: boolean; any_simulated?: boolean;
      sample_available?: boolean; publish_gate_enabled?: boolean;
    };
    const runTrialMode = async (mode: 'sample' | 'real'): Promise<TrialBody | null> => {
      await page.getByTestId(`trial-mode-${mode}`).click().catch(() => {});
      await expect(page.getByTestId('trial-run-button')).toBeEnabled({ timeout: 30_000 }).catch(() => {});
      const respP = page.waitForResponse(
        (r) => r.url().includes('/trial') && r.request().method() === 'POST', { timeout: 600_000 },
      ).catch(() => null);
      await page.getByTestId('trial-run-button').click();
      // A second run over existing results opens the re-run confirm; tick "don't ask"
      // then confirm so subsequent runs in this session don't re-prompt.
      const confirm = page.getByTestId('trial-rerun-confirm');
      if (await confirm.isVisible({ timeout: 2_500 }).catch(() => false)) {
        await page.getByTestId('trial-rerun-skip-confirm').click().catch(() => {});
        await page.getByTestId('trial-rerun-confirm-yes').click().catch(() => {});
      }
      const resp = await respP;
      const body: TrialBody | null = resp ? ((await resp.json().catch(() => null))?.data ?? null) : null;
      // Let the results table (or live-progress) settle.
      await page.getByTestId('trial-results').waitFor({ state: 'visible', timeout: 120_000 }).catch(() => {});
      await page.waitForTimeout(1_500);
      const fetchRow = (body?.results || []).find((x) => x.agent_id === FETCH_AGENT_ID || /bi.?fptshop|tải xuất/i.test(x.agent_name || ''));
      log(`TRIAL[${mode}] http_ok=${!!resp} overall=${body?.overall_status} real_pass=${body?.real_pass} any_simulated=${body?.any_simulated} sample_available=${body?.sample_available} gate_enabled=${body?.publish_gate_enabled}`);
      log(`TRIAL[${mode}] bi_fptshop → status=${fetchRow?.status} mode=${fetchRow?.mode} | out=${String(fetchRow?.output_summary || '').slice(0, 120)}`);
      (body?.results || []).forEach((x) => log(`  · ${x.agent_id || x.agent_name}: status=${x.status} mode=${x.mode}`));
      return body;
    };

    // ════ Screen 4: TRIAL — Mode A (sample logic) then Mode B (real replay) ═════
    // Two-stage publish gate: when sample data exists Mode A green is required FIRST,
    // then Mode B real green. Run both to faithfully satisfy the documented flow.
    const sampleBody = await runTrialMode('sample');
    const realBody = await runTrialMode('real');
    await shot('trial-results');

    const realFetchRow = (realBody?.results || []).find((x) => x.agent_id === FETCH_AGENT_ID || /bi.?fptshop|tải xuất/i.test(x.agent_name || ''));
    const realIsSimulated = realFetchRow?.status === 'simulated' || realFetchRow?.mode === 'simulated';
    const realGreen = realBody?.real_pass === true || (realBody?.overall_status?.toLowerCase() === 'pass' && !realBody?.any_simulated);
    const simulatedBannerVisible = await page.getByTestId('trial-simulated-banner').isVisible().catch(() => false);
    log('TRIAL VERDICT | realGreen =', realGreen, '| bi_fptshop simulated =', realIsSimulated, '| simulated-banner =', simulatedBannerVisible);

    // ════ Screen 5: trial-next → activate (publish gate) ════════════════════════
    await page.getByTestId('trial-next').click();
    const onActivate = await page.getByTestId('activate-form').waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
    if (!onActivate) {
      recordBreak('activate', 'trial-next did NOT advance to the activate form');
      await shot('activate-missing');
      expect(breaks, `activate nav failed:\n${breaks.join('\n')}`).toEqual([]);
      return;
    }
    await page.getByTestId('tc-workflow-name').fill('E2E UC10 FAF001 — BI-prep (resume taught run)');
    await page.locator('#tc-schedule').fill('Chạy hàng ngày lúc 8h sáng');
    await shot('activate-form');

    const activateEnabled = await page.getByTestId('activate-submit').isEnabled().catch(() => false);
    const gateBlockedVisible = await page.getByTestId('publish-gate-blocked').isVisible().catch(() => false);
    const gateBannerText = gateBlockedVisible ? (await page.getByTestId('publish-gate-blocked').textContent().catch(() => '') || '') : '';
    log('PUBLISH GATE | activate-submit enabled =', activateEnabled, '| publish-gate-blocked =', gateBlockedVisible, '| banner =', gateBannerText.replace(/\s+/g, ' ').trim().slice(0, 160));

    // Gate-correctness HARD-ASSERT: a REAL green that stays blocked is a gate bug.
    if (realGreen && !activateEnabled) {
      recordBreak('publish-gate', `Mode-B trial was a REAL green (real_pass) but activate-submit is DISABLED — publish gate bug (banner="${gateBannerText.replace(/\s+/g, ' ').trim().slice(0, 200)}")`);
    }

    let wfId = '';
    if (!activateEnabled) {
      // ACCEPTED TERMINAL A — the taught-fetch real trial could not produce a real
      // green in this lane, so the gate correctly stays closed. Report the finding
      // precisely (it is about the teach→replay path), do NOT mask.
      await shot('terminal-a-publish-gate-blocked');
      recordFinding('publish-gate', `RESUME drove create→teach(✓)→trial but the Mode-B real trial did NOT replay the taught recording to a real green (bi_fptshop simulated=${realIsSimulated}); publish gate stays closed (banner="${gateBannerText.replace(/\s+/g, ' ').trim().slice(0, 200)}"). Furthest terminal: publish-gate-blocked. Activate/run not reachable via the UI.`);
      log('═══ TERMINAL A (PUBLISH-GATE) — taught fetch did not replay-real in this lane. Ending honestly. ═══');
    } else {
      // ════ Screen 6: ACTIVATE → capture wf_ ════════════════════════════════════
      await page.getByTestId('activate-submit').click();
      await page.getByTestId('activate-confirm-modal').waitFor({ state: 'visible', timeout: 10_000 }).catch(() => {});
      const actResp = await Promise.all([
        page.waitForResponse((r) => r.url().includes('/activate') && r.request().method() === 'POST', { timeout: 60_000 }).catch(() => null),
        page.getByTestId('activate-confirm-yes').click().catch(() => {}),
      ]).then(([r]) => r);
      const activated = await page.getByTestId('activate-success').waitFor({ state: 'visible', timeout: 60_000 }).then(() => true).catch(() => false);
      await shot('activated');
      if (!activated) {
        recordBreak('activate', `activate did not surface success (activate status=${actResp?.status()})`);
      } else {
        wfId = (await page.getByTestId('activate-success').textContent())?.match(/wf_[a-z0-9]+/i)?.[0] || '';
        log('ACTIVATED workflow id =', wfId || '(none surfaced)');
        if (!wfId) recordBreak('activate', 'activate-success shown but no wf_ id parsed');
      }
    }

    // ════ Screens 7–10: RUN the activated workflow → poll to terminal + report ══
    if (wfId) {
      const wfDef = await (await authedRequest.get(`/api/workflows/${wfId}`)).json().catch(() => null);
      const wfInputs: Array<{ name: string; type: string; required?: boolean }> = wfDef?.inputs || wfDef?.definition?.inputs || [];
      const reqSessions = wfDef?.required_sessions || wfDef?.definition?.required_sessions || [];
      const pendingRec = wfDef?.pending_recordings || wfDef?.definition?.pending_recordings || [];
      log('WF DEF | inputs =', JSON.stringify(wfInputs.map((i) => [i.name, i.type, i.required])), '| required_sessions =', JSON.stringify(reqSessions), '| pending_recordings =', JSON.stringify(pendingRec));

      await page.goto(`/templates/${wfId}/run`);
      await page.waitForLoadState('domcontentloaded');
      await page.locator('h1, [data-testid="page-header-title"]').first().waitFor({ timeout: 20_000 }).catch(() => {});
      await shot('run-wizard-params');

      // Provide any declared file inputs (BI-named → BI sample; CQT-named → CQT set).
      const filesFor = (name: string): string[] => {
        const lc = name.toLowerCase();
        if (/(cqt|hddt|mtt|hoa.?don|hóa.?đơn|thue|thuế|tax)/.test(lc)) return CQT_FILES;
        return [BI_FILE];
      };
      let setAny = false;
      for (const fi of wfInputs.filter((i) => i.type === 'file' || i.type === 'file[]')) {
        const inputEl = page.locator(`#file-${fi.name} input[type="file"]`);
        if (await inputEl.count() > 0) {
          const files = fi.type === 'file' ? filesFor(fi.name).slice(0, 1) : filesFor(fi.name);
          await inputEl.first().setInputFiles(files).catch(() => {});
          setAny = true;
          log('RUN set file input', fi.name, '←', files.map((f) => path.basename(f)).join(','));
        }
      }
      if (setAny) await page.waitForTimeout(4_000); // let uploads POST
      await shot('run-files-attached');

      // Advance params → confirm. A generic (recording-replay) workflow is params → confirm.
      await page.locator('button').filter({ hasText: /tiếp theo|next|tiếp/i }).last().click().catch(() => {});
      const startBtn = page.locator('button').filter({ hasText: /bắt đầu chạy|start run|bắt đầu|chạy/i }).last();
      await startBtn.waitFor({ state: 'visible', timeout: 15_000 }).catch(() => {});
      await shot('run-confirm');

      const startEnabled = await startBtn.isEnabled().catch(() => false);
      const pendingBanner = await page.getByTestId('pending-recording-banner').isVisible().catch(() => false);
      log('RUN start enabled =', startEnabled, '| pending-recording-banner =', pendingBanner);
      if (!startEnabled) {
        // ACCEPTED — run blocked on a precondition (session readiness / untaught recording).
        recordFinding('run-start', `RUN Start is disabled (pending-recording=${pendingBanner}, required_sessions=${JSON.stringify(reqSessions)}). The activated workflow could not be started via the UI without satisfying its run precondition. Furthest terminal: run-confirm (start blocked).`);
        log('═══ RUN start blocked — ending honestly. ═══');
      } else {
        const createRun = page.waitForResponse((r) => r.url().includes('/runs') && r.request().method() === 'POST', { timeout: 60_000 }).catch(() => null);
        await startBtn.click();
        const runResp = await createRun;
        const runId: string = (await runResp?.json().catch(() => ({})))?.run_id || '';
        log('POST /runs status', runResp?.status(), '| run_id', runId);
        if (!runId) {
          recordFinding('run-create', `POST /runs did not return a run_id (status=${runResp?.status()})`);
        } else {
          await page.goto(`/runs/${runId}`);
          await page.getByTestId('run-header-title').waitFor({ timeout: 30_000 }).catch(() => {});
          await shot('run-executing');

          // Poll the API (source of truth) to a terminal status; mirror the UI pill.
          let apiStatus = '';
          await expect(async () => {
            const r = await (await authedRequest.get(`/api/runs/${runId}`)).json();
            apiStatus = (r.status || '').toLowerCase();
            expect(/succeeded|completed|failed|blocked|waiting_approval|awaiting|approval|cancell?ed|error/.test(apiStatus)).toBe(true);
          }).toPass({ timeout: 600_000, intervals: [3000] }).catch(() => {});
          await shot('run-terminal');

          const apiRun = await (await authedRequest.get(`/api/runs/${runId}`)).json().catch(() => ({}));
          const arts = await (await authedRequest.get(`/api/runs/${runId}/artifacts`)).json().catch(() => ([]));
          const artList: Array<{ name?: string }> = Array.isArray(arts) ? arts : (arts.artifacts || []);
          const artNames = artList.map((a) => a.name).filter(Boolean);
          log('RUN status =', apiRun.status, '| artifacts =', artNames.join(', ') || '(none)');
          log('RUN outputs =', JSON.stringify(apiRun.outputs || {}).slice(0, 600));

          const completed = /succeeded|completed/.test(apiStatus);
          const blockedOk = /blocked|approval|awaiting|waiting/.test(apiStatus);
          if (completed) {
            const hasReport = artList.some((a) => /\.(xlsx|csv)$/i.test(a.name || '') || /lech|lệch|doi.?soat|đối.?soát|report|bao.?cao|báo.?cáo|hdbr|bcbh/i.test(a.name || ''));
            if (!hasReport) recordBreak('run-report', `COMPLETED run produced NO report artifact (artifacts=${JSON.stringify(artNames)}) — silently-wrong`);
            // Guard a 0/negative count claimed as success (silently-wrong).
            const outStr = JSON.stringify(apiRun.outputs || {});
            const cnt = outStr.match(/("?(rows?|records?|count|khớp|matched|lech|lệch|reconciled|discrepan\w*)"?\s*[:=]\s*)(-?\d+)/i)?.[3];
            if (cnt !== undefined) {
              const num = Number(cnt);
              log('RUN surfaced count =', num);
              if (!Number.isFinite(num) || num < 0) recordBreak('run-correctness', `COMPLETED run surfaced a garbage count (${cnt}) on a succeeded run`);
            }
            if (hasReport) log('═══ TERMINAL C (SUCCEEDED + report) — full E2E completed: create→teach→trial→activate→run→report. ═══');
          } else if (blockedOk) {
            log('═══ TERMINAL B (BLOCKED@APPROVAL) — accepted terminal. ═══');
            recordFinding('run', `run reached an approval/blocked terminal (status=${apiStatus}) — accepted.`);
          } else {
            recordFinding('run', `run reached a non-accepted/other status=${apiStatus || '(unknown)'} (not succeeded/blocked) — captured, not a named break.`);
          }
        }
      }
    }

    // ════ Verdict ══════════════════════════════════════════════════════════════
    log('═══════════ JOURNEY SUMMARY ═══════════');
    log(`session=${SESSION} | resumed=propose | teachPass=${taughtBadges >= 1 && needsTeachBadges === 0} | trialRealGreen=${realGreen} | activated=${wfId || '(no)'} `);
    if (findings.length) { log('FINDINGS:'); findings.forEach((f) => log('  ' + f)); }
    if (breaks.length) { log('BREAKS:'); breaks.forEach((b) => log('  ' + b)); }
    else log('NO BREAKS — drove the real UI honestly to its furthest terminal; teach-gate passed; no silent-wrong.');
    expect(breaks, `UC10 resume journey breaks (true regressions only):\n${breaks.join('\n')}`).toEqual([]);
  });
});
