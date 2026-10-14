import { memo, useEffect, useRef, useState } from 'react';
import { Handle, NodeToolbar, Position, type NodeProps } from '@xyflow/react';
import { useIntl } from 'react-intl';
import { AlertTriangle, CheckCircle2, Clock, Paperclip, RotateCcw } from 'lucide-react';
import { cn } from '@/lib/utils';
import { formatDuration } from '@/lib/format';
import { useElapsed } from '@/hooks/useElapsed';
import { mapErrorToCta, failureCategoryLabelKey } from '@/lib/runFailure';
import {
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from '@/components/ui/tooltip';
import type { CSSProperties } from 'react';
import { TERMINAL_AGENT_STATUSES, type AgentWorkNode } from '@/types/agent-work';
import { archetypeColorVar, dotClass, statusOf } from './statusVisual';
import { AgentHoverCard } from './AgentHoverCard';

export interface NeonAgentNodeData {
  node: AgentWorkNode;
  dimmed?: boolean;
  focused?: boolean;
  /** Hover/pin focus (focusId from useNeonHighlight) — drives the detail card. */
  hovered?: boolean;
}

function NeonAgentNodeImpl({ data }: NodeProps) {
  const intl = useIntl();
  const d = data as unknown as NeonAgentNodeData;
  const node = d.node;
  const status = statusOf(node.status);
  const isTerminal = TERMINAL_AGENT_STATUSES.has(node.status);
  const name = node.display_name || node.agent_id;
  // Task line: the agent's MISSION (its one-line job) when known — conveys WHAT it
  // does (feedback V2) — else fall back to the generic capability label.
  const subText =
    (node.mission && node.mission.trim()) ||
    node.capability_label_vi ||
    node.capability ||
    node.kind;
  const statusLabel = intl.formatMessage({
    id: 'agent.status.' + status,
    defaultMessage: status,
  });

  // Live elapsed clock — ticks while running, frozen once terminal (D2).
  const elapsed = useElapsed(node.started_at, isTerminal);

  // Keyboard a11y for the hover card: React Flow focuses the .react-flow__node
  // WRAPPER (our ancestor), so listen for focusin/out on it to mirror the mouse
  // hover state (D5). Mouse hover is driven by `hovered` (focusId) from the DAG.
  const rootRef = useRef<HTMLDivElement>(null);
  const [kbFocused, setKbFocused] = useState(false);
  useEffect(() => {
    const wrapper = rootRef.current?.closest('.react-flow__node') as HTMLElement | null;
    if (!wrapper) return;
    const onFocusIn = () => setKbFocused(true);
    const onFocusOut = (e: FocusEvent) => {
      if (!wrapper.contains(e.relatedTarget as Node | null)) setKbFocused(false);
    };
    wrapper.addEventListener('focusin', onFocusIn);
    wrapper.addEventListener('focusout', onFocusOut);
    return () => {
      wrapper.removeEventListener('focusin', onFocusIn);
      wrapper.removeEventListener('focusout', onFocusOut);
    };
  }, []);

  // Truncation detection for the title tooltip (D6) — only show the tooltip when
  // the name actually overflows (ellipsis), so short names don't get noise.
  const titleRef = useRef<HTMLSpanElement>(null);
  const [titleTruncated, setTitleTruncated] = useState(false);
  useEffect(() => {
    const el = titleRef.current;
    if (el) setTitleTruncated(el.scrollWidth > el.clientWidth);
  }, [name]);

  const failureCategory = status === 'failed' ? mapErrorToCta(node.error).category : null;

  const titleSpan = (
    <span ref={titleRef} className="neon-node__title">
      {name}
    </span>
  );

  return (
    <div
      ref={rootRef}
      className={cn('neon-node', d.dimmed && 'is-dim', d.focused && 'is-focus')}
      data-status={status}
      // Carry the node's ARCHETYPE colour (same palette as teams/new) so a SUCCEEDED
      // node shows its true archetype colour instead of a uniform green — the CSS
      // reads --archetype-c only for the succeeded state (grey→accent-pulse→archetype).
      style={{ ['--archetype-c' as string]: archetypeColorVar(node.kind) } as CSSProperties}
      data-testid={`neon-agent-${node.task_id || node.agent_id}`}
      role="group"
      aria-label={intl.formatMessage(
        { id: 'neon.node.aria', defaultMessage: '{name} — {status}' },
        { name, status: statusLabel },
      )}
    >
      <Handle type="target" position={Position.Top} />

      {/* Detail card on hover / keyboard focus — NodeToolbar renders next to the
          node and does NOT scale with zoom, so it's always legible (D5). */}
      <NodeToolbar
        isVisible={Boolean(d.hovered) || kbFocused}
        position={Position.Right}
        offset={12}
        className="nopan"
      >
        <AgentHoverCard node={node} />
      </NodeToolbar>

      <div className="neon-node__head">
        {titleTruncated ? (
          <TooltipProvider delayDuration={200}>
            <Tooltip>
              <TooltipTrigger asChild>{titleSpan}</TooltipTrigger>
              <TooltipContent className="max-w-[260px] text-[12px] leading-[1.4]">
                {name}
              </TooltipContent>
            </Tooltip>
          </TooltipProvider>
        ) : (
          titleSpan
        )}
        <span className={dotClass(status)} aria-hidden="true" />
      </div>

      {/* Task line (V2): the agent MISSION when known (conveys WHAT it does), else the capability label. Shown for every state. */}
      <div className="neon-node__sub" data-testid="neon-mission" title={subText}>
        {subText}
      </div>

      {/* RUNNING (D2 + D10): spinner + badge + planned step count + live clock. Live op i/N needs per-op SSE (fell back to count in P1; see SDD D9). */}
      {status === 'running' ? (
        <div className="neon-node__running" data-testid="neon-running">
          <span className="neon-node__spinner" aria-hidden="true" />
          <span className="neon-node__running-label">{statusLabel}</span>
          {(node.planned_op_count ?? 0) > 0 ? (
            <span className="neon-node__steps" data-testid="neon-steps">
              {intl.formatMessage(
                { id: 'neon.node.steps', defaultMessage: '{count} bước' },
                { count: node.planned_op_count },
              )}
            </span>
          ) : null}
          {elapsed ? (
            <span className="neon-node__elapsed">
              <Clock size={11} aria-hidden="true" />
              {elapsed}
            </span>
          ) : null}
        </div>
      ) : null}

      {/* SUCCEEDED (D3) — prominent result line from the BE summary + an output
          indicator ONLY when an artifact/output ref exists. */}
      {status === 'succeeded' && node.summary ? (
        <div className="neon-node__result" data-testid="neon-result">
          <CheckCircle2 size={12} className="text-status-ok shrink-0" aria-hidden="true" />
          <span className="neon-node__result-text">{node.summary}</span>
          {node.output_ref ? (
            <span
              className="neon-node__output"
              role="img"
              aria-label={intl.formatMessage({ id: 'neon.node.hasOutput', defaultMessage: 'output' })}
            >
              <Paperclip size={12} aria-hidden="true" />
            </span>
          ) : null}
        </div>
      ) : null}

      {/* FAILED (D4): classified category + short reason + a view-details cue. */}
      {status === 'failed' ? (
        <div className="neon-node__error" data-testid="neon-error">
          <div className="neon-node__error-head">
            <AlertTriangle size={12} className="text-status-err shrink-0" aria-hidden="true" />
            <span className="neon-node__error-cat" data-testid="neon-error-category">
              {intl.formatMessage({ id: failureCategoryLabelKey(failureCategory ?? 'generic') })}
            </span>
            {node.error ? (
              <span className="neon-node__error-reason" title={node.error}>
                {node.error}
              </span>
            ) : null}
          </div>
          <span className="neon-node__error-cta">
            {intl.formatMessage({ id: 'run.failure.cta.viewDetails' })}
          </span>
        </div>
      ) : null}

      {/* Generic handoff summary for non running/succeeded/failed states. */}
      {node.summary && status !== 'running' && status !== 'succeeded' && status !== 'failed' ? (
        <div className="neon-node__summary">{node.summary}</div>
      ) : null}

      <div className="neon-node__meta">
        {node.duration_ms != null ? (
          <span className="inline-flex items-center gap-1">
            <Clock size={11} aria-hidden="true" />
            {formatDuration(node.duration_ms)}
          </span>
        ) : null}
        {(node.rerun_count ?? 0) > 0 ? (
          <span className="inline-flex items-center gap-1">
            <RotateCcw size={11} aria-hidden="true" />
            {node.rerun_count}
          </span>
        ) : null}
      </div>

      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

function areEqual(a: NodeProps, b: NodeProps): boolean {
  const x = a.data as unknown as NeonAgentNodeData;
  const y = b.data as unknown as NeonAgentNodeData;
  return (
    x.node === y.node &&
    x.dimmed === y.dimmed &&
    x.focused === y.focused &&
    x.hovered === y.hovered
  );
}

export const NeonAgentNode = memo(NeonAgentNodeImpl, areEqual);
