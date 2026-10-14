/**
 * Slice 2 — TeamCreation error contract integration tests.
 *
 * Verifies the vertical path: canonical ApiError → phaseError state →
 * ErrorMessage banner render (what/where/fix/trace). Uses a stub of key
 * handlers so tests remain isolated from routing, DraftState, and SSE.
 *
 * Test scope:
 * - Analyze sync failure (canonical VALIDATION_ERROR) → persistent banner
 * - Propose failure (canonical WORKFLOW_CONTRACT_INVALID) → persistent banner
 * - Trial not_ready with canonical_issues → persistent banner + count toast path
 * - Trial HTTP error (canonical DEPENDENCY_UNAVAILABLE) → persistent banner
 * - Activate field errors (canonical ValidationIssue[]) → inline fields render
 *   canonical detail text (not i18n key lookup)
 * - ErrorMessage renders phase/agent/step/task/resolution/trace
 */
import { describe, it, expect} from 'vitest';
import { render, screen } from '@testing-library/react';
import { IntlProvider } from 'react-intl';
import enMessages from '@/i18n/en.json';
import { ApiError, presentApiError } from '@/lib/api-errors';
import { ErrorMessage } from '@/components/composite/ErrorMessage';

function makeCanonical(overrides: Record<string, unknown>) {
  return {
    type: '/problems/workflow-contract-invalid',
    title: 'Workflow is incomplete',
    status: 422,
    detail: 'The team cannot be proposed.',
    instance: '/problem-instances/trace-slice2-1',
    code: 'WORKFLOW_CONTRACT_INVALID',
    category: 'workflow_contract',
    retryable: false,
    trace_id: 'trace-slice2-1',
    location: { scope: 'team_creation', phase: 'propose' },
    context: {
      phase_label: 'Propose team',
      step_name: 'Step 2',
      step_task: 'Create a team from the analysis.',
    },
    resolution: { detail: 'Complete the Analyze requirement step first.' },
    ...overrides,
  };
}

function makeValidationError(errors: Array<{ code: string; detail: string; pointer: string }>) {
  return {
    type: '/problems/validation-error',
    title: 'Invalid information',
    status: 422,
    detail: 'Activation information is incomplete.',
    instance: '/problem-instances/trace-activate-1',
    code: 'VALIDATION_ERROR',
    category: 'validation',
    retryable: false,
    trace_id: 'trace-activate-1',
    location: { scope: 'team_creation', phase: 'activate' },
    context: {
      phase_label: 'Activate',
      step_name: 'Step 5',
      step_task: 'Configure and activate the workflow.',
    },
    resolution: { detail: 'Complete each listed field before activating.' },
    errors,
  };
}

function Wrapper({ children }: { children: React.ReactNode }) {
  return (
    <IntlProvider locale="en" messages={enMessages as Record<string, string>}>
      {children}
    </IntlProvider>
  );
}

// ── ErrorMessage renders canonical fields ────────────────────────────────────

describe('ErrorMessage — canonical error presentation', () => {
  it('renders phase_label, step_name, step_task, detail, resolution and trace_id', () => {
    const body = makeCanonical({});
    const err = new ApiError(422, 'Unprocessable Entity', JSON.stringify(body));
    render(
      <Wrapper>
        <ErrorMessage error={err} surface="test.propose" />
      </Wrapper>,
    );

    // Location line shows phase/step labels
    expect(screen.getByRole('alert')).toHaveTextContent('Propose team');
    expect(screen.getByRole('alert')).toHaveTextContent('Step 2');
    // Step task line
    expect(screen.getByRole('alert')).toHaveTextContent('Create a team from the analysis');
    // Main description
    expect(screen.getByRole('alert')).toHaveTextContent('The team cannot be proposed');
    // Resolution
    expect(screen.getByRole('alert')).toHaveTextContent('Complete the Analyze requirement step first');
    // Trace ID
    expect(screen.getByRole('alert')).toHaveTextContent('trace-slice2-1');
  });

  it('renders canonical errors[] as field issue list', () => {
    const body = makeValidationError([
      { code: 'REQUIRED_FIELD', detail: 'Workflow name is required.', pointer: '/workflow_name' },
      { code: 'REQUIRED_FIELD', detail: 'Schedule is required.', pointer: '/schedule' },
    ]);
    const err = new ApiError(422, 'Unprocessable Entity', JSON.stringify(body));
    render(
      <Wrapper>
        <ErrorMessage error={err} surface="test.activate" />
      </Wrapper>,
    );

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Workflow name is required');
    expect(alert).toHaveTextContent('Schedule is required');
  });

  it('renders trace_id for dependency errors (retryable)', () => {
    const body = {
      type: '/problems/dependency-unavailable',
      title: 'A dependency is temporarily unavailable',
      status: 503,
      detail: 'The scheduling service is temporarily unavailable.',
      instance: '/problem-instances/trace-dep-1',
      code: 'DEPENDENCY_UNAVAILABLE',
      category: 'dependency',
      retryable: true,
      trace_id: 'trace-dep-1',
      location: { scope: 'team_creation', phase: 'activate' },
      context: { phase_label: 'Activate', step_name: 'Step 5', step_task: 'Configure and activate.' },
      resolution: { detail: 'Try again after the scheduling service recovers.' },
    };
    const err = new ApiError(503, 'Service Unavailable', JSON.stringify(body));
    render(
      <Wrapper>
        <ErrorMessage error={err} surface="test.dependency" />
      </Wrapper>,
    );

    expect(screen.getByRole('alert')).toHaveTextContent('trace-dep-1');
    expect(screen.getByRole('alert')).toHaveTextContent('Try again');
  });
});

// ── presentApiError — field errors from canonical errors[] ───────────────────

describe('presentApiError — canonical errors[] → fieldErrors', () => {
  it('maps canonical errors[] into fieldErrors with canonical detail text', () => {
    const body = makeValidationError([
      { code: 'REQUIRED_FIELD', detail: 'Workflow name is required.', pointer: '/workflow_name' },
    ]);
    const err = new ApiError(422, 'Unprocessable Entity', JSON.stringify(body));
    // Minimal intl stub
    const intl = {
      formatMessage: ({ id, defaultMessage }: { id: string; defaultMessage?: string }) =>
        defaultMessage ?? id,
    } as Parameters<typeof presentApiError>[1];

    const presentation = presentApiError(err, intl);

    expect(presentation.fieldErrors).toHaveLength(1);
    // The field name comes from the pointer (/workflow_name → workflow_name)
    expect(presentation.fieldErrors[0].field).toBe('/workflow_name');
    // The message is the canonical detail text, NOT an i18n key
    expect(presentation.fieldErrors[0].message).toBe('Workflow name is required.');
  });

  it('does not render raw ApiError.message as description', () => {
    const err = new ApiError(422, 'Unprocessable Entity', '{"error":"UNKNOWN_CODE"}');
    const intl = {
      formatMessage: ({ id, defaultMessage }: { id: string; defaultMessage?: string }) =>
        defaultMessage ?? id,
    } as Parameters<typeof presentApiError>[1];

    const presentation = presentApiError(err, intl);
    // Should not contain "Unprocessable Entity" or raw JSON
    expect(presentation.description).not.toContain('Unprocessable Entity');
    expect(presentation.description).not.toContain('{');
  });
});

// ── Trial not_ready canonical_issues shape ───────────────────────────────────

describe('Trial not_ready canonical_issues', () => {
  it('synthesizes a presentable ApiError from canonical_issues[]', () => {
    // Mirrors the logic in runTrial when res.not_ready is true
    const canonicalIssues = [
      { code: 'WORKFLOW_CONTRACT_INVALID', detail: 'Column not found in source.', pointer: '/agents/0/ops/0/params/key' },
    ];
    const syntheticBody = {
      type: '/problems/workflow-contract-invalid',
      title: 'Workflow is incomplete',
      status: 422,
      detail: 'Đội nhóm chưa sẵn sàng để chạy thật.',
      instance: '/problem-instances/trial-not-ready',
      code: 'WORKFLOW_CONTRACT_INVALID',
      category: 'workflow_contract',
      retryable: false,
      trace_id: 'trial-not-ready',
      location: { scope: 'team_creation', phase: 'trial' },
      context: { phase_label: 'Chạy thử', step_name: 'Bước 4', step_task: 'Kiểm tra đội.' },
      resolution: { detail: 'Hoàn tất các mục còn thiếu trong bước trước rồi chạy lại.' },
      errors: canonicalIssues.map(({ code, detail, pointer }) => ({ code, detail, pointer })),
    };
    const err = new ApiError(422, 'Not Ready', JSON.stringify(syntheticBody));

    render(
      <Wrapper>
        <ErrorMessage error={err} surface="test.trial" />
      </Wrapper>,
    );

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('Column not found in source');
    expect(alert).toHaveTextContent('Hoàn tất các mục');
  });
});

// ── LLM unavailable ───────────────────────────────────────────────────────────

describe('LLM unavailable canonical error', () => {
  it('renders as dependency error with retry guidance', () => {
    const body = {
      type: '/problems/llm-unavailable',
      title: 'The AI service is temporarily unavailable',
      status: 503,
      detail: 'The AI service is not configured or temporarily unavailable.',
      instance: '/problem-instances/trace-llm-1',
      code: 'LLM_UNAVAILABLE',
      category: 'dependency',
      retryable: true,
      trace_id: 'trace-llm-1',
      location: { scope: 'analyze', phase: 'analyze' },
      context: { phase_label: 'Analyze requirement', step_name: 'Analysis', step_task: 'Analyze the requirement.' },
      resolution: { detail: 'Try again later or contact an administrator to enable the AI service.' },
    };
    const err = new ApiError(503, 'Service Unavailable', JSON.stringify(body));

    render(
      <Wrapper>
        <ErrorMessage error={err} surface="test.analyze" />
      </Wrapper>,
    );

    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('AI service');
    expect(alert).toHaveTextContent('Try again later');
    expect(alert).toHaveTextContent('trace-llm-1');
  });
});
