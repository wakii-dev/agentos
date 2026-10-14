import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { IntlProvider } from 'react-intl';
import { ApprovalCard } from '../components/composite/ApprovalCard';
import type { ApprovalReason } from '@/types/approvals';

const messages = {
  'approval.card.title': 'Approval',
  'approval.card.approve': 'Approve',
  'approval.card.reject': 'Reject',
};

function renderWithIntl(ui: React.ReactElement) {
  return render(
    <IntlProvider locale="en" messages={messages}>{ui}</IntlProvider>,
  );
}

describe('ApprovalCard', () => {
  it('renders title and status badge', () => {
    renderWithIntl(<ApprovalCard title="Tax Reconciliation" status="pending" />);
    expect(screen.getByText('Tax Reconciliation')).toBeInTheDocument();
    expect(screen.getByText('pending')).toBeInTheDocument();
  });

  it('shows approve/reject buttons when pending', () => {
    renderWithIntl(<ApprovalCard title="Test" status="pending" />);
    expect(screen.getByText('Approve')).toBeInTheDocument();
    expect(screen.getByText('Reject')).toBeInTheDocument();
  });

  it('hides buttons when approved', () => {
    renderWithIntl(<ApprovalCard title="Test" status="approved" />);
    expect(screen.queryByText('Approve')).not.toBeInTheDocument();
  });

  it('calls onApprove callback', () => {
    const onApprove = vi.fn();
    renderWithIntl(<ApprovalCard title="Test" status="pending" onApprove={onApprove} />);
    fireEvent.click(screen.getByText('Approve'));
    expect(onApprove).toHaveBeenCalledOnce();
  });

  it('calls onReject callback', () => {
    const onReject = vi.fn();
    renderWithIntl(<ApprovalCard title="Test" status="pending" onReject={onReject} />);
    fireEvent.click(screen.getByText('Reject'));
    expect(onReject).toHaveBeenCalledOnce();
  });

  it('renders summary text', () => {
    renderWithIntl(<ApprovalCard title="Test" summary="Review this data" status="pending" />);
    expect(screen.getByText('Review this data')).toBeInTheDocument();
  });

  it('forwards structured reason payload (ADR-0002) when reason prop set', () => {
    const onApprove = vi.fn();
    const onReject = vi.fn();
    const reason: ApprovalReason = {
      reason_category: 'compliance',
      reason_note: 'Approved under §4.2 of audit policy',
    };
    renderWithIntl(
      <ApprovalCard
        title="Test"
        status="pending"
        reason={reason}
        onApprove={onApprove}
        onReject={onReject}
      />,
    );
    fireEvent.click(screen.getByText('Approve'));
    expect(onApprove).toHaveBeenCalledWith(reason);
    fireEvent.click(screen.getByText('Reject'));
    expect(onReject).toHaveBeenCalledWith(reason);
  });

  it('forwards undefined reason when reason prop omitted', () => {
    const onApprove = vi.fn();
    renderWithIntl(<ApprovalCard title="Test" status="pending" onApprove={onApprove} />);
    fireEvent.click(screen.getByText('Approve'));
    expect(onApprove).toHaveBeenCalledWith(undefined);
  });

  it('uses default i18n title when title prop omitted', () => {
    renderWithIntl(<ApprovalCard status="pending" />);
    expect(screen.getByText('Approval')).toBeInTheDocument();
  });
});
