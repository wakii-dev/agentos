import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import enMessages from '@/i18n/en.json';

// Stub recharts — jsdom gives ResponsiveContainer zero size so charts never paint.
// The component's data-shaping (waitData/escData) still runs; we just render a
// trivial subtree we can assert exists.
vi.mock('recharts', () => {
  const Passthrough = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>;
  return {
    ResponsiveContainer: ({ children }: { children?: React.ReactNode }) => (
      <div data-testid="rc">{children}</div>
    ),
    ComposedChart: Passthrough,
    BarChart: Passthrough,
    Bar: () => <div data-testid="rc-bar" />,
    Line: () => <div data-testid="rc-line" />,
    CartesianGrid: () => null,
    Tooltip: () => null,
    XAxis: () => null,
    YAxis: () => null,
  };
});

vi.mock('@/lib/api', () => ({
  api: {
    diagnosisBottlenecks: vi.fn(),
    diagnosisEvidence: vi.fn(),
  },
}));

import { api } from '@/lib/api';
import Bottlenecks from '@/pages-next/insights/Bottlenecks';
import type { Bottleneck, BottleneckSignals, DiagnosisResult, EvidenceResult } from '@/types/insights';

const mockApi = api as unknown as {
  diagnosisBottlenecks: ReturnType<typeof vi.fn>;
  diagnosisEvidence: ReturnType<typeof vi.fn>;
};

function signals(over: Partial<BottleneckSignals> = {}): BottleneckSignals {
  return {
    p95_wait_ms: null,
    p50_wait_ms: null,
    max_wait_ms: null,
    pending_n: 0,
    oldest_pending_ms: null,
    escalation_density: null,
    retry_rate: null,
    blocked_blast_radius: null,
    handoff_failure_rate: null,
    ...over,
  };
}

function bottleneck(over: Partial<Bottleneck> = {}): Bottleneck {
  return {
    kind: 'gate',
    ref: 'gate:approve',
    label: 'Approve gate',
    signals: signals(),
    sample_n: 12,
    low_confidence: false,
    composite: 0.812,
    rank: 1,
    top_reasons: [],
    dominant_error_code: null,
    evidence: [],
    ...over,
  };
}

function diagnosis(bottlenecks: Bottleneck[], over: Partial<DiagnosisResult> = {}): DiagnosisResult {
  return {
    scope: { tenant_id: 't', domain: null, window: { from: '2026-01-01', to: '2026-02-01' } },
    run_count: 42,
    weights: { wait: 1, escalation: 1, retry: 1, blocked: 1 },
    pending_sla_hours: 24,
    bottlenecks,
    ...over,
  };
}

function renderBottlenecks() {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter>
          <Bottlenecks />
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

// The bottleneck label can appear twice — once in the "Top constraint" KPI card
// and once in the ranked DataTable. Pick the occurrence inside a <tr> so we click
// the actual table row (which wires onRowClick → setSelected).
async function clickTableRow(user: ReturnType<typeof userEvent.setup>, label: string) {
  const cells = await screen.findAllByText(label);
  const cell = cells.find((c) => c.closest('tr'));
  if (!cell) throw new Error(`no table row found for label ${label}`);
  await user.click(cell.closest('tr')!);
}

describe('Bottlenecks page', () => {
  beforeEach(() => vi.clearAllMocks());

  it('renders KPIs, charts and the ranked table from the diagnosis result', async () => {
    const data = diagnosis([
      bottleneck({
        ref: 'gate:approve',
        label: 'Approve gate',
        kind: 'gate',
        rank: 1,
        composite: 0.812,
        signals: signals({ p50_wait_ms: 1500, p95_wait_ms: 7200_000, max_wait_ms: 9000_000 }),
      }),
      bottleneck({
        ref: 'agent:an-thu',
        label: 'An Thu',
        kind: 'agent',
        rank: 2,
        composite: 0.5,
        signals: signals({ escalation_density: 0.25, retry_rate: 0.1, blocked_blast_radius: 3 }),
      }),
    ]);
    mockApi.diagnosisBottlenecks.mockResolvedValue(data);
    renderBottlenecks();

    // Default window = 30 days; first call uses it.
    await waitFor(() =>
      expect(mockApi.diagnosisBottlenecks).toHaveBeenCalledWith({ window_days: 30, domain: undefined }),
    );

    // KPI: bottleneck count = 2, run_count = 42, top constraint = top label.
    expect(await screen.findByText('Bottlenecks found')).toBeInTheDocument();
    expect(screen.getByText('Runs in window')).toBeInTheDocument();
    expect(screen.getByText('42')).toBeInTheDocument();

    // Table rows render the labels + formatted ms/pct.
    expect(screen.getAllByText('Approve gate').length).toBeGreaterThan(0);
    expect(screen.getByText('An Thu')).toBeInTheDocument();
    // p95 wait of 7,200,000ms → "2.0h" (ms() formatter).
    expect(screen.getByText('2.0h')).toBeInTheDocument();
    // escalation_density 0.25 → "25.0%" (pct() formatter).
    expect(screen.getByText('25.0%')).toBeInTheDocument();
    // composite formatted to 3 decimals.
    expect(screen.getByText('0.812')).toBeInTheDocument();

    // Charts (mocked recharts) render because waitData + escData are non-empty.
    expect(screen.getAllByTestId('rc').length).toBeGreaterThanOrEqual(2);
  });

  it('shows empty chart/table states when there are no bottlenecks', async () => {
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([], { run_count: 0 }));
    renderBottlenecks();
    expect(await screen.findByText('No gate wait-time in this window')).toBeInTheDocument();
    expect(screen.getByText('No escalations in this window')).toBeInTheDocument();
    expect(
      screen.getByText('No bottlenecks — no qualifying runs in this window'),
    ).toBeInTheDocument();
    // Top-constraint KPI falls back to "None".
    expect(screen.getByText('None')).toBeInTheDocument();
  });

  it('renders an error state with a retry that refetches', async () => {
    mockApi.diagnosisBottlenecks.mockRejectedValue(new Error('boom'));
    renderBottlenecks();
    const retry = await screen.findByRole('button', { name: /retry/i });
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([]));
    await userEvent.click(retry);
    await waitFor(() => expect(mockApi.diagnosisBottlenecks).toHaveBeenCalledTimes(2));
  });

  it('changes the trailing window and re-queries with the new window_days', async () => {
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([]));
    const user = userEvent.setup();
    renderBottlenecks();
    await screen.findByText('No bottlenecks — no qualifying runs in this window');

    await user.click(screen.getByRole('button', { name: '90d' }));
    await waitFor(() =>
      expect(mockApi.diagnosisBottlenecks).toHaveBeenCalledWith({ window_days: 90, domain: undefined }),
    );
  });

  it('filters by domain and passes it through to the query', async () => {
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([]));
    const user = userEvent.setup();
    renderBottlenecks();
    await screen.findByText('No bottlenecks — no qualifying runs in this window');

    await user.type(screen.getByLabelText('Domain'), 'finance');
    await waitFor(() =>
      expect(mockApi.diagnosisBottlenecks).toHaveBeenCalledWith({ window_days: 30, domain: 'finance' }),
    );
  });

  it('renders the low-confidence badge for thin-sample rows', async () => {
    mockApi.diagnosisBottlenecks.mockResolvedValue(
      diagnosis([bottleneck({ low_confidence: true, label: 'Thin gate' })]),
    );
    renderBottlenecks();
    expect(await screen.findByText('low confidence')).toBeInTheDocument();
  });

  it('opens the evidence drawer on row click and lists evidence refs', async () => {
    const b = bottleneck({
      ref: 'gate:approve',
      label: 'Approve gate',
      evidence: [{ run_id: 'run_123', step_id: 'step_a', approval_id: 'appr_9' }],
    });
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([b]));
    const evResult: EvidenceResult = {
      ref: 'gate:approve',
      kind: 'gate',
      label: 'Approve gate',
      evidence: [{ run_id: 'run_999' }],
      signals: signals(),
    };
    mockApi.diagnosisEvidence.mockResolvedValue(evResult);
    const user = userEvent.setup();
    renderBottlenecks();

    // Click the data row (the label cell in the ranked table).
    await clickTableRow(user, 'Approve gate');

    // Drawer fetches evidence for the bottleneck ref.
    await waitFor(() =>
      expect(mockApi.diagnosisEvidence).toHaveBeenCalledWith('gate:approve', {
        window_days: 30,
        domain: undefined,
      }),
    );
    // The server evidence (run_999) supersedes the inline evidence.
    expect(await screen.findByText(/run_999/)).toBeInTheDocument();
    // "Create objective from this" deep-link is present in the drawer.
    expect(screen.getByRole('link', { name: /Create objective from this/i })).toBeInTheDocument();
  });

  it('closes the evidence drawer via the close button', async () => {
    const b = bottleneck({ ref: 'gate:approve', label: 'Approve gate', evidence: [{ run_id: 'r1' }] });
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([b]));
    mockApi.diagnosisEvidence.mockResolvedValue({
      ref: 'gate:approve',
      kind: 'gate',
      label: 'Approve gate',
      evidence: [{ run_id: 'r1' }],
      signals: signals(),
    } as EvidenceResult);
    const user = userEvent.setup();
    renderBottlenecks();

    await clickTableRow(user, 'Approve gate');
    const closeBtn = await screen.findByRole('button', { name: 'Close' });
    await user.click(closeBtn);
    await waitFor(() =>
      expect(screen.queryByRole('button', { name: 'Close' })).not.toBeInTheDocument(),
    );
  });

  it('shows the no-evidence empty state when the drawer has no refs', async () => {
    const b = bottleneck({ ref: 'agent:x', label: 'Agent X', kind: 'agent', evidence: [] });
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([b]));
    mockApi.diagnosisEvidence.mockResolvedValue({
      ref: 'agent:x',
      kind: 'agent',
      label: 'Agent X',
      evidence: [],
      signals: signals(),
    } as EvidenceResult);
    const user = userEvent.setup();
    renderBottlenecks();

    await clickTableRow(user, 'Agent X');
    expect(await screen.findByText('No evidence refs')).toBeInTheDocument();
  });

  it('links each evidence row with a run ref to its run detail', async () => {
    const b = bottleneck({ ref: 'gate:g', label: 'Gate G', evidence: [{ run_id: 'run_42' }] });
    mockApi.diagnosisBottlenecks.mockResolvedValue(diagnosis([b]));
    mockApi.diagnosisEvidence.mockResolvedValue({
      ref: 'gate:g',
      kind: 'gate',
      label: 'Gate G',
      evidence: [{ run_id: 'run_42', step_id: 'sX' }],
      signals: signals(),
    } as EvidenceResult);
    const user = userEvent.setup();
    renderBottlenecks();

    await clickTableRow(user, 'Gate G');
    const runLink = await screen.findByRole('link', { name: /Run run_42/i });
    expect(runLink).toHaveAttribute('href', '/runs/run_42');
  });
});
