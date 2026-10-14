/**
 * REAL đối-soát hóa đơn với CƠ QUAN THUẾ (CQT) end-to-end through the intake "Cổng
 * vào" UI (local kind cluster; real data under docs/requirements/af/fptshop — gitignored,
 * LOCAL ONLY). Reconciles internal BI invoices (bi_faf001) vs the tax authority's
 * e-invoice/cash-register records (cqt_hddt + cqt_mtt); the known-good mismatch list
 * DS_HD_Lech.xlsx is uploaded as the golden expected result (R-10).
 *
 * Drives: real BRD → analyse → intake extract → readiness → op-chain editor → per-op
 * DRY-RUN on the REAL input files (+ golden verify). Screenshots each step.
 */
import { test, expect } from '@playwright/test';
import path from 'node:path';
import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dismissAssistantDrawer } from './_usecase-harness';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const AF = path.resolve(__dirname, '../../../../docs/requirements/af/fptshop');
const BRD = path.join(AF, 'AI_Ready_DoiSoatHoaDon_L2_S.docx');
const CQT = path.join(AF, 'cqt');
const ART = path.resolve(__dirname, '../artifacts/tax');
fs.mkdirSync(ART, { recursive: true });
const shot = (page: any, n: number, name: string) =>
  page.screenshot({ path: path.join(ART, `${String(n).padStart(2, '0')}-${name}.png`), fullPage: true }).catch(() => {});

// Real reconcile inputs: the 35MB internal BI export (now under the raised 64MB gate)
// + the tax authority's e-invoice + cash-register exports.
const SAMPLES = [
  'bi_faf001_17052026.csv',
  'cqt_hddt_0_17052026.xlsx',
  'cqt_mtt_0_17052026.xlsx',
].map((f) => path.join(CQT, f)).filter((p) => fs.existsSync(p));
const GOLDEN = path.join(CQT, 'DS_HD_Lech.xlsx'); // mismatched-invoice list = expected output

test.describe('CQT — real đối-soát hóa đơn cơ quan thuế through the intake UI', () => {
  test('BRD → intake extract → readiness → dry-run on real BI vs CQT files', async ({ page }) => {
    test.setTimeout(540_000);
    page.on('response', (r) => {
      if (/\/intake/.test(r.url())) console.log('NET', r.request().method(), r.status(), r.url().split('/v1/teams/')[1] || r.url());
    });
    await page.goto('/teams/new');

    // teams-unified-flow (R-01/R-11): no entry-mode door — the unified step-1 form
    // renders immediately; just close the auto-opened chat assistant drawer.
    await dismissAssistantDrawer(page);

    await expect(page.getByTestId('tc-team-name')).toBeVisible({ timeout: 10_000 });
    await page.getByTestId('tc-team-name').fill('Đối soát hóa đơn CQT (real)');
    await page.locator('input[type="file"]').first().setInputFiles(BRD);
    await shot(page, 1, 'brd-attached');

    await page.locator('button').filter({ hasText: /phân tích|analyze/i }).first().click();
    await expect(page.getByTestId('confidence-badge')).toBeVisible({ timeout: 240_000 });
    await shot(page, 2, 'analysis');

    const panel = page.getByTestId('intake-panel');
    const mounted = await panel.waitFor({ state: 'visible', timeout: 30_000 }).then(() => true).catch(() => false);
    console.log('INTAKE PANEL MOUNTED:', mounted);
    const extracted = await page.getByTestId('intake-assessment')
      .waitFor({ state: 'visible', timeout: 240_000 }).then(() => true).catch(() => false);
    await shot(page, 3, 'intake-extracted');
    console.log('INTAKE EXTRACTED:', extracted);

    if (extracted) {
      const mappedRows = await page.locator('[data-testid^="intake-mapped-"]').count();
      const unmappedRows = await page.locator('[data-testid^="intake-unmapped-"]').count();
      const readyOk = await page.getByTestId('intake-readiness-ok').isVisible().catch(() => false);
      const issues = await page.locator('[data-testid^="intake-readiness-issue-"]').allTextContents().catch(() => []);
      console.log('MAPPED:', mappedRows, '| UNMAPPED:', unmappedRows, '| READY OK:', readyOk, '| ISSUES:', issues.length);
      issues.slice(0, 12).forEach((t, i) => console.log(`  issue[${i}]:`, t.replace(/\s+/g, ' ').slice(0, 150)));
    }

    const editor = page.getByTestId('op-chain-editor');
    const hasEditor = await editor.waitFor({ state: 'visible', timeout: 15_000 }).then(() => true).catch(() => false);
    console.log('OP-CHAIN EDITOR:', hasEditor, '| real samples:', SAMPLES.length, '| golden:', fs.existsSync(GOLDEN));
    if (hasEditor && SAMPLES.length > 0) {
      await editor.scrollIntoViewIfNeeded().catch(() => {});
      await shot(page, 4, 'op-chain-editor');
      // Dump the extracted op-chain structure (kind per row, inferred from which
      // kind-specific pickers each op-row renders) so we can see whether a
      // join/merge/reconcile exists + its position.
      const nOps = await page.locator('[data-testid^="op-row-"]').count();
      console.log('OP-CHAIN length:', nOps);
      for (let i = 0; i < nOps; i++) {
        const row = page.locator(`[data-testid="op-row-${i}"]`);
        const kinds: string[] = [];
        for (const [k, sel] of [
          ['join', `op-join-key-${i}`], ['reconcile', `op-reconcile-left-${i}`],
          ['group', `op-group-by-${i}`], ['agg', `op-agg-${i}`],
          ['filter', `op-filter-column-${i}-0`], ['derive', `op-derive-field-${i}`],
          ['pivot', `op-pivot-rows`],
        ] as const) {
          if (await row.locator(`[data-testid^="${sel}"]`).count() > 0) kinds.push(k);
        }
        const txt = (await row.innerText().catch(() => '')).replace(/\s+/g, ' ').slice(0, 90);
        const org = await page.locator(`[data-testid="op-org-${i}"]`).innerText().catch(() => '');
        console.log(`  op[${i}] kinds=[${kinds.join(',')}] org="${(org || '(none)').replace(/\s+/g, ' ')}" :: ${txt}`);
      }
      // intake-opchain-ux R-5/R-1: org line (persona · Tổ · Phòng) + add-step control present.
      // Wait for the editable archetype/category LABELS to resolve from GET /archetypes
      // (async) — the raw id "transform" should be replaced by "Chuẩn hoá dữ liệu".
      await page.waitForFunction(
        () => !/Tổ transform/.test(document.querySelector('[data-testid="op-org-0"]')?.textContent || ''),
        { timeout: 15_000 },
      ).catch(() => {});
      const org0 = await page.locator('[data-testid="op-org-0"]').innerText().catch(() => '');
      const hasAdd = await page.locator('[data-testid="op-add-control"], [data-testid="op-add"]').first().isVisible().catch(() => false);
      console.log('ORG LINE op0:', (org0 || '(none)').replace(/\s+/g, ' '));
      console.log('ADD-STEP control present:', hasAdd, '| Tổ in org:', /Tổ/.test(org0), '| Phòng in org:', /Phòng/.test(org0));
      await page.getByTestId('dry-run-file-input').setInputFiles(SAMPLES);
      await page.getByTestId('dry-run-sample-list').waitFor({ state: 'visible', timeout: 10_000 }).catch(() => {});
      // Golden expected result (R-10) — the known mismatched-invoice list.
      if (fs.existsSync(GOLDEN)) {
        await page.getByTestId('golden-expected-input').setInputFiles(GOLDEN).catch(() => {});
        await page.getByTestId('golden-expected-name').waitFor({ state: 'visible', timeout: 5_000 }).catch(() => {});
      }
      await shot(page, 5, 'samples-attached');
      const runBtn = page.getByTestId('dry-run-run');
      const runnable = await runBtn.waitFor({ state: 'visible', timeout: 10_000 })
        .then(() => expect(runBtn).toBeEnabled({ timeout: 10_000 })).then(() => true).catch(() => false);
      if (runnable) {
        await runBtn.click();
        const done = await Promise.race([
          page.getByTestId('dry-run-result').waitFor({ state: 'visible', timeout: 180_000 }).then(() => 'result').catch(() => null),
          page.getByTestId('dry-run-error').waitFor({ state: 'visible', timeout: 180_000 }).then(() => 'error').catch(() => null),
          page.getByTestId('dry-run-not-ready').waitFor({ state: 'visible', timeout: 180_000 }).then(() => 'not-ready').catch(() => null),
        ]);
        await shot(page, 6, 'dry-run-result');
        console.log('DRY-RUN OUTCOME:', done);
        if (done === 'result') {
          const matched = await page.getByTestId('dry-run-matched').textContent().catch(() => '');
          const golden = await page.getByTestId('golden-match-badge').textContent().catch(() => '(no golden badge)');
          console.log('  matched:', (matched || '').replace(/\s+/g, ' ').slice(0, 160));
          console.log('  GOLDEN MATCH:', (golden || '').replace(/\s+/g, ' ').slice(0, 120));
        } else if (done === 'not-ready') {
          const iss = await page.getByTestId('dry-run-issues').allTextContents().catch(() => []);
          console.log('  NOT-READY issues:', iss.length);
          iss.slice(0, 12).forEach((t, i) => console.log(`    need[${i}]:`, t.replace(/\s+/g, ' ').slice(0, 140)));
        } else if (done === 'error') {
          const e = await page.getByTestId('dry-run-error').textContent().catch(() => '');
          console.log('  dry-run-error:', (e || '').replace(/\s+/g, ' ').slice(0, 250));
        }
      } else {
        console.log('DRY-RUN RUN DISABLED.');
      }
    }

    expect(mounted, 'intake panel mounts').toBeTruthy();
    expect(extracted, 'intake extracted an assessment from the real CQT BRD').toBeTruthy();
  });
});
