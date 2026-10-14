/**
 * Phase-3 E2E — Usecase 2: the teams/new CREATION journey (real LLM builder).
 * Upload the usecase requirement doc → analyse → propose agents → orchestrate →
 * trial → activate, screenshotting every screen. Structural assertions only (the
 * LLM-composed team is not byte-identical to the seeded golden — see spec Q-1):
 * this proves the full creation UX works end-to-end as a real user sees it.
 *
 * Slow + LLM-dependent → the `usecases-llm` project (high timeout). The seeded
 * golden team's run+verify is covered separately by usecase2.run.spec.ts.
 */
import { test } from '../fixtures/base.fixture';
import { driveTeamsNewCreation } from './_usecase-harness';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REQ_DOC = path.resolve(__dirname, '../../../../docs/specs/usecase-requirements/usecase2-quality_audit.docx');

test.describe('Usecase 2 — teams/new creation flow (full UI, screen by screen)', () => {
  test('upload requirement → analyse → propose → orchestrate → trial → activate', async ({ page, authedRequest }) => {
    await driveTeamsNewCreation(page, {
      usecase: 'usecase2',
      teamName: 'E2E Usecase 2 — Kiểm toán chất lượng dữ liệu',
      requirementDoc: REQ_DOC,
    }, authedRequest);
  });
});
