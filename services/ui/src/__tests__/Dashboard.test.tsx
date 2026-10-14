import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

// Passthrough framer-motion so the KPI grid + table render synchronously.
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

vi.mock('@/lib/api', () => ({
  api: { listApprovals: vi.fn(), listRuns: vi.fn() },
}));

import { api } from '@/lib/api';
import Dashboard from '@/pages-next/Dashboard';

type AnyFn = ReturnType<typeof vi.fn>;

const NOW = Date.now();
const within7d = (daysAgo: number) => new Date(NOW - daysAgo * 24 * 60 * 60 * 1000).toISOString();

// 3 runs within the 7-day window: 2 succeeded, 1 failed → total=3, autoRate=67%.
// 1 run is OLD (10 days) and must be excluded from KPIs but still appears in the table.
const RUNS = [
  { run_id: 'r1', workflow_id: 'wf_recon1', workflow_name: 'Recon One', status: 'succeeded', started_at: within7d(1), duration_ms: 65_000, initiator: 'alice' },
  { run_id: 'r2', workflow_id: 'wf_recon2', workflow_name: 'Recon Two', status: 'completed', started_at: within7d(2), duration_ms: 5_000, initiator: 'bob' },
  { run_id: 'r3', workflow_id: 'wf_pay', workflow_name: 'Pay', status: 'failed', started_at: within7d(3), duration_ms: 0, user: 'carol' },
  { run_id: 'r4', workflow_id: 'wf_old', workflow_name: 'Old', status: 'succeeded', started_at: within7d(10), duration_ms: 1_000 },
];

const APPROVALS = [
  { approval_id: 'a1', run_id: 'r9', step_id: 'manager_review', approver_role: 'manager', created_at: within7d(0), payload: { title: 'Approve refund', risk: 'high', submittedBy: 'alice' } },
  { approval_id: 'a2', run_id: 'r10', step_id: 'finance_sign_off', created_at: within7d(1), payload: { risk: 'low' } },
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

function renderDashboard() {
  return render(<Dashboard />, { wrapper: wrapper() });
}

beforeEach(() => {
  vi.clearAllMocks();
  navigateSpy.mockReset();
  (api.listRuns as AnyFn).mockResolvedValue({ items: RUNS, total: RUNS.length });
  (api.listApprovals as AnyFn).mockResolvedValue(APPROVALS);
});

afterEach(() => vi.restoreAllMocks());

describe('Dashboard page', () => {
  it('fetches runs (page_size=200) and pending approvals', async () => {
    renderDashboard();
    await screen.findByText('Recon One');
    expect(api.listRuns).toHaveBeenCalledWith({ page: 1, page_size: 200 });
    expect(api.listApprovals).toHaveBeenCalledWith('pending');
  });

  it('derives KPI cards: 7-day total runs, pending approvals count, auto-rate %', async () => {
    renderDashboard();
    // Wait until the table renders (data loaded).
    await screen.findByText('Recon One');

    // total runs in window = 3 (the 10-day-old run is excluded)
    expect(screen.getByText('3')).toBeInTheDocument();
    // pending approvals = 2
    expect(screen.getByText('2')).toBeInTheDocument();
    // auto-rate = round(2/3*100) = 67%
    expect(screen.getByText('67%')).toBeInTheDocument();
  });

  it('renders the recent-runs table with workflow names + durations', async () => {
    renderDashboard();
    await screen.findByText('Recon One');

    // Both run rows render their workflow display name.
    expect(screen.getByText('Recon One')).toBeInTheDocument();
    expect(screen.getByText('Recon Two')).toBeInTheDocument();
    // formatDuration(65000) = "1m 5s"; formatDuration(5000) = "5s"
    expect(screen.getByText('1m 5s')).toBeInTheDocument();
    expect(screen.getByText('5s')).toBeInTheDocument();
    // run_id appears as the mono sub-label
    expect(screen.getByText('r1')).toBeInTheDocument();
  });

  it('renders a status badge per run (statusToSemantic mapping)', async () => {
    renderDashboard();
    await screen.findByText('Recon One');
    // 'failed' → err badge labelled "Failed"; 'succeeded'/'completed' → "Completed"
    expect(screen.getByText('Failed')).toBeInTheDocument();
    expect(screen.getAllByText('Completed').length).toBeGreaterThan(0);
  });

  it('renders the inbox with the approval title + risk badge', async () => {
    renderDashboard();
    await screen.findByText('Approve refund');
    // High-risk approval shows the high risk label.
    expect(screen.getByText(enMessages['approvals.risk.high'])).toBeInTheDocument();
    // The second approval has no title → derived from step_id ("finance sign off").
    expect(screen.getByText(/finance sign off/i)).toBeInTheDocument();
  });

  it('row click navigates to the run detail route', async () => {
    renderDashboard();
    const cell = await screen.findByText('r1');
    // Click the row (the run_id cell lives inside a clickable <tr>).
    const row = cell.closest('tr');
    expect(row).not.toBeNull();
    row!.click();
    await waitFor(() => expect(navigateSpy).toHaveBeenCalledWith('/runs/r1'));
  });

  it('shows an empty inbox state when there are no pending approvals', async () => {
    (api.listApprovals as AnyFn).mockResolvedValue([]);
    renderDashboard();
    await screen.findByText('Recon One');
    expect(screen.getByText(enMessages['dashboard.v2.inbox.empty'])).toBeInTheDocument();
  });

  it('renders an error state with retry when the runs query rejects', async () => {
    (api.listRuns as AnyFn).mockRejectedValue(new Error('runs down'));
    renderDashboard();
    expect(await screen.findByText(/runs down/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /retry|thử lại/i })).toBeInTheDocument();
  });

  it('renders the quick-action links to templates / runs / audit / teams', async () => {
    renderDashboard();
    await screen.findByText('Recon One');
    const quick = screen.getByText(enMessages['dashboard.v2.quick.runTemplate']).closest('a');
    expect(quick).toHaveAttribute('href', '/workflows');
    expect(screen.getByText(enMessages['dashboard.v2.quick.viewRuns']).closest('a')).toHaveAttribute('href', '/runs');
  });

  it('handles zero runs: total=0 and auto-rate=0%', async () => {
    (api.listRuns as AnyFn).mockResolvedValue({ items: [], total: 0 });
    (api.listApprovals as AnyFn).mockResolvedValue([]);
    renderDashboard();
    await waitFor(() => expect(screen.getByText('0%')).toBeInTheDocument());
    // The recent-runs empty state is shown inside the table.
    expect(await screen.findByText(enMessages['dashboard.recent.empty'])).toBeInTheDocument();
  });
});
