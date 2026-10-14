// Stage A1 — AgentOpChainContainer wires THIS agent's spec.operations[] to the ONE SHARED
// OpChainEditorCore (rules.md §3.5), adding full add / remove / reorder
// on top of the param edit. It is CONTROLLED: the parent owns the spec + persistence. This
// test proves, against a MOCKED api: every op-kind renders editable-or-readonly correctly,
// add (each kind) appends a valid fresh op, remove/reorder produce the right array, a
// reconcile edit round-trips (no-op = byte-identical; real edit preserves siblings), and the
// Đề-xuất-style SELF-SAVE wrapper persists via the EXISTING api.updateAgentSpec (PATCH /spec)
// + dispatches RELOAD — never /intake/*, never a new endpoint.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor, within } from '@testing-library/react';
import { useState, type ReactNode } from 'react';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

// The container itself never calls api; the SELF-SAVE harness below does (api.updateAgentSpec).
vi.mock('@/lib/api', () => ({ api: { updateAgentSpec: vi.fn() } }));

import { api } from '@/lib/api';
import { AgentOpChainContainer } from '@/components/builder/AgentOpChainContainer';
import type { AgentSpec, SpecOperation } from '@/types/agent-spec';

function wrap(ui: ReactNode) {
  return render(<IntlProvider locale="en" messages={enMessages as Record<string, string>}>{ui}</IntlProvider>);
}

// A stateful parent: the container is CONTROLLED, so to fire a SECOND edit (edit-back) the
// parent must actually persist the first edit into the spec prop (mirrors AgentSpecForm's
// patch). `onChange` is a spy on every emitted operations[].
function StatefulHarness({ initial, onChange }: { initial: AgentSpec; onChange: (ops: SpecOperation[]) => void }) {
  const [spec, setSpec] = useState(initial);
  return (
    <AgentOpChainContainer
      spec={spec}
      onOperationsChange={(ops) => { onChange(ops); setSpec((s) => ({ ...s, operations: ops })); }}
    />
  );
}

// One op per family: the editable verbs (reconcile/aggregate/derive/normalize/join/pivot +
// P3 concat-merge, report) then the read-only shapes (fetch / multi-rule transform / detect).
const OPS: SpecOperation[] = [
  { id: 'op_recon', kind: 'reconcile', params: { left_ref: 'bi', right_ref: 'cqt', key: ['MAP'], compare_fields: ['Amt'], tolerance: 0, key_normalize: ['trim'] } }, // 0 editable reconcile
  { id: 'op_agg', kind: 'aggregate', params: { group_by: ['k'], aggregations: [{ field: 'amt', func: 'sum', as: 'sum_amt' }] } }, // 1 editable group
  { id: 'op_derive', kind: 'derive_column', params: { derivations: [{ as: 'CL', expr: 'a - b' }] } }, // 2 editable derive
  { id: 'op_norm', kind: 'transform', params: { rules: [{ type: 'normalize', field: 'Ngày', ops: ['date'], date_format: 'dd/MM/yyyy' }] } }, // 3 editable normalize
  { id: 'op_join', kind: 'merge', input_ref: ['a', 'b'], params: { mode: 'join', join_how: 'left', join_key: ['k'] } }, // 4 editable join
  { id: 'op_pivot', kind: 'pivot', params: { index: ['a'], columns: ['b'], values: ['c'], aggfunc: 'sum' } }, // 5 editable pivot
  { id: 'op_fetch', kind: 'fetch', params: { source: 'api' } }, // 6 read-only
  { id: 'op_concat', kind: 'merge', params: { mode: 'concat', expected_parts: 2 } }, // 7 editable concat-merge (P3)
  { id: 'op_multi', kind: 'transform', params: { rules: [{ type: 'rename', map: { a: 'b' } }, { type: 'cast', field: 'x', to_type: 'int' }] } }, // 8 read-only (multi-rule)
  { id: 'op_detect', kind: 'detect', params: { checks: [] } }, // 9 read-only
  { id: 'op_report', kind: 'report', params: { format: 'xlsx' } }, // 10 read-only
];

const SPEC: AgentSpec = {
  agent_id: 'an_x', name: 'An X', archetype: 'reconcile', mission: 'm', version: 1,
  inputs: [{ name: 'bi', type: 'table' }], outputs: [{ name: 'o', type: 'table' }],
  operations: OPS, acceptance_criteria: [],
} as unknown as AgentSpec;

// report (10) is now picker-editable (spec intake-naming-report-projection R-2) — its
// {format} round-trips, the ReportPicker lets the user fix the output projection.
const EDITABLE = [0, 1, 2, 3, 4, 5, 7, 10];
const READONLY = [6, 8, 9];

describe('AgentOpChainContainer — shared-core wiring for spec.operations[]', () => {
  beforeEach(() => vi.clearAllMocks());

  it('renders every op-kind as an editable picker or a read-only summary (1:1 core rows)', () => {
    wrap(<AgentOpChainContainer spec={SPEC} onOperationsChange={vi.fn()} />);
    for (const i of EDITABLE) {
      const row = screen.getByTestId(`op-row-${i}`);
      expect(row.getAttribute('data-kind'), `op ${i} editable`).not.toBe('readonly');
      expect(within(row).queryByTestId(`op-summary-${i}`)).toBeNull();
    }
    for (const i of READONLY) {
      const row = screen.getByTestId(`op-row-${i}`);
      expect(row.getAttribute('data-kind'), `op ${i} read-only`).toBe('readonly');
      expect(within(row).getByTestId(`op-summary-${i}`)).toBeTruthy();
    }
    // each editable verb mounts its picker inside the core row.
    expect(screen.getByTestId('op-reconcile-key-0')).toBeTruthy();
    expect(screen.getByTestId('op-group-by-1')).toBeTruthy();
    expect(screen.getByTestId('op-derive-field-2')).toBeTruthy();
    expect(screen.getByTestId('op-normalize-field-3')).toBeTruthy();
    expect(screen.getByTestId('op-join-key-4')).toBeTruthy();
    expect(screen.getByTestId('op-pivot-index-5')).toBeTruthy();
    expect(screen.getByTestId('op-report-filename-10')).toBeTruthy();
    expect(screen.getByTestId('op-merge-expected-7')).toBeTruthy(); // P3 concat-merge picker
  });

  it('shows upstream provenance in the report picker without changing the column value', () => {
    const onOperationsChange = vi.fn();
    wrap(
      <AgentOpChainContainer
        spec={SPEC}
        upstreamColumns={[
          { column: 'sum_DueDebitAmount', sourceLabel: 'step 9 · from "An Khanh" (aggregate)' },
        ]}
        onOperationsChange={onOperationsChange}
      />,
    );

    const reportRow = screen.getByTestId('op-row-10');
    expect(within(reportRow).getByText('sum_DueDebitAmount')).toBeTruthy();
    expect(within(reportRow).getByText('— step 9 · from "An Khanh" (aggregate)')).toBeTruthy();

    fireEvent.click(within(reportRow).getByTestId('op-report-col-10-sum_DueDebitAmount'));
    const next = onOperationsChange.mock.calls.at(-1)![0] as SpecOperation[];
    expect(next[10]!.params!.columns).toEqual(['sum_DueDebitAmount']);
  });

  it('add (each kind) appends a valid fresh op of the right lowered kind', () => {
    const KIND_BY_VERB: Record<string, string> = {
      filter: 'transform', join: 'merge', group: 'aggregate', derive: 'derive_column',
      normalize: 'transform', reconcile: 'reconcile', pivot: 'pivot',
      merge: 'merge', dedupe: 'transform', rename: 'transform', cast: 'transform',
    };
    for (const verb of Object.keys(KIND_BY_VERB)) {
      const onOperationsChange = vi.fn();
      const { unmount } = wrap(<AgentOpChainContainer spec={SPEC} onOperationsChange={onOperationsChange} />);
      fireEvent.click(screen.getByTestId('op-add'));
      fireEvent.click(screen.getByTestId(`op-add-kind-${verb}`));
      expect(onOperationsChange).toHaveBeenCalledTimes(1);
      const next = onOperationsChange.mock.calls[0][0] as SpecOperation[];
      expect(next).toHaveLength(OPS.length + 1);
      const added = next[next.length - 1];
      expect(added.kind, `add ${verb}`).toBe(KIND_BY_VERB[verb]);
      expect(added.id).toMatch(/^op_/);
      unmount();
    }
  });

  it('remove splices the op out; move-up swaps adjacent ops (no mapped-reindex on the agent side)', () => {
    const onOperationsChange = vi.fn();
    wrap(<AgentOpChainContainer spec={SPEC} onOperationsChange={onOperationsChange} />);

    fireEvent.click(screen.getByTestId('op-remove-0'));
    let next = onOperationsChange.mock.calls.at(-1)![0] as SpecOperation[];
    expect(next).toHaveLength(OPS.length - 1);
    expect(next.find((o) => o.id === 'op_recon')).toBeUndefined();

    onOperationsChange.mockClear();
    fireEvent.click(screen.getByTestId('op-move-up-1')); // move op 1 (agg) above op 0 (recon)
    next = onOperationsChange.mock.calls.at(-1)![0] as SpecOperation[];
    expect(next[0].id).toBe('op_agg');
    expect(next[1].id).toBe('op_recon');
  });

  it('round-trip identity: editing the reconcile key and back reproduces the op byte-for-byte (key_normalize kept)', () => {
    // A controlled input won't fire onChange for an unchanged value, so prove the no-op
    // identity via edit→edit-back through a stateful parent: the final op MUST equal the
    // original byte-for-byte (the adapter guarantees this; the container must not corrupt it).
    const onChange = vi.fn();
    wrap(<StatefulHarness initial={SPEC} onChange={onChange} />);
    const keyInput = () => screen.getByTestId('op-reconcile-key-0') as HTMLInputElement;
    const original = keyInput().value; // 'MAP'
    fireEvent.change(keyInput(), { target: { value: 'TEMP' } });   // real edit
    fireEvent.change(keyInput(), { target: { value: original } }); // edit back
    const next = onChange.mock.calls.at(-1)![0] as SpecOperation[];
    expect(next[0].params).toEqual(OPS[0].params); // byte-identical round-trip
  });

  it('a real reconcile edit re-lowers + preserves siblings (key_normalize / compare_fields)', () => {
    const onOperationsChange = vi.fn();
    wrap(<AgentOpChainContainer spec={SPEC} onOperationsChange={onOperationsChange} />);
    fireEvent.change(screen.getByTestId('op-reconcile-left-0'), { target: { value: 'bi2' } });
    const next = onOperationsChange.mock.calls.at(-1)![0] as SpecOperation[];
    expect(next[0].params!.left_ref).toBe('bi2');
    expect(next[0].params!.key_normalize).toEqual(['trim']);
    expect(next[0].params!.compare_fields).toEqual(['Amt']);
    expect(next[0].params!.key).toEqual(['MAP']);
  });

  it('a real concat-merge edit (P3) re-lowers via the MergePicker preserving mode', () => {
    const onOperationsChange = vi.fn();
    wrap(<AgentOpChainContainer spec={SPEC} onOperationsChange={onOperationsChange} />);
    fireEvent.change(screen.getByTestId('op-merge-expected-7'), { target: { value: '5' } });
    const next = onOperationsChange.mock.calls.at(-1)![0] as SpecOperation[];
    expect(next[7].params).toEqual({ mode: 'concat', expected_parts: 5 }); // mode preserved, byte-exact
  });

  it('a per-rule transform edit (P3 dedupe) re-lowers + splices the rule byte-exact (strategy change)', () => {
    const dedupeSpec: AgentSpec = {
      ...SPEC, agent_id: 'an_dd',
      operations: [{ id: 'op_dd', kind: 'transform', params: { rules: [{ type: 'dedupe', key: ['sku'], strategy: 'keep_first' }] } }],
    };
    const onOperationsChange = vi.fn();
    wrap(<AgentOpChainContainer spec={dedupeSpec} onOperationsChange={onOperationsChange} />);
    // The DedupePicker mounts (the single dedupe rule is per-rule editable).
    expect(screen.getByTestId('op-dedupe-strategy-0')).toBeTruthy();
    fireEvent.change(screen.getByTestId('op-dedupe-strategy-0'), { target: { value: 'keep_last' } });
    const next = onOperationsChange.mock.calls.at(-1)![0] as SpecOperation[];
    expect((next[0].params!.rules as Array<Record<string, unknown>>)[0]).toEqual({ type: 'dedupe', key: ['sku'], strategy: 'keep_last' });
  });

  it('the self-save wrapper calls api.updateAgentSpec with the re-lowered ops + dispatches RELOAD', async () => {
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SPEC, version: 2 });
    const dispatch = vi.fn();
    wrap(
      <AgentOpChainContainer
        spec={SPEC}
        onOperationsChange={(ops) =>
          void api.updateAgentSpec('sid', 'aid', { ...SPEC, operations: ops }).then(() => dispatch({ type: 'RELOAD' }))
        }
      />,
    );
    fireEvent.change(screen.getByTestId('op-reconcile-left-0'), { target: { value: 'bi3' } });
    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const [sid, aid, savedSpec] = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls.at(-1)!;
    expect(sid).toBe('sid');
    expect(aid).toBe('aid');
    expect((savedSpec as AgentSpec).operations[0].params!.left_ref).toBe('bi3');
    await waitFor(() => expect(dispatch).toHaveBeenCalledWith({ type: 'RELOAD' }));
  });

  it('readOnly hides the structural controls + renders every op as a read-only summary', () => {
    wrap(<AgentOpChainContainer spec={SPEC} readOnly onOperationsChange={vi.fn()} />);
    expect(screen.queryByTestId('op-add')).toBeNull();
    expect(screen.queryByTestId('op-remove-0')).toBeNull();
    // even an editable verb renders a summary (the picker is suppressed while read-only).
    expect(screen.getByTestId('op-summary-0')).toBeTruthy();
    expect(screen.queryByTestId('op-reconcile-key-0')).toBeNull();
  });

  it('the friendly "no formula" note shows only when NO op is editable (headerHint)', () => {
    const fetchOnly: AgentSpec = { ...SPEC, agent_id: 'an_fetch', operations: [{ id: 'f', kind: 'fetch', params: { source: 'api' } }] };
    const { unmount } = wrap(<AgentOpChainContainer spec={fetchOnly} onOperationsChange={vi.fn()} />);
    expect(screen.getByTestId('agent-op-no-formula')).toBeInTheDocument();
    unmount();
    // a spec WITH an editable op shows no note.
    wrap(<AgentOpChainContainer spec={SPEC} onOperationsChange={vi.fn()} />);
    expect(screen.queryByTestId('agent-op-no-formula')).toBeNull();
  });

  // Bugfix teams-new-form-upload-op-affordance: for a form_upload ingest agent
  // (identity pass-through merge/concat op + input source:'upload'), the shared
  // editor must render UploadReceivePicker with the upload facets, NOT MergePicker.
  // The non-ingest merge case (concat-merge in SPEC at index 7, archetype 'reconcile')
  // must keep its MergePicker rendering — preservation §3.1.
  describe('ingest (form_upload) — UploadReceivePicker rendering (bugfix)', () => {
    function ingestSpec(overrides: Partial<AgentSpec> = {}): AgentSpec {
      const base: AgentSpec = {
        agent_id: 'an_phuc',
        name: 'An Phúc',
        archetype: 'form_upload',
        mission: 'Nhận tệp',
        version: 1,
        inputs: [{
          name: 'sales_ledger_upload',
          type: 'table',
          source: 'upload',
          required: true,
          accept: '*.xlsx',
          description: 'Sổ bán hàng tháng',
        }] as unknown as AgentSpec['inputs'],
        outputs: [{ name: 'sales_ledger_data', type: 'table' }],
        operations: [{
          id: 'op_ingest_sales',
          kind: 'merge',
          input_ref: 'sales_ledger_upload',
          params: { mode: 'concat' },
        }],
        acceptance_criteria: [],
      } as unknown as AgentSpec;
      return { ...base, ...overrides };
    }

    it('renders UploadReceivePicker (not MergePicker) with the upload facets for a single-file ingest agent', () => {
      const spec = ingestSpec();
      wrap(<AgentOpChainContainer spec={spec} onOperationsChange={vi.fn()} />);

      // The upload affordance replaces MergePicker.
      expect(screen.getByTestId('op-upload-receive-0')).toBeInTheDocument();
      expect(screen.queryByTestId('op-merge-expected-0')).toBeNull();
      expect(screen.queryByTestId('op-merge-on-missing-0')).toBeNull();

      // Facets surfaced from agent_spec.inputs[0].
      expect(screen.getByTestId('op-upload-receive-name-0')).toHaveTextContent('sales_ledger_upload');
      expect(screen.getByTestId('op-upload-receive-description-0')).toHaveTextContent('Sổ bán hàng tháng');
      expect(screen.getByTestId('op-upload-receive-accept-0')).toHaveTextContent('*.xlsx');

      // Single-file → advanced disclosure NOT rendered.
      const kind = screen.getByTestId('op-upload-receive-kind-0');
      expect(kind.getAttribute('data-multi')).toBeNull();
      expect(screen.queryByTestId('op-upload-receive-advanced-0')).toBeNull();
    });

    it('exposes the advanced merge disclosure (with MergePicker inside) for a multi-file (file[]) ingest agent', () => {
      const spec = ingestSpec({
        inputs: [{
          name: 'sales_folder_upload',
          type: 'file[]',
          source: 'upload',
          required: true,
          accept: '*.xlsx',
          description: 'Thư mục sổ bán hàng',
        }] as unknown as AgentSpec['inputs'],
        operations: [{
          id: 'op_ingest_folder',
          kind: 'merge',
          input_ref: 'sales_folder_upload',
          params: { mode: 'concat' },
        }],
      });
      wrap(<AgentOpChainContainer spec={spec} onOperationsChange={vi.fn()} />);

      // Upload affordance renders, kind flag marks multi.
      expect(screen.getByTestId('op-upload-receive-0')).toBeInTheDocument();
      expect(screen.getByTestId('op-upload-receive-kind-0').getAttribute('data-multi')).toBe('true');

      // Advanced disclosure appears but starts collapsed — MergePicker not mounted.
      const toggle = screen.getByTestId('op-upload-receive-advanced-toggle-0');
      expect(toggle).toBeInTheDocument();
      expect(toggle.getAttribute('aria-expanded')).toBe('false');
      expect(screen.queryByTestId('op-merge-expected-0')).toBeNull();

      // Opening the disclosure mounts MergePicker for round-trip-safe edits.
      fireEvent.click(toggle);
      expect(toggle.getAttribute('aria-expanded')).toBe('true');
      expect(screen.getByTestId('op-merge-expected-0')).toBeInTheDocument();
    });

    it('round-trip: opening advanced and editing expected_parts on a folder ingest re-lowers via merge (mode preserved)', () => {
      const spec = ingestSpec({
        inputs: [{
          name: 'folder_upload',
          type: 'file[]',
          source: 'upload',
          accept: '*.xlsx',
        }] as unknown as AgentSpec['inputs'],
        operations: [{
          id: 'op_ingest_folder',
          kind: 'merge',
          input_ref: 'folder_upload',
          params: { mode: 'concat' },
        }],
      });
      const onOperationsChange = vi.fn();
      wrap(<AgentOpChainContainer spec={spec} onOperationsChange={onOperationsChange} />);

      fireEvent.click(screen.getByTestId('op-upload-receive-advanced-toggle-0'));
      fireEvent.change(screen.getByTestId('op-merge-expected-0'), { target: { value: '3' } });

      const next = onOperationsChange.mock.calls.at(-1)![0] as SpecOperation[];
      expect(next[0].kind).toBe('merge');
      expect(next[0].params).toEqual({ mode: 'concat', expected_parts: 3 });
    });

    it('preservation: a non-ingest concat-merge (archetype "reconcile") still renders MergePicker unchanged', () => {
      // SPEC[7] is a concat-merge on an archetype "reconcile" agent (no upload input).
      // The bugfix must NOT switch it to UploadReceivePicker — §3.1 preservation.
      wrap(<AgentOpChainContainer spec={SPEC} onOperationsChange={vi.fn()} />);
      expect(screen.getByTestId('op-merge-expected-7')).toBeInTheDocument();
      expect(screen.queryByTestId('op-upload-receive-7')).toBeNull();
    });

    it('does not switch when archetype is form_upload but the op is NOT merge/concat', () => {
      // Defensive: a form_upload agent whose op is (hypothetically) a fetch stays
      // in its default rendering path — C(X) requires all three conjuncts.
      const oddSpec = ingestSpec({
        operations: [{ id: 'f', kind: 'fetch', params: { source: 'api' } }],
      });
      wrap(<AgentOpChainContainer spec={oddSpec} onOperationsChange={vi.fn()} />);
      expect(screen.queryByTestId('op-upload-receive-0')).toBeNull();
    });
  });
});
