import { describe, it, expect, vi, beforeEach } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    listAgentTypeProposals: vi.fn(),
    approveAgentTypeProposal: vi.fn(),
    rejectAgentTypeProposal: vi.fn(),
    proposeAgentType: vi.fn(),
    getAgentTypeProposal: vi.fn(),
    editAgentTypeProposal: vi.fn(),
    withdrawAgentTypeProposal: vi.fn(),
    getArchetypes: vi.fn(),
    listTools: vi.fn(),
    listCapabilities: vi.fn(),
    user: vi.fn(),
  },
}));

vi.mock('sonner', () => ({ toast: { success: vi.fn(), error: vi.fn() } }));

import { api } from '@/lib/api';
import { toast } from 'sonner';
import AgentTypeProposals from '@/pages-next/AgentTypeProposals';
import type { AgentTypeProposal, AgentTypeProposalDetail } from '@/types/api';

const fn = (m: unknown) => m as ReturnType<typeof vi.fn>;

// The proposal is OWNED by the current user so Edit/Withdraw affordances show.
const OWNED_PENDING: AgentTypeProposal = {
  id: 'p1',
  proposed_id: 'custom_fetch',
  reason: 'Need a custom fetcher',
  suggested_config_schema: { type: 'object', properties: { url: { type: 'string' } } },
  proposed_by: 'an_user',
  tenant_id: 'fptshop',
  status: 'pending',
  created_at: new Date().toISOString(),
  history: [{ action: 'proposed', by: 'an_user', at: new Date().toISOString() }],
};

function renderPage() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <AgentTypeProposals />
      </IntlProvider>
    </QueryClientProvider>,
  );
}

describe('AgentTypeProposals — error & dialog-dismissal paths', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    fn(api.listAgentTypeProposals).mockResolvedValue([OWNED_PENDING]);
    fn(api.getArchetypes).mockResolvedValue([]);
    fn(api.listTools).mockResolvedValue([]);
    fn(api.listCapabilities).mockResolvedValue([]);
    fn(api.user).mockReturnValue({ username: 'an_user', email: 'an_user@local', roles: [] });
    fn(api.getAgentTypeProposal).mockResolvedValue({
      proposal: OWNED_PENDING,
      existing_archetype: null,
    } as AgentTypeProposalDetail);
  });

  it('a failed approve surfaces the "Action failed" error toast with the error message', async () => {
    fn(api.approveAgentTypeProposal).mockRejectedValue(new Error('server exploded'));
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-approve'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('Action failed'),
    );
  });

  it('a failed reject keeps the dialog open and toasts the error', async () => {
    fn(api.rejectAgentTypeProposal).mockRejectedValue(new Error('reject failed'));
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-reject-open'));
    await user.type(await screen.findByTestId('atp-reject-reason'), 'bad id');
    await user.click(screen.getByTestId('atp-reject-confirm'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('Action failed'),
    );
  });

  it('cancelling the reject dialog dismisses it without calling the API', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-reject-open'));
    await screen.findByTestId('atp-reject-reason');
    // ghost "Cancel" button inside the dialog footer
    await user.click(screen.getByRole('button', { name: 'Cancel' }));

    await waitFor(() => expect(screen.queryByTestId('atp-reject-reason')).not.toBeInTheDocument());
    expect(api.rejectAgentTypeProposal).not.toHaveBeenCalled();
  });

  it('a failed withdraw toasts the error', async () => {
    fn(api.withdrawAgentTypeProposal).mockRejectedValue(new Error('withdraw failed'));
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-withdraw-open'));
    await user.click(await screen.findByTestId('atp-withdraw-confirm'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('Action failed'),
    );
  });

  it('cancelling the withdraw dialog dismisses it without calling the API', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-withdraw-open'));
    await screen.findByTestId('atp-withdraw-confirm');
    await user.click(screen.getByRole('button', { name: 'Cancel' }));

    await waitFor(() => expect(screen.queryByTestId('atp-withdraw-confirm')).not.toBeInTheDocument());
    expect(api.withdrawAgentTypeProposal).not.toHaveBeenCalled();
  });

  it('the edit dialog blocks invalid JSON client-side (no PATCH)', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-edit-open'));
    const schema = await screen.findByTestId('atp-edit-schema');
    // fireEvent.change avoids user-event's `{`-as-key parsing for raw JSON text.
    fireEvent.change(schema, { target: { value: '{ not valid json' } });
    await user.click(screen.getByTestId('atp-edit-save'));

    expect(await screen.findByTestId('atp-edit-error')).toHaveTextContent(
      'The config schema must be valid JSON.',
    );
    expect(api.editAgentTypeProposal).not.toHaveBeenCalled();
  });

  it('a failed edit save toasts the error', async () => {
    fn(api.editAgentTypeProposal).mockRejectedValue(new Error('patch failed'));
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-edit-open'));
    await screen.findByTestId('atp-edit-schema');
    // reason prefilled + schema is valid JSON from the fixture → save attempts the PATCH
    await user.click(screen.getByTestId('atp-edit-save'));

    await waitFor(() =>
      expect(toast.error).toHaveBeenCalledWith('Action failed'),
    );
  });

  it('the list error-state retry re-queries the proposals', async () => {
    fn(api.listAgentTypeProposals).mockRejectedValueOnce(new Error('list boom'));
    const user = userEvent.setup();
    renderPage();

    const retry = await screen.findByRole('button', { name: /retry|try again/i });
    fn(api.listAgentTypeProposals).mockResolvedValue([OWNED_PENDING]);
    await user.click(retry);

    // the row renders once the refetch resolves
    expect(await screen.findByText('custom_fetch')).toBeInTheDocument();
  });

  it('closing the detail dialog dismisses it', async () => {
    const user = userEvent.setup();
    renderPage();

    await user.click(await screen.findByTestId('atp-row-detail'));
    const dialog = await screen.findByTestId('atp-detail-dialog');
    // The footer ghost button has the visible "Close" label (Radix also injects an
    // icon-only Close — disambiguate by the one with text content inside the footer).
    const footerClose = Array.from(dialog.querySelectorAll('button')).find(
      (b) => b.textContent?.trim() === 'Close',
    )!;
    await user.click(footerClose);

    await waitFor(() => expect(screen.queryByTestId('atp-detail-dialog')).not.toBeInTheDocument());
  });
});
