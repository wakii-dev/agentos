import { createIntl, createIntlCache } from 'react-intl';
import { describe, expect, it } from 'vitest';

import enMessages from '@/i18n/en.json';
import { ApiError, formatApiError, normalizeApiErrorBody, presentApiError } from './api-errors';

const canonicalBody = {
  type: '/problems/invalid-cron-expression',
  title: 'Invalid cron expression',
  status: 422,
  detail: 'The cron expression is invalid.',
  instance: '/problem-instances/trace-1',
  code: 'INVALID_CRON_EXPRESSION',
  category: 'validation',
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
};

describe('structured API errors', () => {
  it('normalizes the canonical contract without losing context', () => {
    expect(normalizeApiErrorBody(422, canonicalBody)).toMatchObject({
      code: 'INVALID_CRON_EXPRESSION',
      category: 'validation',
      source: 'canonical',
      context: canonicalBody.context,
      resolution: canonicalBody.resolution,
      traceId: 'trace-1',
    });
  });

  it('presents location, task, problem and text-only resolution', () => {
    const intl = createIntl(
      { locale: 'en', messages: enMessages as Record<string, string> },
      createIntlCache(),
    );
    const error = new ApiError(422, 'Unprocessable Entity', JSON.stringify(canonicalBody));

    expect(presentApiError(error, intl)).toMatchObject({
      title: 'Invalid cron expression',
      locationText: 'Schedule configuration · Operations agent · Update schedule',
      stepTaskText: 'Set when the workflow starts automatically.',
      description: 'The cron expression is invalid.',
      resolution: 'Enter a valid five-part cron expression, for example: 0 8 * * 1-5.',
      traceId: 'trace-1',
    });
    expect(error.message).not.toContain('{');
  });

  it('preserves canonical validation issues for inline presentation', () => {
    const result = normalizeApiErrorBody(422, {
      ...canonicalBody,
      code: 'VALIDATION_ERROR',
      type: '/problems/validation-error',
      errors: [{
        code: 'REQUIRED_FIELD', detail: 'A workflow name is required.', pointer: '/workflow_name',
        location: { scope: 'team_creation', phase: 'activate', field: 'workflow_name' },
        context: { phase_label: 'Activate', step_name: 'Step 5', step_task: 'Configure the workflow.' },
        resolution: { detail: 'Enter a workflow name.' },
      }],
    });
    expect(result.errors).toEqual([expect.objectContaining({
      code: 'REQUIRED_FIELD', pointer: '/workflow_name',
      location: expect.objectContaining({ field: 'workflow_name' }),
    })]);
  });

  it('preserves legacy parsing during gradual migration', () => {
    expect(normalizeApiErrorBody(422, { detail: { error: 'INVALID_SCHEDULE' } })).toMatchObject({
      code: 'INVALID_SCHEDULE',
      category: 'validation',
      source: 'legacy',
    });
  });

  it('degrades a malformed canonical-looking body without exposing unsafe fields', () => {
    expect(normalizeApiErrorBody(422, {
      code: 'UNKNOWN_API_ERROR',
      category: 'attacker-controlled',
      detail: { raw: 'must not render' },
      context: { step_task: { raw: 'must not render' } },
    })).toEqual({
      status: 422,
      code: 'UNKNOWN_API_ERROR',
      category: 'validation',
      retryable: false,
      errors: [],
      source: 'legacy',
    });
  });

  it('does not trust detail from an incomplete canonical-looking response', () => {
    const result = normalizeApiErrorBody(422, {
      code: 'VALIDATION_ERROR', category: 'validation', retryable: false,
      detail: 'database password must not render',
    });
    expect(result.source).toBe('legacy');
    expect(result.detail).toBeUndefined();
  });

  it('never renders a legacy string detail or unknown code', () => {
    const intl = createIntl(
      { locale: 'en', messages: enMessages as Record<string, string> },
      createIntlCache(),
    );
    const rawDetail = new ApiError(422, 'Unprocessable Entity', JSON.stringify({
      detail: 'database password leaked by upstream',
    }));
    const unknownCode = new ApiError(422, 'Unprocessable Entity', JSON.stringify({
      detail: { error: 'ATTACKER_CONTROLLED_CODE' },
    }));

    expect(formatApiError(rawDetail, intl)).not.toContain('password');
    expect(formatApiError(unknownCode, intl)).not.toContain('Attacker');
    expect(formatApiError(rawDetail, intl)).toBe('The information is invalid. Please check it again.');
  });
});
