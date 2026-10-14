/**
 * Phase-3 E2E — Usecase 5 (Web-export competitor price watch): the deterministic
 * golden journey. Open the seeded 12-agent team on /templates, run it ONE-CLICK
 * (empty inputs — the recorded portal export + the two reference tables are all
 * fixture-embedded fetch snapshots), watch /runs/{id} reach succeeded, and verify
 * the golden result (6 deduped SKUs, P001+P005 undercuts, the reconciled price
 * changes, the per-category pressure scores, the report) on the UI + API.
 *
 * NO LLM, NO web, NO upload — fully deterministic (record→fetch→replay), reliably
 * green, re-runnable by the user. Mirrors usecase1.run.spec.ts exactly.
 */
import { test, expect } from '../fixtures/base.fixture';
import { runSeededUsecase } from './_usecase-harness';

// Locate a frame (array of row records) or report object by an output name anywhere
// in the run's step outputs (outputs = {step_id: {output_name: records}}).
function findFrame(outputs: Record<string, any>, name: string): any[] | null {
  for (const vals of Object.values(outputs)) {
    if (vals && typeof vals === 'object' && name in vals) return (vals as any)[name];
  }
  return null;
}

// Same lookup but returns the raw value (used for the report artifact, which
// serializes to an object {format, filename, columns, row_count, frame}, not a frame).
function findValue(outputs: Record<string, any>, name: string): any {
  for (const vals of Object.values(outputs)) {
    if (vals && typeof vals === 'object' && name in vals) return (vals as any)[name];
  }
  return null;
}

test.describe('Usecase 5 — Web-export competitor price watch (run + verify golden)', () => {
  test.setTimeout(150_000);

  test('seeded team runs one-click → succeeded → golden result correct', async ({ page, authedRequest }) => {
    await runSeededUsecase(
      page,
      authedRequest,
      { usecase: 'usecase5', workflowId: 'usecase5_web_export', name: 'Usecase 5 — Web-export competitor price watch', agentCount: 12 },
      (outputs) => {
        // 1. The cleaned export = 6 unique SKUs after parse + drop-blanks + fill +
        //    dedupe (the flash-sale P005 duplicate collapsed, the blank footer
        //    dropped, the canonical `comp_price` column present).
        const unique = findFrame(outputs, 'unique_export');
        expect(unique, 'unique_export output present').toBeTruthy();
        const skus = [...new Set((unique as any[]).map((r) => String(r.sku)))].sort();
        expect(skus).toEqual(['P001', 'P002', 'P003', 'P004', 'P005', 'P006']);
        // The portal's string price became a real numeric `comp_price`; the raw
        // `comp_price_str` column is gone; the missing P003 stock cell was filled.
        const p003 = (unique as any[]).find((r) => String(r.sku) === 'P003');
        expect(p003, 'P003 row present in cleaned export').toBeTruthy();
        expect('comp_price' in p003 && !('comp_price_str' in p003)).toBe(true);
        expect(String(p003.stock)).toBe('unknown');

        // 2. Catalog merge + derive: margin is col-A − col-B and the competitor
        //    undercuts us on EXACTLY P001 + P005 (comp < our*0.90).
        const priced = findFrame(outputs, 'priced');
        expect(priced, 'priced output present').toBeTruthy();
        const byCol = new Map((priced as any[]).map((r) => [String(r.sku), r]));
        const expectedMargin: Record<string, number> = {
          P001: 1_500_000, P002: 20_000, P003: 600_000,
          P004: 10_000, P005: 3_000_000, P006: 300_000,
        };
        for (const [sku, m] of Object.entries(expectedMargin)) {
          expect(Math.abs(Number((byCol.get(sku) as any).margin) - m), `${sku} margin`).toBeLessThan(1);
        }
        const flaggedByCol = [...new Set(
          (priced as any[]).filter((r) => Number(r.undercut_flag) === 1).map((r) => String(r.sku)),
        )].sort();
        expect(flaggedByCol).toEqual(['P001', 'P005']);

        // 3. detect_undercut fires on exactly P001 + P005 (map findings row_index
        //    back to sku via the priced rows, mirroring the Python golden).
        const undercuts = findFrame(outputs, 'undercuts');
        expect(undercuts, 'undercuts output present').toBeTruthy();
        const pricedRows = priced as any[];
        const flaggedByDetect = [...new Set(
          (undercuts as any[]).map((u) => String(pricedRows[Number(u.row_index)].sku)),
        )].sort();
        expect(flaggedByDetect).toEqual(['P001', 'P005']);
        expect([...new Set((undercuts as any[]).map((u) => String(u.check_id)))]).toEqual(['competitor_undercut']);
        expect([...new Set((undercuts as any[]).map((u) => String(u.severity)))]).toEqual(['warn']);

        // 4. reconcile vs the prior snapshot: exactly P001 + P002 + P005 changed price.
        const recon = findFrame(outputs, 'recon');
        expect(recon, 'recon output present').toBeTruthy();
        const changed = [...new Set(
          (recon as any[]).filter((r) => String(r._match) === 'mismatch').map((r) => String(r.sku)),
        )].sort();
        expect(changed).toEqual(['P001', 'P002', 'P005']);

        // 5. Category aggregate: exact count + mean competitor price + undercut count.
        const catAgg = findFrame(outputs, 'cat_agg');
        expect(catAgg, 'cat_agg output present').toBeTruthy();
        const aggByCat = new Map((catAgg as any[]).map((r) => [String(r.category), r]));
        const expectedCount: Record<string, number> = { phone: 2, accessory: 3, tablet: 1 };
        const expectedMean: Record<string, number> = {
          phone: (7_500_000 + 13_000_000) / 2,
          accessory: (180_000 + 150_000 + 2_700_000) / 3,
          tablet: 5_400_000,
        };
        const expectedUndercuts: Record<string, number> = { phone: 2, accessory: 0, tablet: 0 };
        for (const cat of Object.keys(expectedCount)) {
          const row = aggByCat.get(cat) as any;
          expect(row, `${cat} aggregate row present`).toBeTruthy();
          expect(Number(row.sku_count), `${cat} sku_count`).toBe(expectedCount[cat]);
          expect(Math.abs(Number(row.mean_comp_price) - expectedMean[cat]), `${cat} mean_comp_price`).toBeLessThan(1e-3);
          expect(Number(row.undercut_count), `${cat} undercut_count`).toBe(expectedUndercuts[cat]);
        }

        // 6. Pressure score per category = round(undercut_count / sku_count, 2).
        const scored = findFrame(outputs, 'cat_scored');
        expect(scored, 'cat_scored output present').toBeTruthy();
        const scoreByCat = new Map((scored as any[]).map((r) => [String(r.category), r]));
        const expectedPressure: Record<string, number> = { phone: 1.0, accessory: 0.0, tablet: 0.0 };
        for (const [cat, p] of Object.entries(expectedPressure)) {
          expect(Math.abs(Number((scoreByCat.get(cat) as any).pressure_score) - p), `${cat} pressure_score`).toBeLessThan(1e-9);
        }

        // 7. Final report artifact: 3 category rows, the selected columns, CSV.
        const report = findValue(outputs, 'pressure_report');
        expect(report, 'final pressure_report present').toBeTruthy();
        const frame: any[] = (report && (report as any).frame) ? (report as any).frame : (report as any[]);
        expect(Array.isArray(frame) ? frame.length : (report as any).row_count, 'report has 3 category rows').toBe(3);
      },
    );
  });
});
