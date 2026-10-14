import { useIntl } from 'react-intl';
import { cn } from '@/lib/utils';
import { formatDuration } from '@/lib/format';
import { useElapsed } from '@/hooks/useElapsed';
import { TERMINAL_AGENT_STATUSES, type AgentWorkNode } from '@/types/agent-work';
import { statusOf } from './statusVisual';
import { mapErrorToCta, failureCategoryLabelKey } from '@/lib/runFailure';

export interface AgentHoverCardProps {
  node: AgentWorkNode;
}

/** Status chip tone — semantic tokens only (mirrors the classic node pill). */
const STATUS_CHIP: Record<string, string> = {
  pending: 'bg-paper-2 text-muted-foreground',
  queued: 'bg-status-info-bg text-status-info',
  running: 'bg-accent-soft text-accent',
  succeeded: 'bg-status-ok-bg text-status-ok',
  failed: 'bg-status-err-bg text-status-err',
  skipped: 'bg-paper-2 text-muted-foreground',
  cancelled: 'bg-paper-2 text-muted-foreground',
};

/**
 * AgentHoverCard — a presentational detail card surfaced next to a run node via
 * React Flow's <NodeToolbar> on hover / keyboard focus. Read-only; uses only
 * semantic tokens so it themes (light/dark/tenant) automatically. The clock
 * shows the LIVE elapsed time while running and the settled duration once the
 * step is terminal.
 */
export function AgentHoverCard({ node }: AgentHoverCardProps) {
  const intl = useIntl();
  const status = statusOf(node.status);
  const isTerminal = TERMINAL_AGENT_STATUSES.has(node.status);
  const elapsed = useElapsed(node.started_at, isTerminal);
  const name = node.display_name || node.agent_id;

  const statusLabel = intl.formatMessage({
    id: 'agent.status.' + status,
    defaultMessage: status,
  });

  // Running → live clock; terminal → settled duration; otherwise nothing.
  const timeText =
    status === 'running'
      ? elapsed || null
      : node.duration_ms != null
        ? formatDuration(node.duration_ms)
        : null;

  const roleLabel = node.role
    ? intl.formatMessage({ id: 'agent.role.' + node.role, defaultMessage: node.role })
    : null;

  const failureLabel =
    status === 'failed'
      ? intl.formatMessage({ id: failureCategoryLabelKey(mapErrorToCta(node.error).category) })
      : null;

  return (
    <div
      className="w-[280px] rounded-xl border border-line-soft bg-paper p-3.5 text-left shadow-2"
      role="tooltip"
      data-testid={`neon-agent-hovercard-${node.task_id || node.agent_id}`}
    >
      <p className="text-[14px] leading-[1.3] font-semibold text-ink break-words">{name}</p>
      <p className="mt-0.5 text-[12px] leading-[1.4] text-muted-foreground break-words">
        {node.capability_label_vi || node.capability || node.kind}
        {node.kind ? <span className="text-muted-foreground"> · {node.kind}</span> : null}
      </p>

      {/* Mission (agent's one-line job) — full text, clamped to 3 lines; shown only when the BE resolved one. */}
      {node.mission && node.mission.trim() ? (
        <p
          className="mt-1.5 text-[12px] leading-[1.4] text-ink-2 break-words [display:-webkit-box] [-webkit-line-clamp:3] [-webkit-box-orient:vertical] overflow-hidden"
          data-testid={`neon-agent-hovercard-mission-${node.task_id || node.agent_id}`}
        >
          <span className="font-medium text-muted-foreground">
            {intl.formatMessage({ id: 'agent.hover.mission', defaultMessage: 'Mission' })}:{' '}
          </span>
          {node.mission}
        </p>
      ) : null}

      <dl className="mt-2.5 grid grid-cols-[84px_1fr] gap-x-2 gap-y-1.5 text-[12px] leading-[1.4]">
        <dt className="text-muted-foreground">
          {intl.formatMessage({ id: 'agent.hover.status', defaultMessage: 'Status' })}
        </dt>
        <dd className="flex items-center gap-1.5">
          <span
            className={cn(
              'inline-block rounded-full px-1.5 py-0.5 text-[11px] font-medium',
              STATUS_CHIP[status] ?? STATUS_CHIP.pending,
            )}
          >
            {statusLabel}
          </span>
          {timeText ? <span className="font-mono text-ink">{timeText}</span> : null}
        </dd>

        {roleLabel ? (
          <>
            <dt className="text-muted-foreground">
              {intl.formatMessage({ id: 'agent.hover.role', defaultMessage: 'Role' })}
            </dt>
            <dd className="text-ink">{roleLabel}</dd>
          </>
        ) : null}

        <dt className="text-muted-foreground">
          {intl.formatMessage({ id: 'agent.hover.reruns', defaultMessage: 'Reruns' })}
        </dt>
        <dd className="text-ink">{node.rerun_count ?? 0}</dd>

        {failureLabel ? (
          <>
            <dt className="text-status-err">
              {intl.formatMessage({ id: 'agent.hover.error', defaultMessage: 'Error' })}
            </dt>
            <dd className="min-w-0 text-status-err">
              <span className="font-medium">{failureLabel}</span>
              {node.error ? (
                <span className="mt-0.5 block break-words text-ink-2">{node.error}</span>
              ) : null}
            </dd>
          </>
        ) : null}
      </dl>
    </div>
  );
}
