/**
 * Phase-3 E2E — Usecase 2 (Dataset quality audit): the deterministic golden
 * journey. Open the seeded 14-agent team on /templates, run it ONE-CLICK (empty
 * inputs — the slightly-dirty extract is fixture-embedded), watch /runs/{id} reach
 * succeeded, and verify the golden audit result (6 canonical rows, col_ab = a+b,
 * Q005 outlier, Q004 reconcile mismatch, 0.6667 quality score → gate FAILS, the
 * report with column D dropped) on the UI + API.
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

test.describe('Usecase 2 — Dataset quality audit (run + verify golden)', () => {
  test.setTimeout(150_000);

  test('seeded team runs one-click → succeeded → golden result correct', async ({ page, authedRequest }) => {
    await runSeededUsecase(
      page,
      authedRequest,
      { usecase: 'usecase2', workflowId: 'usecase2_quality_audit', name: 'Usecase 2 — Kiểm toán chất lượng dữ liệu', agentCount: 14 },
      (outputs) => {
        // 1. dedupe → 6 canonical unique ids (blank footer + Q002 twin collapsed).
        const deduped = findFrame(outputs, 'deduped');
        expect(deduped, 'deduped output present').toBeTruthy();
        const dedupedIds = [...new Set((deduped as any[]).map((r) => String(r.id)))].sort();
        expect(dedupedIds).toEqual(['Q001', 'Q002', 'Q003', 'Q004', 'Q005', 'Q006']);

        // 2. derive_ab → the literal col_ab = a + b, exact per id (incl. the
        //    blank-filled Q002 a=0 → 800 and Q004 b=0 → 30, and the Q005 outlier).
        const derived = findFrame(outputs, 'derived');
        expect(derived, 'derived output present').toBeTruthy();
        const colAbById: Record<string, number> = {};
        for (const r of derived as any[]) colAbById[String(r.id)] = Number(r.col_ab);
        const expectedColAb: Record<string, number> = {
          Q001: 1_600, Q002: 800, Q003: 250, Q004: 30, Q005: 1_005_000, Q006: 4_010,
        };
        for (const [id, ab] of Object.entries(expectedColAb)) {
          expect(Math.abs(colAbById[id] - ab), `col_ab[${id}]`).toBeLessThan(1e-6);
        }

        // 3. detect_outliers → exactly Q005 (col_ab 1_005_000 > 1_000_000). Map the
        //    finding row_index back to id via the derived frame it ran on.
        const outlierFindings = findFrame(outputs, 'outlier_findings');
        expect(outlierFindings, 'outlier_findings present').toBeTruthy();
        const outlierIds = [...new Set(
          (outlierFindings as any[]).map((f) => String((derived as any[])[Number(f.row_index)].id)),
        )].sort();
        expect(outlierIds).toEqual(['Q005']);

        // 4. reconcile_vs_reference → exactly Q004 mismatches (filled b=0 vs ref 5000).
        const recon = findFrame(outputs, 'recon');
        expect(recon, 'recon output present').toBeTruthy();
        const mismatchIds = [...new Set(
          (recon as any[]).filter((r) => r._match === 'mismatch').map((r) => String(r.id)),
        )].sort();
        expect(mismatchIds).toEqual(['Q004']);

        // 5. score_quality + compare_threshold → 4/6 clean = 0.6667 < 0.80 → FAIL.
        const scored = findFrame(outputs, 'scored');
        expect(scored, 'scored output present').toBeTruthy();
        expect(Number((scored as any[])[0].clean_rows)).toBe(4);
        expect(Number((scored as any[])[0].total_rows)).toBe(6);
        expect(Math.abs(Number((scored as any[])[0].quality_score) - 0.6667)).toBeLessThan(1e-4);
        const gated = findFrame(outputs, 'gated');
        expect(gated, 'gated output present').toBeTruthy();
        expect(Boolean((gated as any[])[0].quality_pass), 'dataset FAILS the quality gate').toBe(false);

        // 6. final report → column "d" DROPPED, the kept columns present, 6 rows.
        //    The report op emits a ReportArtifact: {frame:[...rows], columns:[...], ...}.
        const report: any = findFrame(outputs, 'quality_report');
        expect(report, 'final quality_report present').toBeTruthy();
        const reportRows = (Array.isArray(report) ? report : report.frame) as any[];
        expect(reportRows.length, 'report has 6 rows').toBe(6);
        const reportCols = (report.columns ?? Object.keys(reportRows[0])) as string[];
        expect(reportCols.includes('d'), 'column d was dropped (xoá cột D)').toBe(false);
        expect(reportCols).toEqual(['id', 'category', 'a', 'b', 'col_ab', 'row_quality']);
      },
    );
  });
});
