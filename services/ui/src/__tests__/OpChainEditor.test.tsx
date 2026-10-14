// Phase 6 coverage (spec teams-new-intake-mapping-layer R-03a editable op-chain +
// column-aware pickers, R-06 per-op dry-run on the real sample). Verifies, against a
// MOCKED api (no network):
//   1. R-03a/R-05 — the join_key picker lists the SAMPLED columns (from the restored
//      sample-columns), and editing a param round-trips through POST /intake/confirm
//      (the lock) → the parent's onConfirmed fires with the rebuild outcome.
//   2. R-06 — the dry-run renders the per-op preview (the "table after each op") AND
//      surfaces a precise per-op error (a wrong join_key) inline — never a silent green.
// Deterministic: the api module is mocked.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    postIntakeConfirm: vi.fn(),
    intakeSampleColumns: vi.fn(),
    intakeDryRun: vi.fn(),
    getArchetypes: vi.fn(),
    deleteSampleFile: vi.fn(),
    getIntake: vi.fn(),
  },
}));

import { api } from '@/lib/api';
import {
  appendMappedForInsertedOp,
  OpChainEditor as RawOpChainEditor,
  reindexMappedAfterMove,
  reindexMappedAfterRemoval,
} from '@/pages-next/teamCreation/OpChainEditor';
import type { IntakeMapped, IntakeTransform, SampleColumnsResponse, SourceSample } from '@/lib/api';
import type { ComponentProps } from 'react';

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        {children}
      </IntlProvider>
    </QueryClientProvider>
  );
}

// A 2-op chain: a join with an UNFILLED join_key, then a group-by-sum.
const TRANSFORMS: IntakeTransform[] = [
  { op: 'join', params: { on: [], how: 'outer' }, description: 'Ghép BI + CQT' },
  { op: 'group', params: { by: [], agg: { 'Tiền chưa VAT': 'sum' } }, description: 'Gộp theo HĐ' },
];

// The REAL columns the user's sample exposed (R-05) — the join_key picker lists these.
const SAMPLE_COLS: Record<string, SampleColumnsResponse> = {
  'bi.xlsx': { filename: 'bi.xlsx', columns: ['Số HĐ', 'Ký hiệu', 'Tiền chưa VAT', 'Tiền VAT'] },
};

const READY_SAMPLES: Record<string, SourceSample> = {
  'BI': { kind: 'upload', content_kind: 'table', revision: 1, files: [
    { sample_id: 's1', filename: 'bcbh.csv', sha256: 'abc', size_bytes: 20 },
  ] },
};
function OpChainEditor(props: ComponentProps<typeof RawOpChainEditor>) {
  return <RawOpChainEditor
    intake={{ sources: [{ name: 'BI', role: 'input', kind: 'file', content_kind: 'table' }] }}
    sourceSamples={READY_SAMPLES}
    {...props}
  />;
}

describe('OpChainEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mockResolvedValue({ built: false, issues: [] });
    (api.getIntake as ReturnType<typeof vi.fn>).mockResolvedValue({ sample_columns: {} });
    (api.deleteSampleFile as ReturnType<typeof vi.fn>).mockResolvedValue({ ok: true, slot: null });
    (api.getArchetypes as ReturnType<typeof vi.fn>).mockResolvedValue([
      { type_id: 'transform', display_name: 'Chuẩn hoá dữ liệu', description: '', config_schema: {},
        category: 'transform', category_label: 'Chuẩn hoá' },
      { type_id: 'reconcile', display_name: 'Đối soát', description: '', config_schema: {},
        category: 'assess', category_label: 'Đánh giá' },
    ]);
  });

  it('R-03a/R-05/R-3: the join_key combobox suggests the sampled columns (choose-or-type)', () => {
    render(
      <OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />,
      { wrapper },
    );
    // R-3: the column control is now a choose-or-type combobox (native <input list> +
    // <datalist>), so a mid-chain/typed column is always usable. The suggestions live in
    // the linked <datalist> (op-join-key-0-list), the input carries the value.
    const input = screen.getByTestId('op-join-key-0') as HTMLInputElement;
    expect(input.tagName).toBe('INPUT');
    const list = screen.getByTestId('op-join-key-0-list');
    const options = within(list).getAllByRole('option', { hidden: true }).map((o) => (o as HTMLOptionElement).value);
    // Every real sampled column is offered as a suggestion.
    expect(options).toContain('Số HĐ');
    expect(options).toContain('Ký hiệu');
    expect(options).toContain('Tiền chưa VAT');
  });

  it('multi-source readiness: exposes one uploader per confirmed branch and aggregate aliases before dry-run', async () => {
    (api.intakeSampleColumns as ReturnType<typeof vi.fn>).mockResolvedValue({
      slot: { __slot__: 'intake:Bravo', files: [{ filename: 'bravo.csv', columns: ['MAP', 'ReceiptAmount'] }], columns: ['MAP', 'ReceiptAmount'] },
    });
    const user = userEvent.setup();
    const intakeTransforms: IntakeTransform[] = [
      { op: 'filter', from_ref: 'FRT', params: { column: 'DueDebitAmount', predicate: '> 0' } },
      { op: 'group', from_ref: 'FRT', params: { by: ['MAP'], agg: { DueDebitAmount: 'sum' } } },
      { op: 'filter', from_ref: 'Bravo', params: { column: 'ReceiptAmount', predicate: '> 0' } },
      { op: 'group', from_ref: 'Bravo', params: { by: ['MAP'], agg: { ReceiptAmount: 'sum' } } },
      { op: 'join', params: { on: ['MAP'], how: 'outer' } },
      { op: 'derive', params: { as: 'ChenhLech', kind: 'sub', left: '', right: '' } },
    ];
    // Production boundary: IntakePanel's editable projection historically stripped the
    // top-level refs. The editor must hydrate them from raw intake.transforms (the SoT).
    const transforms = intakeTransforms.map(({ op, params, description }) => ({ op, params, description }));
    render(
      <OpChainEditor
        sessionId="s1"
        transforms={transforms}
        intake={{ sources: [{ name: 'FRT' }, { name: 'Bravo' }], transforms: intakeTransforms }}
        sampleColumns={{}}
      />,
      { wrapper },
    );

    expect(screen.getAllByTestId('sample-uploader-FRT')).toHaveLength(1);
    expect(screen.getAllByTestId('sample-uploader-Bravo')).toHaveLength(1);

    const bravo = new File(['MAP,ReceiptAmount\nSP001,98000'], 'bravo.csv', { type: 'text/csv' });
    await user.upload(screen.getByTestId('sample-uploader-input-Bravo') as HTMLInputElement, bravo);
    await waitFor(() => expect(api.intakeSampleColumns).toHaveBeenCalledWith(
      's1', bravo, 'intake:Bravo', 'Bravo',
    ));

    const options = within(screen.getByTestId('op-derive-left-5-list'))
      .getAllByRole('option', { hidden: true })
      .map((option) => (option as HTMLOptionElement).value);
    expect(options).toContain('sum_DueDebitAmount');
    expect(options).toContain('sum_ReceiptAmount');
  });

  it('R-03a: editing the join_key locks the param via POST /intake/confirm + reports the outcome', async () => {
    const onConfirmed = vi.fn();
    (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mockResolvedValue({
      built: false,
      issues: ['group cần chọn group_by'],
    });
    const user = userEvent.setup();
    render(
      <OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} onConfirmed={onConfirmed} />,
      { wrapper },
    );

    // R-3 combobox: typing (or choosing) a column sets the join_key. Type the full name
    // (a suggested column) — the last commit carries it locked into params.on.
    await user.type(screen.getByTestId('op-join-key-0'), 'Số HĐ');

    // The edit round-trips through /confirm with the LOCKED join_key. CRITICAL: it must
    // go under `intake.transforms` (the builder reads intake, NOT the unread `overrides`).
    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const [sid, body] = calls[calls.length - 1];
    expect(sid).toBe('s1');
    const sentTransforms = (body.intake as { transforms: IntakeTransform[] }).transforms;
    expect(sentTransforms[0].params.on).toEqual(['Số HĐ']);

    // The rebuild outcome is reported to the parent so the readiness checklist updates.
    // intake-resolvable-inputs: the callback widened to (built, issues, definition, unresolved)
    // so a picker rebuild can shrink the DraftState `unresolved` (R-4). No gaps here → [].
    // SoT: a 5th arg carries the server's persisted intake up to the controller (undefined
    // here — this mock omits `intake`).
    await waitFor(() => expect(onConfirmed).toHaveBeenCalledWith(false, ['group cần chọn group_by'], undefined, [], undefined));
  });

  it('R-06: the dry-run renders the per-op preview + a precise wrong-key error inline', async () => {
    (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue({
      ok: true,
      overall_status: 'fail',
      per_agent: [
        { agent_id: 'an_ghep', name: 'An Ghép', status: 'error', mode: 'executed', error: "join_key ['RSA'] missing in an input: 'RSA'" },
      ],
      preview: {
        per_op: [
          { agent_id: 'an_ghep', agent_name: 'An Ghép', op_id: 'op1', kind: 'merge', status: 'error', error: "join_key ['RSA'] missing in an input: 'RSA'" },
          { agent_id: 'an_gop', agent_name: 'An Gộp', op_id: 'op2', kind: 'aggregate', status: 'ok', rows: 3, columns: ['Số HĐ', 'Tiền chưa VAT'], sample_rows: [{ 'Số HĐ': 'HD001', 'Tiền chưa VAT': 1000 }] },
        ],
        final: null,
        truncated: false,
      },
      matched_inputs: ['bcbh'],
    });
    const user = userEvent.setup();
    render(
      <OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />,
      { wrapper },
    );

    // The source sample is already persisted; the footer only runs it.
    await user.click(screen.getByTestId('dry-run-run'));

    await waitFor(() => expect(api.intakeDryRun).toHaveBeenCalledTimes(1));
    expect((api.intakeDryRun as ReturnType<typeof vi.fn>).mock.calls[0][0]).toBe('s1');
    expect(screen.queryByTestId('dry-run-file-input')).not.toBeInTheDocument();

    // The per-op preview (table after each op) renders…
    const perOp = await screen.findByTestId('dry-run-per-op');
    expect(perOp).toBeInTheDocument();
    // …op 0 failed with the PRECISE join_key error inline (never a silent green)…
    const op0 = screen.getByTestId('dry-run-op-0');
    expect(op0).toHaveAttribute('data-status', 'error');
    expect(screen.getByTestId('dry-run-op-error-0')).toHaveTextContent("join_key ['RSA'] missing in an input: 'RSA'");
    // …op 1 produced a frame (rows + columns + a sample row).
    const op1 = screen.getByTestId('dry-run-op-1');
    expect(op1).toHaveAttribute('data-status', 'ok');
    expect(op1).toHaveTextContent('Số HĐ');
    expect(op1).toHaveTextContent('HD001');

    // The per-agent honest verdict shows the error, and matched inputs are surfaced.
    expect(screen.getByTestId('dry-run-agent-an_ghep')).toHaveAttribute('data-status', 'error');
    expect(screen.getByTestId('dry-run-matched')).toHaveTextContent('bcbh');
  });

  it('R-03a: removing a MIDDLE op re-indexes the mapped transforms[i] refs in the same commit', async () => {
    // The builder confirms transforms BY INDEX — removal must shift the mapped refs
    // down past the removed index (and drop the removed op's ref) or the rebuild
    // silently drops/builds the wrong op.
    const mapped: IntakeMapped = {
      mapped: [
        { element_ref: 'sources[0]', primitive_kind: 'source', primitive: 'upload', confidence: 0.9, rationale: '', unknown: false },
        { element_ref: 'transforms[0]', primitive_kind: 'op', primitive: 'merge', confidence: 0.9, rationale: '', unknown: false },
        { element_ref: 'transforms[1]', primitive_kind: 'op', primitive: 'aggregate', confidence: 0.9, rationale: '', unknown: false },
      ],
      unmapped: [],
      readiness: { ok: false, issues: [] },
    };
    const onMappedChange = vi.fn();
    const user = userEvent.setup();
    render(
      <OpChainEditor
        sessionId="s1"
        transforms={TRANSFORMS}
        mapped={mapped}
        sampleColumns={SAMPLE_COLS}
        onMappedChange={onMappedChange}
      />,
      { wrapper },
    );

    await user.click(screen.getByTestId('op-remove-0'));

    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalledTimes(1));
    const [, body] = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls[0];
    // The edited intake dropped the removed op…
    expect((body.intake as { transforms: IntakeTransform[] }).transforms).toHaveLength(1);
    expect((body.intake as { transforms: IntakeTransform[] }).transforms[0].op).toBe('group');
    // …and the SAME commit carries the re-indexed mapped (transforms[1] → transforms[0];
    // the removed transforms[0] entry is gone; sources[0] untouched).
    const refs = (body.mapped as IntakeMapped).mapped.map((m) => m.element_ref);
    expect(refs).toEqual(['sources[0]', 'transforms[0]']);
    expect((body.mapped as IntakeMapped).mapped[1].primitive).toBe('aggregate');
    // The parent is told to adopt the new mapped (its build round-trip must not resend
    // the stale pre-removal refs).
    expect(onMappedChange).toHaveBeenCalledWith(
      expect.objectContaining({ mapped: expect.arrayContaining([expect.objectContaining({ element_ref: 'transforms[0]', primitive: 'aggregate' })]) }),
    );
  });

  // ── R-1 add / reorder a step (intake-opchain-ux) ───────────────────────────
  it('R-1: "+ Thêm bước" inserts an op of the chosen kind + re-confirms', async () => {
    const user = userEvent.setup();
    const mapped: IntakeMapped = {
      mapped: TRANSFORMS.map((op, index) => ({
        element_ref: `transforms[${index}]`, primitive_kind: 'transform',
        primitive: op.op === 'group' ? 'aggregate' : 'merge', confidence: 1,
        rationale: '', unknown: false,
      })),
      unmapped: [], readiness: { ok: true, issues: [] },
    };
    render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} mapped={mapped} sampleColumns={SAMPLE_COLS} />, { wrapper });

    expect(screen.getAllByTestId(/^op-row-\d+$/)).toHaveLength(2);
    await user.click(screen.getByTestId('op-add'));
    await user.click(screen.getByTestId('op-add-kind-filter'));

    // A third row appeared (the fresh filter op) and the chain re-confirmed.
    await waitFor(() => expect(screen.getAllByTestId(/^op-row-\d+$/)).toHaveLength(3));
    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] }; mapped: IntakeMapped };
    expect(last.intake.transforms).toHaveLength(3);
    expect(last.intake.transforms[2].op).toBe('filter');
    expect(last.mapped.mapped).toContainEqual(expect.objectContaining({
      element_ref: 'transforms[2]', primitive: 'transform', unknown: false,
    }));
  });

  it('R-1: inserted derive is confirmed in mapped[] at the same transform index', () => {
    const mapped: IntakeMapped = {
      mapped: [{ element_ref: 'sources[0]', primitive_kind: 'source', primitive: 'upload', confidence: 1, rationale: '', unknown: false }],
      unmapped: [],
      readiness: { ok: true, issues: [] },
    };
    const next = appendMappedForInsertedOp(
      mapped,
      3,
      { op: 'derive', params: { derivations: [{ as: 'Ngày', expr: 'regex_extract(Ngày, pattern)' }] } },
    );
    expect(next.mapped).toContainEqual(expect.objectContaining({
      element_ref: 'transforms[3]', primitive: 'derive_column', unknown: false,
    }));
  });

  it('R-1: move-up reorders the ops + re-confirms in the new order', async () => {
    const user = userEvent.setup();
    render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

    // The first row's move-up is disabled; move the SECOND row (group) up.
    expect(screen.getByTestId('op-move-up-0')).toBeDisabled();
    await user.click(screen.getByTestId('op-move-down-0')); // join (0) → after group

    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    // The order flipped: group is now first, join second.
    expect(last.intake.transforms.map((t) => t.op)).toEqual(['group', 'join']);
  });

  it('R-1: a reorder that would push a referenced step AFTER its consumer is refused', async () => {
    // op[1] (group) reads op[0]'s output via from_ref → transforms[0]. Moving op[0]
    // DOWN (past op[1]) makes the ref forward → refusal, surfaced inline; no commit.
    const REF_TRANSFORMS: IntakeTransform[] = [
      { op: 'join', params: { on: ['k'], how: 'inner' }, description: 'A' },
      { op: 'group', params: { by: ['k'], agg: {}, from_ref: 'transforms[0]' }, description: 'B' },
    ];
    const user = userEvent.setup();
    render(<OpChainEditor sessionId="s1" transforms={REF_TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

    await user.click(screen.getByTestId('op-move-down-0'));
    expect(await screen.findByTestId('op-chain-reorder-error')).toBeInTheDocument();
    // No commit fired (the move was refused before /confirm).
    expect(api.postIntakeConfirm).not.toHaveBeenCalled();
  });

  // ── R-3 choose-or-type a mid-chain column (not in any sample) ──────────────
  it('R-3: typing a column unknown to every sample still builds (combobox, not a dropdown)', async () => {
    const user = userEvent.setup();
    render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

    // "CL" is a mid-chain column present in no sample — type it into the join_key.
    await user.type(screen.getByTestId('op-join-key-0'), 'CL');
    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    expect(last.intake.transforms[0].params.on).toEqual(['CL']);
  });

  // ── R-5 / P4 org line per step (Tổ/role — NOT a fabricated employee name) ──
  it('R-5/P4: each step card shows the Tổ/role (NOT a fake employee name) before a dry-run', () => {
    render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });
    // P4: pre-build NO agent exists yet → the org line shows the Tổ/VAI TRÒ (the role
    // category), resolved by the ONE shared archetypeGroupLabel SoT (join/group both lower to
    // the 'transform' archetype → "Processing" in EN), NEVER a fabricated persona NAME
    // ("An Gộp Nguồn"/"An Tổng Hợp"). The actual role-persona name lives on the BUILT agent.
    expect(screen.getByTestId('op-org-0')).toHaveTextContent('Processing');
    expect(screen.getByTestId('op-org-1')).toHaveTextContent('Processing');
    expect(screen.getByTestId('op-org-0')).not.toHaveTextContent('An Gộp Nguồn');
    expect(screen.getByTestId('op-org-1')).not.toHaveTextContent('An Tổng Hợp');
  });

  it('R-5/R-7/P4: after a dry-run the org line shows the shared Tổ label + editable Phòng (not the raw id)', async () => {
    (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue({
      ok: true,
      overall_status: 'pass',
      per_agent: [{ agent_id: 'a0', name: 'An Gộp Nguồn', status: 'pass', mode: 'executed' }],
      preview: {
        per_op: [
          // The backend stamps the archetype id + labels; P4 renders the Tổ via the shared
          // archetypeGroupLabel ("Processing" for 'transform' — same as Đề xuất), the Phòng via
          // the editable category_label ("Chuẩn hoá"), never the raw English id.
          { agent_id: 'a0', agent_name: 'An Gộp Nguồn', op_id: 'op1', kind: 'merge', status: 'ok', rows: 2, columns: ['Số HĐ'], sample_rows: [], archetype: 'transform', archetype_label: 'Chuẩn hoá dữ liệu', category: 'transform', category_label: 'Chuẩn hoá' },
          { agent_id: 'a1', agent_name: 'An Tổng Hợp', op_id: 'op2', kind: 'aggregate', status: 'ok', rows: 1, columns: ['Số HĐ'], sample_rows: [], archetype: 'transform', archetype_label: 'Chuẩn hoá dữ liệu', category: 'transform', category_label: 'Chuẩn hoá' },
        ],
        final: null,
        truncated: false,
      },
      matched_inputs: ['bcbh'],
    });
    const user = userEvent.setup();
    render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

    await user.click(screen.getByTestId('dry-run-run'));

    // The org line shows the Tổ via the ONE shared archetypeGroupLabel SoT (the SAME label the
    // Đề xuất badge uses → "Processing" in EN for the transform family), and the Phòng keeps the
    // EDITABLE /archetypes category label (R-7 — "Chuẩn hoá"). The level WORDS come from i18n
    // (EN locale → "Team"/"Department"). Consistency across the 3 steps > a divergent per-step label.
    await waitFor(() => expect(screen.getByTestId('op-org-0')).toHaveTextContent('Team Processing'));
    expect(screen.getByTestId('op-org-0')).toHaveTextContent('Department Chuẩn hoá');
    // The raw archetype id must NOT leak into the displayed line.
    expect(screen.getByTestId('op-org-0').textContent).not.toMatch(/Team transform\b/);
  });

  it('reindexMappedAfterRemoval drops the removed ref and shifts later ones only', () => {
    const mapped: IntakeMapped = {
      mapped: [
        { element_ref: 'transforms[0]', primitive_kind: 'op', primitive: 'merge', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'transforms[1]', primitive_kind: 'op', primitive: 'aggregate', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'transforms[2]', primitive_kind: 'op', primitive: 'reconcile', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'transforms[*]', primitive_kind: 'op', primitive: 'reconcile', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'sources[1]', primitive_kind: 'source', primitive: 'upload', confidence: 1, rationale: '', unknown: false },
      ],
      unmapped: [],
      readiness: { ok: true, issues: [] },
    };
    const out = reindexMappedAfterRemoval(mapped, 1);
    expect(out.mapped.map((m) => `${m.element_ref}:${m.primitive}`)).toEqual([
      'transforms[0]:merge',
      'transforms[1]:reconcile', // was transforms[2]
      'transforms[*]:reconcile', // wildcard untouched
      'sources[1]:upload',       // non-transform untouched
    ]);
    // Pure: the input is not mutated.
    expect(mapped.mapped).toHaveLength(5);
  });

  it('reindexMappedAfterMove keeps each primitive attached to its moved transform', () => {
    const mapped: IntakeMapped = {
      mapped: [
        { element_ref: 'transforms[0]', primitive_kind: 'op', primitive: 'unpivot', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'transforms[1]', primitive_kind: 'op', primitive: 'derive_column', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'transforms[2]', primitive_kind: 'op', primitive: 'transform', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'transforms[3]', primitive_kind: 'op', primitive: 'derive_column', confidence: 1, rationale: '', unknown: false },
        { element_ref: 'sources[0]', primitive_kind: 'source', primitive: 'upload', confidence: 1, rationale: '', unknown: false },
      ],
      unmapped: [],
      readiness: { ok: true, issues: [] },
    };

    // Move filter 2 -> 1: unpivot, filter, derive, derive.
    const up = reindexMappedAfterMove(mapped, 2, 1);
    expect(up.mapped.map((m) => `${m.element_ref}:${m.primitive}`)).toEqual([
      'transforms[0]:unpivot',
      'transforms[2]:derive_column',
      'transforms[1]:transform',
      'transforms[3]:derive_column',
      'sources[0]:upload',
    ]);

    // Moving downward applies the inverse range shift and leaves the input pure.
    const down = reindexMappedAfterMove(mapped, 1, 3);
    expect(down.mapped.slice(0, 4).map((m) => `${m.element_ref}:${m.primitive}`)).toEqual([
      'transforms[0]:unpivot',
      'transforms[3]:derive_column',
      'transforms[1]:transform',
      'transforms[2]:derive_column',
    ]);
    expect(mapped.mapped[1].element_ref).toBe('transforms[1]');
  });

  // ── derive picker (the đối-soát DERIVE-before-filter blocker) ──────────────────
  // A single-derive op-chain: the new CL column = Tien_x - Tien_y after an outer-join.
  const DERIVE_TRANSFORMS: IntakeTransform[] = [
    { op: 'derive', params: {}, description: 'Tính chênh lệch' },
  ];
  const DERIVE_COLS: Record<string, SampleColumnsResponse> = {
    'joined.csv': { filename: 'joined.csv', columns: ['Số HĐ', 'Tien_x', 'Tien_y'] },
  };

  it('derive: a column name + expression writes the canonical params.derivations=[{as,expr}]', async () => {
    const user = userEvent.setup();
    render(
      <OpChainEditor sessionId="s1" transforms={DERIVE_TRANSFORMS} sampleColumns={DERIVE_COLS} />,
      { wrapper },
    );

    // A fresh derive op defaults to the no-typing guided builder (concat); pick the
    // free-expression mode so the expr textarea is shown (MR !239 behaviour).
    await user.click(screen.getByTestId('op-derive-kind-0'));
    await user.click(await screen.findByRole('option', { name: 'Free expression' }));
    await user.type(screen.getByTestId('op-derive-field-0'), 'CL');
    await user.type(screen.getByTestId('op-derive-expr-0'), 'Tien_x - Tien_y');

    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    // The FE commits the intake `{as, kind, expr}` shape; the BE _normalize_derivations
    // canonicalizes it to derivations:[{as,expr}] at build time (covered by the BE tests).
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    expect(last.intake.transforms[0].params).toEqual({ as: 'CL', kind: 'expr', expr: 'Tien_x - Tien_y' });
  });

  it('derive: the column chips render the sampled columns and insert a real column token', async () => {
    const user = userEvent.setup();
    render(
      <OpChainEditor sessionId="s1" transforms={DERIVE_TRANSFORMS} sampleColumns={DERIVE_COLS} />,
      { wrapper },
    );

    // The sampled-column chips live in the free-expression mode (kind=expr).
    await user.click(screen.getByTestId('op-derive-kind-0'));
    await user.click(await screen.findByRole('option', { name: 'Free expression' }));
    const chips = screen.getByTestId('op-derive-columns-0');
    expect(within(chips).getByTestId('op-derive-col-0-Tien_x')).toBeInTheDocument();
    expect(within(chips).getByTestId('op-derive-col-0-Tien_y')).toBeInTheDocument();

    // Clicking a chip inserts that REAL column into the expression (no typo path).
    await user.click(screen.getByTestId('op-derive-col-0-Tien_x'));
    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    expect(last.intake.transforms[0].params).toEqual({ as: '', kind: 'expr', expr: 'Tien_x' });
  });

  it('derive: pre-populates the guided fields from an existing derivations list (round-trip)', () => {
    const seeded: IntakeTransform[] = [
      { op: 'derive', params: { derivations: [{ as: 'CL', expr: 'Tien_x - Tien_y' }] }, description: '' },
    ];
    render(
      <OpChainEditor sessionId="s1" transforms={seeded} sampleColumns={DERIVE_COLS} />,
      { wrapper },
    );
    expect((screen.getByTestId('op-derive-field-0') as HTMLInputElement).value).toBe('CL');
    expect((screen.getByTestId('op-derive-expr-0') as HTMLInputElement).value).toBe('Tien_x - Tien_y');
  });

  it('derive: the free-expression mode (kind=expr) edits the canonical derivations shape', async () => {
    const user = userEvent.setup();
    render(
      <OpChainEditor sessionId="s1" transforms={DERIVE_TRANSFORMS} sampleColumns={DERIVE_COLS} />,
      { wrapper },
    );

    // A fresh derive op defaults to the no-typing guided builder; the free-expression
    // textarea is the "advanced" escape hatch, shown only after picking kind=expr.
    expect(screen.queryByTestId('op-derive-expr-0')).not.toBeInTheDocument();
    await user.click(screen.getByTestId('op-derive-kind-0'));
    await user.click(await screen.findByRole('option', { name: 'Free expression' }));
    const raw = await screen.findByTestId('op-derive-expr-0');
    expect(raw.tagName).toBe('TEXTAREA');

    await user.type(raw, 'round(Tien_x - Tien_y, 2)');
    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    expect(last.intake.transforms[0].params).toEqual({ as: '', kind: 'expr', expr: 'round(Tien_x - Tien_y, 2)' });
  });

  // ── reconcile picker: the đối-soát COMPARISON RULE (compare_fields + tolerance) ──
  // The central đối-soát rule (which value columns are compared + the numeric tolerance)
  // is an editable form. Renders from op.params; every edit round-trips through /confirm
  // and carries on_mismatch (a key the picker does NOT edit) along untouched.
  const RECON_TRANSFORMS: IntakeTransform[] = [
    {
      op: 'reconcile',
      params: {
        left: 'bi', right: 'cqt', key: ['MAP'],
        compare_fields: ['NetAmount', 'VatAmount', 'TotalAmount'],
        tolerance: 100, on_mismatch: 'flag',
      },
      description: 'Đối soát BI ↔ CQT',
    },
  ];
  const RECON_COLS: Record<string, SampleColumnsResponse> = {
    'joined.csv': { filename: 'joined.csv', columns: ['MAP', 'NetAmount', 'VatAmount', 'TotalAmount', 'OtherCol'] },
  };

  it('reconcile: renders the compare_fields chips + tolerance input from op.params', () => {
    render(<OpChainEditor sessionId="s1" transforms={RECON_TRANSFORMS} sampleColumns={RECON_COLS} />, { wrapper });
    // The left/right/key form stays, AND the comparison rule renders.
    expect(screen.getByTestId('op-reconcile-key-0')).toBeInTheDocument();
    const compare = screen.getByTestId('op-reconcile-compare-0');
    expect(within(compare).getByTestId('op-reconcile-compare-0-NetAmount')).toBeInTheDocument();
    expect(within(compare).getByTestId('op-reconcile-compare-0-VatAmount')).toBeInTheDocument();
    expect(within(compare).getByTestId('op-reconcile-compare-0-TotalAmount')).toBeInTheDocument();
    // The add-box offers only columns NOT already compared.
    const addList = screen.getByTestId('op-reconcile-compare-add-0-list');
    const opts = within(addList).getAllByRole('option', { hidden: true }).map((o) => (o as HTMLOptionElement).value);
    expect(opts).toContain('OtherCol');
    expect(opts).not.toContain('NetAmount');
    // tolerance prefilled.
    expect((screen.getByTestId('op-reconcile-tolerance-0') as HTMLInputElement).value).toBe('100');
  });

  it('reconcile: a match-only reconcile (no compare/tolerance) keeps the left/right/key-only form', () => {
    const matchOnly: IntakeTransform[] = [{ op: 'reconcile', params: { left: 'a', right: 'b', key: ['k'] }, description: '' }];
    render(<OpChainEditor sessionId="s1" transforms={matchOnly} sampleColumns={RECON_COLS} />, { wrapper });
    expect(screen.getByTestId('op-reconcile-key-0')).toBeInTheDocument();
    // No comparison-rule fields are injected when absent.
    expect(screen.queryByTestId('op-reconcile-compare-0')).not.toBeInTheDocument();
    expect(screen.queryByTestId('op-reconcile-tolerance-0')).not.toBeInTheDocument();
  });

  it('reconcile: removing a compare_field round-trips through /confirm, on_mismatch preserved', async () => {
    const user = userEvent.setup();
    render(<OpChainEditor sessionId="s1" transforms={RECON_TRANSFORMS} sampleColumns={RECON_COLS} />, { wrapper });

    // Remove the TotalAmount chip (its Trash2 button).
    await user.click(within(screen.getByTestId('op-reconcile-compare-0-TotalAmount')).getByRole('button'));

    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    const p = last.intake.transforms[0].params;
    expect(p.compare_fields).toEqual(['NetAmount', 'VatAmount']);
    // The picker does NOT edit on_mismatch / key / left / right — they ride along untouched.
    expect(p.on_mismatch).toBe('flag');
    expect(p.key).toEqual(['MAP']);
    expect(p.left).toBe('bi');
    expect(p.right).toBe('cqt');
  });

  it('reconcile: editing tolerance round-trips through /confirm, on_mismatch + compare_fields preserved', async () => {
    render(<OpChainEditor sessionId="s1" transforms={RECON_TRANSFORMS} sampleColumns={RECON_COLS} />, { wrapper });

    // fireEvent.change sets the whole value in one shot (deterministic for a numeric field).
    fireEvent.change(screen.getByTestId('op-reconcile-tolerance-0'), { target: { value: '50' } });

    await waitFor(() => {
      const c = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
      const l = c[c.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
      expect(l.intake.transforms[0].params.tolerance).toBe(50);
    });
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const p = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    const params = p.intake.transforms[0].params;
    expect(params.on_mismatch).toBe('flag');
    expect(params.compare_fields).toEqual(['NetAmount', 'VatAmount', 'TotalAmount']);
    expect(params.key).toEqual(['MAP']);
  });

  // ── pivot picker (cross-tab) ───────────────────────────────────────────────────
  const PIVOT_TRANSFORMS: IntakeTransform[] = [
    { op: 'pivot', params: {}, description: 'Doanh thu theo cửa hàng × tháng' },
  ];
  const PIVOT_COLS: Record<string, SampleColumnsResponse> = {
    'sales.csv': { filename: 'sales.csv', columns: ['store', 'month', 'rev'] },
  };

  it('pivot: index/columns/values multi-selects list the sampled columns', () => {
    render(
      <OpChainEditor sessionId="s1" transforms={PIVOT_TRANSFORMS} sampleColumns={PIVOT_COLS} />,
      { wrapper },
    );
    for (const role of ['index', 'columns', 'values'] as const) {
      const group = screen.getByTestId(`op-pivot-${role}-0`);
      expect(within(group).getByTestId(`op-pivot-${role}-0-store`)).toBeInTheDocument();
      expect(within(group).getByTestId(`op-pivot-${role}-0-month`)).toBeInTheDocument();
      expect(within(group).getByTestId(`op-pivot-${role}-0-rev`)).toBeInTheDocument();
    }
  });

  it('pivot: selecting roles + aggfunc writes params.{index,columns,values,aggfunc}', async () => {
    const user = userEvent.setup();
    render(
      <OpChainEditor sessionId="s1" transforms={PIVOT_TRANSFORMS} sampleColumns={PIVOT_COLS} />,
      { wrapper },
    );

    await user.click(screen.getByTestId('op-pivot-index-0-store'));
    await user.click(screen.getByTestId('op-pivot-columns-0-month'));
    await user.click(screen.getByTestId('op-pivot-values-0-rev'));
    await user.click(screen.getByTestId('op-pivot-aggfunc-0'));
    await user.click(await screen.findByRole('option', { name: 'mean' }));

    await waitFor(() => expect(api.postIntakeConfirm).toHaveBeenCalled());
    const calls = (api.postIntakeConfirm as ReturnType<typeof vi.fn>).mock.calls;
    const last = calls[calls.length - 1][1] as { intake: { transforms: IntakeTransform[] } };
    const params = last.intake.transforms[0].params;
    expect(params.index).toEqual(['store']);
    expect(params.columns).toEqual(['month']);
    expect(params.values).toEqual(['rev']);
    expect(params.aggfunc).toBe('mean');
  });

  it('pivot: a column taken in one role is disabled in the other roles (no double-use)', async () => {
    const user = userEvent.setup();
    render(
      <OpChainEditor sessionId="s1" transforms={PIVOT_TRANSFORMS} sampleColumns={PIVOT_COLS} />,
      { wrapper },
    );

    await user.click(screen.getByTestId('op-pivot-index-0-store'));
    // `store` is now owned by index → its checkbox in columns + values is disabled.
    expect(screen.getByTestId('op-pivot-columns-0-store')).toBeDisabled();
    expect(screen.getByTestId('op-pivot-values-0-store')).toBeDisabled();
    // A different column stays selectable everywhere.
    expect(screen.getByTestId('op-pivot-columns-0-month')).not.toBeDisabled();
  });

  it('R-06: a NOT-READY dry-run surfaces the issues to resolve first (no green)', async () => {
    (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue({
      ok: false,
      issues: ["Phép biến đổi 'derive' chưa được xây dựng cho mẫu này."],
    });
    const user = userEvent.setup();
    render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

    await user.click(screen.getByTestId('dry-run-run'));

    const notReady = await screen.findByTestId('dry-run-not-ready');
    expect(notReady).toBeInTheDocument();
    expect(screen.getByTestId('dry-run-issues')).toHaveTextContent("Phép biến đổi 'derive' chưa được xây dựng");
    // No per-op green panel rendered for a refusal.
    expect(screen.queryByTestId('dry-run-result')).not.toBeInTheDocument();
  });

  // ── R-10 golden-fixture verify (the actual terminal frame vs an uploaded expected
  // output → match% + the 3 discrepancy buckets). The diff is computed server-side; the
  // FE renders preview.golden (and rides the expected file + keys/tolerance on the call). ──
  describe('R-10 golden-fixture verify', () => {
    // The 3 buckets each carry a discrepancy row; a wrong cell value differs beyond tolerance.
    const GOLDEN = {
      match_pct: 80.0,
      total_expected: 5,
      total_actual: 5,
      matched: 4,
      keys: ['Số HĐ'],
      tolerance: 0.01,
      missing: [{ 'Số HĐ': 'HD-MISS' }],
      extra: [{ 'Số HĐ': 'HD-EXTRA' }],
      value_differs: [
        { key: { 'Số HĐ': 'HD-DIFF' }, col: 'Tiền chưa VAT', actual: 1000, expected: 1500 },
      ],
      truncated: false,
    };

    function dryRunWith(golden: unknown) {
      return {
        ok: true,
        overall_status: 'pass',
        per_agent: [{ agent_id: 'an_gop', name: 'An Gộp', status: 'pass', mode: 'executed' }],
        preview: {
          per_op: [
            { agent_id: 'an_gop', agent_name: 'An Gộp', op_id: 'op1', kind: 'aggregate', status: 'ok', rows: 5, columns: ['Số HĐ', 'Tiền chưa VAT'], sample_rows: [{ 'Số HĐ': 'HD001', 'Tiền chưa VAT': 1000 }] },
          ],
          final: { rows: 5, columns: ['Số HĐ', 'Tiền chưa VAT'], sample_rows: [{ 'Số HĐ': 'HD001', 'Tiền chưa VAT': 1000 }] },
          truncated: false,
          golden,
        },
        matched_inputs: ['bcbh'],
      };
    }

    async function uploadSampleAndExpected(user: ReturnType<typeof userEvent.setup>) {
      const expected = new File(['Số HĐ,Tiền\nHD001,1000'], 'expected.csv', { type: 'text/csv' });
      await user.upload(screen.getByTestId('golden-expected-input') as HTMLInputElement, expected);
    }

    it('renders the match% badge + the 3 discrepancy buckets with their rows', async () => {
      (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue(dryRunWith(GOLDEN));
      const user = userEvent.setup();
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

      await uploadSampleAndExpected(user);
      await user.click(screen.getByTestId('dry-run-run'));

      // The match% badge surfaces (80%) — and the result block carries the parsed pct.
      const result = await screen.findByTestId('golden-result');
      expect(result).toHaveAttribute('data-match', '80');
      expect(screen.getByTestId('golden-match-badge')).toHaveTextContent('80');
      // The summary line counts each bucket.
      expect(screen.getByTestId('golden-summary')).toHaveTextContent('1');

      // Each bucket carries its count; expand one to see the discrepancy row.
      expect(screen.getByTestId('golden-missing')).toHaveAttribute('data-count', '1');
      expect(screen.getByTestId('golden-extra')).toHaveAttribute('data-count', '1');
      expect(screen.getByTestId('golden-value-differs')).toHaveAttribute('data-count', '1');

      await user.click(screen.getByTestId('golden-missing-toggle'));
      expect(within(screen.getByTestId('golden-missing-rows')).getByText('HD-MISS')).toBeInTheDocument();

      await user.click(screen.getByTestId('golden-extra-toggle'));
      expect(within(screen.getByTestId('golden-extra-rows')).getByText('HD-EXTRA')).toBeInTheDocument();

      // The value-differs row shows the key + col + actual vs expected.
      await user.click(screen.getByTestId('golden-value-differs-toggle'));
      const diffRows = screen.getByTestId('golden-value-differs-rows');
      expect(within(diffRows).getByText('HD-DIFF')).toBeInTheDocument();
      expect(within(diffRows).getByText('Tiền chưa VAT')).toBeInTheDocument();
      expect(within(diffRows).getByText('1000')).toBeInTheDocument(); // actual
      expect(within(diffRows).getByText('1500')).toBeInTheDocument(); // expected
    });

    it('rides the expected file + key columns + tolerance on the dry-run call', async () => {
      (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue(dryRunWith(GOLDEN));
      const user = userEvent.setup();
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

      await uploadSampleAndExpected(user);
      // The keys + tolerance fields appear only once an expected file is attached.
      await user.type(screen.getByTestId('golden-keys'), 'Số HĐ, Ký hiệu');
      await user.type(screen.getByTestId('golden-tolerance'), '0.5');
      await user.click(screen.getByTestId('dry-run-run'));

      await waitFor(() => expect(api.intakeDryRun).toHaveBeenCalledTimes(1));
      const [sid, opts] = (api.intakeDryRun as ReturnType<typeof vi.fn>).mock.calls[0];
      expect(sid).toBe('s1');
      expect(opts.expected).toBeInstanceOf(File);
      expect((opts.expected as File).name).toBe('expected.csv');
      expect(opts.goldenKeys).toBe('Số HĐ, Ký hiệu');
      expect(opts.goldenTolerance).toBe('0.5');
    });

    it('a clean 100% match renders the buckets at zero (no false discrepancies)', async () => {
      (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue(dryRunWith({
        match_pct: 100.0, total_expected: 5, total_actual: 5, matched: 5,
        keys: ['Số HĐ'], tolerance: 0.01, missing: [], extra: [], value_differs: [], truncated: false,
      }));
      const user = userEvent.setup();
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

      await uploadSampleAndExpected(user);
      await user.click(screen.getByTestId('dry-run-run'));

      const result = await screen.findByTestId('golden-result');
      expect(result).toHaveAttribute('data-match', '100');
      expect(screen.getByTestId('golden-match-badge')).toHaveTextContent('100');
      expect(screen.getByTestId('golden-missing')).toHaveAttribute('data-count', '0');
      expect(screen.getByTestId('golden-extra')).toHaveAttribute('data-count', '0');
      expect(screen.getByTestId('golden-value-differs')).toHaveAttribute('data-count', '0');
      // An empty bucket toggle is disabled (nothing to expand) — never a silent expand.
      expect(screen.getByTestId('golden-missing-toggle')).toBeDisabled();
    });

    it('a WRONG key column renders the key_error — NEVER a silent 100%', async () => {
      (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue(dryRunWith({
        match_pct: null,
        key_error: "Cột khoá không khớp giữa hai bảng: 'RSA' không có trong kết quả thực tế.",
        keys: ['RSA'], tolerance: 0.01, missing: [], extra: [], value_differs: [], truncated: false,
      }));
      const user = userEvent.setup();
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

      await uploadSampleAndExpected(user);
      await user.click(screen.getByTestId('dry-run-run'));

      const result = await screen.findByTestId('golden-result');
      expect(result).toHaveAttribute('data-match', 'key_error');
      // The badge carries the honest reason, NOT a percentage.
      const badge = screen.getByTestId('golden-match-badge');
      expect(badge).toHaveTextContent("'RSA' không có trong kết quả thực tế");
      expect(badge).not.toHaveTextContent('100');
      // No buckets/summary are rendered on a key_error (nothing to diff).
      expect(screen.queryByTestId('golden-summary')).not.toBeInTheDocument();
      expect(screen.queryByTestId('golden-missing')).not.toBeInTheDocument();
    });

    it('an off-by-tolerance amount is NOT a discrepancy (the BE matched it; FE shows the higher %)', async () => {
      // The differ contract: a cell within tolerance never reaches value_differs. We assert
      // the FE faithfully renders a near-perfect match the BE returns (no FE re-diff).
      (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue(dryRunWith({
        match_pct: 100.0, total_expected: 3, total_actual: 3, matched: 3,
        keys: ['Số HĐ'], tolerance: 0.01, missing: [], extra: [], value_differs: [], truncated: false,
      }));
      const user = userEvent.setup();
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

      await uploadSampleAndExpected(user);
      await user.click(screen.getByTestId('dry-run-run'));

      expect(await screen.findByTestId('golden-result')).toHaveAttribute('data-match', '100');
      expect(screen.getByTestId('golden-value-differs')).toHaveAttribute('data-count', '0');
    });

    it('surfaces a non-unique-key caution (a weak oracle) without blocking', async () => {
      (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue(dryRunWith({
        ...GOLDEN,
        key_warning: 'Cột khoá không phân biệt được từng dòng (file mong muốn có 2 dòng trùng khoá). Hãy chọn cột khoá khác để so khớp chính xác.',
      }));
      const user = userEvent.setup();
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

      await uploadSampleAndExpected(user);
      await user.click(screen.getByTestId('dry-run-run'));

      const warn = await screen.findByTestId('golden-key-warning');
      expect(warn).toHaveTextContent('trùng khoá');
      // It is a caution, NOT a key_error — the % + buckets still render.
      expect(screen.getByTestId('golden-result')).toHaveAttribute('data-match', '80');
      expect(screen.getByTestId('golden-summary')).toBeInTheDocument();
    });

    it('without an expected file, the dry-run runs as before (no golden, expected omitted)', async () => {
      (api.intakeDryRun as ReturnType<typeof vi.fn>).mockResolvedValue(dryRunWith(undefined));
      const user = userEvent.setup();
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });

      await user.click(screen.getByTestId('dry-run-run'));

      await waitFor(() => expect(api.intakeDryRun).toHaveBeenCalledTimes(1));
      const [, opts] = (api.intakeDryRun as ReturnType<typeof vi.fn>).mock.calls[0];
      // No expected attached → the golden params are absent/falsy.
      expect(opts.expected).toBeFalsy();
      // The per-op preview still renders; no golden block appears.
      expect(await screen.findByTestId('dry-run-per-op')).toBeInTheDocument();
      expect(screen.queryByTestId('golden-result')).not.toBeInTheDocument();
      // The keys/tolerance inputs never appear without an expected file.
      expect(screen.queryByTestId('golden-keys')).not.toBeInTheDocument();
    });

    it('shows the persisted source sample in the footer without a second upload control', () => {
      render(<OpChainEditor sessionId="s1" transforms={TRANSFORMS} sampleColumns={SAMPLE_COLS} />, { wrapper });
      expect(screen.getByTestId('dry-run-source-BI')).toHaveTextContent('bcbh.csv');
      expect(screen.queryByTestId('dry-run-file-input')).not.toBeInTheDocument();
      expect(api.intakeSampleColumns).not.toHaveBeenCalled();
      expect(api.deleteSampleFile).not.toHaveBeenCalled();
    });
  });
});
