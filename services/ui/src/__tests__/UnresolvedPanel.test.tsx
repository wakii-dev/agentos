// intake-resolvable-inputs (T-6): the "Cần bạn xác nhận" panel (UnresolvedPanel) surfaces
// the degraded build's resolvable gaps and resolves each through the SHARED surface:
//   • kind==='source_choice' → a labelled <select> of the source DISPLAY-names (writes from_ref);
//   • kind==='op_param'      → the shared OpChainEditorCore mounted on that union step
//     (co-located via step_id) so the user fills union_columns/as through the UnionPicker.
// Also: an empty gap list renders nothing (there is nothing to confirm). Deterministic —
// the panel is presentational; the re-build side-effects live in the IntakePanel host.
import { describe, it, expect, vi } from 'vitest';
import { render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import type { Unresolved } from '@/lib/api';
import { UnresolvedPanel, gapFilled, allGapsFilled } from '@/pages-next/teamCreation/UnresolvedPanel';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const sourceGap: Unresolved = {
  step_id: 'T1', transform_index: 0, kind: 'source_choice',
  label: "Bước 'filter' đọc dữ liệu từ nguồn nào?", field: 'from_ref',
  options: ['BC_113_BRAVO', 'Report FRT'],
};
const unionGap: Unresolved = {
  step_id: 'T5', transform_index: 4, kind: 'op_param',
  label: 'Chọn cột khóa từ mỗi nguồn', field: 'union_columns', options: [],
};
// join_inputs (spec intake-branch-wiring-trial-gate R-2): a 2-input op naming BOTH branches.
const joinGap: Unresolved = {
  step_id: 'T3', transform_index: 2, kind: 'join_inputs',
  label: "Bước 'join' chưa rõ nối hai nhánh nào", field: 'join_refs',
  options: ['BC_113_BRAVO', 'Report FRT', 'T1'],
};

// A raw intake whose transforms co-locate with the gaps (index 0 = filter, index 4 = union).
const intake = {
  transforms: [
    { op: 'filter', params: {}, from_ref: '' },
    { op: 'filter', params: {} },
    { op: 'group', params: {} },
    { op: 'normalize', params: {} },
    { op: 'merge', params: { mode: 'union', union_columns: [] } },
  ],
};

describe('UnresolvedPanel — "Cần bạn xác nhận" (R-3/R-5)', () => {
  it('renders nothing when there are no gaps', () => {
    const { container } = render(
      <UnresolvedPanel unresolved={[]} intake={intake} columns={[]} onResolveSource={vi.fn()} onResolveUnion={vi.fn()} onResolveJoin={vi.fn()} onApply={vi.fn()} />,
      { wrapper },
    );
    expect(container).toBeEmptyDOMElement();
    expect(screen.queryByTestId('unresolved-panel')).toBeNull();
  });

  it('renders a source_choice <select> of options + an op_param union editor mount', () => {
    render(
      <UnresolvedPanel
        unresolved={[sourceGap, unionGap]}
        intake={intake}
        columns={['PaymentRequestCode', 'Mã đối soát']}
        onResolveSource={vi.fn()}
        onResolveUnion={vi.fn()} onResolveJoin={vi.fn()}
        onApply={vi.fn()}
      />,
      { wrapper },
    );
    expect(screen.getByTestId('unresolved-panel')).toBeInTheDocument();
    // The pre-localized VI label renders as-is.
    expect(screen.getByText("Bước 'filter' đọc dữ liệu từ nguồn nào?")).toBeInTheDocument();

    // source_choice → a labelled <select> carrying both source display-names.
    const select = screen.getByTestId('unresolved-source-select-0') as HTMLSelectElement;
    expect(select).toBeInTheDocument();
    expect(select).toHaveAccessibleName(); // a11y: aria-label present
    expect(within(select).getByRole('option', { name: 'BC_113_BRAVO' })).toBeInTheDocument();
    expect(within(select).getByRole('option', { name: 'Report FRT' })).toBeInTheDocument();

    // op_param → the shared op-chain editor mounts on that step (co-located via step_id),
    // rendering the UnionPicker (op-union-*) — NOT a bespoke per-step editor (INV-2).
    const unionMount = screen.getByTestId('unresolved-union-editor-4');
    expect(unionMount).toBeInTheDocument();
    expect(within(unionMount).getByTestId('op-union-0')).toBeInTheDocument();
  });

  it('choosing a source calls onResolveSource with the chosen DISPLAY-name', async () => {
    const onResolveSource = vi.fn();
    render(
      <UnresolvedPanel
        unresolved={[sourceGap]}
        intake={intake}
        columns={[]}
        onResolveSource={onResolveSource}
        onResolveUnion={vi.fn()} onResolveJoin={vi.fn()}
        onApply={vi.fn()}
      />,
      { wrapper },
    );
    await userEvent.selectOptions(screen.getByTestId('unresolved-source-select-0'), 'Report FRT');
    expect(onResolveSource).toHaveBeenCalledWith(sourceGap, 'Report FRT');
  });

  it('editing a union key column calls onResolveUnion with the picker params', async () => {
    const onResolveUnion = vi.fn();
    render(
      <UnresolvedPanel
        unresolved={[unionGap]}
        intake={intake}
        columns={['PaymentRequestCode']}
        onResolveSource={vi.fn()}
        onResolveUnion={onResolveUnion} onResolveJoin={vi.fn()}
        onApply={vi.fn()}
      />,
      { wrapper },
    );
    // Type a key column into the first union combobox → the UnionPicker patches params.
    await userEvent.type(screen.getByTestId('op-union-col-0-0'), 'X');
    expect(onResolveUnion).toHaveBeenCalled();
    const [gapArg, paramsArg] = onResolveUnion.mock.calls[onResolveUnion.mock.calls.length - 1];
    expect(gapArg).toEqual(unionGap);
    expect(paramsArg.mode).toBe('union');
    expect(Array.isArray(paramsArg.union_columns)).toBe(true);
  });
});

// intake-resolvable-inputs (Pass 2 consolidation): the BATCH-resolve gate. The rebuild is a
// SINGLE re-submit of the fully-picked intake — the "Áp dụng" control is DISABLED until EVERY
// unresolved item has a pick, so a partial rebuild (which would orphan a source mid-resolution)
// can NEVER fire. A single pick STAGES (calls onResolve*) but never auto-rebuilds (onApply).
describe('UnresolvedPanel — batch-apply gate (Áp dụng)', () => {
  // Same 5-transform shape, but with the source_choice + union gaps ALREADY picked.
  const intakeFilled = {
    transforms: [
      { op: 'filter', params: {}, from_ref: 'BC_113_BRAVO' },
      { op: 'filter', params: {} },
      { op: 'group', params: {} },
      { op: 'normalize', params: {} },
      { op: 'merge', params: { mode: 'union', union_columns: ['PaymentRequestCode', 'Mã đối soát'] } },
    ],
  };

  it('disables Áp dụng (with an a11y hint) until EVERY gap has a pick', () => {
    render(
      <UnresolvedPanel
        unresolved={[sourceGap, unionGap]}
        intake={intake}                 // unfilled: from_ref '' + union_columns []
        columns={[]}
        onResolveSource={vi.fn()}
        onResolveUnion={vi.fn()} onResolveJoin={vi.fn()}
        onApply={vi.fn()}
      />,
      { wrapper },
    );
    const apply = screen.getByTestId('unresolved-apply');
    expect(apply).toBeDisabled();
    // a11y: the disabled control is described by the hint explaining WHY.
    expect(apply).toHaveAttribute('aria-describedby', 'unresolved-apply-hint');
    expect(screen.getByTestId('unresolved-apply-hint')).toBeInTheDocument();
  });

  it('a PARTIAL fill keeps Áp dụng disabled — no partial rebuild can orphan a source', () => {
    // Source picked (from_ref set) but the union columns are still empty → NOT all filled.
    const partial = {
      transforms: [
        { op: 'filter', params: {}, from_ref: 'BC_113_BRAVO' },
        { op: 'filter', params: {} },
        { op: 'group', params: {} },
        { op: 'normalize', params: {} },
        { op: 'merge', params: { mode: 'union', union_columns: [] } },
      ],
    };
    const onApply = vi.fn();
    render(
      <UnresolvedPanel
        unresolved={[sourceGap, unionGap]}
        intake={partial}
        columns={[]}
        onResolveSource={vi.fn()}
        onResolveUnion={vi.fn()} onResolveJoin={vi.fn()}
        onApply={onApply}
      />,
      { wrapper },
    );
    expect(screen.getByTestId('unresolved-apply')).toBeDisabled();
    expect(onApply).not.toHaveBeenCalled();
  });

  it('enables Áp dụng once EVERY gap has a pick; clicking rebuilds exactly ONCE', async () => {
    const onApply = vi.fn();
    render(
      <UnresolvedPanel
        unresolved={[sourceGap, unionGap]}
        intake={intakeFilled}
        columns={['PaymentRequestCode', 'Mã đối soát']}
        onResolveSource={vi.fn()}
        onResolveUnion={vi.fn()} onResolveJoin={vi.fn()}
        onApply={onApply}
      />,
      { wrapper },
    );
    const apply = screen.getByTestId('unresolved-apply');
    expect(apply).toBeEnabled();
    // No hint once every gap is picked (nothing left to explain).
    expect(screen.queryByTestId('unresolved-apply-hint')).toBeNull();
    await userEvent.click(apply);
    expect(onApply).toHaveBeenCalledTimes(1);   // ONE batch rebuild, never per-pick
  });

  it('choosing a source STAGES the pick but does NOT auto-rebuild (batch, not per-pick)', async () => {
    const onResolveSource = vi.fn();
    const onApply = vi.fn();
    render(
      <UnresolvedPanel
        unresolved={[sourceGap, unionGap]}
        intake={intake}                 // union still unfilled → Áp dụng stays disabled
        columns={[]}
        onResolveSource={onResolveSource}
        onResolveUnion={vi.fn()} onResolveJoin={vi.fn()}
        onApply={onApply}
      />,
      { wrapper },
    );
    await userEvent.selectOptions(screen.getByTestId('unresolved-source-select-0'), 'Report FRT');
    expect(onResolveSource).toHaveBeenCalledWith(sourceGap, 'Report FRT');  // staged
    expect(onApply).not.toHaveBeenCalled();                                 // NOT rebuilt
    expect(screen.getByTestId('unresolved-apply')).toBeDisabled();          // union gap remains
  });
});

// intake-branch-wiring-trial-gate (R-2): a join_inputs gap needs TWO branch picks. The panel
// renders two selectors (left/right) writing transforms[i].left_ref/right_ref; the batch-apply
// gate stays closed until BOTH are picked AND distinct (a self-join is a mis-pick, not done).
describe('UnresolvedPanel — join_inputs (R-2)', () => {
  const joinIntake = {
    transforms: [
      { op: 'filter', params: {}, from_ref: 'BC_113_BRAVO' },
      { op: 'filter', params: {} },
      { op: 'join', params: { left_on: ['k'], right_on: ['k'] } },  // index 2 == joinGap
      { op: 'normalize', params: {} },
      { op: 'merge', params: {} },
    ],
  };

  it('renders TWO branch <select>s carrying the options', () => {
    render(
      <UnresolvedPanel
        unresolved={[joinGap]} intake={joinIntake} columns={[]}
        onResolveSource={vi.fn()} onResolveUnion={vi.fn()} onResolveJoin={vi.fn()} onApply={vi.fn()}
      />,
      { wrapper },
    );
    const left = screen.getByTestId('unresolved-join-left-2') as HTMLSelectElement;
    const right = screen.getByTestId('unresolved-join-right-2') as HTMLSelectElement;
    expect(left).toHaveAccessibleName();
    expect(right).toHaveAccessibleName();
    expect(within(left).getByRole('option', { name: 'Report FRT' })).toBeInTheDocument();
    expect(within(right).getByRole('option', { name: 'T1' })).toBeInTheDocument();
  });

  it('picking a branch calls onResolveJoin with the current (left,right) pair', async () => {
    const onResolveJoin = vi.fn();
    render(
      <UnresolvedPanel
        unresolved={[joinGap]} intake={joinIntake} columns={[]}
        onResolveSource={vi.fn()} onResolveUnion={vi.fn()} onResolveJoin={onResolveJoin} onApply={vi.fn()}
      />,
      { wrapper },
    );
    await userEvent.selectOptions(screen.getByTestId('unresolved-join-left-2'), 'BC_113_BRAVO');
    expect(onResolveJoin).toHaveBeenLastCalledWith(joinGap, 'BC_113_BRAVO', '');
    await userEvent.selectOptions(screen.getByTestId('unresolved-join-right-2'), 'Report FRT');
    expect(onResolveJoin).toHaveBeenLastCalledWith(joinGap, '', 'Report FRT');
  });

  it('gapFilled: join_inputs needs BOTH refs, DISTINCT (self-join is not filled)', () => {
    const unfilled = { transforms: [{}, {}, { left_ref: 'A', right_ref: '' }] };
    const selfJoin = { transforms: [{}, {}, { left_ref: 'A', right_ref: 'A' }] };
    const filled = { transforms: [{}, {}, { left_ref: 'A', right_ref: 'B' }] };
    expect(gapFilled(joinGap, unfilled)).toBe(false);
    expect(gapFilled(joinGap, selfJoin)).toBe(false);
    expect(gapFilled(joinGap, filled)).toBe(true);
    // The batch-apply gate reflects it.
    expect(allGapsFilled([joinGap], filled)).toBe(true);
    expect(allGapsFilled([joinGap], selfJoin)).toBe(false);
  });
});
