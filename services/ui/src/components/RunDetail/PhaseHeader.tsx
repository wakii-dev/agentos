import { useIntl } from 'react-intl';
import { ChevronDown, ChevronRight } from 'lucide-react';
import { cn } from '@/lib/utils';
import type { AgentWorkNode, AgentWorkPhase } from '@/types/agent-work';

interface Props {
  phase: AgentWorkPhase;
  nodes: AgentWorkNode[]; // nodes belonging to this phase
  collapsed: boolean;
  onToggle: () => void;
}

/**
 * PhaseHeader — clickable band rendered alongside the DAG canvas. Shows the
 * phase label, an aggregate status pill, and a `<succeeded>/<total>` count.
 */
export function PhaseHeader({ phase, nodes, collapsed, onToggle }: Props) {
  const intl = useIntl();
  const total = nodes.length;
  const succeeded = nodes.filter((n) => n.status === 'succeeded').length;
  const failed = nodes.some((n) => n.status === 'failed');
  const running = nodes.some((n) => n.status === 'running');

  let pillCls = 'bg-paper-2 text-muted-foreground';
  let pillLabel = intl.formatMessage({ id: 'phase.status.pending', defaultMessage: 'Chờ' });
  if (failed) {
    pillCls = 'bg-status-err-bg text-status-err';
    pillLabel = intl.formatMessage({ id: 'phase.status.failed', defaultMessage: 'Lỗi' });
  } else if (succeeded === total && total > 0) {
    pillCls = 'bg-status-ok-bg text-status-ok';
    pillLabel = intl.formatMessage({ id: 'phase.status.succeeded', defaultMessage: 'Hoàn tất' });
  } else if (running) {
    pillCls = 'bg-accent-soft text-accent';
    pillLabel = intl.formatMessage({ id: 'phase.status.running', defaultMessage: 'Đang chạy' });
  }

  return (
    <button
      type="button"
      onClick={onToggle}
      aria-expanded={!collapsed}
      data-testid={`phase-header-${phase.id}`}
      className={cn(
        'w-full text-left flex items-center gap-2 px-3 py-2 rounded-md',
        'bg-paper border border-line hover:bg-paper-2 transition-colors',
        'focus:outline-none focus:ring-2 focus:ring-accent',
      )}
    >
      {collapsed ? (
        <ChevronRight className="h-4 w-4 text-muted-foreground shrink-0" aria-hidden="true" />
      ) : (
        <ChevronDown className="h-4 w-4 text-muted-foreground shrink-0" aria-hidden="true" />
      )}
      <div className="min-w-0 flex-1">
        <p className="text-sm font-semibold text-ink truncate">{phase.label_vi}</p>
        <p className="text-[11px] text-muted-foreground">
          {succeeded}/{total} agents
        </p>
      </div>
      <span
        className={cn(
          'inline-block px-2 py-0.5 rounded-full text-[11px] font-semibold whitespace-nowrap',
          pillCls,
        )}
      >
        {pillLabel}
      </span>
    </button>
  );
}
