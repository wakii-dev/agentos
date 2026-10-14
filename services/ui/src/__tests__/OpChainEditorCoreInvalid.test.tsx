// teams-unified-flow — the op-chain editor must COLOR the step that a readiness op_issue
// flags as incomplete (so the agent-named refusal "An Uyên chưa cấu hình" maps to a
// visible, semantically-alerted step) and leave the OK steps un-alerted.
import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { describe, it, expect, vi } from 'vitest';
import { OpChainEditorCore, type CoreOp } from '@/pages-next/teamCreation/OpChainEditorCore';

function renderCore(invalidOps?: Set<number>) {
  const ops: CoreOp[] = [
    { key: 'filter-0', verb: null, params: {}, description: 'Lọc', badge: 'filter', editable: false },
    { key: 'group-1', verb: null, params: {}, description: 'Nhóm', badge: 'group', editable: false },
  ];
  return render(
    <IntlProvider locale="vi" messages={{}}>
      <OpChainEditorCore
        ops={ops}
        columns={[]}
        onPatch={vi.fn()}
        onAdd={vi.fn()}
        onRemove={vi.fn()}
        onMove={vi.fn()}
        invalidOps={invalidOps}
      />
    </IntlProvider>,
  );
}

describe('OpChainEditorCore — per-op invalid alert state', () => {
  it('the flagged step gets the semantic alert border; the OK step does not', () => {
    renderCore(new Set([1]));
    const bad = screen.getByTestId('op-row-1');
    const ok = screen.getByTestId('op-row-0');
    expect(bad).toHaveAttribute('data-invalid', 'true');
    expect(bad.className).toContain('border-status-err-border');
    expect(bad.className).toContain('bg-status-err-bg');
    expect(ok).not.toHaveAttribute('data-invalid');
    expect(ok.className).toContain('border-line-soft');
  });

  it('no invalidOps → no step is alerted (no false red)', () => {
    renderCore(undefined);
    expect(screen.getByTestId('op-row-0')).not.toHaveAttribute('data-invalid');
    expect(screen.getByTestId('op-row-1')).not.toHaveAttribute('data-invalid');
  });
});
