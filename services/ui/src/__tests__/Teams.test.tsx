import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { IntlProvider } from 'react-intl';
import { QueryClientProvider, QueryClient } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

const mockTeamList = vi.fn();
const mockTeamDelete = vi.fn((..._a: unknown[]) => Promise.resolve<{ session_id: string; action: 'deleted' | 'deactivated'; workflow_id?: string | null }>({ session_id: 'ts', action: 'deleted', workflow_id: null }));
vi.mock('@/lib/api', () => ({
  api: {
    teamList: (...a: unknown[]) => mockTeamList(...a),
    teamDelete: (...a: unknown[]) => mockTeamDelete(...a),
  },
  // Teams.tsx imports the TeamStatus enum alongside `api` — the mock must
  // export it too (used for the status-badge branch).
  TeamStatus: { Draft: 'draft', Activated: 'activated', Deactivated: 'deactivated' },
}));

const mockNavigate = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual('react-router-dom');
  return { ...actual, useNavigate: () => mockNavigate };
});

import Teams from '@/pages-next/Teams';

function wrapper({ children }: { children: React.ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={['/teams']}>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

const DRAFT_ROWS = [
  { session_id: 'ts_1', name: 'Reconciliation Q2', phase: 'propose', status: 'draft', agent_count: 3, updated_at: '2026-06-01T03:00:00Z' },
  { session_id: 'ts_2', name: 'Tax report', phase: 'activate', status: 'activated', agent_count: 5, updated_at: '2026-05-31T09:00:00Z' },
  { session_id: 'ts_3', name: 'Old audit', phase: 'activate', status: 'deactivated', agent_count: 2, updated_at: '2026-05-20T09:00:00Z' },
];

// Phase-1 server pagination: teamList returns Paginated<draft> (.items + total).
function paged<T>(items: T[]) {
  return { items, page: 1, page_size: 20, total: items.length };
}
const DRAFTS = paged(DRAFT_ROWS);
const EMPTY = paged([]);

beforeEach(() => { vi.clearAllMocks(); });

describe('Teams (drafts list)', () => {
  it('renders empty state with a create button when there are no drafts', async () => {
    mockTeamList.mockResolvedValue(EMPTY);
    render(<Teams />, { wrapper });
    await waitFor(() => expect(screen.getByText('No teams yet')).toBeInTheDocument());
  });

  it('lists drafts with name + phase + status badges', async () => {
    mockTeamList.mockResolvedValue(DRAFTS);
    render(<Teams />, { wrapper });
    await waitFor(() => expect(screen.getByText('Reconciliation Q2')).toBeInTheDocument());
    expect(screen.getByText('Tax report')).toBeInTheDocument();
    expect(screen.getAllByTestId('team-draft-row')).toHaveLength(3);
    expect(screen.getByText('Draft')).toBeInTheDocument();
    expect(screen.getByText('Activated')).toBeInTheDocument();
    expect(screen.getByText('Deactivated')).toBeInTheDocument();
  });

  it('resume navigates to /teams/new?session=<id>', async () => {
    mockTeamList.mockResolvedValue(DRAFTS);
    render(<Teams />, { wrapper });
    await waitFor(() => screen.getByText('Reconciliation Q2'));
    const resumeBtns = screen.getAllByTestId('team-draft-resume');
    await userEvent.click(resumeBtns[0]);
    expect(mockNavigate).toHaveBeenCalledWith('/teams/new?session=ts_1');
  });

  it('delete asks for confirmation then calls teamDelete', async () => {
    mockTeamList.mockResolvedValue(DRAFTS);
    render(<Teams />, { wrapper });
    await waitFor(() => screen.getByText('Reconciliation Q2'));
    await userEvent.click(screen.getAllByTestId('team-draft-delete')[0]);
    // Confirm dialog appears
    await waitFor(() => expect(screen.getByText('Delete this draft?')).toBeInTheDocument());
    // Click the confirm (destructive) button
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(mockTeamDelete).toHaveBeenCalledWith('ts_1'));
  });

  it('activated row → deactivate dialog copy, still calls teamDelete', async () => {
    mockTeamList.mockResolvedValue(DRAFTS);
    render(<Teams />, { wrapper });
    await waitFor(() => screen.getByText('Tax report'));
    await userEvent.click(screen.getAllByTestId('team-draft-delete')[1]);
    await waitFor(() => expect(screen.getByText('Deactivate this team?')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'Deactivate' }));
    await waitFor(() => expect(mockTeamDelete).toHaveBeenCalledWith('ts_2'));
  });

  it('deactivated row → delete-history dialog copy', async () => {
    mockTeamList.mockResolvedValue(DRAFTS);
    render(<Teams />, { wrapper });
    await waitFor(() => screen.getByText('Old audit'));
    await userEvent.click(screen.getAllByTestId('team-draft-delete')[2]);
    await waitFor(() => expect(screen.getByText('Delete team history?')).toBeInTheDocument());
    await userEvent.click(screen.getByRole('button', { name: 'Delete' }));
    await waitFor(() => expect(mockTeamDelete).toHaveBeenCalledWith('ts_3'));
  });

  it('deactivation result invalidates BOTH teams and workflows caches', async () => {
    mockTeamList.mockResolvedValue(DRAFTS);
    mockTeamDelete.mockResolvedValueOnce({ session_id: 'ts_2', action: 'deactivated', workflow_id: 'wf_9' });
    const spy = vi.spyOn(QueryClient.prototype, 'invalidateQueries');
    render(<Teams />, { wrapper });
    await waitFor(() => screen.getByText('Tax report'));
    await userEvent.click(screen.getAllByTestId('team-draft-delete')[1]);
    await waitFor(() => screen.getByText('Deactivate this team?'));
    await userEvent.click(screen.getByRole('button', { name: 'Deactivate' }));
    await waitFor(() => expect(mockTeamDelete).toHaveBeenCalledWith('ts_2'));
    await waitFor(() => {
      expect(spy).toHaveBeenCalledWith({ queryKey: ['teams'] });
      expect(spy).toHaveBeenCalledWith({ queryKey: ['workflows'] });
    });
    spy.mockRestore();
  });

  it('"New team" header button navigates to a bare /teams/new (clean start)', async () => {
    mockTeamList.mockResolvedValue(EMPTY);
    render(<Teams />, { wrapper });
    await waitFor(() => screen.getByText('No teams yet'));
    await userEvent.click(screen.getAllByText('New team')[0]);
    // No sessionStorage snapshot anymore → a bare /teams/new is always a clean start.
    expect(mockNavigate).toHaveBeenCalledWith('/teams/new');
  });
});
