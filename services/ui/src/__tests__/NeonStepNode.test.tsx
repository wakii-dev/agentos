/**
 * NeonStepNode (P1 / D11) — the orchestrate (design-time) node must say more than
 * a bare name: an archetype TEXT label (not colour alone) + the mission clamped to
 * 2 lines, with the full mission available on hover (title attr).
 *
 * Rendered inside ReactFlowProvider (the node reads RF context via <Handle>) and
 * IntlProvider (archetypeGroupLabel localises the archetype).
 */
import { describe, it, expect } from 'vitest';
import type { ComponentProps } from 'react';
import { render } from '@testing-library/react';
import { ReactFlowProvider } from '@xyflow/react';
import { IntlProvider } from 'react-intl';
import { NeonStepNode } from '@/components/neon-flow/NeonStepNode';
import type { NeonStepNodeData } from '@/components/neon-flow/NeonStepNode';
import enMessages from '@/i18n/en.json';

function renderStep(data: NeonStepNodeData) {
  return render(
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <ReactFlowProvider>
        <NeonStepNode
          {...({ data } as unknown as ComponentProps<typeof NeonStepNode>)}
        />
      </ReactFlowProvider>
    </IntlProvider>,
  );
}

const LONG_MISSION =
  'Đối soát doanh thu BI với tờ khai CQT theo mã cửa hàng và kỳ kê khai, ' +
  'đánh dấu các dòng lệch để rà soát thủ công';

describe('NeonStepNode — archetype label + 2-line mission (D11)', () => {
  it('renders the archetype as a TEXT label (a11y — not colour alone)', () => {
    const { getByTestId } = renderStep({
      label: 'An Hoa',
      archetype: 'reconcile',
      desc: 'Đối soát BI vs CQT',
      mission: 'Đối soát BI vs CQT',
    });
    // reconcile → team_creation.group.reconcile = "Reconciliation" (en).
    expect(getByTestId('neon-step-archetype')).toHaveTextContent('Reconciliation');
  });

  it('shows the mission (clamped to 2 lines) and the FULL mission on hover (title)', () => {
    const { getByTestId, getByRole } = renderStep({
      label: 'An Hoa',
      archetype: 'reconcile',
      desc: LONG_MISSION,
      mission: LONG_MISSION,
    });
    const desc = getByTestId('neon-step-desc');
    expect(desc).toHaveTextContent(LONG_MISSION);
    // The CSS 2-line clamp is applied via a dedicated modifier class.
    expect(desc.className).toContain('neon-node__sub--clamp2');
    // Full mission reachable on hover via the node's title attribute.
    expect(getByRole('group')).toHaveAttribute('title', LONG_MISSION);
  });

  it('uses the archetype label in the aria-label alongside the agent name', () => {
    const { getByRole } = renderStep({
      label: 'An Quang',
      archetype: 'fetch',
      desc: 'Tải tờ khai CQT',
      mission: 'Tải tờ khai CQT',
    });
    // fetch → "Collection" (en).
    expect(getByRole('group')).toHaveAttribute('aria-label', 'An Quang — Collection');
  });
});
