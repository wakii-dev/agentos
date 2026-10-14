import { render, screen } from '@testing-library/react';
import { describe, it, expect } from 'vitest';
import { IntlProvider } from 'react-intl';
import { EscalatedBadge, QuorumProgress } from '@/components/approvals/GovernanceBadges';
import { isPendingDecision } from '@/types/api';
import type { ApprovalDecisionResult } from '@/types/api';

const messages = {
  'approvals.quorum.progress': '{k}/{n} approved',
  'approvals.escalated.badge': 'Escalated',
  'approvals.escalated.tooltip': 'Amount ≥ escalation threshold — senior review required.',
};

function renderWithIntl(ui: React.ReactElement) {
  return render(<IntlProvider locale="en" messages={messages}>{ui}</IntlProvider>);
}

describe('QuorumProgress', () => {
  it('renders k/N when required_approvers > 1', () => {
    renderWithIntl(<QuorumProgress approvals={1} requiredApprovers={3} />);
    expect(screen.getByText('1/3 approved')).toBeInTheDocument();
  });

  it('defaults approvals to 0 when absent', () => {
    renderWithIntl(<QuorumProgress requiredApprovers={2} />);
    expect(screen.getByText('0/2 approved')).toBeInTheDocument();
  });

  it('renders nothing when required_approvers is 1 (back-compat)', () => {
    const { container } = renderWithIntl(<QuorumProgress approvals={0} requiredApprovers={1} />);
    expect(container).toBeEmptyDOMElement();
  });

  it('renders nothing when required_approvers is absent (back-compat)', () => {
    const { container } = renderWithIntl(<QuorumProgress approvals={1} />);
    expect(container).toBeEmptyDOMElement();
  });
});

describe('EscalatedBadge', () => {
  it('renders the Escalated label with an accessible description', () => {
    renderWithIntl(<EscalatedBadge />);
    expect(screen.getByText('Escalated')).toBeInTheDocument();
    expect(
      screen.getByLabelText(
        'Escalated: Amount ≥ escalation threshold — senior review required.',
      ),
    ).toBeInTheDocument();
  });
});

describe('isPendingDecision', () => {
  it('narrows a partial-decide response', () => {
    const partial: ApprovalDecisionResult = { status: 'pending', approvals: 1, required: 2 };
    expect(isPendingDecision(partial)).toBe(true);
  });

  it('rejects a resolved approval (no required/approvals counts)', () => {
    const resolved = {
      approval_id: 'a1',
      id: 'a1',
      run_id: 'r1',
      step_id: 's1',
      status: 'approved' as const,
      created_at: '2026-06-08T00:00:00Z',
    };
    expect(isPendingDecision(resolved as ApprovalDecisionResult)).toBe(false);
  });
});
