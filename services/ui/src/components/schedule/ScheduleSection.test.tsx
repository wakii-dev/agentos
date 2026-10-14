import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { beforeEach, describe, expect, it, vi } from 'vitest';

import enMessages from '@/i18n/en.json';
import { ApiError } from '@/lib/api-errors';
import { ScheduleSection } from './ScheduleSection';

const apiMock = vi.hoisted(() => ({
  getSchedule: vi.fn(),
  workflow: vi.fn(),
  createSchedule: vi.fn(),
  updateSchedule: vi.fn(),
  deleteSchedule: vi.fn(),
}));

vi.mock('@/lib/api', () => ({ api: apiMock }));

function renderSection() {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <ScheduleSection workflowId="workflow-1" />
      </IntlProvider>
    </QueryClientProvider>,
  );
}

describe('ScheduleSection structured error proof', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMock.getSchedule.mockResolvedValue({ schedule: null });
    apiMock.workflow.mockResolvedValue({ inputs: [] });
  });

  it('keeps the canonical create error visible and links it to the cron input', async () => {
    apiMock.createSchedule.mockRejectedValue(new ApiError(422, 'Unprocessable Entity', JSON.stringify({
      type: '/problems/invalid-cron-expression',
      title: 'Invalid cron expression',
      status: 422,
      code: 'INVALID_CRON_EXPRESSION',
      category: 'validation',
      detail: 'The schedule expression is not a valid cron expression.',
      instance: '/problem-instances/trace-schedule-1',
      location: { scope: 'workflow_schedule', field: 'cron_expression' },
      context: {
        phase_label: 'Schedule configuration',
        step_name: 'Configure schedule',
        step_task: 'Set when the workflow starts automatically.',
      },
      resolution: { detail: 'Enter a five-part cron expression.' },
      retryable: false,
      trace_id: 'trace-schedule-1',
    })));
    const user = userEvent.setup();
    renderSection();

    const input = await screen.findByLabelText(/cron expression/i);
    await user.type(input, 'not a cron');
    await user.click(screen.getByRole('button', { name: /create schedule/i }));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Schedule configuration · Configure schedule');
    expect(alert).toHaveTextContent('Set when the workflow starts automatically.');
    expect(alert).toHaveTextContent('The schedule expression is not a valid cron expression.');
    expect(alert).toHaveTextContent('trace-schedule-1');
    expect(alert).not.toHaveTextContent('{"');
    await waitFor(() => expect(input).toHaveAttribute('aria-invalid', 'true'));
    expect(input).toHaveAttribute('aria-describedby', 'schedule-error');
    expect(alert).toHaveAttribute('id', 'schedule-error');
  });
});
