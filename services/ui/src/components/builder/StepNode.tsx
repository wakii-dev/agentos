import { useIntl } from "react-intl";
import { Handle, Position, type NodeProps } from "@xyflow/react";
import { AlertCircle, CheckCircle2 } from "lucide-react";
import { STEP_TYPES } from "@/hooks/useBuilderGraph";
import { avatarColor, initials } from "@/lib/avatarUtils";

export function StepNode({ data }: NodeProps) {
  const intl = useIntl();
  const meta = STEP_TYPES.find((s) => s.type === data.stepType) ?? STEP_TYPES[0];
  const hasError = !!data.validationError;
  const name = (data.agentName as string) || (data.label as string) || 'Agent';
  const color = avatarColor(name);
  const readiness = (data.readiness as 'new' | 'training' | 'ready') || 'new';

  return (
    <div
      className="relative flex items-center gap-3 rounded-2xl border border-line-soft bg-paper px-4 py-3 shadow-sm transition-shadow hover:shadow-md"
      style={hasError ? { borderColor: 'var(--status-err)' } : undefined}
    >
      <Handle type="target" position={Position.Top} className="!bg-line-soft" />

      {/* Avatar with readiness indicator */}
      <div className="relative">
        <div
          className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-sm font-bold text-white"
          style={{ background: color }}
        >
          {initials(name)}
        </div>
        {readiness === 'ready' && (
          <CheckCircle2 size={14} className="absolute -bottom-0.5 -right-0.5 text-status-ok fill-paper" />
        )}
        {readiness === 'training' && (
          <span className="absolute -bottom-0.5 -right-0.5 h-3.5 w-3.5 rounded-full bg-status-warn border-2 border-paper animate-pulse" />
        )}
      </div>

      {/* Info */}
      <div className="min-w-0 flex-1">
        <div className="text-sm font-semibold text-ink truncate">{name}</div>
        <div className="text-xs text-muted-foreground truncate">
          {intl.formatMessage({ id: meta.label, defaultMessage: meta.label.split(".").pop() })}
        </div>
        {readiness === 'new' && (
          <div className="text-[11px] text-status-info mt-0.5">{intl.formatMessage({ id: 'agent.readiness.new' })}</div>
        )}
      </div>

      {/* Error indicator */}
      {hasError && (
        <div className="absolute -top-1.5 -right-1.5" title={String(data.validationError)}>
          <AlertCircle size={16} strokeWidth={1.5} className="text-status-err" />
        </div>
      )}

      {/* AI badge */}
      {!!data._ai_generated && (
        <span
          className="absolute -top-1 -right-1 flex h-5 w-5 items-center justify-center rounded-full bg-accent text-white text-[9px] font-bold"
          title={intl.formatMessage({ id: 'builder.node.aiGenerated', defaultMessage: 'Do AI đề xuất' })}
        >
          AI
        </span>
      )}

      <Handle type="source" position={Position.Bottom} className="!bg-line-soft" />
    </div>
  );
}
