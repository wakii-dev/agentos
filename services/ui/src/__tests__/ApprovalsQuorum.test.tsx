/**
 * Governance policy enforcement — Approvals page quorum + escalated behaviour.
 *
 * Covers: escalated badge + k/N progress on the row card, and the partial
 * decide response ({status:"pending", approvals, required}) producing an
 * "awaiting more" toast + a query invalidation (NOT treated as fully approved).
 */
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

const listApprovals = vi.fn();
const decide = vi.fn();
const successToast = vi.fn();

vi.mock('@/lib/featureFlags', () => ({ VISUAL_V2: true }));
vi.mock('@/hooks/useSSE', () => ({ useSSE: vi.fn(() => ({ data: null })) }));
vi.mock('sonner', () => ({
  toast: { success: (...a: unknown[]) => successToast(...a), error: vi.fn() },
}));
vi.mock('@/lib/api', () => ({
  api: {
    listApprovals: (...a: unknown[]) => listApprovals(...a),
    decide: (...a: unknown[]) => decide(...a),
  },
}));

const ESCALATED_APPROVAL = {
  approval_id: 'apr-1',
  id: 'apr-1',
  run_id: 'run-quorum-1',
  step_id: 'finance_approval',
  status: 'pending' as const,
  created_at: '2026-06-08T00:00:00Z',
  required_approvers: 2,
  approvals: 1,
  escalated: true,
  amount: 50000000,
  payload: { title: 'High-value reconciliation' },
};

function createWrapper(route = '/approvals') {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return function Wrapper({ children }: { children: React.ReactNode }) {
    return (
      <QueryClientProvider client={qc}>
        <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
          <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>
        </IntlProvider>
      </QueryClientProvider>
    );
  };
}

async function loadApprovals() {
  return (await import('@/pages-next/Approvals')).default;
}

describe('Approvals — governance quorum + escalated', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listApprovals.mockResolvedValue([ESCALATED_APPROVAL]);
  });

  it('shows the Escalated badge and k/N progress on the row card', async () => {
    const Approvals = await loadApprovals();
    render(<Approvals />, { wrapper: createWrapper() });

    const card = await screen.findByTestId('approval-card');
    expect(within(card).getByText('Escalated')).toBeInTheDocument();
    expect(within(card).getByText('1/2 approved')).toBeInTheDocument();
  });

  it('shows quorum + amount in the detail sheet', async () => {
    const Approvals = await loadApprovals();
    render(<Approvals />, { wrapper: createWrapper() });

    const card = await screen.findByTestId('approval-card');
    fireEvent.click(card);

    // Amount label appears in the sheet context block.
    await waitFor(() => {
      expect(screen.getByText(/Amount/)).toBeInTheDocument();
    });
    // Number is formatted vi-VN; the unit is joined with a non-breaking space.
    expect(screen.getByText(/50\.000\.000/)).toBeInTheDocument();
    // Quorum progress also surfaces inside the sheet.
    expect(screen.getAllByText('1/2 approved').length).toBeGreaterThan(0);
  });

  it('partial approve → "awaiting more" toast, not full-approved', async () => {
    decide.mockResolvedValue({ status: 'pending', approvals: 1, required: 2 });
    const user = userEvent.setup();
    const Approvals = await loadApprovals();
    render(<Approvals />, { wrapper: createWrapper() });

    const card = await screen.findByTestId('approval-card');
    fireEvent.click(card);

    // Fill the required reason form, then approve.
    await waitFor(() => expect(screen.getByLabelText(/Reason/)).toBeInTheDocument());
    await user.click(screen.getByRole('combobox'));
    await user.click(await screen.findByRole('option', { name: 'Compliance' }));
    const note = screen.getByRole('textbox');
    await user.type(note, 'Approving partial under quorum policy');
    await user.click(screen.getByRole('button', { name: 'Approve' }));

    await waitFor(() => expect(decide).toHaveBeenCalledOnce());
    await waitFor(() => expect(successToast).toHaveBeenCalledOnce());
    // The partial toast carries the "awaiting more" copy, not the plain approved copy.
    const msg = String(successToast.mock.calls[0][0]);
    expect(msg).toContain('Awaiting 1 more');
    expect(msg).not.toContain('Approved');
  });
});
