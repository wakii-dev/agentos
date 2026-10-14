/**
 * REAL đối-soát ALEPAY end-to-end through the intake "Cổng vào" UI (local kind
 * cluster; real customer data under docs/requirements/af/fptshop/ALEPAY — gitignored,
 * LOCAL ONLY). intake.structured now DEFAULTS ON, so the IntakePanel mounts in the
 * normal teams/new flow. This drives: real BRD → analyse → intake extract →
 * readiness → op-chain editor → per-op DRY-RUN on the REAL input files. Each phase is
 * screenshotted + soft-captured so one run shows exactly how the real ALEPAY reconcile
 * behaves on real data through the UI.
 */
import { test, expect } from '@playwright/test';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dismissAssistantDrawer } from './_usecase-harness';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const AF = path.resolve(__dirname, '../../../../docs/requirements/af/fptshop');
const BRD = path.join(AF, 'BRD_AI_Ready_ALEPAY_v3_full.docx');
const ALEPAY = path.join(AF, 'ALEPAY');
const ART = path.resolve(__dirname, '../artifacts/alepay');
fs.mkdirSync(ART, { recursive: true });
const shot = (page: any, n: number, name: string) =>
  page.screenshot({ path: path.join(ART, `${String(n).padStart(2, '0')}-${name}.png`), fullPage: true }).catch(() => {});

// Real input samples — now including the ~40MB "money-in-transit" bravo sheet (the
// op-chain's bravo_desktop_bc_113_data source) after the dry-run gate was raised to 64MB.
const SAMPLES = [
  'Báo cáo chi tiết tiền đang chuyển 113.xlsx',
  'BaoCaoQuy.xlsx',
  'DanhsachGDRutTien_all_260519.xlsx',
  'Check_FRT_Bravo_260518.xlsx',
  'OP_ALP_ImportBCBank.xlsx',
].map((f) => path.join(ALEPAY, f)).filter((p) => fs.existsSync(p));

test.describe('ALEPAY — real đối-soát through the intake "Cổng vào" UI', () => {
  test('BRD → intake extract → readiness → dry-run on real input files', async ({ page }) => {
    test.setTimeout(540_000);
    // Network diagnostics: surface every /intake call + status so a stuck extraction
    // is visible (GET=restore, POST=extract).
    page.on('response', (r) => {
      if (/\/intake/.test(r.url())) console.log('NET', r.request().method(), r.status(), r.url().split('/v1/teams/')[1] || r.url());
    });
    page.on('console', (m) => { if (/intake|error/i.test(m.text())) console.log('PAGE', m.type(), m.text().slice(0, 200)); });
    await page.goto('/teams/new');

    // teams-unified-flow (R-01/R-11): no entry-mode door — the unified step-1 form
    // renders immediately; just close the auto-opened chat assistant drawer.
    await dismissAssistantDrawer(page);

    await expect(page.getByTestId('tc-team-name')).toBeVisible({ timeout: 10_000 });
    await page.getByTestId('tc-team-name').fill('Đối soát ALEPAY (intake real)');
    await page.locator('input[type="file"]').first().setInputFiles(BRD);
    await shot(page, 1, 'brd-attached');

    await page.locator('button').filter({ hasText: /phân tích|analyze/i }).first().click();
    await expect(page.getByTestId('confidence-badge')).toBeVisible({ timeout: 240_000 });
    await shot(page, 2, 'analysis');

    // ── intake "Cổng vào" — flag now defaults ON → IntakePanel mounts ──
    const panel = page.getByTestId('intake-panel');
    const mounted = await panel.waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
    console.log('INTAKE PANEL MOUNTED (default ON):', mounted);
    // Extraction done ⟺ the assessment section renders (mapped populated). waitFor
    // (NOT isVisible — that returns instantly) so we actually wait for the POST.
    const extracted = await page.getByTestId('intake-assessment')
      .waitFor({ state: 'visible', timeout: 240_000 }).then(() => true).catch(() => false);
    await shot(page, 3, 'intake-extracted');
    console.log('INTAKE EXTRACTED:', extracted);
    if (!extracted) {
      const ptxt = await page.getByTestId('intake-panel').innerText().catch(() => '(no panel)');
      const ierr = await page.getByTestId('intake-error').textContent().catch(() => '(no error testid)');
      console.log('PANEL TEXT:', (ptxt || '').replace(/\s+/g, ' ').slice(0, 300));
      console.log('INTAKE ERROR:', (ierr || '').replace(/\s+/g, ' ').slice(0, 200));
    }

    if (extracted) {
      const mappedRows = await page.locator('[data-testid^="intake-mapped-"]').count();
      const unmappedRows = await page.locator('[data-testid^="intake-unmapped-"]').count();
      const readyOk = await page.getByTestId('intake-readiness-ok').isVisible().catch(() => false);
      const issues = await page.locator('[data-testid^="intake-readiness-issue-"]').allTextContents().catch(() => []);
      console.log('MAPPED:', mappedRows, '| UNMAPPED (need new):', unmappedRows, '| READY OK:', readyOk, '| ISSUES:', issues.length);
      issues.slice(0, 12).forEach((t, i) => console.log(`  issue[${i}]:`, t.replace(/\s+/g, ' ').slice(0, 150)));
    }

    // ── op-chain editor + DRY-RUN on REAL input files (R-05/R-06) ──
    const editor = page.getByTestId('op-chain-editor');
    const hasEditor = await editor.waitFor({ state: 'visible', timeout: 15_000 }).then(() => true).catch(() => false);
    console.log('OP-CHAIN EDITOR:', hasEditor, '| real samples:', SAMPLES.length);
    if (hasEditor && SAMPLES.length > 0) {
      await editor.scrollIntoViewIfNeeded().catch(() => {});
      await shot(page, 4, 'op-chain-editor');
      // The hidden file input's onChange = addSamples → populates the sample list and
      // enables the run button. setInputFiles triggers it directly.
      await page.getByTestId('dry-run-file-input').setInputFiles(SAMPLES);
      const listed = await page.getByTestId('dry-run-sample-list')
        .waitFor({ state: 'visible', timeout: 10_000 }).then(() => true).catch(() => false);
      console.log('SAMPLES LISTED:', listed);
      await shot(page, 5, 'samples-attached');
      const runBtn = page.getByTestId('dry-run-run');
      const runnable = await runBtn.waitFor({ state: 'visible', timeout: 10_000 })
        .then(() => expect(runBtn).toBeEnabled({ timeout: 10_000 })).then(() => true).catch(() => false);
      if (runnable) {
        await runBtn.click();
        const done = await Promise.race([
          page.getByTestId('dry-run-result').waitFor({ state: 'visible', timeout: 150_000 }).then(() => 'result').catch(() => null),
          page.getByTestId('dry-run-error').waitFor({ state: 'visible', timeout: 150_000 }).then(() => 'error').catch(() => null),
          page.getByTestId('dry-run-not-ready').waitFor({ state: 'visible', timeout: 150_000 }).then(() => 'not-ready').catch(() => null),
        ]);
        await shot(page, 6, 'dry-run-result');
        console.log('DRY-RUN OUTCOME:', done);
        const err = page.getByTestId('dry-run-error');
        if (done === 'result') {
          const matched = await page.getByTestId('dry-run-matched').textContent().catch(() => '');
          const finalTbl = await page.getByTestId('dry-run-final').isVisible().catch(() => false);
          const issues = await page.getByTestId('dry-run-issues').textContent().catch(() => '');
          console.log('  matched:', (matched || '').replace(/\s+/g, ' ').slice(0, 160));
          console.log('  final-table:', finalTbl, '| issues:', (issues || '(none)').replace(/\s+/g, ' ').slice(0, 160));
        } else if (done === 'not-ready') {
          const iss = await page.getByTestId('dry-run-issues').allTextContents().catch(() => []);
          console.log('  NOT-READY issues (params to fill):', iss.length);
          iss.slice(0, 12).forEach((t, i) => console.log(`    need[${i}]:`, t.replace(/\s+/g, ' ').slice(0, 140)));
        } else if (done === 'error') {
          const e = await err.textContent().catch(() => '');
          console.log('  dry-run-error:', (e || '').replace(/\s+/g, ' ').slice(0, 250));
        }
      } else {
        console.log('DRY-RUN RUN DISABLED — samples may not have registered.');
      }
    }

    expect(mounted, 'intake panel mounts (flag default ON)').toBeTruthy();
    expect(extracted, 'intake extracted an assessment from the real BRD').toBeTruthy();
  });
});
