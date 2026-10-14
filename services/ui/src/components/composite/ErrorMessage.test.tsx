import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import { describe, expect, it } from 'vitest';

import enMessages from '@/i18n/en.json';
import { ApiError } from '@/lib/api-errors';
import { ErrorMessage } from './ErrorMessage';

describe('ErrorMessage', () => {
  it('renders actionable text without a navigation action', () => {
    const error = new ApiError(422, 'Unprocessable Entity', JSON.stringify({
      type: '/problems/invalid-cron-expression',
      title: 'Invalid cron expression',
      status: 422,
      code: 'INVALID_CRON_EXPRESSION',
      category: 'validation',
      detail: 'The cron expression is invalid.',
      instance: '/problem-instances/trace-1',
      location: { scope: 'workflow_schedule', field: 'cron_expression' },
      context: {
        phase_label: 'Schedule configuration',
        agent_name: 'Operations agent',
        step_name: 'Update schedule',
        step_task: 'Set when the workflow starts automatically.',
      },
      resolution: { detail: 'Enter a valid five-part cron expression.' },
      retryable: false,
      trace_id: 'trace-1',
    }));

    render(
      <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
        <ErrorMessage id="field-error" error={error} surface="test" />
      </IntlProvider>,
    );

    expect(screen.getByRole('alert')).toHaveTextContent('Schedule configuration · Operations agent · Update schedule');
    expect(screen.getByRole('alert')).toHaveTextContent('Set when the workflow starts automatically.');
    expect(screen.getByRole('alert')).toHaveAttribute('id', 'field-error');
    expect(screen.getByRole('alert')).toHaveTextContent('The cron expression is invalid.');
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a valid five-part cron expression, for example: 0 8 * * 1-5.');
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('renders every canonical field issue without creating an action', () => {
    const error = new ApiError(422, 'Unprocessable Entity', JSON.stringify({
      type: '/problems/validation-error', title: 'Invalid information', status: 422,
      code: 'VALIDATION_ERROR', category: 'validation', detail: 'Fix the listed fields.',
      instance: '/problem-instances/trace-2', location: { scope: 'team_creation', phase: 'activate' },
      context: { phase_label: 'Activate', step_name: 'Step 5', step_task: 'Configure the workflow.' },
      resolution: { detail: 'Correct the listed fields.' }, retryable: false, trace_id: 'trace-2',
      errors: [{
        code: 'REQUIRED_FIELD', detail: 'A workflow name is required.', pointer: '/workflow_name',
        location: { scope: 'team_creation', phase: 'activate', field: 'workflow_name' },
      }],
    }));
    render(<IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      <ErrorMessage error={error} surface="test" />
    </IntlProvider>);
    expect(screen.getByRole('alert')).toHaveTextContent('workflow_name: A workflow name is required.');
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});
