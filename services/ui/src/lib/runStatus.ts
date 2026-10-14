import { useIntl } from 'react-intl';
import { createElement } from 'react';

export type RunStatus =
  | 'succeeded'
  | 'completed'
  | 'running'
  | 'pending'
  | 'awaiting_approval'
  | 'failed'
  | 'cancelled';

export const STATUS_META: Record<string, { labelKey: string; cls: string }> = {
  succeeded:         { labelKey: 'runStatus.succeeded',         cls: 'bg-status-ok-bg text-status-ok' },
  completed:         { labelKey: 'runStatus.completed',         cls: 'bg-status-ok-bg text-status-ok' },
  running:           { labelKey: 'runStatus.running',           cls: 'bg-status-info-bg text-status-info' },
  pending:           { labelKey: 'runStatus.pending',           cls: 'bg-status-warn-bg text-status-warn' },
  awaiting_approval: { labelKey: 'runStatus.awaiting_approval', cls: 'bg-status-warn-bg text-status-warn' },
  failed:            { labelKey: 'runStatus.failed',            cls: 'bg-status-err-bg text-status-err' },
  cancelled:         { labelKey: 'runStatus.cancelled',         cls: 'bg-status-neutral-bg text-status-neutral' },
};

export function StatusBadge({ status }: { status: string }) {
  const intl = useIntl();
  const meta = STATUS_META[status] ?? STATUS_META.cancelled;
  return createElement(
    'span',
    { className: `inline-block px-2.5 py-0.5 rounded-full text-xs font-semibold ${meta.cls}` },
    intl.formatMessage({ id: meta.labelKey }),
  );
}
