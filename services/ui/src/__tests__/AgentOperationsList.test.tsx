// Stage A2 (rules.md §3.5): the Đề xuất proposal card edits the op-chain
// for REAL through the ONE SHARED AgentOpChainContainer — the same core AgentSpecForm and the
// intake panel use — replacing the old description-only inline editor. This test verifies it
// (1) renders read-only ops as friendly describeOp summaries (with the op description) and
// editable ops as real pickers, (2) a real PARAM edit (reconcile left) self-persists the
// re-lowered ops via the EXISTING updateAgentSpec (PATCH /spec) + calls onSaved (RELOAD),
// (3) is read-only when there is no session, and (4) degrades to nothing with no operations.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';

// The container itself never calls api; AgentOperationsList's self-save wrapper does.
vi.mock('@/lib/api', () => ({ api: { updateAgentSpec: vi.fn() } }));

import { api } from '@/lib/api';
import { AgentOperationsList } from '@/pages-next/teamCreation/AgentOperationsList';
import type { AgentSpec } from '@/types/agent-spec';

function wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

const SPEC: AgentSpec = {
  agent_id: 'an_tu',
  name: 'An Tú',
  archetype: 'transform',
  mission: 'làm sạch dữ liệu',
  inputs: [{ name: 'cqt', type: 'file[]', source: 'user' }],
  outputs: [{ name: 'out', type: 'table' }],
  operations: [
    // op_0: a concat-merge → EDITABLE via the MergePicker (P3); carries its own description.
    { id: 'op_0', kind: 'merge', params: { mode: 'concat', expected_parts: 2 }, description: 'Gộp 2 file, khử trùng lặp theo txn_id' },
    // op_1: a full reconcile → EDITABLE comparison-rule picker (round-trips to identity).
    { id: 'op_1', kind: 'reconcile', params: { left_ref: 'bi', right_ref: 'cqt', key: ['MAP'], compare_fields: ['Amt'], tolerance: 0 } },
  ],
  acceptance_criteria: [],
  version: 1,
};

/** The op-chain lives inside the collapsed <details>; open it before firing picker edits. */
function openOps(agentId = 'an_tu') {
  const d = screen.getByTestId(`agent-operations-${agentId}`) as HTMLDetailsElement;
  if (!d.open) d.open = true;
}

describe('AgentOperationsList', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('renders the shared op-chain surface: read-only ops as summaries (+ description), editable ops as real pickers', () => {
    render(<AgentOperationsList agentId="an_tu" sessionId="s1" spec={SPEC} />, { wrapper });
    // The expandable section header counts the operations.
    expect(screen.getByTestId('agent-operations-an_tu')).toHaveTextContent('Operations (2)');
    // op_0 (concat merge) is now EDITABLE (P3) → the MergePicker; its description still renders in the row header.
    expect(screen.getByTestId('op-row-0').getAttribute('data-kind')).not.toBe('readonly');
    expect(screen.getByTestId('op-row-0')).toHaveTextContent('Gộp 2 file, khử trùng lặp theo txn_id');
    expect(screen.queryByTestId('op-summary-0')).not.toBeInTheDocument();
    expect(screen.getByTestId('op-merge-expected-0')).toBeInTheDocument();
    // op_1 (reconcile) is editable → the REAL comparison-rule picker (not a description box).
    expect(screen.getByTestId('op-row-1').getAttribute('data-kind')).not.toBe('readonly');
    expect(screen.getByTestId('op-reconcile-left-1')).toBeInTheDocument();
  });

  it('hides the section entirely when there are no operations (graceful degrade)', () => {
    const empty: AgentSpec = { ...SPEC, operations: [] };
    const { container } = render(<AgentOperationsList agentId="an_tu" sessionId="s1" spec={empty} />, { wrapper });
    expect(container).toBeEmptyDOMElement();
  });

  // ── P4 lineage (teams-wizard-coherence): "← từ Phân tích" from op.provenance ──
  it('P4 lineage: an op with provenance renders the "← từ Phân tích" hint (intake step vs analysis lane)', () => {
    const SPEC_LINEAGE: AgentSpec = {
      ...SPEC,
      operations: [
        // intake lane → the numbered Phân tích step (intake_idx 2 → step 3).
        { id: 'op_0', kind: 'merge', params: { mode: 'concat' }, provenance: { intake_idx: 2, entry_mode: 'intake' } },
        // analysis lane → the classic analysis op-chain (no per-step index shown).
        { id: 'op_1', kind: 'reconcile', params: { left_ref: 'a', right_ref: 'b', key: ['k'] }, provenance: { intake_idx: 0, entry_mode: 'analysis' } },
        // no provenance → NO lineage hint (a hand-added op, never came from Phân tích).
        { id: 'op_2', kind: 'transform', params: { rules: [{ type: 'drop_rows', predicate: 'x' }] } },
      ],
    };
    render(<AgentOperationsList agentId="an_tu" sessionId="s1" spec={SPEC_LINEAGE} />, { wrapper });
    // EN locale wrapper → "from step 3 (Analysis)" / "from analysis".
    expect(screen.getByTestId('op-lineage-0')).toHaveTextContent('from step 3 (Analysis)');
    expect(screen.getByTestId('op-lineage-1')).toHaveTextContent('from analysis');
    // An op without provenance shows no lineage hint (the back-pointer is the gate).
    expect(screen.queryByTestId('op-lineage-2')).not.toBeInTheDocument();
  });

  it('a REAL param edit (reconcile left) self-persists the re-lowered ops via updateAgentSpec + calls onSaved', async () => {
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SPEC, version: 2 });
    const onSaved = vi.fn();
    render(<AgentOperationsList agentId="an_tu" sessionId="s1" spec={SPEC} onSaved={onSaved} />, { wrapper });
    openOps();

    // Change the reconcile LEFT field — a real op PARAMETER edit (not just the description).
    fireEvent.change(screen.getByTestId('op-reconcile-left-1'), { target: { value: 'bi2' } });

    await waitFor(() => expect(api.updateAgentSpec).toHaveBeenCalledTimes(1));
    const [sid, aid, sentSpec] = (api.updateAgentSpec as ReturnType<typeof vi.fn>).mock.calls[0];
    expect(sid).toBe('s1');
    expect(aid).toBe('an_tu');
    // The PATCH carries the FULL spec with op_1's re-lowered left_ref changed; siblings preserved.
    expect(sentSpec.operations[1].params.left_ref).toBe('bi2');
    expect(sentSpec.operations[1].params.key).toEqual(['MAP']);
    expect(sentSpec.operations[1].params.compare_fields).toEqual(['Amt']);
    // op_0 untouched (whole-spec PATCH, not a partial diff).
    expect(sentSpec.operations[0].params.expected_parts).toBe(2);
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  it('P1 guard — optimistic draft: a param edit reflects IMMEDIATELY and does not revert to the prop', () => {
    // The bug (caught in senior review): the container is CONTROLLED, so without a local
    // optimistic copy a free-text edit snapped the input back to the un-saved `spec` prop on
    // the next render (only reappearing after the PATCH + reloadTeam), dropping characters
    // mid-typing. The fix drives the editor from a synchronous local `draft`.
    (api.updateAgentSpec as ReturnType<typeof vi.fn>).mockResolvedValue({ spec: SPEC, version: 2 });
    render(<AgentOperationsList agentId="an_tu" sessionId="s1" spec={SPEC} />, { wrapper });
    openOps();
    const left = screen.getByTestId('op-reconcile-left-1') as HTMLInputElement;
    fireEvent.change(left, { target: { value: 'bi2' } });
    // Synchronous optimistic reflect — NOT a revert to the prop's original 'bi'.
    expect(left.value).toBe('bi2');
  });

  it('is read-only when there is no session (container hides add / remove / pickers)', () => {
    render(<AgentOperationsList agentId="an_tu" sessionId="" spec={SPEC} />, { wrapper });
    // No "+ Thêm bước", no per-op remove, and the editable verb collapses to a summary.
    expect(screen.queryByTestId('op-add')).not.toBeInTheDocument();
    expect(screen.queryByTestId('op-remove-1')).not.toBeInTheDocument();
    expect(screen.queryByTestId('op-reconcile-left-1')).not.toBeInTheDocument();
    expect(screen.getByTestId('op-summary-1')).toBeInTheDocument();
  });

  it('surfaces the editor affordance when onOpenEditor is provided', async () => {
    const onOpenEditor = vi.fn();
    const user = userEvent.setup();
    render(<AgentOperationsList agentId="an_tu" sessionId="s1" spec={SPEC} onOpenEditor={onOpenEditor} />, { wrapper });
    await user.click(screen.getByTestId('agent-operations-open-editor-an_tu'));
    expect(onOpenEditor).toHaveBeenCalled();
  });
});
