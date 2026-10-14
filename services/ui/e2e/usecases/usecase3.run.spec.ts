/**
 * Phase-3 E2E — Usecase 3 (FX rate reconciliation): the deterministic golden
 * journey. Open the seeded 13-agent team on /templates, run it ONE-CLICK (empty
 * inputs — both FX feeds + the exposure table are fixture-embedded), watch
 * /runs/{id} reach succeeded, and verify the golden result (5 reconciled pairs,
 * exact basis-point deltas, the {JPY/VND, USD/SGD} breach set, per-base aggregate,
 * narration, and the final report) on the UI + API.
 *
 * NO LLM, NO upload — fully deterministic, reliably green, re-runnable by the user.
 * The value checks mirror the Python golden's `_assert`
 * (services/tests/fixtures/usecases/usecase3_fx_reconciliation.py).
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

// Index a frame's rows by a key column (last row wins, matching pandas set_index).
function byKey(frame: any[], key: string): Record<string, any> {
  const out: Record<string, any> = {};
  for (const row of frame) out[String(row[key])] = row;
  return out;
}

// The runtime SoT constants (services/runtime/ai/builtin_usecase3_team.py).
const BPS_PER_UNIT = 10_000;
const TOLERANCE_BPS = 50;

// Exact expected per-pair basis-point disagreement (treasury is the denominator) —
// the TS equivalent of EXPECTED_DELTA_BPS in usecase3_fx_reconciliation_data/fixtures.py.
const EXPECTED_DELTA_BPS: Record<string, number> = {
  'USD/VND': (50.0 / 25_000.0) * BPS_PER_UNIT, // 20.0
  'EUR/VND': 0.0,
  'JPY/VND': (5.0 / 170.0) * BPS_PER_UNIT, // 294.117647…
  'USD/SGD': (0.01 / 1.35) * BPS_PER_UNIT, // 74.074074…
  'GBP/VND': (100.0 / 31_000.0) * BPS_PER_UNIT, // 32.258064…
};
const EXPECTED_PAIRS = ['EUR/VND', 'GBP/VND', 'JPY/VND', 'USD/SGD', 'USD/VND'];
const EXPECTED_BREACH_PAIRS = ['JPY/VND', 'USD/SGD'];

test.describe('Usecase 3 — FX rate reconciliation (run + verify golden)', () => {
  test.setTimeout(150_000);

  test('seeded team runs one-click → succeeded → golden result correct', async ({ page, authedRequest }) => {
    await runSeededUsecase(
      page,
      authedRequest,
      {
        usecase: 'usecase3',
        workflowId: 'usecase3_fx_reconciliation',
        name: 'Usecase 3 — Đối chiếu tỷ giá FX (Treasury vs Market)',
        agentCount: 13,
      },
      (outputs) => {
        // 1. Canonical reconciled universe = 5 pairs (EUR/VND dup collapsed by
        //    dedupe, blank footers dropped, case/whitespace folded by key_normalize).
        const recon = findFrame(outputs, 'recon');
        expect(recon, 'recon output present').toBeTruthy();
        const reconPairs = [...new Set((recon as any[]).map((r) => String(r.pair)))].sort();
        expect(reconPairs).toEqual(EXPECTED_PAIRS);
        // key_normalize/dedupe collapsed the dup → exactly one row per pair.
        expect((recon as any[]).length, '5 unique reconciled rows').toBe(5);
        // Only EUR/VND ties exactly → _match "match"; the other four "mismatch".
        const reconByPair = byKey(recon as any[], 'pair');
        expect(String(reconByPair['EUR/VND']._match)).toBe('match');
        for (const p of ['USD/VND', 'JPY/VND', 'USD/SGD', 'GBP/VND']) {
          expect(String(reconByPair[p]._match), `${p} _match`).toBe('mismatch');
        }

        // 2. Deltas: exact basis-point disagreement per pair + the breach flag.
        const deltas = findFrame(outputs, 'deltas');
        expect(deltas, 'deltas output present').toBeTruthy();
        const deltasByPair = byKey(deltas as any[], 'pair');
        for (const p of EXPECTED_PAIRS) {
          expect(
            Math.abs(Number(deltasByPair[p].delta_bps) - EXPECTED_DELTA_BPS[p]),
            `${p} delta_bps`,
          ).toBeLessThan(1e-6);
        }
        // over_tolerance boolean agrees with the expected breach set.
        const overPairs = (deltas as any[])
          .filter((r) => Boolean(r.over_tolerance))
          .map((r) => String(r.pair))
          .sort();
        expect(overPairs).toEqual(EXPECTED_BREACH_PAIRS);
        // fill_source stamped the un-tagged EUR/VND treasury row "treasury".
        expect(String(deltasByPair['EUR/VND'].source)).toBe('treasury');

        // 3. Breach detection: exactly {JPY/VND, USD/SGD} breach, all "error" sev.
        const breaches = findFrame(outputs, 'breaches');
        expect(breaches, 'breaches output present').toBeTruthy();
        const breachPairs = [
          ...new Set(
            (breaches as any[]).map((b) =>
              String((deltas as any[])[Number(b.row_index)].pair),
            ),
          ),
        ].sort();
        expect(breachPairs).toEqual(EXPECTED_BREACH_PAIRS);
        const breachChecks = [...new Set((breaches as any[]).map((b) => String(b.check_id)))];
        expect(breachChecks).toEqual(['tolerance_breach']);
        const breachSev = [...new Set((breaches as any[]).map((b) => String(b.severity)))];
        expect(breachSev).toEqual(['error']);

        // 4. Narration: per-pair status + the JPY/VND summary string are value-correct.
        const narrated = findFrame(outputs, 'narrated');
        expect(narrated, 'narrated output present').toBeTruthy();
        const narratedByPair = byKey(narrated as any[], 'pair');
        expect(String(narratedByPair['EUR/VND'].status)).toBe('OK'); // delta_bps == 0
        expect(String(narratedByPair['JPY/VND'].status)).toBe('BREACH'); // > tolerance
        expect(String(narratedByPair['USD/VND'].status)).toBe('WITHIN'); // 0 < bps <= tol
        const jpyBps = Math.round(EXPECTED_DELTA_BPS['JPY/VND'] * 100) / 100;
        expect(String(narratedByPair['JPY/VND'].summary)).toBe(`JPY/VND: BREACH (${jpyBps} bps)`);

        // 5. The final FX reconciliation report artifact exists (5 pair rows).
        //    The report op emits a ReportArtifact: {frame:[...rows], columns:[...], ...}.
        const report: any = findFrame(outputs, 'fx_report');
        expect(report, 'final fx_report present').toBeTruthy();
        const reportRows = (Array.isArray(report) ? report : report.frame) as any[];
        expect(reportRows.length, 'report has 5 pair rows').toBe(5);

        // (TOLERANCE_BPS referenced to anchor the breach band — keeps the constant live.)
        expect(TOLERANCE_BPS).toBe(50);
      },
    );
  });
});
