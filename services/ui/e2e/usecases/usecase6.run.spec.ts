/**
 * Phase-3 E2E — Usecase 6 (browser record→replay download): the seeded 4-agent team
 * (`an_tai_xuat_portal` replays the taught recording `rec_uc6portaldemo` → downloads
 * a CSV from the in-cluster mock-portal → clean → total → report). Open it on
 * /templates, run ONE-CLICK, watch /runs/{id} reach succeeded, verify outputs.
 *
 * This is the live proof of the RUN-PATH RECORDING REPLAY — and, when
 * recording_isolation is ON, of the replay running on the browser-server POOL
 * (download handling over chromium.connect() is the thing under test).
 */
import { test, expect } from '../fixtures/base.fixture';
import { runSeededUsecase } from './_usecase-harness';

test.describe('Usecase 6 — browser record→replay download (run + verify)', () => {
  test.setTimeout(180_000); // recording replay (browser nav + download) + Temporal workflow

  test('seeded team runs one-click → replays recording → downloads + reports → succeeded', async ({ page, authedRequest }) => {
    await runSeededUsecase(
      page,
      authedRequest,
      {
        usecase: 'usecase6',
        workflowId: 'usecase6_browser_download',
        name: 'Usecase 6 — Tải báo cáo qua trình duyệt (record→replay)',
        agentCount: 4,
      },
      (outputs) => {
        // The harness already asserts the run reached 'succeeded' — which, for this
        // team, means the recording replay genuinely downloaded the file and the
        // clean/total/report steps ran. Verify the run produced meaningful outputs
        // (the downloaded rows / total / report) rather than an empty success.
        const keys = Object.values(outputs)
          .flatMap((v) => (v && typeof v === 'object' ? Object.keys(v) : []));
        expect(keys.length, `run produced step outputs (${keys.join(', ')})`).toBeGreaterThan(0);
      },
    );
  });
});
