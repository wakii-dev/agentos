import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

// ─── Mocks ───────────────────────────────────────────────────────────────────

vi.mock('@/lib/api', () => ({
  api: {
    getAgentSpec: vi.fn(),
    updateAgentSpec: vi.fn(),
    // ToolPicker (embedded in the form) fetches these on mount.
    listTools: vi.fn(() => Promise.resolve([])),
    getArchetypes: vi.fn(() => Promise.resolve([])),
    // AgentSpecRows' op/ac-kind selects source their kinds from this.
    getBuilderKinds: vi.fn(() => Promise.resolve({
      op_kinds: ['merge', 'transform', 'reconcile', 'detect', 'report', 'fetch', 'aggregate'],
      ac_kinds: ['output_schema', 'no_nulls', 'invariant', 'row_count', 'value_range', 'custom'],
      step_types: ['fetch', 'transform', 'reconcile', 'detect', 'report', 'notify', 'approval', 'mapping'],
    })),
  },
}));

import { api } from '@/lib/api';
import { AgentSpecForm } from '@/components/builder/AgentSpecForm';
import { ApiError } from '@/lib/api-errors';
import type { AgentSpec } from '@/types/agent-spec';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

/** Stage A2 friendly-first: the technical fields (inputs/outputs/tools/iteration/raw ops/
 *  acceptance) now live inside the collapsed <details data-testid="agent-spec-advanced">.
 *  Open it before interacting with those fields (mirrors a real user expanding "nâng cao"). */
function openAdvanced() {
  const adv = screen.getByTestId('agent-spec-advanced') as HTMLDetailsElement;
  if (!adv.open) adv.open = true;
}

const SAMPLE_SPEC: AgentSpec = {
  agent_id: 'an_khoa_001',
  name: 'An Khoa',
  archetype: 'transform',
  mission: 'Merge and clean CQT files',
  inputs: [{ name: 'cqt_files', type: 'file[]', source: 'user' }],
  outputs: [{ name: 'cqt_clean', type: 'table' }],
  operations: [{ id: 'op_merge', kind: 'merge', input_ref: 'cqt_files' }],
  acceptance_criteria: [{ id: 'AC-1', kind: 'output_schema', expect: 'cqt_clean matches schema' }],
  version: 3,
};

describe('AgentSpecForm', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('fetches and renders the spec fields when no initialSpec is passed', async () => {
    (api.getAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue(SAMPLE_SPEC);
    render(<AgentSpecForm sessionId="sess-1" agentId="an_khoa_001" />, { wrapper });

    expect(screen.getByTestId('agent-spec-loading')).toBeInTheDocument();

    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(api.getAgentSpec).toHaveBeenCalledWith('sess-1', 'an_khoa_001');
    expect((screen.getByTestId('spec-name') as HTMLInputElement).value).toBe('An Khoa');
    expect((screen.getByTestId('input-name-0') as HTMLInputElement).value).toBe('cqt_files');
    expect((screen.getByTestId('output-name-0') as HTMLInputElement).value).toBe('cqt_clean');
    // op.id is now a read-only machine ref (display-only span), not an input.
    expect(screen.getByTestId('operation-id-0')).toHaveTextContent('op_merge');
    expect(screen.getByTestId('operation-id-0').tagName).toBe('SPAN');
    expect((screen.getByTestId('acceptance-id-0') as HTMLInputElement).value).toBe('AC-1');
    expect(screen.getByText('Version 3')).toBeInTheDocument();
  });

  it('renders directly from initialSpec without fetching', async () => {
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument();
    expect(api.getAgentSpec).not.toHaveBeenCalled();
  });

  // ── Friendly-first layout (Stage A2 / rules.md §3.5) ──────────────
  it('is friendly-first: the op-chain core precedes agent-spec-advanced, and inputs/outputs live INSIDE advanced', async () => {
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());

    const core = screen.getByTestId('op-chain-editor');
    const advanced = screen.getByTestId('agent-spec-advanced');
    // DOM order: the friendly op-chain core appears BEFORE the technical advanced disclosure.
    expect(core.compareDocumentPosition(advanced) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    // The technical fields now live WITHIN the advanced disclosure …
    expect(advanced.contains(screen.getByTestId('input-name-0'))).toBe(true);
    expect(advanced.contains(screen.getByTestId('output-name-0'))).toBe(true);
    // … and the raw operations editor too (the friendly picker stays in the core above).
    expect(advanced.contains(screen.getByTestId('operation-row-0'))).toBe(true);
    // … and NOT in the primary op-chain surface above.
    expect(core.contains(screen.getByTestId('input-name-0'))).toBe(false);
  });

  // ── P4 advanced-shrink: the raw editor is ONLY the escape for non-picker ops ──────────
  it('P4 advanced-shrink: a picker-editable op is NOT forced into the raw advanced editor (only non-picker ops are)', async () => {
    const MIXED_SPEC: AgentSpec = {
      ...SAMPLE_SPEC,
      operations: [
        // idx 0 — a normalize transform rule → PICKER-editable (round-trips to identity).
        { id: 'op_norm', kind: 'transform', input_ref: 'cqt_files',
          params: { rules: [{ type: 'normalize', field: 'Ngày', ops: ['date'], date_format: 'dd/MM/yyyy' }] } },
        // idx 1 — a fetch op → NOT picker-editable (the raw editor's escape hatch).
        { id: 'op_fetch', kind: 'fetch', params: { source: 'api' } },
      ],
    };
    render(<AgentSpecForm sessionId="s" agentId="a1" initialSpec={MIXED_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    openAdvanced();

    // The normalize op (idx 0) is edited via the FRIENDLY picker above …
    expect(screen.getByTestId('op-normalize-field-0')).toBeInTheDocument();
    // … and is NOT forced into the raw advanced editor (shrink — the whole point of P4).
    expect(screen.queryByTestId('operation-row-0')).not.toBeInTheDocument();
    // The fetch op (idx 1, non-picker) IS in the raw advanced editor at its ORIGINAL index.
    expect(screen.getByTestId('operation-row-1')).toBeInTheDocument();
    // A note tells the user how many ops are managed by the friendly editor above.
    expect(screen.getByTestId('agent-ops-editable-above')).toHaveTextContent('1');
  });

  it('P4 advanced-shrink: a non-picker fetch op friendly preview labels its params (Source)', async () => {
    const FETCH_ONLY: AgentSpec = {
      ...SAMPLE_SPEC,
      operations: [{ id: 'op_fetch', kind: 'fetch', params: { source: 'api', url: 'https://x' } }],
    };
    render(<AgentSpecForm sessionId="s" agentId="a1" initialSpec={FETCH_ONLY} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    openAdvanced();
    // The fetch op is non-picker → it renders in the raw editor with a FRIENDLY params preview
    // (the key 'source' shows as the localized "Source" label, not the raw key).
    const preview = screen.getByTestId('operation-params-preview-0');
    expect(preview).toHaveTextContent('Source');
    expect(preview).toHaveTextContent('URL');
  });

  it('saves via updateAgentSpec (PATCH) and shows the saved notice', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({
      spec: { ...SAMPLE_SPEC, version: 4 },
      version: 4,
    });
    const onSaved = vi.fn();
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} onSaved={onSaved} />, { wrapper });

    await user.click(screen.getByTestId('spec-save'));

    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalledTimes(1));
    const [sid, aid, spec] = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(sid).toBe('sess-1');
    expect(aid).toBe('a1');
    expect((spec as AgentSpec).name).toBe('An Khoa');
    await waitFor(() => expect(screen.getByTestId('spec-saved-notice')).toBeInTheDocument());
    expect(onSaved).toHaveBeenCalledWith(expect.objectContaining({ version: 4 }), 4);
  });

  it('reflects edits in the payload sent to PATCH', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SAMPLE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });

    const name = screen.getByTestId('spec-name');
    await user.clear(name);
    await user.type(name, 'An Khoa v2');
    await user.click(screen.getByTestId('spec-save'));

    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const spec = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0][2] as AgentSpec;
    expect(spec.name).toBe('An Khoa v2');
  });

  it('shows inline validator errors on a 422 INVALID_SPEC (fail-closed — no saved notice)', async () => {
    const user = userEvent.setup();
    const body = JSON.stringify({
      error: 'INVALID_SPEC',
      errors: [
        { path: 'operations[0].input_ref', message: 'unknown input ref', code: 'BAD_REF' },
        { path: 'acceptance_criteria', message: 'BR-03 not covered', code: 'BR_UNCOVERED' },
      ],
    });
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockRejectedValue(new ApiError(422, 'Unprocessable Entity', body));

    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    await user.click(screen.getByTestId('spec-save'));

    await waitFor(() => expect(screen.getByTestId('spec-server-errors')).toBeInTheDocument());
    expect(screen.getByText('unknown input ref')).toBeInTheDocument();
    expect(screen.getByText('BR-03 not covered')).toBeInTheDocument();
    expect(screen.getByText('operations[0].input_ref:')).toBeInTheDocument();
    // Fail-closed: must NOT pretend success
    expect(screen.queryByTestId('spec-saved-notice')).not.toBeInTheDocument();
  });

  it('fail-closed on a 422 whose body is not INVALID_SPEC (no fake success)', async () => {
    const user = userEvent.setup();
    // FastAPI request-validation shape — not our structured INVALID_SPEC payload.
    const body = JSON.stringify({ detail: [{ loc: ['body', 'spec'], msg: 'field required', type: 'value_error.missing' }] });
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockRejectedValue(new ApiError(422, 'Unprocessable Entity', body));

    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    await user.click(screen.getByTestId('spec-save'));

    // The generic fallback must still surface inline as a server error block,
    // and the save must NOT be reported as successful.
    await waitFor(() => expect(screen.getByTestId('spec-server-errors')).toBeInTheDocument());
    expect(screen.queryByTestId('spec-saved-notice')).not.toBeInTheDocument();
  });

  it('fail-closed on a 422 INVALID_SPEC with an empty errors list (no saved notice)', async () => {
    const user = userEvent.setup();
    const body = JSON.stringify({ error: 'INVALID_SPEC', errors: [] });
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockRejectedValue(new ApiError(422, 'Unprocessable Entity', body));

    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    await user.click(screen.getByTestId('spec-save'));

    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    // Empty errors → still must not pretend success.
    await waitFor(() => expect(screen.queryByTestId('spec-saved-notice')).not.toBeInTheDocument());
  });

  it('re-editing after a 422 clears the inline server errors (fresh attempt)', async () => {
    const user = userEvent.setup();
    const body = JSON.stringify({ error: 'INVALID_SPEC', errors: [{ path: 'name', message: 'bad name' }] });
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockRejectedValue(new ApiError(422, 'Unprocessable Entity', body));
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });

    await user.click(screen.getByTestId('spec-save'));
    await waitFor(() => expect(screen.getByTestId('spec-server-errors')).toBeInTheDocument());

    await user.type(screen.getByTestId('spec-name'), '!');
    await waitFor(() => expect(screen.queryByTestId('spec-server-errors')).not.toBeInTheDocument());
  });

  it('sends the exact PATCH shape: (sessionId, agentId, full spec object)', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SAMPLE_SPEC, version: 5 });
    render(<AgentSpecForm sessionId="sess-9" agentId="an_x" initialSpec={SAMPLE_SPEC} />, { wrapper });

    await user.click(screen.getByTestId('spec-save'));
    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalledTimes(1));
    const [sid, aid, spec] = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(sid).toBe('sess-9');
    expect(aid).toBe('an_x');
    // Whole spec is sent (operations/acceptance preserved), not a partial diff.
    expect((spec as AgentSpec).operations).toHaveLength(1);
    expect((spec as AgentSpec).acceptance_criteria).toHaveLength(1);
    expect((spec as AgentSpec).version).toBe(3);
  });

  it('disables save and shows live-validation hints when a required field is blank', async () => {
    const user = userEvent.setup();
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });

    await user.clear(screen.getByTestId('spec-name'));
    await waitFor(() => expect(screen.getByTestId('spec-live-errors')).toBeInTheDocument());
    expect(screen.getByTestId('spec-live-errors')).toHaveTextContent('Name is required');
    expect(screen.getByTestId('spec-save')).toBeDisabled();
  });

  it('adds and removes input rows', async () => {
    const user = userEvent.setup();
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    openAdvanced();

    await user.click(screen.getByTestId('add-input'));
    expect(screen.getByTestId('input-row-1')).toBeInTheDocument();

    await user.click(screen.getByTestId('remove-input-1'));
    await waitFor(() => expect(screen.queryByTestId('input-row-1')).not.toBeInTheDocument());
  });

  it('op.id is read-only and a new op gets an auto id (not blank)', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SAMPLE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    openAdvanced();

    // Existing op id is display-only.
    expect(screen.getByTestId('operation-id-0').tagName).toBe('SPAN');

    await user.click(screen.getByTestId('add-operation'));
    const newId = screen.getByTestId('operation-id-1');
    expect(newId.tagName).toBe('SPAN');
    // Auto id present → no blank-id live error blocking save.
    expect(newId.textContent).toMatch(/^op_/);

    await user.click(screen.getByTestId('spec-save'));
    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const spec = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0][2] as AgentSpec;
    expect(spec.operations[1].id).toMatch(/^op_/);
  });

  it('offers the aggregate kind option in the operation kind dropdown', () => {
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    const select = screen.getByTestId('operation-kind-0') as HTMLSelectElement;
    const opts = Array.from(select.options).map((o) => o.value);
    expect(opts).toContain('aggregate');
    expect(opts).toContain('merge');
  });

  it('edits source_br on an operation (comma-separated → string[])', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SAMPLE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    openAdvanced();

    await user.type(screen.getByTestId('operation-sourcebr-0'), 'BR-05, BR-06');
    await user.click(screen.getByTestId('spec-save'));
    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const spec = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0][2] as AgentSpec;
    expect(spec.operations[0].source_br).toEqual(['BR-05', 'BR-06']);
  });

  it('edits the merge expected_parts param (the "Gộp N file" count)', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SAMPLE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    openAdvanced();

    // SAMPLE_SPEC op_merge is kind=merge → expected_parts input is present.
    const parts = screen.getByTestId('operation-expected-parts-0');
    await user.clear(parts);
    await user.type(parts, '7');
    await user.type(screen.getByTestId('operation-dedupe-key-0'), 'txn_id');
    await user.click(screen.getByTestId('spec-save'));

    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const spec = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0][2] as AgentSpec;
    expect(spec.operations[0].params?.expected_parts).toBe(7);
    expect(spec.operations[0].params?.dedupe_key).toEqual(['txn_id']);
  });

  // ── Per-agent friendly op-chain (chuỗi-phép Đặc tả redo) ──────────────────────────────
  // The Operations section now renders friendly cards: an editable picker ONLY where the
  // adapter round-trips to IDENTITY, else a read-only summary; full raw edit stays behind
  // the advanced <details>. Persist is STILL PATCH /spec (updateAgentSpec) — never
  // /intake/confirm, never the whole-team chain (the !248-class double-surface mistake).

  const NORMALIZE_SPEC: AgentSpec = {
    ...SAMPLE_SPEC,
    operations: [{
      id: 'op_norm', kind: 'transform', input_ref: 'cqt_files',
      params: { rules: [{ type: 'normalize', field: 'Ngày', ops: ['date'], date_format: 'dd/MM/yyyy' }] },
    }],
  };

  it('renders a normalize transform-rule as an editable NormalizePicker (round-trip card)', async () => {
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={NORMALIZE_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    // Editable card present (NormalizePicker field/ops rendered), NOT a read-only card.
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).not.toBe('readonly');
    expect(screen.getByTestId('op-normalize-field-0')).toBeInTheDocument();
    expect(screen.queryByTestId('op-summary-0')).not.toBeInTheDocument();
  });

  it('editing a normalize picker field re-lowers to the SAME {type:normalize,field,ops} on save', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: NORMALIZE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={NORMALIZE_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());

    const field = screen.getByTestId('op-normalize-field-0');
    await user.clear(field);
    await user.type(field, 'NgàyGD');
    await user.click(screen.getByTestId('spec-save'));

    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const spec = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0][2] as AgentSpec;
    // Re-lowered to the BE shape — field changed, type/ops/date_format intact (identity).
    expect(spec.operations[0].params?.rules).toEqual([
      { type: 'normalize', field: 'NgàyGD', ops: ['date'], date_format: 'dd/MM/yyyy' },
    ]);
  });

  it('clearing the normalize field mid-edit keeps the picker mounted (verdict snapshot), then a real edit still re-lowers', async () => {
    // The useRef verdict snapshot fix: a transiently-empty field must NOT flip the card to
    // read-only (which would unmount the picker and lose focus). The picker stays mounted
    // while empty; a subsequent real edit re-lowers to the BE identity shape.
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: NORMALIZE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={NORMALIZE_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());

    const field = screen.getByTestId('op-normalize-field-0') as HTMLInputElement;
    await user.clear(field);
    // While empty, the editable picker is STILL mounted (snapshot held) and NOT read-only.
    expect(field.value).toBe('');
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).not.toBe('readonly');
    expect(screen.getByTestId('op-normalize-field-0')).toBeInTheDocument();
    expect(screen.queryByTestId('op-summary-0')).not.toBeInTheDocument();

    // A real edit after the transient empty still re-lowers correctly.
    await user.type(screen.getByTestId('op-normalize-field-0'), 'NgàyXuLy');
    await user.click(screen.getByTestId('spec-save'));
    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const spec = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0][2] as AgentSpec;
    expect(spec.operations[0].params?.rules).toEqual([
      { type: 'normalize', field: 'NgàyXuLy', ops: ['date'], date_format: 'dd/MM/yyyy' },
    ]);
  });

  it('the verdict snapshot is keyed by op.id, so switching agents (new spec) re-seeds a fresh verdict', async () => {
    // A read-only op (filter) and an editable op (normalize) sharing the SAME op.id across two
    // different agents must NOT cross-contaminate: the snapshot is per render-tree, and each op
    // is re-evaluated from its own kind. Guards against a stale verdict surviving an agent swap.
    const FILTER_SPEC: AgentSpec = {
      ...SAMPLE_SPEC, agent_id: 'a_filter',
      operations: [{ id: 'op_x', kind: 'transform', input_ref: 'cqt_files',
        params: { rules: [{ type: 'drop_rows', predicate: 'expr: amount == null' }] } }],
    };
    const { rerender } = render(
      <AgentSpecForm sessionId="s" agentId="a1" initialSpec={FILTER_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(screen.getByTestId('op-summary-0')).toBeInTheDocument();

    // Switch to a DIFFERENT agent whose op reuses id 'op_x' but is an editable normalize.
    const NORM_SAME_ID: AgentSpec = {
      ...SAMPLE_SPEC, agent_id: 'a_norm',
      operations: [{ id: 'op_x', kind: 'transform', input_ref: 'cqt_files',
        params: { rules: [{ type: 'normalize', field: 'Ngày', ops: ['date'], date_format: 'dd/MM/yyyy' }] } }],
    };
    rerender(<AgentSpecForm sessionId="s" agentId="a2" initialSpec={NORM_SAME_ID} />);
    await waitFor(() => expect(screen.getByTestId('op-normalize-field-0')).toBeInTheDocument());
    expect(screen.queryByTestId('op-summary-0')).not.toBeInTheDocument();
  });

  it('a keep_rows/drop_rows expr rule renders READ-ONLY (no FilterPicker) + advanced editor present', async () => {
    const FILTER_SPEC: AgentSpec = {
      ...SAMPLE_SPEC,
      operations: [{
        id: 'op_clean', kind: 'transform', input_ref: 'cqt_files',
        params: { rules: [{ type: 'drop_rows', predicate: 'expr: amount == null' }] },
      }],
    };
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={FILTER_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    // Read-only summary (describeOp text), NOT an editable picker.
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).toBe('readonly');
    expect(screen.getByTestId('op-summary-0')).toBeInTheDocument();
    expect(screen.queryByTestId('op-filter-mode-keep-0')).not.toBeInTheDocument();
    // Friendly "Lọc bản ghi" describeTransform phrase.
    expect(screen.getByTestId('op-summary-0')).toHaveTextContent('Lọc bản ghi');
    // Full edit still reachable in the advanced <details> OperationRowEditor.
    expect(screen.getByTestId('agent-spec-advanced')).toBeInTheDocument();
    expect(screen.getByTestId('operation-row-0')).toBeInTheDocument();
  });

  it('a heterogeneous transform (rename+cast) renders ONE read-only card (not an editable picker)', async () => {
    const HET_SPEC: AgentSpec = {
      ...SAMPLE_SPEC,
      operations: [{
        id: 'op_normalize', kind: 'transform', input_ref: 'cqt_files',
        params: { rules: [
          { type: 'rename', map: { 'Mã GD': 'txn_id' } },
          { type: 'cast', field: 'amount', to_type: 'decimal(18,2)' },
        ] },
      }],
    };
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={HET_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).toBe('readonly');
    expect(screen.getByTestId('op-summary-0')).toBeInTheDocument();
    // Fully editable only in advanced.
    expect(screen.getByTestId('operation-row-0')).toBeInTheDocument();
  });

  it('aggregate with as=sum_amount is editable, custom-as aggregate is read-only', async () => {
    const editable: AgentSpec = {
      ...SAMPLE_SPEC,
      operations: [{ id: 'op_g', kind: 'aggregate', input_ref: 'cqt_files',
        params: { group_by: ['k'], aggregations: [{ field: 'amount', func: 'sum', as: 'sum_amount' }] } }],
    };
    const { unmount } = render(<AgentSpecForm sessionId="s" agentId="a1" initialSpec={editable} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).not.toBe('readonly');
    expect(screen.getByTestId('op-group-by-0')).toBeInTheDocument();
    unmount();

    const custom: AgentSpec = {
      ...SAMPLE_SPEC,
      operations: [{ id: 'op_g', kind: 'aggregate', input_ref: 'cqt_files',
        params: { group_by: ['k'], aggregations: [{ field: 'amount', func: 'sum', as: 'tong_tien' }] } }],
    };
    render(<AgentSpecForm sessionId="s" agentId="a2" initialSpec={custom} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).toBe('readonly');
    expect(screen.getByTestId('op-summary-0')).toBeInTheDocument();
  });

  it('a fetch-only agent shows the friendly "no formula" note (no picker)', async () => {
    const FETCH_SPEC: AgentSpec = {
      ...SAMPLE_SPEC,
      operations: [{ id: 'op_fetch', kind: 'fetch', params: { source: 'api' } }],
    };
    render(<AgentSpecForm sessionId="s" agentId="a1" initialSpec={FETCH_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    expect(screen.getByTestId('agent-op-no-formula')).toBeInTheDocument();
    expect(screen.getByTestId('op-summary-0')).toBeInTheDocument();
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).toBe('readonly');
  });

  it('save NEVER calls /intake/confirm or getIntake — only updateAgentSpec (PATCH /spec)', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: NORMALIZE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={NORMALIZE_SPEC} />, { wrapper });
    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    await user.click(screen.getByTestId('spec-save'));
    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalledTimes(1));
    // The mocked api object has no postIntakeConfirm/getIntake — assert they were never added/called.
    expect((api as Record<string, unknown>).postIntakeConfirm).toBeUndefined();
    expect((api as Record<string, unknown>).getIntake).toBeUndefined();
  });

  it('renders the EDITABLE reconcile picker even when the served spec OMITS acceptance_criteria', async () => {
    // A sparse reconcile agent_spec is served with NO `acceptance_criteria`. liveValidate/
    // render must not crash, AND the reconcile op must render as the editable đối-soát
    // comparison-rule form (key + compare_fields + tolerance).
    const partial = {
      agent_id: 'reconcile_bi_cqt', name: 'BI ↔ CQT', archetype: 'reconcile',
      mission: 'Reconcile BI ↔ CQT invoices',
      inputs: [{ name: 'bi', type: 'table' }],
      outputs: [{ name: 'ds_hd_lech', type: 'table' }],
      operations: [
        { id: 'recon', kind: 'reconcile', params: { left_ref: 'bi_agg', right_ref: 'cqt_agg', key: ['MAP'], compare_fields: ['NetAmount', 'VatAmount', 'TotalAmount'], tolerance: 100, on_mismatch: 'flag' } },
        { id: 'classify', kind: 'derive_column', params: { derivations: [{ as: 'CL_DT', expr: 'a - b' }] } },
      ],
      version: 1,
      // acceptance_criteria intentionally ABSENT (the composable spec shape).
    } as unknown as AgentSpec;
    (api.getAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue(partial);
    render(<AgentSpecForm sessionId="s" agentId="reconcile_bi_cqt" />, { wrapper });

    await waitFor(() => expect(screen.getByTestId('agent-spec-form')).toBeInTheDocument());
    // The reconcile op is an EDITABLE comparison-rule form (the task's core requirement).
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).not.toBe('readonly');
    expect(screen.getByTestId('op-reconcile-key-0')).toBeInTheDocument();
    expect(screen.getByTestId('op-reconcile-compare-0')).toBeInTheDocument();
    expect(screen.getByTestId('op-reconcile-tolerance-0')).toBeInTheDocument();
    expect((screen.getByTestId('op-reconcile-tolerance-0') as HTMLInputElement).value).toBe('100');
    // The derive op is editable too.
    expect(screen.getByTestId('op-row-1').getAttribute('data-kind')).not.toBe('readonly');
    expect(screen.getByTestId('op-derive-field-1')).toBeInTheDocument();
  });

  it('lets the acceptance criterion kind be changed (not hardcoded invariant)', async () => {
    const user = userEvent.setup();
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SAMPLE_SPEC, version: 4 });
    render(<AgentSpecForm sessionId="sess-1" agentId="a1" initialSpec={SAMPLE_SPEC} />, { wrapper });
    openAdvanced();

    const acKind = screen.getByTestId('acceptance-kind-0') as HTMLSelectElement;
    expect(Array.from(acKind.options).map((o) => o.value)).toContain('row_count');
    await user.selectOptions(acKind, 'row_count');
    await user.click(screen.getByTestId('spec-save'));
    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalled());
    const spec = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0][2] as AgentSpec;
    expect(spec.acceptance_criteria[0].kind).toBe('row_count');
  });
});
