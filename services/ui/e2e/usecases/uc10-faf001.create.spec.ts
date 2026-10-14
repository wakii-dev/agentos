/**
 * UC10 (FAF001 tax/invoice reconciliation) — the teams/new CREATION journey on the
 * REAL UI with the REAL requirement doc + real LLM builder. Upload the FAF001 tax
 * requirement → analyse → propose the đối-soát (BI vs CQT) agents → orchestrate →
 * trial → activate, screenshotting every screen.
 *
 * This is the "can a user actually drive UC10 through the UI" proof. The reconcile
 * CORRECTNESS on real UC10 data is verified separately (the product TaxReconciler
 * matched 10108 invoices + 1 discrepancy = the shipped DS_HD_Lech). Structural
 * assertions only here (LLM-composed team is not byte-identical) — the harness
 * tolerates the publish-/teach-gate as the documented correct terminal state.
 *
 * Slow + LLM-dependent. Run against the deployed cluster:
 *   E2E_BASE_URL=https://agentops.test npx playwright test --project=auth-setup \
 *     --project=usecases-llm usecases/uc10-faf001.create --workers=1
 */
import { test } from '../fixtures/base.fixture';
import { driveTeamsNewCreation } from './_usecase-harness';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REQ_DOC = path.resolve(
  __dirname,
  '../../../../docs/requirements/af/fptshop/uc10/AI_Bi_FAF001_Tax.docx',
);

test.describe('UC10 FAF001 — teams/new creation flow (full UI, screen by screen)', () => {
  test('upload FAF001 requirement → analyse → propose đối-soát team → orchestrate → trial → activate', async ({ page, authedRequest }) => {
    await driveTeamsNewCreation(page, {
      usecase: 'uc10-faf001',
      teamName: 'E2E UC10 — Đối soát hóa đơn BI ↔ CQT (FAF001)',
      requirementDoc: REQ_DOC,
    }, authedRequest);
  });
});
