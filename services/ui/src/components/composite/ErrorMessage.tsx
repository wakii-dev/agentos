import { useEffect } from 'react';
import { AlertCircle } from 'lucide-react';
import { useIntl } from 'react-intl';

import { presentApiError, trackApiError } from '@/lib/api-errors';
import { cn } from '@/lib/utils';

interface Props {
  error: unknown;
  /** Telemetry surface tag. Optional so lightweight/inline banners can omit it. */
  surface?: string;
  id?: string;
  className?: string;
  'data-testid'?: string;
  /** When set, each field/issue <li> gets data-testid=`${issueTestId}-${index}` so a
   *  bespoke issue checklist migrated into ErrorMessage keeps its per-issue test hooks. */
  issueTestId?: string;
}

export function ErrorMessage({ error, surface, id, className, issueTestId, 'data-testid': dataTestId }: Props) {
  const intl = useIntl();
  const presentation = presentApiError(error, intl);

  useEffect(() => {
    trackApiError(error, surface ?? 'unknown');
  }, [error, surface]);

  return (
    <div id={id} data-testid={dataTestId} className={cn('border border-status-err/40 bg-status-err-bg p-3', className)} role="alert" aria-live="assertive" aria-atomic="true">
      <div className="flex items-start gap-2">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-status-err" aria-hidden />
        <div className="min-w-0 space-y-1 text-sm">
          <p className="font-medium text-ink">{presentation.title}</p>
          {presentation.locationText && <p className="text-ink-muted">{presentation.locationText}</p>}
          {presentation.stepTaskText && (
            <p className="text-ink-muted">
              {intl.formatMessage({ id: 'errors.message.step_task' }, { task: presentation.stepTaskText })}
            </p>
          )}
          <p className="text-ink">{presentation.description}</p>
          {presentation.resolution && (
            <p className="text-ink">
              {intl.formatMessage({ id: 'errors.message.resolution' }, { resolution: presentation.resolution })}
            </p>
          )}
          {presentation.fieldErrors.length > 0 && (
            <ul className="list-disc space-y-1 pl-5 text-ink" aria-label={intl.formatMessage({ id: 'errors.message.field_errors', defaultMessage: 'Chi tiết cần sửa' })}>
              {presentation.fieldErrors.map((fieldError, i) => (
                <li key={`${fieldError.field}-${fieldError.message}`}
                  data-testid={issueTestId ? `${issueTestId}-${i}` : undefined}
                  data-code={fieldError.code}>
                  <span className="font-medium">{fieldError.field}: </span>{fieldError.message}
                </li>
              ))}
            </ul>
          )}
          {presentation.traceId && (
            <p className="text-xs text-ink-muted">
              {intl.formatMessage({ id: 'errors.message.trace_id' }, { traceId: presentation.traceId })}
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
