// T-3.4 / F-10: formatApiError must surface the FRIENDLY "AI chưa được cấu hình"
// copy for the structured 503 LLM_UNAVAILABLE degradation — not swallow it into
// the generic 5xx "Lỗi máy chủ" message (which is what the plain >=500 branch
// would do). Regression guard for the W3 senior-review patch.
import { describe, it, expect } from 'vitest';
import { createIntl, createIntlCache } from 'react-intl';
import { ApiError, formatApiError, presentApiError } from '@/lib/api-errors';
import viMessages from '@/i18n/vi.json';
import enMessages from '@/i18n/en.json';

const intl = createIntl(
  { locale: 'vi', messages: viMessages as Record<string, string> },
  createIntlCache(),
);

describe('formatApiError — LLM_UNAVAILABLE friendly degradation (T-3.4/F-10)', () => {
  it('renders the friendly llm_unavailable copy for the structured 503, NOT the generic server error', () => {
    const e = new ApiError(
      503,
      'Service Unavailable',
      JSON.stringify({
        detail: {
          error: 'LLM_UNAVAILABLE',
          message: 'AI chưa được cấu hình hoặc tạm thời không phản hồi — vui lòng thử lại sau.',
          message_vi: 'AI chưa được cấu hình hoặc tạm thời không phản hồi — vui lòng thử lại sau.',
        },
      }),
    );
    const msg = formatApiError(e, intl);
    expect(msg).toBe((viMessages as Record<string, string>)['errors.api.llm_unavailable']);
    expect(msg).toContain('AI chưa được cấu hình');
    expect(msg).not.toBe((viMessages as Record<string, string>)['errors.api.server_error']);
  });

  it('still maps other 5xx errors to the generic server-error message (behaviour unchanged)', () => {
    const e = new ApiError(500, 'Internal Server Error', JSON.stringify({ detail: { error: 'ANALYSIS_FAILED' } }));
    expect(formatApiError(e, intl)).toBe((viMessages as Record<string, string>)['errors.api.server_error']);
  });

  it('still maps known 4xx codes through ERROR_CODE_TO_I18N (behaviour unchanged)', () => {
    const e = new ApiError(422, 'Unprocessable Entity', JSON.stringify({ detail: { error: 'INVALID_SCHEDULE' } }));
    expect(formatApiError(e, intl)).toBe((viMessages as Record<string, string>)['errors.api.invalid_schedule']);
  });
});

describe('TRIAL_STALE registry coverage', () => {
  it.each([
    ['vi', viMessages] as const,
    ['en', enMessages] as const,
  ])('maps description and resolution through the shared registry for %s', (locale, messages) => {
    const localeIntl = createIntl(
      { locale, messages: messages as Record<string, string> },
      createIntlCache(),
    );
    const error = new ApiError(409, 'Conflict', JSON.stringify({
      type: '/problems/conflict',
      title: 'Conflict',
      status: 409,
      instance: '/problem-instances/trial-stale',
      code: 'TRIAL_STALE',
      category: 'conflict',
      retryable: true,
      trace_id: 'trial-stale',
    }));

    const presentation = presentApiError(error, localeIntl);
    expect(presentation.description).toBe(messages['errors.api.trial_stale']);
    expect(presentation.resolution).toBe(messages['errors.resolution.trial_stale']);
    expect(formatApiError(error, localeIntl)).toBe(messages['errors.api.trial_stale']);
  });
});

// MR !394 package 2B (operation 5): every code of the frozen session-liveness +
// remediation matrix must resolve to localized copy, so no toast falls back to the
// category placeholder (or to a server string the FE cannot control).
describe('formatApiError — frozen session/remediation error matrix', () => {
  const MATRIX: Array<[number, string, string]> = [
    [409, 'SESSION_NOT_READY', 'errors.api.session_not_ready'],
    [404, 'SESSION_NOT_FOUND', 'errors.api.session_not_found'],
    [500, 'SESSION_REVOKE_FAILED', 'errors.api.session_revoke_failed'],
    [409, 'SOURCE_SYSTEM_MISMATCH', 'errors.api.source_system_mismatch'],
    [404, 'REMEDIATION_NOT_FOUND', 'errors.api.remediation_not_found'],
    [403, 'REMEDIATION_FORBIDDEN', 'errors.api.remediation_forbidden'],
    [410, 'REMEDIATION_EXPIRED', 'errors.api.remediation_expired'],
    [409, 'REMEDIATION_ALREADY_APPLIED', 'errors.api.remediation_already_applied'],
    [409, 'REMEDIATION_STALE', 'errors.api.remediation_stale'],
    [409, 'REMEDIATION_CONTEXT_MISSING', 'errors.api.remediation_context_missing'],
    [500, 'REMEDIATION_APPLY_FAILED', 'errors.api.remediation_apply_failed'],
    [422, 'VALIDATION_ERROR', 'errors.api.validation_error'],
  ];

  it.each(MATRIX)('maps %s %s to its localized copy', (status, code, key) => {
    const e = new ApiError(status, 'Error', JSON.stringify({
      type: `/problems/${code.toLowerCase().replace(/_/g, '-')}`,
      title: 'Blocked',
      status,
      detail: 'Server detail',
      instance: '/problem-instances/x',
      code,
      category: status === 409 ? 'conflict' : status === 403 ? 'permission' : status >= 500 ? 'system' : 'validation',
      retryable: false,
      trace_id: 't',
    }));
    const msg = formatApiError(e, intl);
    expect(msg).toBe((viMessages as Record<string, string>)[key]);
    expect(msg).not.toContain('Server detail');
    expect(msg).not.toMatch(/[{}]/);
  });
});

describe('async analyze failure — canonical problem boundary (TD-0044)', () => {
  // The exact shape services/api/error_handlers.build_problem_dict produces for a FAILED
  // background analyze, carried on the SSE `analysis_failed` payload (analysis_error_canonical)
  // and re-served by GET team-detail on resume. The wizard builds `new ApiError(status,
  // title, JSON.stringify(canonical))`; this pins that the FE reads it as CANONICAL (not
  // legacy) so ErrorMessage renders a PERSISTENT banner with detail + resolution + trace id
  // — the failure used to surface only as a transient toast with neither.
  const analyzeCanonical = {
    type: '/problems/analysis-timeout',
    title: 'Phân tích yêu cầu quá thời gian',
    status: 504,
    detail: 'Phân tích yêu cầu quá thời gian cho phép — vui lòng thử lại.',
    instance: '/problem-instances/abc123',
    code: 'ANALYSIS_TIMEOUT',
    category: 'dependency',
    location: { scope: 'team_creation', phase: 'recruit' },
    context: { phase_label: 'Phân tích yêu cầu', step_name: 'Bước 1' },
    resolution: { detail: 'Vui lòng thử phân tích lại. Nếu lỗi tiếp diễn, liên hệ quản trị viên.' },
    retryable: true,
    trace_id: 'abc123',
    errors: null,
  };

  it('normalizes the analyze canonical as source=canonical with its code + trace id', () => {
    const e = new ApiError(504, analyzeCanonical.title, JSON.stringify(analyzeCanonical));
    expect(e.source).toBe('canonical');
    expect(e.code).toBe('ANALYSIS_TIMEOUT');
    expect(e.retryable).toBe(true);
    expect(e.traceId).toBe('abc123');
  });

  it('presents the canonical detail + resolution + trace id (a persistent banner, not a toast)', () => {
    const e = new ApiError(504, analyzeCanonical.title, JSON.stringify(analyzeCanonical));
    const p = presentApiError(e, intl);
    expect(p.title).toBe(analyzeCanonical.title);
    expect(p.description).toBe(analyzeCanonical.detail);
    expect(p.resolution).toBe(analyzeCanonical.resolution.detail);
    expect(p.traceId).toBe('abc123');
    expect(p.retryable).toBe(true);
  });
});
