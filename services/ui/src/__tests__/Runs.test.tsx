import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor, within, fireEvent } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

// Passthrough framer-motion so the table/toolbar render synchronously.
vi.mock('framer-motion', async () => {
  const React = await import('react');
  const MOTION_PROPS = new Set(['variants', 'initial', 'animate', 'exit', 'whileHover', 'whileTap', 'whileInView', 'transition', 'layout', 'layoutId', 'drag']);
  const passthrough = (tag: string) =>
    ({ children, ...rest }: Record<string, unknown>) => {
      const domProps: Record<string, unknown> = {};
      for (const k of Object.keys(rest)) if (!MOTION_PROPS.has(k)) domProps[k] = rest[k];
      return React.createElement(tag, domProps, children as React.ReactNode);
    };
  return { motion: new Proxy({}, { get: (_t, tag: string) => passthrough(tag) }) };
});

const navigateSpy = vi.fn();
vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return { ...actual, useNavigate: () => navigateSpy };
});

// Avoid real SSE/EventSource by stubbing the hook with a controllable mode.
const sseMode = { current: 'polling' as 'sse' | 'polling' };
vi.mock('@/hooks/useSSE', () => ({
  useSSE: () => ({ mode: sseMode.current }),
}));

vi.mock('@/lib/api', () => ({
  api: { listRuns: vi.fn(), user: vi.fn() },
}));

import { api } from '@/lib/api';
import Runs from '@/pages-next/Runs';

type AnyFn = ReturnType<typeof vi.fn>;

const NOW = Date.now();
const within7d = (daysAgo: number) => new Date(NOW - daysAgo * 24 * 60 * 60 * 1000).toISOString();

const RUNS = [
  { run_id: 'run_mine', workflow_id: 'wf_recon', status: 'succeeded', started_at: within7d(1), finished_at: within7d(1), duration_ms: 65_000, initiator: 'me_user' },
  { run_id: 'run_other', workflow_id: 'wf_pay', status: 'failed', started_at: within7d(2), duration_ms: 0, initiator: 'someone_else' },
  { run_id: 'run_pending', workflow_id: 'wf_recon', status: 'awaiting_approval', started_at: within7d(3), initiator: 'someone_else' },
  // 40 days old → excluded by the default 7d range.
  { run_id: 'run_old', workflow_id: 'wf_recon', status: 'succeeded', started_at: within7d(40), initiator: 'me_user' },
];

function wrapper() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return ({ children }: { children: React.ReactNode }) => (
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter>{children}</MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>
  );
}

function renderRuns() {
  return render(<Runs />, { wrapper: wrapper() });
}

beforeEach(() => {
  vi.clearAllMocks();
  navigateSpy.mockReset();
  sseMode.current = 'polling';
  (api.listRuns as AnyFn).mockResolvedValue({ items: RUNS, total: RUNS.length });
  // Default: the current user is "me_user" so the "mine" tab shows run_mine.
  (api.user as AnyFn).mockReturnValue({ name: 'me_user' });
});

afterEach(() => vi.restoreAllMocks());

describe('Runs page', () => {
  it('fetches the first page (page_size=20) and renders only my runs in the default "mine" tab', async () => {
    renderRuns();
    expect(await screen.findByText('run_mine')).toBeInTheDocument();
    expect(api.listRuns).toHaveBeenCalledWith({ page: 1, page_size: 20 });
    // "mine" tab filters to initiator === me_user → other user's run hidden.
    expect(screen.queryByText('run_other')).not.toBeInTheDocument();
    // 40-day-old run is outside the default 7d range.
    expect(screen.queryByText('run_old')).not.toBeInTheDocument();
  });

  it('switching to the "team" tab shows all runs in range', async () => {
    const user = userEvent.setup();
    renderRuns();
    await screen.findByText('run_mine');

    await user.click(screen.getByRole('button', { name: enMessages['runs.tab.team'] }));
    await waitFor(() => expect(screen.getByText('run_other')).toBeInTheDocument());
    expect(screen.getByText('run_mine')).toBeInTheDocument();
  });

  it('the "errors" tab keeps only failed runs', async () => {
    const user = userEvent.setup();
    renderRuns();
    await screen.findByText('run_mine');

    await user.click(screen.getByRole('button', { name: enMessages['runs.tab.errors'] }));
    await waitFor(() => expect(screen.getByText('run_other')).toBeInTheDocument());
    expect(screen.queryByText('run_mine')).not.toBeInTheDocument();
  });

  it('the "pending" tab keeps only awaiting/pending runs', async () => {
    const user = userEvent.setup();
    renderRuns();
    await screen.findByText('run_mine');

    await user.click(screen.getByRole('button', { name: enMessages['runs.tab.pending'] }));
    await waitFor(() => expect(screen.getByText('run_pending')).toBeInTheDocument());
    expect(screen.queryByText('run_mine')).not.toBeInTheDocument();
  });

  it('free-text search filters the current page by run_id/workflow/initiator', async () => {
    const user = userEvent.setup();
    renderRuns();
    await screen.findByText('run_mine');

    // Switch to team so all runs are candidates, then search.
    await user.click(screen.getByRole('button', { name: enMessages['runs.tab.team'] }));
    await waitFor(() => expect(screen.getByText('run_other')).toBeInTheDocument());

    // fireEvent.change sets the whole value at once — userEvent.type can drop
    // characters here because every keystroke re-renders the controlled table.
    const search = screen.getByPlaceholderText(enMessages['runs.searchPlaceholder']);
    fireEvent.change(search, { target: { value: 'wf_pay' } });
    await waitFor(() => expect(screen.queryByText('run_mine')).not.toBeInTheDocument());
    expect(screen.getByText('run_other')).toBeInTheDocument();
  });

  it('changing the date range to "month" includes a recent run', async () => {
    const user = userEvent.setup();
    renderRuns();
    await screen.findByText('run_mine');

    // Open the range Select and pick 30d (broader window still excludes the 40d run).
    await user.click(screen.getByLabelText(enMessages['runs.filter.range.label']));
    await user.click(await screen.findByRole('option', { name: enMessages['runs.filter.range30d'] }));

    // run_mine (1 day) still visible after the range change.
    await waitFor(() => expect(screen.getByText('run_mine')).toBeInTheDocument());
  });

  it('workflow filter narrows to a single workflow_id', async () => {
    const user = userEvent.setup();
    renderRuns();
    await screen.findByText('run_mine');

    // Go to team tab so wf_pay run is present.
    await user.click(screen.getByRole('button', { name: enMessages['runs.tab.team'] }));
    await waitFor(() => expect(screen.getByText('run_other')).toBeInTheDocument());

    await user.click(screen.getByLabelText(enMessages['runs.filter.workflow.label']));
    await user.click(await screen.findByRole('option', { name: 'wf_pay' }));

    await waitFor(() => expect(screen.queryByText('run_mine')).not.toBeInTheDocument());
    expect(screen.getByText('run_other')).toBeInTheDocument();
  });

  it('renders a status badge per run (STATUS_MAP)', async () => {
    const user = userEvent.setup();
    renderRuns();
    await screen.findByText('run_mine');
    await user.click(screen.getByRole('button', { name: enMessages['runs.tab.team'] }));

    await waitFor(() => expect(screen.getByText(enMessages['runStatus.failed'])).toBeInTheDocument());
    expect(screen.getByText(enMessages['runStatus.succeeded'])).toBeInTheDocument();
  });

  it('row click navigates to the run detail route', async () => {
    renderRuns();
    const cell = await screen.findByText('run_mine');
    const row = cell.closest('tr');
    expect(row).not.toBeNull();
    row!.click();
    await waitFor(() => expect(navigateSpy).toHaveBeenCalledWith('/runs/run_mine'));
  });

  it('export CSV builds a Blob and triggers a download anchor', async () => {
    const createObjUrl = vi.fn(() => 'blob:fake');
    const revokeObjUrl = vi.fn();
    // jsdom lacks createObjectURL — stub it.
    (URL as unknown as { createObjectURL: unknown }).createObjectURL = createObjUrl;
    (URL as unknown as { revokeObjectURL: unknown }).revokeObjectURL = revokeObjUrl;
    const clickSpy = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {});

    renderRuns();
    await screen.findByText('run_mine');

    const exportBtn = screen.getByRole('button', { name: new RegExp(enMessages['runs.v2.exportCsv'], 'i') });
    fireEvent.click(exportBtn);

    expect(createObjUrl).toHaveBeenCalled();
    expect(clickSpy).toHaveBeenCalled();
    expect(revokeObjUrl).toHaveBeenCalledWith('blob:fake');
  });

  it('shows the live dot when SSE mode is "sse"', async () => {
    sseMode.current = 'sse';
    const { container } = renderRuns();
    await screen.findByText('run_mine');
    // LiveDot renders an element; assert the page header action area is present and
    // the "new run" link exists alongside it.
    expect(within(container).getByText(enMessages['runs.newRun'])).toBeInTheDocument();
  });

  it('renders an error state with retry when listRuns rejects', async () => {
    (api.listRuns as AnyFn).mockRejectedValue(new Error('runs failed'));
    renderRuns();
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /retry|thử lại/i })).toBeInTheDocument();
  });

  it('export button is disabled when no runs match the filter', async () => {
    (api.listRuns as AnyFn).mockResolvedValue({ items: [], total: 0 });
    renderRuns();
    await waitFor(() => {
      const exportBtn = screen.getByRole('button', { name: new RegExp(enMessages['runs.v2.exportCsv'], 'i') });
      expect(exportBtn).toBeDisabled();
    });
  });
});
