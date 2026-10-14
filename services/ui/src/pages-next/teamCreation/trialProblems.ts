import type { IntlShape } from 'react-intl';

/** One blocking issue rendered as a row of the canonical problem's `errors[]`. */
export interface TrialProblemIssue { code: string; detail: string; pointer?: string | null }

export type TrialProblemKind = 'not_ready' | 'stale';

interface TrialProblemParams {
  type: string;
  status: number;
  instance: string;
  code: string;
  category: string;
  retryable: boolean;
  traceId: string;
  errors: TrialProblemIssue[];
}

const COPY_KEYS: Record<TrialProblemKind, { title: string; detail: string; resolution: string }> = {
  not_ready: {
    title: 'team_creation.trial.problem.not_ready.title',
    detail: 'team_creation.trial.problem.not_ready.detail',
    resolution: 'team_creation.trial.problem.not_ready.resolution',
  },
  stale: {
    title: 'team_creation.trial.problem.stale.title',
    detail: 'team_creation.trial.problem.stale.detail',
    resolution: 'team_creation.trial.problem.stale.resolution',
  },
};

/**
 * Build the canonical RFC 9457-shaped body for a synthetic trial refusal.
 *
 * Both refusal kinds share one typed localization path and one context definition,
 * preventing future call sites from copying user-facing literals into orchestration
 * code or drifting away from the ErrorMessage contract.
 */
export function buildTrialProblemBody(
  intl: IntlShape,
  kind: TrialProblemKind,
  params: TrialProblemParams,
) {
  const keys = COPY_KEYS[kind];
  return {
    type: params.type,
    title: intl.formatMessage({ id: keys.title }),
    status: params.status,
    detail: intl.formatMessage({ id: keys.detail }),
    instance: params.instance,
    code: params.code,
    category: params.category,
    retryable: params.retryable,
    trace_id: params.traceId,
    location: { scope: 'team_creation', phase: 'trial' },
    context: {
      phase_label: intl.formatMessage({ id: 'team_creation.trial.problem.context.phase' }),
      step_name: intl.formatMessage({ id: 'team_creation.trial.problem.context.step' }),
      step_task: intl.formatMessage({ id: 'team_creation.trial.problem.context.task' }),
    },
    resolution: { detail: intl.formatMessage({ id: keys.resolution }) },
    errors: params.errors,
  };
}
