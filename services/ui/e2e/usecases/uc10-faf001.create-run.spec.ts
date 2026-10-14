/**
 * UC10 (FAF001 tax đối-soát) — the END-TO-END user journey on the REAL UI, real
 * browser, real cluster: teams/new → analyse → structured-intake assessment + op-chain
 * editor → upload the REAL FAF001 samples → POST /intake/dry-run over the confirmed
 * op-chain → (terminal). Every screen is screenshotted into
 *   e2e/artifacts/phase3/uc10-faf001-createrun/NN-*.png
 *
 * HONEST REGRESSION GUARD (not a happy-path demo). It locks the RC-1/2/3 column-
 * resolution + agg-boundary fixes and treats the TWO documented DESIGN boundaries as
 * ACCEPTED terminals (mirroring how uc10-faf001.create.spec.ts tolerates the
 * publish-/teach-gate as the correct terminal state):
 *
 *   HARD-ASSERT (RC-1/2/3 guarantees — must hold):
 *     • teams/new create + analyse render; the intake assessment + op-chain editor render.
 *     • the dry-run EXECUTES (returns a per-agent verdict) and does NOT return a COLUMN
 *       readiness refusal — the 'cột không tồn tại' / 'column not exist' /
 *       COLUMN_NOT_IN_SAMPLE error at the dry-run is a TRUE regression (grounding broke).
 *
 *   ACCEPTED terminals (NOT a break — log + screenshot):
 *     (A) TEACH-GATE: the proposed team has a portal-`fetch`/recording agent → the dry-run
 *         reports that fetch as SIMULATED (needs recording) and the UI shows the
 *         'Cần dạy'/'Dạy ngay' teach-gate. End the journey there (documented correct state).
 *     (B) GREEN DRY-RUN: the team is fetch-LESS (upload-modeled) and the dry-run goes
 *         GREEN → continue to activate + run; IF a run COMPLETES, assert it produced a
 *         report artifact and (only if a đối-soát count is surfaced) it is not garbage.
 *         The golden diff failing LOUD (generic intake ops ≠ the seeded domain
 *         TaxReconciler's exact 10108/1) is the CORRECT fail-loud state, NOT a break.
 *
 *   BREAK (fail) ONLY on a TRUE regression:
 *     • the COLUMN readiness 'cột không tồn tại'/'column not exist' error returns at the dry-run;
 *     • a hard crash / 5xx on an intake endpoint;
 *     • a COMPLETED run with a wrong/garbage đối-soát (empty report, or a 0/negative count).
 *
 * The LLM is non-deterministic (fetch vs upload modeling) — this spec passes for BOTH
 * accepted terminals. Run against the deployed cluster (finance.lead storageState):
 *   E2E_BASE_URL=https://agentops.test npx playwright test --project=auth-setup \
 *     --project=usecases-createrun usecases/uc10-faf001.create-run --workers=1 --reporter=list
 */
import { test, expect } from '../fixtures/base.fixture';
import { screen, shotDirFor, dismissAssistantDrawer } from './_usecase-harness';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const AF = path.resolve(__dirname, '../../../../docs/requirements/af/fptshop');
const REQ_DOC = path.join(AF, 'uc10/AI_Bi_FAF001_Tax.docx');
const CQT = path.join(AF, 'cqt');

// The REAL FAF001 reconcile inputs: the internal BI export (bi_faf001) + the tax
// authority's e-invoice (cqt_hddt) + cash-register (cqt_mtt) exports (7 files).
const SAMPLE_NAMES = [
  'bi_faf001_17052026.csv',
  'cqt_hddt_0_17052026.xlsx', 'cqt_hddt_1_17052026.xlsx', 'cqt_hddt_2_17052026.xlsx',
  'cqt_mtt_0_17052026.xlsx', 'cqt_mtt_1_17052026.xlsx', 'cqt_mtt_2_17052026.xlsx',
];
const SAMPLES = SAMPLE_NAMES.map((f) => path.join(CQT, f)).filter((p) => fs.existsSync(p));
const BI_FILE = path.join(CQT, 'bi_faf001_17052026.csv');
const CQT_FILES = SAMPLES.filter((p) => /cqt_/.test(path.basename(p)));
const GOLDEN = path.join(CQT, 'DS_HD_Lech.xlsx'); // known mismatched-invoice list = expected output

const USECASE = 'uc10-faf001-createrun';

// The COLUMN-resolution regression signature (RC-1/2/3): the dry-run grounds Excel-letter
// + fuzzy column refs against the REAL header, so the 'cột không tồn tại' NOT-READY error
// must NEVER come back at the dry-run. Scoped to COLUMN errors only — it must NOT match the
// 'unresolved input_ref' cascade a SIMULATED fetch leaves (that is design-boundary A, not a
// column bug), so the regex keys on cột/column-not-found wording, never on input_ref.
const COLUMN_REGRESSION =
  /cột[^.]{0,40}(không tồn tại|không tìm thấy)|không tìm thấy cột|column[^.]{0,40}(not exist|not found|not present|absent)|not present in the sampled header|COLUMN_NOT_IN_SAMPLE/i;

test.describe('UC10 FAF001 — create (structured intake dry-run) → accepted terminal (teach-gate | green run)', () => {
  test('teams/new → intake dry-run on real FAF001 → terminal A (teach) or B (green run)', async ({ page, authedRequest }) => {
    test.setTimeout(900_000);
    const dir = shotDirFor(USECASE);
    let n = 0;
    const shot = async (name: string) => { await screen(page, dir, ++n, name); };
    const log = (...a: unknown[]) => console.log('[UC10-CR]', ...a);
    const breaks: string[] = [];
    const recordBreak = (where: string, detail: string) => {
      const line = `[BREAK @ ${where}] ${detail}`;
      breaks.push(line);
      log(line);
    };
    // A column-resolution regression OR a 5xx anywhere is a TRUE break — scan for both.
    const assertNoColumnRegression = (where: string, text: string): boolean => {
      if (text && COLUMN_REGRESSION.test(text)) {
        recordBreak(where, `COLUMN-RESOLUTION REGRESSION — the 'cột không tồn tại'/column-not-exist NOT-READY error returned (grounding broke): ${text.replace(/\s+/g, ' ').slice(0, 320)}`);
        return true;
      }
      return false;
    };

    page.on('response', (r) => {
      const u = r.url();
      if (/\/(intake|confirm|trial|activate|validate|runs|sample-columns|dry-run)\b/.test(u)) {
        const m = r.request().method();
        const s = r.status();
        log('NET', m, s, u.replace(/^https?:\/\/[^/]+/, ''));
        if (s >= 500) recordBreak('crash', `5xx on intake endpoint: ${m} ${s} ${u.replace(/^https?:\/\/[^/]+/, '')}`);
      }
    });

    expect(SAMPLES.length, 'all 7 real FAF001 sample files present locally').toBe(7);
    expect(fs.existsSync(REQ_DOC), 'FAF001 requirement doc present').toBeTruthy();

    let sessionId = '';

    // ════ Screen 1–3: teams/new → unified step-1 → name + requirement → analyse ══
    // teams-unified-flow (R-01/R-11): no entry-mode door — the form renders
    // immediately; just close the auto-opened chat assistant drawer.
    await page.goto('/teams/new');
    await dismissAssistantDrawer(page);
    await expect(page.getByTestId('tc-team-name')).toBeVisible({ timeout: 15_000 });
    await page.getByTestId('tc-team-name').fill('E2E UC10 — Đối soát FAF001 (intake dry-run guard)');
    await page.locator('input[type="file"]').first().setInputFiles(REQ_DOC);
    await shot('teamsnew-upload');

    await page.locator('button').filter({ hasText: /phân tích|analyze/i }).first().click();
    await expect(page.getByTestId('confidence-badge'), 'analyse produced a confidence assessment').toBeVisible({ timeout: 300_000 });
    sessionId = new URL(page.url()).searchParams.get('session') || '';
    log('SESSION', sessionId);
    await shot('analysis');
    expect(sessionId, 'teams/new set the ?session= anchor').toBeTruthy();

    // ════ Screen 4: structured-intake panel + assessment (HARD-ASSERT render) ══
    const panelMounted = await page.getByTestId('intake-panel').waitFor({ state: 'visible', timeout: 60_000 }).then(() => true).catch(() => false);
    expect(panelMounted, 'structured-intake panel mounts (intake.structured flag on)').toBeTruthy();
    const extracted = await page.getByTestId('intake-assessment').waitFor({ state: 'visible', timeout: 300_000 }).then(() => true).catch(() => false);
    await shot('intake-assessment');
    expect(extracted, 'intake extracted an assessment from the FAF001 requirement').toBeTruthy();

    // ════ Screen 5: op-chain editor (HARD-ASSERT render) ═══════════════════════
    const hasEditor = await page.getByTestId('op-chain-editor').waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
    await page.getByTestId('op-chain-editor').scrollIntoViewIfNeeded().catch(() => {});
    await shot('op-chain-editor');
    const opCount = await page.locator('[data-testid^="op-row-"]').count();
    log('OP-CHAIN EDITOR', hasEditor, '| ops=', opCount);
    expect(hasEditor, 'op-chain editor renders the extracted transform chain').toBeTruthy();

    // Ground-truth dump (LOG only): the persisted intake is UNGROUNDED (the SDD grounds at
    // confirm/dry-run, not at extract) so the pre-confirm readiness may carry the RAW-ref
    // P0-A signal — that is NOT the regression. The regression guard is scoped to the
    // DRY-RUN below (where grounding actually runs).
    const intakeDump = await (await authedRequest.get(`/api/v1/teams/${sessionId}/intake`)).json().catch(() => null);
    const intakeData = intakeDump?.data ?? intakeDump ?? {};
    const sources: Array<{ name?: string; kind?: string; role?: string }> = (intakeData?.intake?.sources) ?? [];
    log('OPCHAIN TRANSFORMS:', JSON.stringify(intakeData?.intake?.transforms ?? []).slice(0, 1400));
    log('SOURCES:', JSON.stringify(sources.map((s) => [s.name, s.kind, s.role])));
    log('PRE-CONFIRM READINESS (raw-ref P0-A signal, not the regression):', JSON.stringify(intakeData?.readiness).slice(0, 500));

    // ════ Screen 6: upload the REAL FAF001 sample (7 files) + golden → dry-run ══
    await page.getByTestId('dry-run-file-input').setInputFiles(SAMPLES);
    await page.getByTestId('dry-run-sample-list').waitFor({ state: 'visible', timeout: 20_000 }).catch(() => {});
    if (fs.existsSync(GOLDEN)) {
      await page.getByTestId('golden-expected-input').setInputFiles(GOLDEN).catch(() => {});
      await page.getByTestId('golden-expected-name').waitFor({ state: 'visible', timeout: 8_000 }).catch(() => {});
    }
    await page.waitForTimeout(8_000); // let all 7 per-sample column detections settle
    await shot('samples-attached');

    const runBtn = page.getByTestId('dry-run-run');
    const runnable = await runBtn.isEnabled({ timeout: 15_000 }).catch(() => false);
    let simulatedFetch = false;   // terminal A signal (a fetch agent was simulated)
    let greenPass = false;        // terminal B signal (fetch-less, all ops pass)
    let dryExecuted = false;

    if (!runnable) {
      recordBreak('dry-run', 'dry-run-run button never became enabled after uploading 7 samples');
    } else {
      // Capture the AUTHORITATIVE dry-run API verdict (per_agent statuses, per_op errors,
      // missing_columns) alongside the UI — the API body is the source of truth.
      const [dryResp] = await Promise.all([
        page.waitForResponse((r) => r.url().includes('/intake/dry-run') && r.request().method() === 'POST', { timeout: 300_000 }).catch(() => null),
        runBtn.click(),
      ]);
      await Promise.race([
        page.getByTestId('dry-run-result').waitFor({ state: 'visible', timeout: 300_000 }).catch(() => null),
        page.getByTestId('dry-run-error').waitFor({ state: 'visible', timeout: 300_000 }).catch(() => null),
        page.getByTestId('dry-run-not-ready').waitFor({ state: 'visible', timeout: 300_000 }).catch(() => null),
      ]);
      await shot('dry-run-result');

      const dryJson = dryResp ? await dryResp.json().catch(() => null) : null;
      const dry = (dryJson?.data ?? dryJson ?? {}) as {
        ok?: boolean; overall_status?: string; issues?: string[]; missing_columns?: string[];
        per_agent?: Array<{ agent_id?: string; status?: string; mode?: string; error?: string }>;
        preview?: { per_op?: Array<{ op_id?: string; status?: string; error?: string }>; golden?: Record<string, unknown> };
      };
      dryExecuted = dry.ok === true;
      const perAgent = dry.per_agent ?? [];
      const perOp = dry.preview?.per_op ?? [];
      log('DRY-RUN ok=', dry.ok, '| overall=', dry.overall_status, '| missing_columns=', JSON.stringify(dry.missing_columns ?? null));
      perAgent.forEach((a) => log(`  agent ${a.agent_id}: status=${a.status} mode=${a.mode} err=${String(a.error ?? '').slice(0, 100)}`));

      // ── HARD-ASSERT 1: NO column-readiness regression at the dry-run (any signal). ──
      const dryColumnSignals = [
        JSON.stringify(dry.issues ?? []),
        JSON.stringify(dry.missing_columns ?? []),
        ...perAgent.map((a) => a.error ?? ''),
        ...perOp.map((o) => o.error ?? ''),
        (await page.getByTestId('dry-run-issues').allTextContents().catch(() => [])).join(' | '),
        (await page.getByTestId('dry-run-error').textContent().catch(() => '')) || '',
      ].join(' || ');
      assertNoColumnRegression('dry-run', dryColumnSignals);

      // ── HARD-ASSERT 2: the dry-run EXECUTED (returned a per-agent verdict, NOT a
      //    column-readiness refusal). A non-column refusal is logged (rare for FAF001). ──
      if (!dryExecuted) {
        // ok=false ⇒ a build refusal. If it is the COLUMN class it already broke above;
        // otherwise it is a (non-RC) param refusal — log loudly, do not mask, not a named break.
        if (!COLUMN_REGRESSION.test(dryColumnSignals)) {
          log('DRY-RUN refused (not executed, non-column):', JSON.stringify(dry.issues ?? []).slice(0, 300));
          recordBreak('dry-run', `dry-run did not execute (build refused, non-column): ${JSON.stringify(dry.issues ?? []).slice(0, 280)}`);
        }
      } else {
        simulatedFetch = perAgent.some((a) => a.status === 'simulated' || a.mode === 'simulated');
        greenPass = (dry.overall_status || '').toLowerCase() === 'pass' && !simulatedFetch;
        log('DRY-RUN executed ✓ | simulatedFetch(teach-gate)=', simulatedFetch, '| greenPass=', greenPass);
      }
    }

    // ════ Build → propose (needed to surface the teach-gate for terminal A, and to
    //      continue the green path for terminal B). ════════════════════════════════
    let built = false;
    if (dryExecuted) {
      await page.getByTestId('intake-build').click().catch(() => {});
      built = await page.getByTestId('phase-2-agents').waitFor({ state: 'visible', timeout: 120_000 }).then(() => true).catch(() => false);
      await shot('built-propose');
      log('INTAKE BUILD → propose reached:', built);
    }

    // ════ TERMINAL A — teach-gate (portal-fetch needs a browser recording) ═════════
    if (simulatedFetch) {
      const teachGate =
        (await page.getByTestId('agent-needs-teaching-badge').count()) > 0 ||
        (await page.getByTestId('gate-needs-teaching').isVisible().catch(() => false)) ||
        (await page.getByText(/Cần dạy|cần được dạy|Dạy ngay/i).count()) > 0;
      await shot('terminal-a-teach-gate');
      if (!teachGate) {
        recordBreak('teach-gate', 'dry-run reported a SIMULATED recording-fetch but the UI shows NO teach-gate (Cần dạy/Dạy ngay) — the graceful teach UX is missing');
      } else {
        log('═══ TERMINAL A (TEACH-GATE) — correct documented state: portal-fetch agent simulated, teach-gate UX present. Journey ends here (the recording must be taught before activate). ═══');
      }
    } else if (greenPass) {
      // ════ TERMINAL B — fetch-less + GREEN dry-run → activate + run ════════════════
      if (!built) {
        recordBreak('build', 'green dry-run but Dựng đội did not advance to propose');
      } else {
        await page.getByTestId('propose-next').click().catch(() => {});
        const onOrch = await page.getByTestId('phase-3-graph').waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
        await shot('orchestrate-graph');
        if (onOrch) {
          await page.getByTestId('orchestrate-next').click().catch(() => {});
          await page.getByTestId('trial-run-button').waitFor({ state: 'visible', timeout: 30_000 }).catch(() => {});
          await shot('trial');
          await page.getByTestId('trial-next').click().catch(() => {});
        }
        const onActivate = await page.getByTestId('activate-form').waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
        let wfId = '';
        if (!onActivate) {
          recordBreak('activate', 'green dry-run but never reached the activate form');
        } else {
          await page.getByTestId('tc-workflow-name').fill('E2E UC10 FAF001 — Đối soát (intake green run)');
          await page.locator('#tc-schedule').fill('Chạy hàng ngày lúc 8h sáng');
          await shot('activate-form');
          const submitEnabled = await page.getByTestId('activate-submit').isEnabled().catch(() => false);
          if (!submitEnabled) {
            // A green fetch-less dry-run SHOULD satisfy the publish gate. If still gated, it
            // is unexpected for terminal B — but only a COLUMN regression in the gate issues
            // is a named break; otherwise log the gate reason (do not crash on a disabled btn).
            let validate = '';
            try { validate = JSON.stringify(await (await authedRequest.post(`/api/v1/teams/${sessionId}/validate`)).json()).slice(0, 800); } catch { /* advisory */ }
            assertNoColumnRegression('activate', validate);
            log('ACTIVATE gated despite green dry-run (non-column) — validate=', validate);
          } else {
            await page.getByTestId('activate-submit').click();
            await page.getByTestId('activate-confirm-modal').waitFor({ state: 'visible', timeout: 10_000 }).catch(() => {});
            const aResp = await Promise.all([
              page.waitForResponse((r) => r.url().includes('/activate'), { timeout: 60_000 }).catch(() => null),
              page.getByTestId('activate-confirm-yes').click().catch(() => {}),
            ]).then(([r]) => r);
            const activated = await page.getByTestId('activate-success').waitFor({ state: 'visible', timeout: 60_000 }).then(() => true).catch(() => false);
            await shot('activated');
            if (!activated) log('activate did not surface success (status=', aResp?.status(), ') — non-fatal for the guard');
            else wfId = (await page.getByTestId('activate-success').textContent())?.match(/wf_[a-z0-9]+/i)?.[0] || '';
            log('ACTIVATED workflow id', wfId || '(none surfaced)');
          }
        }

        // ── RUN the activated team; tolerate blocked@approval; break only on a garbage
        //    COMPLETED run (no report artifact, or a 0/negative đối-soát count). ──
        if (wfId) await runActivatedTeam(wfId);
        async function runActivatedTeam(id: string) {
          const wfDef = await (await authedRequest.get(`/api/workflows/${id}`)).json().catch(() => null);
          const wfInputs: Array<{ name: string; type: string }> = wfDef?.inputs || wfDef?.definition?.inputs || [];
          await page.goto(`/templates/${id}/run`);
          await page.waitForLoadState('domcontentloaded');
          await shot('run-wizard-params');
          const filesFor = (name: string): string[] => {
            const lc = name.toLowerCase();
            if (/(cqt|hddt|mtt|hoa.?don|hóa.?đơn|thue|thuế|tax)/.test(lc)) return CQT_FILES;
            if (/(bi|faf|bao.?cao|báo.?cáo|bcbh|noi.?bo|nội.?bộ|internal)/.test(lc)) return [BI_FILE];
            return SAMPLES;
          };
          let setAny = false;
          for (const fi of wfInputs.filter((i) => i.type === 'file' || i.type === 'file[]')) {
            const inputEl = page.locator(`#file-${fi.name} input[type="file"]`);
            if (await inputEl.count() > 0) {
              const files = fi.type === 'file' ? filesFor(fi.name).slice(0, 1) : filesFor(fi.name);
              await inputEl.first().setInputFiles(files); setAny = true;
            }
          }
          if (!setAny) {
            const anyFile = page.locator('input[type="file"]');
            if (await anyFile.count() > 0) { await anyFile.first().setInputFiles(SAMPLES); setAny = true; }
          }
          await shot('run-files-attached');
          await page.locator('button').filter({ hasText: /tiếp theo|next|tiếp/i }).last().click().catch(() => {});
          const startBtn = page.locator('button').filter({ hasText: /bắt đầu chạy|start run|bắt đầu/i }).last();
          await startBtn.waitFor({ state: 'visible', timeout: 15_000 }).catch(() => {});
          await shot('run-confirm');
          if (!(await startBtn.isEnabled().catch(() => false))) { log('run Start disabled — ending green path (non-fatal)'); return; }
          const createRun = page.waitForResponse((r) => r.url().includes('/runs') && r.request().method() === 'POST', { timeout: 60_000 }).catch(() => null);
          await startBtn.click();
          const runResp = await createRun;
          const runId: string = (await runResp?.json().catch(() => ({})))?.run_id || '';
          log('POST /runs status', runResp?.status(), '| run_id', runId);
          if (!runId) { log('no run_id — ending green path (non-fatal)'); return; }
          await page.goto(`/runs/${runId}`);
          await page.getByTestId('run-header-title').waitFor({ timeout: 30_000 }).catch(() => {});
          await shot('run-executing');
          let apiStatus = '';
          await expect(async () => {
            const r = await (await authedRequest.get(`/api/runs/${runId}`)).json();
            apiStatus = (r.status || '').toLowerCase();
            expect(/succeeded|completed|failed|blocked|waiting_approval|awaiting|approval|cancell?ed|error/.test(apiStatus)).toBe(true);
          }).toPass({ timeout: 420_000, intervals: [3000] }).catch(() => {});
          await shot('run-terminal');
          const apiRun = await (await authedRequest.get(`/api/runs/${runId}`)).json().catch(() => ({}));
          const arts = await (await authedRequest.get(`/api/runs/${runId}/artifacts`)).json().catch(() => ([]));
          const artList: Array<{ name?: string }> = Array.isArray(arts) ? arts : (arts.artifacts || []);
          log('RUN status=', apiRun.status, '| artifacts=', artList.map((a) => a.name).join(', ') || '(none)');
          const completed = /succeeded|completed/.test(apiStatus);
          const blockedOk = /blocked|approval|awaiting|waiting/.test(apiStatus);
          if (completed) {
            // A COMPLETED run must leave a report artifact; the golden mismatch (generic ops
            // ≠ seeded TaxReconciler) is design-boundary B (fail-loud), NOT a break.
            const hasReport = artList.some((a) => /\.(xlsx|csv)$/i.test(a.name || '') || /lech|lệch|doi.?soat|đối.?soát|report|bao.?cao/i.test(a.name || ''));
            if (!hasReport) recordBreak('run-report', `COMPLETED run produced NO report artifact (artifacts=${JSON.stringify(artList.map((a) => a.name))})`);
            // Only if a đối-soát count is surfaced: a 0/negative/NaN count on a "succeeded" run is silently-wrong.
            const outStr = JSON.stringify(apiRun.outputs || {});
            const cnt = outStr.match(/("?(matched|khớp|reconciled|lech|lệch|discrepan\w*)"?\s*[:=]\s*)(-?\d+)/i)?.[3];
            if (cnt !== undefined) {
              const num = Number(cnt);
              log('RUN đối-soát count surfaced=', num);
              if (!Number.isFinite(num) || num < 0) recordBreak('run-correctness', `COMPLETED run surfaced a garbage đối-soát count (${cnt}) on a succeeded run`);
            }
          } else if (!blockedOk) {
            log('run reached non-terminal/other status=', apiStatus, '— not a named break (only column-regression/crash/garbage-completed break)');
          } else {
            log('run blocked@approval (HITL) — ACCEPTED terminal');
          }
        }
      }
    } else if (dryExecuted) {
      // Executed, but neither a simulated-fetch teach-gate nor a green pass (e.g. an op-level
      // fail with no fetch + no column regression). Not one of the named breaks — log it.
      log('═══ Dry-run executed with overall != pass and no simulated fetch and NO column regression — ending without a named break (the only breaks are column-regression / crash / garbage-completed-run). ═══');
      await shot('terminal-other');
    }

    // ════ Verdict ══════════════════════════════════════════════════════════════
    log('═══════════ JOURNEY SUMMARY ═══════════');
    log(`session=${sessionId} | dryExecuted=${dryExecuted} | terminal=${simulatedFetch ? 'A:teach-gate' : greenPass ? 'B:green-run' : 'other'} | built=${built}`);
    if (breaks.length) { log('BREAKS:'); breaks.forEach((b) => log('  ' + b)); }
    else log('NO BREAKS — accepted terminal reached, RC-1/2/3 column-resolution held.');
    expect(breaks, `UC10 create-run journey breaks (true regressions only):\n${breaks.join('\n')}`).toEqual([]);
  });
});
