// AgentSpecAdvanced — the "Chi tiết kỹ thuật (nâng cao)" disclosure of the per-agent edit form.
// It owns NO state: it reads the parent's `spec` and writes through `patch(updater)`. These tests
// drive a real controlled host (a tiny wrapper that holds the spec in useState and applies the
// updater) so we exercise EVERY add/remove/edit handler and assert the produced spec shape, plus
// the iteration section, the picker-editable-above counter, and the raw-ops filtering (only ops
// that are NOT picker-editable show in the raw list). The api (for the embedded ToolPicker +
// useBuilderKinds) is mocked so behaviour is deterministic.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { useState } from 'react';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    listTools: vi.fn().mockResolvedValue([]),
    getArchetypes: vi.fn().mockResolvedValue([]),
    getBuilderKinds: vi.fn().mockResolvedValue({
      op_kinds: ['merge', 'transform', 'reconcile', 'fetch', 'aggregate'],
      ac_kinds: ['invariant', 'row_count', 'output_schema'],
      step_types: ['transform'],
    }),
  },
}));

import { AgentSpecAdvanced } from '@/components/builder/AgentSpecAdvanced';
import { __resetBuilderKindsCache } from '@/hooks/useBuilderKinds';
import type { AgentSpec } from '@/types/agent-spec';

function baseSpec(over: Partial<AgentSpec> = {}): AgentSpec {
  return {
    agent_id: 'a1',
    name: 'An Test',
    archetype: 'transform',
    mission: 'm',
    inputs: [{ name: 'src', type: 'table' }],
    outputs: [{ name: 'out', type: 'table' }],
    operations: [],
    acceptance_criteria: [{ id: 'AC-1', kind: 'invariant', expect: 'rows>0' }],
    version: 1,
    ...over,
  };
}

/** A controlled host: keeps the spec in state + applies the pure updater (mirrors AgentSpecForm). */
function Host({ initial, disabled = false, onSpec }: { initial: AgentSpec; disabled?: boolean; onSpec?: (s: AgentSpec) => void }) {
  const [spec, setSpec] = useState<AgentSpec>(initial);
  const patch = (updater: (s: AgentSpec) => AgentSpec) =>
    setSpec((prev) => { const next = updater(prev); onSpec?.(next); return next; });
  return <AgentSpecAdvanced spec={spec} disabled={disabled} patch={patch} />;
}

function renderHost(initial: AgentSpec, opts: { disabled?: boolean; onSpec?: (s: AgentSpec) => void } = {}) {
  return render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <Host initial={initial} disabled={opts.disabled} onSpec={opts.onSpec} />
    </IntlProvider>,
  );
}

describe('AgentSpecAdvanced', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    __resetBuilderKindsCache();
  });

  it('renders the advanced disclosure with the existing input/output rows', () => {
    renderHost(baseSpec());
    expect(screen.getByTestId('agent-spec-advanced')).toBeInTheDocument();
    expect(screen.getByTestId('input-row-0')).toBeInTheDocument();
    expect((screen.getByTestId('input-name-0') as HTMLInputElement).value).toBe('src');
    expect(screen.getByTestId('output-row-0')).toBeInTheDocument();
    expect((screen.getByTestId('output-name-0') as HTMLInputElement).value).toBe('out');
  });

  it('add-input appends an empty input row', async () => {
    const onSpec = vi.fn();
    renderHost(baseSpec(), { onSpec });
    const user = userEvent.setup();
    await user.click(screen.getByTestId('add-input'));
    expect(await screen.findByTestId('input-row-1')).toBeInTheDocument();
    expect(onSpec).toHaveBeenLastCalledWith(expect.objectContaining({ inputs: [{ name: 'src', type: 'table' }, { name: '', type: '' }] }));
  });

  it('editing an input name + type writes through patch', async () => {
    const onSpec = vi.fn();
    renderHost(baseSpec(), { onSpec });
    const user = userEvent.setup();
    await user.clear(screen.getByTestId('input-name-0'));
    await user.type(screen.getByTestId('input-name-0'), 'bank');
    await waitFor(() => expect((screen.getByTestId('input-name-0') as HTMLInputElement).value).toBe('bank'));
    expect(onSpec.mock.calls.at(-1)![0].inputs[0].name).toBe('bank');

    await user.type(screen.getByTestId('input-type-0'), 'x');
    expect(onSpec.mock.calls.at(-1)![0].inputs[0].type).toBe('tablex');
  });

  it('remove-input drops the row', async () => {
    const onSpec = vi.fn();
    renderHost(baseSpec(), { onSpec });
    const user = userEvent.setup();
    await user.click(screen.getByTestId('remove-input-0'));
    await waitFor(() => expect(screen.queryByTestId('input-row-0')).not.toBeInTheDocument());
    expect(onSpec.mock.calls.at(-1)![0].inputs).toEqual([]);
  });

  it('add-output / remove-output mutate the outputs list', async () => {
    const onSpec = vi.fn();
    renderHost(baseSpec(), { onSpec });
    const user = userEvent.setup();
    await user.click(screen.getByTestId('add-output'));
    expect(await screen.findByTestId('output-row-1')).toBeInTheDocument();
    await user.click(screen.getByTestId('remove-output-1'));
    await waitFor(() => expect(screen.queryByTestId('output-row-1')).not.toBeInTheDocument());
    expect(onSpec.mock.calls.at(-1)![0].outputs).toEqual([{ name: 'out', type: 'table' }]);
  });

  it('add-operation appends a transform op (which then shows in the raw list)', async () => {
    const onSpec = vi.fn();
    renderHost(baseSpec(), { onSpec });
    const user = userEvent.setup();
    await user.click(screen.getByTestId('add-operation'));
    // A fresh transform op (no rules) is NOT picker-editable → it appears in the raw editor.
    expect(await screen.findByTestId('operation-row-0')).toBeInTheDocument();
    const last = onSpec.mock.calls.at(-1)![0];
    expect(last.operations).toHaveLength(1);
    expect(last.operations[0].kind).toBe('transform');
    expect(last.operations[0].id).toBeTruthy();
  });

  it('a picker-editable op is hidden from the raw list + counted in "editable above"', () => {
    // A bare same-name join (merge mode=join, only join_key) round-trips → picker-editable →
    // it is NOT rendered raw, and the "N steps editable above" hint counts it.
    const spec = baseSpec({
      operations: [
        { id: 'op_join', kind: 'merge', params: { mode: 'join', join_how: 'inner', join_key: ['k'] } },
        { id: 'op_fetch', kind: 'fetch', params: { url: 'https://x' } }, // NOT picker-editable → raw
      ],
    });
    renderHost(spec);
    // The fetch op shows raw (its index is preserved → operation-row-1).
    expect(screen.getByTestId('operation-row-1')).toBeInTheDocument();
    expect(screen.queryByTestId('operation-row-0')).not.toBeInTheDocument();
    // The editable-above hint counts the 1 picker-editable op.
    const hint = screen.getByTestId('agent-ops-editable-above');
    expect(hint).toHaveTextContent('1');
  });

  it('removing a raw op deletes it from spec.operations at the original index', async () => {
    const onSpec = vi.fn();
    const spec = baseSpec({
      operations: [
        { id: 'op_join', kind: 'merge', params: { mode: 'join', join_how: 'inner', join_key: ['k'] } }, // editable → hidden
        { id: 'op_fetch', kind: 'fetch', params: { url: 'https://x' } },                                // raw at index 1
      ],
    });
    renderHost(spec, { onSpec });
    const user = userEvent.setup();
    await user.click(screen.getByTestId('remove-operation-1'));
    const last = onSpec.mock.calls.at(-1)![0];
    // The join (index 0) survives, the fetch (index 1) is gone.
    expect(last.operations.map((o: { id: string }) => o.id)).toEqual(['op_join']);
  });

  it('editing a raw op description writes back at its original index', async () => {
    const onSpec = vi.fn();
    const spec = baseSpec({ operations: [{ id: 'op_fetch', kind: 'fetch', params: {} }] });
    renderHost(spec, { onSpec });
    const user = userEvent.setup();
    const descInput = screen.getByTestId('operation-row-0').querySelector('input')!;
    await user.type(descInput, 'Pull');
    const last = onSpec.mock.calls.at(-1)![0];
    expect(last.operations[0].description).toBe('Pull');
  });

  it('add-acceptance / remove-acceptance mutate acceptance_criteria', async () => {
    const onSpec = vi.fn();
    renderHost(baseSpec(), { onSpec });
    const user = userEvent.setup();
    await user.click(screen.getByTestId('add-acceptance'));
    expect(await screen.findByTestId('acceptance-row-1')).toBeInTheDocument();
    const added = onSpec.mock.calls.at(-1)![0];
    expect(added.acceptance_criteria).toHaveLength(2);

    await user.click(screen.getByTestId('remove-acceptance-1'));
    await waitFor(() => expect(screen.queryByTestId('acceptance-row-1')).not.toBeInTheDocument());
    expect(onSpec.mock.calls.at(-1)![0].acceptance_criteria).toHaveLength(1);
  });

  it('renders the iteration section + edits "over"; the remove button clears iteration', async () => {
    const onSpec = vi.fn();
    const spec = baseSpec({ iteration: { over: ['HCM', 'HNI'], as: 'region', bind_session_by: 'sid' } });
    renderHost(spec, { onSpec });
    const user = userEvent.setup();

    const overInput = screen.getByLabelText('Iterate over') as HTMLInputElement;
    expect(overInput.value).toBe('HCM, HNI');
    // The input value is derived from over.join(', '); typing char-by-char would collapse the
    // comma mid-stream, so set the whole value in one shot (deterministic for a CSV field).
    fireEvent.change(overInput, { target: { value: 'DAG, CTH' } });
    await waitFor(() => {
      const s = onSpec.mock.calls.at(-1)![0];
      expect(s.iteration.over).toEqual(['DAG', 'CTH']);
    });

    await user.click(screen.getByRole('button', { name: 'Remove iteration' }));
    const last = onSpec.mock.calls.at(-1)![0];
    expect(last.iteration).toBeUndefined();
  });

  it('disables every add/edit control when disabled=true', () => {
    renderHost(baseSpec(), { disabled: true });
    expect(screen.getByTestId('add-input')).toBeDisabled();
    expect(screen.getByTestId('add-output')).toBeDisabled();
    expect(screen.getByTestId('add-operation')).toBeDisabled();
    expect(screen.getByTestId('add-acceptance')).toBeDisabled();
    expect(screen.getByTestId('input-name-0')).toBeDisabled();
  });

  it('embeds the ToolPicker (renders its loading/empty state once the catalog resolves)', async () => {
    renderHost(baseSpec({ allowed_tools: [] }));
    // listTools resolves to [] → the picker shows its empty state.
    expect(await screen.findByTestId('tool-picker-empty')).toBeInTheDocument();
  });
});
