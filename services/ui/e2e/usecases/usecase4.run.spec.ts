/**
 * Phase-3 E2E — Usecase 4 (Inventory / stock-movement audit): the deterministic
 * golden journey. Open the seeded 14-agent team on /templates, run it ONE-CLICK
 * (empty inputs — the two scan feeds + balance table are fixture-embedded fetch
 * snapshots), watch /runs/{id} reach succeeded, and verify the golden audit result
 * (net movement per SKU, expected closing, the S002 oversell, the S003 variance,
 * the approval roll-up, report) on the UI + API.
 *
 * NO LLM, NO upload — fully deterministic, reliably green, re-runnable by the user.
 */
import { test, expect } from '../fixtures/base.fixture';
import { runSeededUsecase } from './_usecase-harness';

// Locate a frame by an output name anywhere in the run's step outputs.
// The live outputs dict is {step_id: {output_name: records}} where each frame is an
// array of row objects (a DataFrame serialized via df.to_dict('records')).
function findFrame(outputs: Record<string, any>, name: string): any[] | null {
  for (const vals of Object.values(outputs)) {
    if (vals && typeof vals === 'object' && name in vals) return (vals as any)[name];
  }
  return null;
}

// A ReportArtifact serializes either as {frame: [...], ...} or directly as records.
function frameOf(value: any): any[] | null {
  if (Array.isArray(value)) return value;
  if (value && typeof value === 'object' && Array.isArray(value.frame)) return value.frame;
  return null;
}

test.describe('Usecase 4 — Inventory / stock-movement audit (run + verify golden)', () => {
  test.setTimeout(150_000);

  test('seeded team runs one-click → succeeded → golden audit result correct', async ({ page, authedRequest }) => {
    await runSeededUsecase(
      page,
      authedRequest,
      { usecase: 'usecase4', workflowId: 'usecase4_inventory_audit', name: 'Usecase 4 — Kiểm kê biến động tồn kho', agentCount: 14 },
      (outputs) => {
        // 1. Net movement per SKU after clean + fill + sign + concat-merge. The set
        //    of SKUs and each net value must match the golden EXACTLY. The S004 value
        //    (+75) proves the missing movement_type was filled to a receipt BEFORE the
        //    sign derivation; S003 nets to 0 (issues split across both feeds, merged).
        const skuNet = findFrame(outputs, 'sku_net');
        expect(skuNet, 'sku_net output present').toBeTruthy();
        const expectedNet: Record<string, number> = {
          S001: 20, S002: -60, S003: 0, S004: 75, S005: -30,
        };
        const netSkus = [...new Set((skuNet as any[]).map((r) => String(r.sku)))].sort();
        expect(netSkus).toEqual(['S001', 'S002', 'S003', 'S004', 'S005']);
        for (const r of skuNet as any[]) {
          const sku = String(r.sku);
          expect(Math.abs(Number(r.net_movement) - expectedNet[sku]), `${sku} net_movement`).toBeLessThan(1e-6);
        }
        // S004 was filled to a receipt (+75) — the fill ran before the sign derivation.
        const s004 = (skuNet as any[]).find((r) => String(r.sku) === 'S004');
        expect(Math.abs(Number(s004.net_movement) - 75)).toBeLessThan(1e-6);

        // 2. Expected closing balance = opening + net_movement, per SKU. S002 goes
        //    negative (40 - 60 = -20 → oversell), S003 stays at 200.
        const expectedTable = findFrame(outputs, 'expected_table');
        expect(expectedTable, 'expected_table output present').toBeTruthy();
        const expectedClosing: Record<string, number> = {
          S001: 120, S002: -20, S003: 200, S004: 75, S005: 0,
        };
        for (const r of expectedTable as any[]) {
          const sku = String(r.sku);
          if (sku in expectedClosing) {
            expect(Math.abs(Number(r.expected_closing) - expectedClosing[sku]), `${sku} expected_closing`).toBeLessThan(1e-6);
          }
        }

        // 3. Negative-stock detection: EXACTLY S002 ends negative (oversell). The
        //    detect op emits findings keyed by row_index into the expected_table frame;
        //    map each back to its SKU. All findings are the negative_stock error check.
        const negatives = findFrame(outputs, 'negative_findings');
        expect(negatives, 'negative_findings output present').toBeTruthy();
        const flaggedNegative = [
          ...new Set((negatives as any[]).map((f) => String((expectedTable as any[])[Number(f.row_index)].sku))),
        ].sort();
        expect(flaggedNegative).toEqual(['S002']);
        expect([...new Set((negatives as any[]).map((f) => String(f.check_id)))]).toEqual(['negative_stock']);
        expect([...new Set((negatives as any[]).map((f) => String(f.severity)))]).toEqual(['error']);

        // 4. Reconcile: EXACTLY S003's reported closing diverges from expected (a
        //    mismatch); its variance = expected(200) - reported(180) = +20.
        const recon = findFrame(outputs, 'recon');
        const variance = findFrame(outputs, 'variance_table');
        expect(recon && variance, 'recon + variance_table present').toBeTruthy();
        const mismatched = [
          ...new Set((recon as any[]).filter((r) => String(r._match) !== 'match').map((r) => String(r.sku))),
        ].sort();
        expect(mismatched).toEqual(['S003']);
        const v003 = (variance as any[]).find((r) => String(r.sku) === 'S003');
        expect(Math.abs(Number(v003.variance) - 20)).toBeLessThan(1e-6);

        // 5. The final report artifact exists and carries the selected audit columns.
        //    The report op emits a ReportArtifact: {frame:[...rows], columns, ...};
        //    frameOf unwraps that (or accepts a bare records array).
        const reportFrame = frameOf(findFrame(outputs, 'audit_report'));
        expect(reportFrame, 'audit_report present').toBeTruthy();
        expect((reportFrame as any[]).length).toBe(5);

        // 6. Approval summary roll-up: 5 SKUs audited, 2 flagged (S002 + S003),
        //    total severity = 3 (2 for the oversell + 1 for the variance).
        const summary = findFrame(outputs, 'summary');
        expect(summary, 'summary output present').toBeTruthy();
        expect((summary as any[]).length).toBe(1);
        const row = (summary as any[])[0];
        expect(Number(row.total_skus)).toBe(5);
        expect(Number(row.flagged_skus)).toBe(2);
        expect(Number(row.total_severity)).toBe(3);
      },
    );
  });
});
