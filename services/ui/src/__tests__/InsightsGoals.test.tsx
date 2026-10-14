import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MemoryRouter } from 'react-router-dom';
import enMessages from '@/i18n/en.json';

// recharts renders nothing useful under jsdom (zero-size ResponsiveContainer) and
// is heavy; stub it so the component's data-mapping branches still execute while
// the chart subtree is a trivial DOM node we can assert against.
vi.mock('recharts', () => {
  const Passthrough = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>;
  return {
    ResponsiveContainer: ({ children }: { children?: React.ReactNode }) => (
      <div data-testid="rc">{children}</div>
    ),
    LineChart: Passthrough,
    Line: () => <div data-testid="rc-line" />,
    CartesianGrid: () => null,
    ReferenceLine: () => null,
    Tooltip: () => null,
    XAxis: () => null,
    YAxis: () => null,
  };
});

vi.mock('@/lib/api', () => ({
  api: {
    user: vi.fn(),
    listGoals: vi.fn(),
    goalSeries: vi.fn(),
    goalMetrics: vi.fn(),
    createGoal: vi.fn(),
    createGoalFromBottleneck: vi.fn(),
    updateGoal: vi.fn(),
  },
}));

import { api } from '@/lib/api';
import Goals from '@/pages-next/insights/Goals';
import type {
  Objective,
  ObjectivesResult,
  ObjectiveSeriesResult,
  TrackableMetricsResult,
} from '@/types/insights';

const mockApi = api as unknown as {
  user: ReturnType<typeof vi.fn>;
  listGoals: ReturnType<typeof vi.fn>;
  goalSeries: ReturnType<typeof vi.fn>;
  goalMetrics: ReturnType<typeof vi.fn>;
  createGoal: ReturnType<typeof vi.fn>;
  createGoalFromBottleneck: ReturnType<typeof vi.fn>;
  updateGoal: ReturnType<typeof vi.fn>;
};

function objective(over: Partial<Objective> = {}): Objective {
  return {
    objective_id: 'obj_1',
    workspace: 'ws',
    domain: 'finance',
    title: 'Cut escalation rate',
    metric_key: 'escalation_density',
    direction: 'decrease',
    baseline_value: 0.4,
    baseline_at: '2026-01-01T00:00:00Z',
    target_value: 0.2,
    horizon_date: '2026-12-31T00:00:00Z',
    bottleneck_ref: null,
    created_by: 'me',
    created_at: '2026-01-01T00:00:00Z',
    updated_at: '2026-01-01T00:00:00Z',
    status: 'on_track',
    realized_value: 0.3,
    trackable: true,
    progress_pct: 50,
    ...over,
  };
}

const WRITER = { id: 'u1', username: 'lead', roles: ['platform.admin'] };
const READER = { id: 'u2', username: 'viewer', roles: ['viewer'] };

const METRICS: TrackableMetricsResult = {
  metrics: [
    { key: 'escalation_density', unit: '%', direction: 'decrease' },
    { key: 'throughput', unit: 'runs', direction: 'increase' },
  ],
};

function renderGoals(initialEntries: string[] = ['/insights/goals']) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <MemoryRouter initialEntries={initialEntries}>
          <Goals />
        </MemoryRouter>
      </IntlProvider>
    </QueryClientProvider>,
  );
}

describe('Goals page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockApi.user.mockReturnValue(WRITER);
    mockApi.goalMetrics.mockResolvedValue(METRICS);
    mockApi.goalSeries.mockResolvedValue({
      objective: objective(),
      series: [],
    } as ObjectiveSeriesResult);
  });

  it('renders KPI counts grouped by status', async () => {
    const result: ObjectivesResult = {
      workspace: 'ws',
      domain: null,
      objectives: [
        objective({ objective_id: 'a', status: 'on_track', title: 'Goal A' }),
        objective({ objective_id: 'b', status: 'at_risk', title: 'Goal B' }),
        objective({ objective_id: 'c', status: 'at_risk', title: 'Goal C' }),
        objective({ objective_id: 'd', status: 'off_track', title: 'Goal D' }),
      ],
    };
    mockApi.listGoals.mockResolvedValue(result);
    renderGoals();

    // All four objective cards render with their titles.
    expect(await screen.findByText('Goal A')).toBeInTheDocument();
    expect(screen.getByText('Goal D')).toBeInTheDocument();

    // KPI counts: on_track=1, at_risk=2, off_track=1. "On track"/"At risk" also
    // appear as StatusPill labels on the cards, so scope to the KPI MetricCard:
    // its label span sits in a `flex items-center justify-between` row, and the
    // big value lives in the sibling `flex items-baseline` row of the same card.
    const kpiValue = (label: string): string => {
      const labelEls = screen.getAllByText(label);
      const card = labelEls
        .map((el) => el.closest('div.flex.flex-col.gap-2'))
        .find((c): c is HTMLElement => !!c && c.className.includes('bg-paper'));
      expect(card).toBeTruthy();
      return within(card as HTMLElement).getByText(/^\d+$/).textContent!;
    };
    expect(kpiValue('On track')).toBe('1');
    expect(kpiValue('At risk')).toBe('2');
    expect(kpiValue('Off track')).toBe('1');
  });

  it('shows the empty state when there are no objectives', async () => {
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    renderGoals();
    expect(
      await screen.findByText('No objectives yet — define one to start tracking progress'),
    ).toBeInTheDocument();
  });

  it('renders an error state with a retry that refetches', async () => {
    mockApi.listGoals.mockRejectedValue(new Error('boom'));
    renderGoals();
    const retry = await screen.findByRole('button', { name: /retry/i });
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    await userEvent.click(retry);
    expect(mockApi.listGoals).toHaveBeenCalledTimes(2);
  });

  it('hides the create button for read-only users', async () => {
    mockApi.user.mockReturnValue(READER);
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    renderGoals();
    await screen.findByText('No objectives yet — define one to start tracking progress');
    expect(screen.queryByRole('button', { name: /New objective/i })).not.toBeInTheDocument();
  });

  it('toggles the create form open and closed via the header button', async () => {
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('No objectives yet — define one to start tracking progress');

    await user.click(screen.getByRole('button', { name: /New objective/i }));
    // The form heading appears.
    expect(await screen.findByRole('heading', { name: /New objective/i })).toBeInTheDocument();
    // Metric default selected from first metric once metrics load.
    await waitFor(() => expect(mockApi.goalMetrics).toHaveBeenCalled());

    // Toggle closed again.
    await user.click(screen.getByRole('button', { name: /New objective/i }));
    await waitFor(() =>
      expect(screen.queryByRole('heading', { name: /New objective/i })).not.toBeInTheDocument(),
    );
  });

  it('submits a new objective with the typed values', async () => {
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    mockApi.createGoal.mockResolvedValue(objective());
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('No objectives yet — define one to start tracking progress');
    await user.click(screen.getByRole('button', { name: /New objective/i }));
    await screen.findByRole('heading', { name: /New objective/i });
    await waitFor(() => expect(mockApi.goalMetrics).toHaveBeenCalled());

    await user.type(screen.getByPlaceholderText('e.g. Cut escalation rate to 20%'), 'My goal');
    // baseline + target numeric inputs + horizon date input.
    const baseline = screen.getByText('Baseline value').querySelector('input')!;
    const target = screen.getByText('Target value').querySelector('input')!;
    const horizon = screen.getByText('Horizon date').querySelector('input')!;
    await user.type(baseline, '0.4');
    await user.type(target, '0.2');
    await user.clear(horizon);
    await user.type(horizon, '2026-12-31');

    await user.click(screen.getByRole('button', { name: 'Create objective' }));

    await waitFor(() => expect(mockApi.createGoal).toHaveBeenCalledTimes(1));
    const body = mockApi.createGoal.mock.calls[0][0];
    expect(body).toMatchObject({
      title: 'My goal',
      metric_key: 'escalation_density',
      direction: 'decrease',
      baseline_value: 0.4,
      target_value: 0.2,
      horizon_date: '2026-12-31',
    });
  });

  it('does not submit when required fields are missing', async () => {
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('No objectives yet — define one to start tracking progress');
    await user.click(screen.getByRole('button', { name: /New objective/i }));
    await screen.findByRole('heading', { name: /New objective/i });
    // Submit immediately with empty title/baseline/target/horizon → guarded no-op.
    await user.click(screen.getByRole('button', { name: 'Create objective' }));
    expect(mockApi.createGoal).not.toHaveBeenCalled();
  });

  it('surfaces a field-level validation error from the API', async () => {
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    // ApiError-shaped error with detail.field → fieldFromError extracts it.
    mockApi.createGoal.mockRejectedValue({
      body: { detail: { error: 'VALIDATION', field: 'target_value' } },
    });
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('No objectives yet — define one to start tracking progress');
    await user.click(screen.getByRole('button', { name: /New objective/i }));
    await screen.findByRole('heading', { name: /New objective/i });
    await waitFor(() => expect(mockApi.goalMetrics).toHaveBeenCalled());

    await user.type(screen.getByPlaceholderText('e.g. Cut escalation rate to 20%'), 'My goal');
    const baseline = screen.getByText('Baseline value').querySelector('input')!;
    const target = screen.getByText('Target value').querySelector('input')!;
    const horizon = screen.getByText('Horizon date').querySelector('input')!;
    await user.type(baseline, '1');
    await user.type(target, '2');
    await user.clear(horizon);
    await user.type(horizon, '2026-12-31');
    await user.click(screen.getByRole('button', { name: 'Create objective' }));

    expect(await screen.findByText(/Check the highlighted field \(target_value\)/)).toBeInTheDocument();
  });

  it('auto-opens a prefilled form when deep-linked from a bottleneck', async () => {
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    mockApi.createGoalFromBottleneck.mockResolvedValue(objective());
    const user = userEvent.setup();
    renderGoals([
      '/insights/goals?from_bottleneck=gate%3Aapprove&kind=gate&label=Approve%20gate',
    ]);
    // useEffect auto-opens the form because canEdit && from_bottleneck.
    expect(await screen.findByRole('heading', { name: /New objective/i })).toBeInTheDocument();
    // Title prefilled with "Improve <label>".
    const titleInput = screen.getByPlaceholderText('e.g. Cut escalation rate to 20%') as HTMLInputElement;
    expect(titleInput.value).toBe('Improve Approve gate');
    await waitFor(() => expect(mockApi.goalMetrics).toHaveBeenCalled());

    const baseline = screen.getByText('Baseline value').querySelector('input')!;
    const target = screen.getByText('Target value').querySelector('input')!;
    const horizon = screen.getByText('Horizon date').querySelector('input')!;
    await user.type(baseline, '0.5');
    await user.type(target, '0.1');
    await user.clear(horizon);
    await user.type(horizon, '2026-10-01');
    await user.click(screen.getByRole('button', { name: 'Create objective' }));

    await waitFor(() => expect(mockApi.createGoalFromBottleneck).toHaveBeenCalledTimes(1));
    const body = mockApi.createGoalFromBottleneck.mock.calls[0][0];
    expect(body.bottleneck_ref).toEqual({ ref: 'gate:approve', kind: 'gate' });
  });

  it('expands an objective trajectory and loads the series lazily', async () => {
    mockApi.listGoals.mockResolvedValue({
      workspace: 'ws',
      domain: null,
      objectives: [objective({ title: 'Tracked goal' })],
    });
    mockApi.goalSeries.mockResolvedValue({
      objective: objective(),
      series: [
        { observed_at: '2026-02-01T00:00:00Z', realized_value: 0.35, expected_value: 0.33, status_at_point: 'on_track' },
      ],
    } as ObjectiveSeriesResult);
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('Tracked goal');

    // Series query is disabled until the card is expanded.
    expect(mockApi.goalSeries).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: 'Show trajectory' }));
    await waitFor(() => expect(mockApi.goalSeries).toHaveBeenCalledWith('obj_1'));
    // Mocked recharts container rendered.
    expect(await screen.findByTestId('rc')).toBeInTheDocument();

    // Collapse hides it again.
    await user.click(screen.getByRole('button', { name: 'Hide trajectory' }));
    await waitFor(() => expect(screen.queryByTestId('rc')).not.toBeInTheDocument());
  });

  it('shows the empty trajectory state when no series points exist', async () => {
    mockApi.listGoals.mockResolvedValue({
      workspace: 'ws',
      domain: null,
      objectives: [objective({ title: 'No points goal' })],
    });
    mockApi.goalSeries.mockResolvedValue({ objective: objective(), series: [] } as ObjectiveSeriesResult);
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('No points goal');
    await user.click(screen.getByRole('button', { name: 'Show trajectory' }));
    expect(await screen.findByText('No realized points recorded yet')).toBeInTheDocument();
  });

  it('inline-edits an objective title/target/horizon and saves', async () => {
    mockApi.listGoals.mockResolvedValue({
      workspace: 'ws',
      domain: null,
      objectives: [objective({ title: 'Editable goal' })],
    });
    mockApi.updateGoal.mockResolvedValue(objective());
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('Editable goal');

    await user.click(screen.getByRole('button', { name: 'Edit' }));
    // Edit panel exposes a Title input prefilled with the objective title.
    const titleInput = (await screen.findByDisplayValue('Editable goal')) as HTMLInputElement;
    await user.clear(titleInput);
    await user.type(titleInput, 'Renamed goal');
    await user.click(screen.getByRole('button', { name: 'Save' }));

    await waitFor(() => expect(mockApi.updateGoal).toHaveBeenCalledTimes(1));
    expect(mockApi.updateGoal.mock.calls[0][0]).toBe('obj_1');
    expect(mockApi.updateGoal.mock.calls[0][1]).toMatchObject({ title: 'Renamed goal' });
  });

  it('changes the metric and inherits its direction', async () => {
    mockApi.listGoals.mockResolvedValue({ workspace: 'ws', domain: null, objectives: [] });
    mockApi.createGoal.mockResolvedValue(objective());
    const user = userEvent.setup();
    renderGoals();
    await screen.findByText('No objectives yet — define one to start tracking progress');
    await user.click(screen.getByRole('button', { name: /New objective/i }));
    await screen.findByRole('heading', { name: /New objective/i });
    await waitFor(() => expect(mockApi.goalMetrics).toHaveBeenCalled());

    // Open the metric Select and pick the "increase"-direction metric.
    const metricTrigger = screen.getByText('Metric').querySelector('[role="combobox"]') as HTMLElement;
    await user.click(metricTrigger);
    await user.click(await screen.findByRole('option', { name: /throughput/i }));

    // Now submit and confirm direction flipped to 'increase'.
    await user.type(screen.getByPlaceholderText('e.g. Cut escalation rate to 20%'), 'Throughput goal');
    const baseline = screen.getByText('Baseline value').querySelector('input')!;
    const target = screen.getByText('Target value').querySelector('input')!;
    const horizon = screen.getByText('Horizon date').querySelector('input')!;
    await user.type(baseline, '10');
    await user.type(target, '20');
    await user.clear(horizon);
    await user.type(horizon, '2026-12-31');
    await user.click(screen.getByRole('button', { name: 'Create objective' }));

    await waitFor(() => expect(mockApi.createGoal).toHaveBeenCalledTimes(1));
    expect(mockApi.createGoal.mock.calls[0][0]).toMatchObject({
      metric_key: 'throughput',
      direction: 'increase',
    });
  });
});
