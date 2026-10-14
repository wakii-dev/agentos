/**
 * Phase-3 E2E — Usecase 1 (Retail price intelligence): the deterministic golden
 * journey. Open the seeded 12-agent team on /templates, run it ONE-CLICK (empty
 * inputs — data is fixture-embedded), watch /runs/{id} reach succeeded, and verify
 * the golden result (6 deduped SKUs, USD→VND, P005 anomaly, report) on the UI + API.
 *
 * NO LLM, NO upload — fully deterministic, reliably green, re-runnable by the user.
 */
import { test, expect } from '../fixtures/base.fixture';
import { runSeededUsecase } from './_usecase-harness';

// Locate a frame by an output name anywhere in the run's step outputs.
function findFrame(outputs: Record<string, any>, name: string): any[] | null {
  for (const vals of Object.values(outputs)) {
    if (vals && typeof vals === 'object' && name in vals) return (vals as any)[name];
  }
  return null;
}

test.describe('Usecase 1 — Retail price intelligence (run + verify golden)', () => {
  test.setTimeout(150_000);

  test('seeded team runs one-click → succeeded → golden result correct', async ({ page, authedRequest }) => {
    await runSeededUsecase(
      page,
      authedRequest,
      { usecase: 'usecase1', workflowId: 'usecase1_price_intel', name: 'Usecase 1 — Retail price intelligence', agentCount: 12 },
      (outputs) => {
        // 1. Catalog = 6 unique SKUs after clean + normalize + dedupe.
        let catalog: any[] | null = null;
        for (const vals of Object.values(outputs)) {
          if (vals && typeof vals === 'object' && 'catalog' in vals) { catalog = (vals as any).catalog; break; }
        }
        expect(catalog, 'catalog output present').toBeTruthy();
        const skus = [...new Set((catalog as any[]).map((r) => r.sku))].sort();
        expect(skus).toEqual(['P001', 'P002', 'P003', 'P004', 'P005', 'P006']);

        // 2. P004 (240 USD) normalized to 6,000,000 VND.
        const p004 = (catalog as any[]).find((r) => r.sku === 'P004');
        expect(Math.abs(Number(p004.price_vnd) - 6_000_000)).toBeLessThan(1);

        // 3. Exactly P005 is a price anomaly (+60% > +20%).
        const recon = findFrame(outputs, 'recon');
        const anomalies = findFrame(outputs, 'anomalies');
        expect(recon && anomalies, 'recon + anomalies present').toBeTruthy();
        const flagged = [...new Set((anomalies as any[]).map((a) => String((recon as any[])[Number(a.row_index)].sku)))].sort();
        expect(flagged).toEqual(['P005']);

        // 4. The final report artifact exists.
        const report = findFrame(outputs, 'price_report');
        expect(report, 'final price_report present').toBeTruthy();
      },
    );
  });
});
