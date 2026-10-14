import { Handle, Position, type NodeProps } from '@xyflow/react';
import { useIntl } from 'react-intl';
import { cn } from '@/lib/utils';
import { formatDuration } from '@/lib/format';
import { initials } from '@/lib/avatarUtils';
import { lifecycleColorVar } from '@/components/neon-flow/statusVisual';
import type { AgentWorkNode } from '@/types/agent-work';

interface AgentNodeData {
  node: AgentWorkNode;
  selected?: boolean;
}

const STATUS_RING: Record<string, string> = {
  pending: 'ring-line',
  queued: 'ring-status-info',
  running: 'ring-accent',
  succeeded: 'ring-status-ok',
  failed: 'ring-status-err',
  skipped: 'ring-line-soft',
  cancelled: 'ring-line-soft',
};

const STATUS_PILL: Record<string, string> = {
  pending: 'bg-paper-2 text-muted-foreground',
  queued: 'bg-status-info-bg text-status-info',
  running: 'bg-accent-soft text-accent',
  succeeded: 'bg-status-ok-bg text-status-ok',
  failed: 'bg-status-err-bg text-status-err',
  skipped: 'bg-paper-2 text-muted-foreground',
  cancelled: 'bg-paper-2 text-muted-foreground',
};

// Accountability role badge styling (cross-domain runs). accountable = the
// step's signer (governance), reviewer = human check, contributor = doer.
const ROLE_BADGE: Record<string, string> = {
  accountable: 'bg-status-warn-bg text-status-warn',
  reviewer: 'bg-status-info-bg text-status-info',
  contributor: 'bg-paper-2 text-muted-foreground',
};

export function AgentNode({ data, selected }: NodeProps & { data: AgentNodeData }) {
  const intl = useIntl();
  const node = (data?.node ?? (data as unknown as AgentWorkNode));
  const status = node.status ?? 'pending';
  const ringCls = STATUS_RING[status] ?? 'ring-line';
  const pillCls = STATUS_PILL[status] ?? STATUS_PILL.pending;
  const statusLabel = intl.formatMessage({ id: 'agent.status.' + status, defaultMessage: status });
  const name = node.display_name || node.agent_id || 'Agent';
  // LIFECYCLE-driven avatar colour — how a user expects a run to "light up":
  //   • not started (pending/queued/skipped/cancelled) → GREY
  //   • running → the archetype colour, PULSING (so a >5s step is visibly working)
  //   • succeeded → the SAME archetype colour teams/new shows (fetch/transform/…)
  //   • failed → error red
  // The archetype colour comes from the SAME ``archetypeColorVar`` the teams/new
  // orchestration diagram uses (node.kind carries the design-time archetype), so a
  // finished node matches exactly the colour the agent had at creation time.
  // grey (not started) → accent + pulse (running) → archetype colour (done) → red —
  // the SAME lifecycle the Neon node + minimap use (one shared helper).
  const color = lifecycleColorVar(status, node.kind);
  const avatarPulse = status === 'running';

  return (
    <div
      className={cn(
        'w-[260px] bg-paper border border-line-soft rounded-2xl shadow-sm px-4 py-3 select-none transition-shadow hover:shadow-md',
        selected && 'ring-2 ring-offset-2 ring-accent',
      )}
      data-testid={`agent-node-${node.task_id || node.agent_id}`}
      data-status={status}
    >
      <Handle type="target" position={Position.Top} className="!bg-line-soft" />

      <div className="flex items-start gap-3">
        {/* Avatar with status ring */}
        <div
          className={cn('flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-sm font-bold text-white ring-2 ring-offset-1', ringCls, avatarPulse && 'animate-pulse')}
          style={{ background: color }}
        >
          {initials(name)}
          {status === 'running' && (
            <span className="absolute bottom-0 right-0 h-2.5 w-2.5 rounded-full bg-accent animate-pulse border-2 border-paper" />
          )}
        </div>

        <div className="min-w-0 flex-1">
          {/* Name + status */}
          <div className="flex items-center justify-between gap-2">
            <p className="text-sm font-semibold text-ink truncate">{name}</p>
            <span className={cn('inline-block px-1.5 py-0.5 rounded-full text-[11px] font-medium whitespace-nowrap', pillCls)}>
              {statusLabel}
            </span>
          </div>

          {/* Role / capability */}
          <p className="text-xs text-muted-foreground truncate mt-0.5">
            {node.capability_label_vi || node.capability || node.kind}
          </p>

          {/* Accountability role + domain badges (cross-domain runs) */}
          {(node.role || node.domain) && (
            <div className="flex items-center gap-1 mt-1 flex-wrap">
              {node.role && (
                <span
                  className={cn(
                    'inline-block px-1.5 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wide',
                    ROLE_BADGE[node.role] ?? ROLE_BADGE.contributor,
                  )}
                  data-testid={`agent-role-${node.role}`}
                >
                  {intl.formatMessage({
                    id: 'agent.role.' + node.role,
                    defaultMessage: node.role,
                  })}
                </span>
              )}
              {node.domain && (
                <span
                  className="inline-block px-1.5 py-0.5 rounded-full text-[10px] font-medium bg-accent-soft text-accent"
                  data-testid={`agent-domain-${node.domain}`}
                >
                  {node.domain}
                </span>
              )}
            </div>
          )}

          {/* Handoff message — what this agent did */}
          {node.summary && (
            <p className="text-xs text-ink-2 mt-1.5 italic line-clamp-2">
              "{node.summary}"
            </p>
          )}

          {/* Duration / error */}
          <div className="flex items-center gap-2 mt-1.5 text-[11px] text-muted-foreground">
            {node.duration_ms != null && (
              <span className="font-mono">⏱ {formatDuration(node.duration_ms)}</span>
            )}
            {(node.rerun_count ?? 0) > 0 && (
              <span className="text-status-warn font-semibold">↻ {node.rerun_count}</span>
            )}
            {node.error && status === 'failed' && (
              <span className="truncate text-status-err" title={node.error}>{node.error}</span>
            )}
          </div>
        </div>
      </div>

      <Handle type="source" position={Position.Bottom} className="!bg-line-soft" />
    </div>
  );
}
