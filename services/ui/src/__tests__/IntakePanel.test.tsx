// Phase 5 coverage (spec teams-new-intake-mapping-layer R-02/R-04): the IntakePanel
// renders the structured-intake assessment + the live readiness checklist from a
// MOCKED /intake response. Verifies:
//   1. R-02 assessment — each mapped[] entry shows its primitive + a confidence badge
//      (high/med/low from the 0..1 score) + the VI rationale.
//   2. an `unknown:true` entry is flagged "Chưa hỗ trợ"; an unmapped[] entry surfaces
//      "Cần năng lực mới: {needs_capability}".
//   3. R-04 readiness — the ⚠️/❌ issue list renders from readiness {ok:false, issues}.
//   4. a build refusal (built:false) renders the returned issues back into the checklist.
// Deterministic: the api module is mocked (no network).
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: { postIntake: vi.fn(), postIntakeConfirm: vi.fn(), getIntake: vi.fn() },
}));

import { api } from '@/lib/api';
import { IntakePanel, confidenceLevel, overallConfidence } from '@/pages-next/teamCreation/IntakePanel';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const INTAKE_RESPONSE = {
  intake: { goal: 'reconcile' },
  mapped: {
    mapped: [
      {
        element_ref: 'source[0]',
        primitive_kind: 'source',
        primitive: 'portal-fetch',
        confidence: 0.92,
        rationale: 'Cổng BI cần đăng nhập 1 lần → portal-fetch.',
        unknown: false,
      },
      {
        element_ref: 'transform[0]',
        primitive_kind: 'transform',
        primitive: 'derive_column',
        confidence: 0,
        rationale: 'Phép derive chưa được xây dựng.',
        unknown: true,
        needs_capability: 'derive_column',
      },
    ],
    unmapped: [
      {
        requirement: "Nguồn 'Email' (email)",
        reason: 'Email-trigger chưa được xây dựng.',
        needs_capability: 'email-trigger',
      },
    ],
    readiness: {
      ok: false,
      issues: ["⚠️ merge mode=join cần chọn join_key", '❌ Bước "An Tú" bị mồ côi (orphan)'],
    },
  },
  readiness: {
    ok: false,
    issues: ["⚠️ merge mode=join cần chọn join_key", '❌ Bước "An Tú" bị mồ côi (orphan)'],
  },
};

describe('IntakePanel', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    // Default: nothing persisted yet (R-09) → the panel falls through to POST /intake.
    (api.getIntake as ReturnType<typeof vi.fn>).mockResolvedValue({ intake: null });
  });

  it('confidenceLevel maps the 0..1 score to high/med/low bands', () => {
    expect(confidenceLevel(0.92)).toBe('high');
    expect(confidenceLevel(0.8)).toBe('high');
    expect(confidenceLevel(0.6)).toBe('med');
    expect(confidenceLevel(0.49)).toBe('low');
    expect(confidenceLevel(0)).toBe('low');
    expect(confidenceLevel(NaN)).toBe('low');
  });

  it('overallConfidence headline reads HIGH for a faithful chain (not the old product ~0.25)', () => {
    const entry = (confidence: number, unknown = false) => ({
      element_ref: 'x', primitive_kind: 'op', primitive: unknown ? '' : 'merge',
      confidence: unknown ? 0 : confidence, rationale: 'r', unknown,
    });
    // The exact bug-report set: 0.9·0.9·0.85·0.85·0.7·0.7 ≈ 0.29 if multiplied.
    const scores = [0.9, 0.9, 0.85, 0.85, 0.7, 0.7];
    const mapped = { mapped: scores.map((s) => entry(s)), unmapped: [], readiness: { ok: true, issues: [] } };

    // Prefers the backend field when present…
    expect(overallConfidence({ ...mapped, overall_confidence: 0.817 })).toBeCloseTo(0.817, 3);
    // …and falls back to the MEAN client-side (NOT the product) when it is absent.
    const fallback = overallConfidence(mapped);
    expect(fallback).toBeGreaterThanOrEqual(0.7);
    expect(fallback).toBeCloseTo(0.817, 2);

    // Honest on the low end + edge cases.
    expect(overallConfidence({ mapped: [entry(0.3), entry(0.3)], unmapped: [], readiness: { ok: true, issues: [] } })).toBeCloseTo(0.3, 5);
    expect(overallConfidence({ mapped: [], unmapped: [], readiness: { ok: true, issues: [] } })).toBe(0);
    // An unknown (pinned-0) entry is EXCLUDED from the mean (not averaged in as a 0) and
    // reflected ONLY by the bounded per-unknown penalty — IDENTICAL to the backend rollup
    // (intake_mapper.overall_confidence): mean(known)=0.9 minus one 0.15 penalty = 0.75.
    expect(overallConfidence({ mapped: [entry(0.9), entry(0, true)], unmapped: [], readiness: { ok: true, issues: [] } })).toBeCloseTo(0.75, 5);
    // The penalty is bounded (≤0.45) so a flurry of unknowns dents but never inverts a
    // high known mean (matches the backend's min(0.15·n, 0.45) cap).
    expect(overallConfidence({
      mapped: [entry(0.9), entry(0, true), entry(0, true), entry(0, true), entry(0, true)],
      unmapped: [], readiness: { ok: true, issues: [] },
    })).toBeCloseTo(0.45, 5); // 0.9 − min(0.15·4, 0.45) = 0.9 − 0.45 = 0.45
  });

  it('renders the R-02 assessment + flags unknown / unmapped, and the R-04 readiness', async () => {
    (api.postIntake as ReturnType<typeof vi.fn>).mockResolvedValue(INTAKE_RESPONSE);
    render(<IntakePanel sessionId="s1" />, { wrapper });

    // The panel auto-runs intake on mount.
    await waitFor(() => expect(api.postIntake).toHaveBeenCalledWith('s1', { doc: undefined, locale: 'en' }));

    // ── R-02 assessment ──
    const assessment = await screen.findByTestId('intake-assessment');
    expect(assessment).toBeInTheDocument();

    // Entry 0: a known mapping → primitive + a HIGH confidence badge + the VI rationale.
    const row0 = screen.getByTestId('intake-mapped-0');
    expect(row0).toHaveTextContent('portal-fetch');
    expect(row0).toHaveTextContent('Cổng BI cần đăng nhập 1 lần');
    const conf0 = screen.getByTestId('intake-mapped-confidence-0');
    expect(conf0).toHaveAttribute('data-level', 'high');
    expect(conf0).toHaveTextContent('High confidence');

    // Entry 1: unknown:true → flagged "Not supported" (Chưa hỗ trợ) + needs_capability.
    const row1 = screen.getByTestId('intake-mapped-1');
    expect(row1).toHaveAttribute('data-unknown', 'true');
    expect(screen.getByTestId('intake-mapped-unknown-1')).toHaveTextContent('Not supported');
    expect(row1).toHaveTextContent('New capability needed: derive_column');
    // An unknown entry never shows a confidence badge.
    expect(screen.queryByTestId('intake-mapped-confidence-1')).not.toBeInTheDocument();

    // The unmapped[] entry → "New capability needed: email-trigger".
    const unmapped = screen.getByTestId('intake-unmapped-0');
    expect(unmapped).toHaveTextContent("Nguồn 'Email' (email)");
    expect(unmapped).toHaveTextContent('New capability needed: email-trigger');

    // ── R-04 readiness ──
    const readiness = screen.getByTestId('intake-readiness');
    expect(readiness).toBeInTheDocument();
    const issues = screen.getByTestId('intake-readiness-issues');
    expect(issues).toHaveTextContent('merge mode=join cần chọn join_key');
    expect(issues).toHaveTextContent('bị mồ côi');
    // The join_key prompt is a WARN; the orphan is an ERROR (severity surfaced for the picker phase).
    expect(screen.getByTestId('intake-readiness-issue-0')).toHaveAttribute('data-severity', 'warn');
    expect(screen.getByTestId('intake-readiness-issue-1')).toHaveAttribute('data-severity', 'error');
  });

  it('renders a build refusal (built:false) issues back into the readiness checklist', async () => {
    // A clean extraction (readiness ok) so the build button is the next action.
    const cleanMapped = { ...INTAKE_RESPONSE.mapped, readiness: { ok: true, issues: [] } };
    (api.postIntake as ReturnType<typeof vi.fn>).mockResolvedValue({
      ...INTAKE_RESPONSE,
      readiness: { ok: true, issues: [] },
      mapped: cleanMapped,
    });
    (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mockResolvedValue({
      built: false,
      issues: ["merge mode=join requires 'join_key' — cần chọn join_key"],
    });
    const onBuilt = vi.fn();
    const user = userEvent.setup();
    render(<IntakePanel sessionId="s1" name="Đối soát" onBuilt={onBuilt} />, { wrapper });

    // Initial readiness is OK (a clean extraction) — the ok line renders.
    await screen.findByTestId('intake-readiness-ok');

    // Click "Build team" → the backend refuses with MISSING_OP_PARAM issues. The
    // panel sends the (clean) confirmed proposal it received from /intake.
    await user.click(screen.getByTestId('intake-build'));
    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalledTimes(1));
    expect(api.postIntakeConfirm).toHaveBeenCalledWith('s1', {
      // "Dựng đội" carries the explicit build intent so the backend may emit the
      // advance signal (config/dry-run confirms omit it → no spurious auto-advance).
      intake: { goal: 'reconcile' }, mapped: cleanMapped, name: 'Đối soát', build_intent: true,
    });

    // The refusal issues replace the checklist; the wizard does NOT advance.
    const issues = await screen.findByTestId('intake-readiness-issues');
    expect(issues).toHaveTextContent('cần chọn join_key');
    expect(onBuilt).not.toHaveBeenCalled();
  });

  it('restores the persisted IntakeSpec on re-open (R-09) without re-extracting', async () => {
    // A persisted spec exists → the panel hydrates from GET /intake and MUST NOT
    // auto-POST (a silent re-extract resets the persisted overrides/definition,
    // violating R-03 "a re-extract may fill blanks but never overwrite").
    (api.getIntake as ReturnType<typeof vi.fn>).mockResolvedValue({
      intake: INTAKE_RESPONSE.intake,
      mapped: INTAKE_RESPONSE.mapped,
      overrides: { confirmed: true },
      definition: null,
      readiness: INTAKE_RESPONSE.readiness,
    });
    render(<IntakePanel sessionId="s1" />, { wrapper });

    // The assessment renders from the RESTORED spec…
    const assessment = await screen.findByTestId('intake-assessment');
    expect(assessment).toBeInTheDocument();
    expect(screen.getByTestId('intake-mapped-0')).toHaveTextContent('portal-fetch');
    expect(screen.getByTestId('intake-readiness-issues')).toHaveTextContent('cần chọn join_key');
    // …and no implicit re-extract fired. "Re-analyze" stays the explicit door.
    expect(api.postIntake).not.toHaveBeenCalled();
  });

  it('renders structured post-build checklist rows {severity, message, where} honestly', async () => {
    // The /confirm built-lane readiness carries STRUCTURED rows (the contract
    // re-validation summary), not VI strings — the panel must surface message+where
    // with the explicit severity, never "[object Object]" or a render crash.
    (api.getIntake as ReturnType<typeof vi.fn>).mockResolvedValue({
      intake: INTAKE_RESPONSE.intake,
      mapped: { ...INTAKE_RESPONSE.mapped, readiness: { ok: true, issues: [] } },
      readiness: {
        ok: false,
        issues: [
          { code: 'UNRESOLVED_REF', severity: 'warning', where: 'step:an_tong_hop', message: 'Tham chiếu ${bcbh.rows} chưa phân giải được' },
          { code: 'ORPHAN_NODE', severity: 'error', where: 'step:an_le', message: 'Bước không nối vào luồng' },
        ],
      },
    });
    render(<IntakePanel sessionId="s1" />, { wrapper });

    const issues = await screen.findByTestId('intake-readiness-issues');
    expect(issues).toHaveTextContent('Tham chiếu ${bcbh.rows} chưa phân giải được (step:an_tong_hop)');
    expect(issues).toHaveTextContent('Bước không nối vào luồng (step:an_le)');
    expect(issues).not.toHaveTextContent('[object Object]');
    // The explicit severities drive the icons — warning vs error.
    expect(screen.getByTestId('intake-readiness-issue-0')).toHaveAttribute('data-severity', 'warn');
    expect(screen.getByTestId('intake-readiness-issue-1')).toHaveAttribute('data-severity', 'error');
  });

  it('advances (onBuilt) on a clean build (built:true)', async () => {
    (api.postIntake as ReturnType<typeof vi.fn>).mockResolvedValue(INTAKE_RESPONSE);
    (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mockResolvedValue({
      built: true,
      definition: { id: 'wf_1', steps: [] },
      readiness: { ok: true, issues: [] },
    });
    const onBuilt = vi.fn();
    const user = userEvent.setup();
    render(<IntakePanel sessionId="s1" onBuilt={onBuilt} />, { wrapper });

    await screen.findByTestId('intake-build');
    await user.click(screen.getByTestId('intake-build'));

    await waitFor(() => expect(onBuilt).toHaveBeenCalledTimes(1));
    expect(onBuilt).toHaveBeenCalledWith({ id: 'wf_1', steps: [] }, { ok: true, issues: [] });
  });
});
