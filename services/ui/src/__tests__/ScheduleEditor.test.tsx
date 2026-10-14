// Coverage for the wizard step-5 ScheduleEditor (src/pages-next/teamCreation/ScheduleEditor.tsx).
//
// Focus: the relative-date-inputs (RD-4) wiring added on top of the mode/NL-schedule
// editor. Asserts the shared RelativeDateInputs control mounts for an AUTO schedule when
// the workflow declares date inputs, stays hidden for MANUAL, and that Save forwards the
// default_inputs descriptors (so a cron firing resolves them) — manual sends none.
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { IntlProvider } from 'react-intl';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import enMessages from '@/i18n/en.json';

vi.mock('@/lib/api', () => ({
  api: {
    workflow: vi.fn(),
    getSchedule: vi.fn(),
    previewScheduleDates: vi.fn(),
  },
}));

import { api } from '@/lib/api';
import { ScheduleEditor } from '@/pages-next/teamCreation/ScheduleEditor';
import { ApiError } from '@/lib/api-errors';

const asMock = <T,>(fn: T) => fn as unknown as ReturnType<typeof vi.fn>;

function renderEditor(props: Partial<React.ComponentProps<typeof ScheduleEditor>> = {}) {
  const onSave = vi.fn().mockResolvedValue(undefined);
  const onCancel = vi.fn();
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={qc}>
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <ScheduleEditor
          workflowId="wf_test"
          initialMode="auto"
          initialSchedule="daily at 8am"
          onSave={onSave}
          onCancel={onCancel}
          {...props}
        />
      </IntlProvider>
    </QueryClientProvider>,
  );
  return { onSave, onCancel };
}

beforeEach(() => {
  vi.clearAllMocks();
  asMock(api.previewScheduleDates).mockResolvedValue({
    resolved: { date_from: '2026-07-08' },
    next_fire: '2026-07-10T08:00:00+07:00',
    timezone: 'Asia/Ho_Chi_Minh',
  });
});

describe('ScheduleEditor relative-date wiring', () => {
  it('mounts RelativeDateInputs for an auto schedule when the workflow declares date inputs', async () => {
    asMock(api.workflow).mockResolvedValue({
      inputs: [{ name: 'date_from', type: 'date', format: 'yyyy-MM-dd' }],
    });
    asMock(api.getSchedule).mockResolvedValue({
      schedule: { cron_expression: '0 8 * * *', timezone: 'Asia/Ho_Chi_Minh', default_inputs: {} },
    });

    renderEditor();

    // The shared control renders once the workflow's date inputs load.
    expect(await screen.findByTestId('relative-date-inputs')).toBeInTheDocument();
  });

  it('does not render RelativeDateInputs when the workflow has no date inputs', async () => {
    asMock(api.workflow).mockResolvedValue({ inputs: [{ name: 'region', type: 'string' }] });
    asMock(api.getSchedule).mockResolvedValue({ schedule: null });

    renderEditor();

    // The NL schedule field is present (auto mode) but the date control never mounts.
    expect(await screen.findByTestId('tc-schedule-edit-input')).toBeInTheDocument();
    expect(screen.queryByTestId('relative-date-inputs')).not.toBeInTheDocument();
  });

  it('hides both schedule input and date control in manual mode', async () => {
    asMock(api.workflow).mockResolvedValue({
      inputs: [{ name: 'date_from', type: 'date', format: 'yyyy-MM-dd' }],
    });
    asMock(api.getSchedule).mockResolvedValue({ schedule: null });

    renderEditor({ initialMode: 'manual' });

    expect(await screen.findByTestId('tc-schedule-edit-manual-hint')).toBeInTheDocument();
    expect(screen.queryByTestId('tc-schedule-edit-input')).not.toBeInTheDocument();
    expect(screen.queryByTestId('relative-date-inputs')).not.toBeInTheDocument();
  });

  it('Save forwards the schedule default_inputs for an auto schedule', async () => {
    asMock(api.workflow).mockResolvedValue({
      inputs: [{ name: 'date_from', type: 'date', format: 'yyyy-MM-dd' }],
    });
    asMock(api.getSchedule).mockResolvedValue({
      schedule: {
        cron_expression: '0 8 * * *',
        timezone: 'Asia/Ho_Chi_Minh',
        default_inputs: { date_from: { relative: 'D-1', format: 'yyyy-MM-dd' } },
      },
    });

    const { onSave } = renderEditor();
    await screen.findByTestId('relative-date-inputs');

    await userEvent.click(screen.getByTestId('tc-schedule-edit-save'));

    await waitFor(() =>
      expect(onSave).toHaveBeenCalledWith(
        'auto',
        'daily at 8am',
        { date_from: { relative: 'D-1', format: 'yyyy-MM-dd' } },
      ),
    );
  });

  it('Save sends no default_inputs in manual mode', async () => {
    asMock(api.workflow).mockResolvedValue({ inputs: [] });
    asMock(api.getSchedule).mockResolvedValue({ schedule: null });

    const { onSave } = renderEditor({ initialMode: 'manual' });
    await screen.findByTestId('tc-schedule-edit-manual-hint');

    await userEvent.click(screen.getByTestId('tc-schedule-edit-save'));

    await waitFor(() => expect(onSave).toHaveBeenCalledWith('manual', '', undefined));
  });

  it('keeps a canonical schedule error visible and links it to the owning input', async () => {
    asMock(api.workflow).mockResolvedValue({ inputs: [] });
    asMock(api.getSchedule).mockResolvedValue({ schedule: null });
    const onSave = vi.fn().mockRejectedValue(new ApiError(422, 'Unprocessable Entity', JSON.stringify({
      type: '/problems/invalid-schedule',
      title: 'Invalid schedule',
      status: 422,
      detail: 'The run time could not be determined from the entered schedule.',
      instance: '/problem-instances/trace-team-schedule-1',
      code: 'INVALID_SCHEDULE',
      category: 'validation',
      retryable: false,
      trace_id: 'trace-team-schedule-1',
      location: { scope: 'workflow_schedule', field: 'schedule' },
      context: {
        phase_label: 'Schedule configuration',
        step_name: 'Edit schedule',
        step_task: 'Set when the workflow starts automatically.',
      },
      resolution: { detail: 'Enter a clear frequency and time, for example: daily at 8am.' },
    })));
    renderEditor({ initialSchedule: 'nice weather', onSave });

    const input = await screen.findByTestId('tc-schedule-edit-input');
    await userEvent.click(screen.getByTestId('tc-schedule-edit-save'));

    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Schedule configuration · Edit schedule');
    // With canonical source, description is the canonical detail text from the backend,
    // not the i18n key. The resolution text carries the user guidance.
    expect(alert).toHaveTextContent('could not be determined');
    expect(alert).toHaveTextContent('daily at 8am');
    expect(alert).toHaveTextContent('trace-team-schedule-1');
    expect(input).toHaveAttribute('aria-invalid', 'true');
    expect(input).toHaveAttribute('aria-describedby', 'tc-schedule-edit-error');
  });
});
