/**
 * Phase-3 E2E — Usecase 7 (LIVE API fetch): the api fetch-source proof. Open the seeded
 * 3-agent team on /templates, run it ONE-CLICK, watch /runs/{id} reach succeeded, and
 * verify the FX rates were fetched from the REAL public API (frankfurter, source="api").
 *
 * Unlike usecase 1–6 this does a REAL HTTP call at run time (no embedded snapshot) — the
 * whole point is to confirm source="api" works end-to-end. Network-dependent (needs worker
 * egress + the API up). FX rates change daily, so the golden asserts STRUCTURE (the
 * requested currency columns exist + are positive), NOT exact values.
 */
import { test, expect } from '../fixtures/base.fixture';
import { runSeededUsecase } from './_usecase-harness';

const CURRENCIES = ['EUR', 'JPY', 'GBP', 'CNY'];

function findFrame(outputs: Record<string, any>, name: string): any[] | null {
  for (const vals of Object.values(outputs)) {
    if (vals && typeof vals === 'object' && name in vals) return (vals as any)[name];
  }
  return null;
}

test.describe('Usecase 7 — Live API FX rates (source="api" → real fetch → report)', () => {
  test.setTimeout(180_000);

  test('seeded api team runs one-click → succeeded → live FX rates fetched', async ({ page, authedRequest }) => {
    await runSeededUsecase(
      page,
      authedRequest,
      { usecase: 'usecase7', workflowId: 'usecase7_api_fetch', name: 'Usecase 7 — Lấy tỷ giá qua API (nguồn API trực tiếp)', agentCount: 3 },
      (outputs) => {
        // 1. The api fetch produced a 1-row rate table with the requested currency columns.
        const rates = findFrame(outputs, 'fx_rates');
        expect(rates, 'fx_rates (live API fetch) output present').toBeTruthy();
        expect((rates as any[]).length, 'one rate row from frankfurter /latest').toBeGreaterThanOrEqual(1);
        const row = (rates as any[])[0];
        for (const c of CURRENCIES) {
          expect(row, `rate column ${c} present`).toHaveProperty(c);
          expect(Number(row[c]), `${c} rate is a positive number (real FX value)`).toBeGreaterThan(0);
        }

        // 2. The label transform stamped base=USD.
        const labeled = findFrame(outputs, 'fx_labeled');
        expect(labeled, 'fx_labeled output present').toBeTruthy();
        expect(String((labeled as any[])[0].base)).toBe('USD');

        // 3. The final report artifact exists.
        const report = findFrame(outputs, 'fx_api_report');
        expect(report, 'final fx_api_report present').toBeTruthy();
      },
    );
  });
});
