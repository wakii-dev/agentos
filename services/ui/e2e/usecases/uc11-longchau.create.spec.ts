/**
 * UC11 (Long Châu — "Check doanh thu giá vốn mỗi ngày" / daily revenue vs cost-of-goods
 * check) — the teams/new CREATION journey on the REAL UI with the REAL requirement doc
 * + real LLM builder. Upload the UC11 requirement → analyse → propose the revenue/COGS
 * check agents → orchestrate → trial → activate, screenshotting every screen.
 *
 * Same proof shape as the UC10 spec: a user can drive UC11 creation through the real UI.
 * The harness tolerates the publish-/teach-gate as the documented correct terminal.
 *
 * Run against the deployed cluster:
 *   E2E_BASE_URL=https://agentops.test npx playwright test --project=auth-setup \
 *     --project=usecases-llm usecases/uc11-longchau.create --workers=1
 */
import { test } from '../fixtures/base.fixture';
import { driveTeamsNewCreation } from './_usecase-harness';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const REQ_DOC = path.resolve(
  __dirname,
  '../../../../docs/requirements/af/long-chau/uc11/Check doanh thu giá vốn mỗi ngày.docx',
);

test.describe('UC11 Long Châu — teams/new creation flow (full UI, screen by screen)', () => {
  test('upload UC11 requirement → analyse → propose revenue/COGS team → orchestrate → trial → activate', async ({ page, authedRequest }) => {
    await driveTeamsNewCreation(page, {
      usecase: 'uc11-longchau',
      teamName: 'E2E UC11 — Check doanh thu giá vốn mỗi ngày (Long Châu)',
      requirementDoc: REQ_DOC,
    }, authedRequest);
  });
});
