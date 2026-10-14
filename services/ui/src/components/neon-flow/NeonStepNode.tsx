import { memo, type CSSProperties } from 'react';
import { Handle, Position, type NodeProps } from '@xyflow/react';
import { useIntl } from 'react-intl';
import { cn } from '@/lib/utils';
import { archetypeColorVar, archetypeGroupLabel } from './statusVisual';

export interface NeonStepNodeData {
  label: string;
  archetype: string;
  /** Cleaned mission shown on the node (clamps to 2 lines via CSS). */
  desc?: string;
  /** Full mission text — surfaced on hover via the title attribute. */
  mission?: string;
  dimmed?: boolean;
  focused?: boolean;
}

/* Node cho sơ đồ điều phối (design-time) — màu theo archetype, không status runtime.
   Hiện nhãn archetype (chữ) + nhiệm vụ tối đa 2 dòng; mission đầy đủ xem khi hover. */
function NeonStepNodeImpl({ data }: NodeProps) {
  const intl = useIntl();
  const d = data as unknown as NeonStepNodeData;
  const archetypeLabel = archetypeGroupLabel(d.archetype, intl);
  return (
    <div
      className={cn('neon-node', d.dimmed && 'is-dim', d.focused && 'is-focus')}
      style={{ ['--c']: archetypeColorVar(d.archetype) } as CSSProperties}
      role="group"
      aria-label={`${d.label} — ${archetypeLabel}`}
      // Full mission on hover — the node clamps to 2 lines, so the title carries
      // the complete text (NeonStepNode has no hover card; a title is the low-risk
      // affordance). Falls back to the label when there is no mission.
      title={d.mission || d.desc || d.label}
    >
      <Handle type="target" position={Position.Top} />
      <div className="neon-node__head">
        <span className="neon-node__title">{d.label}</span>
        <span className="neon-node__archetype-badge" data-testid="neon-step-archetype">
          {archetypeLabel}
        </span>
      </div>
      {d.desc ? (
        <div className="neon-node__sub neon-node__sub--clamp2" data-testid="neon-step-desc">
          {d.desc}
        </div>
      ) : null}
      <Handle type="source" position={Position.Bottom} />
    </div>
  );
}

function areEqual(a: NodeProps, b: NodeProps): boolean {
  const x = a.data as unknown as NeonStepNodeData;
  const y = b.data as unknown as NeonStepNodeData;
  return (
    x.label === y.label &&
    x.archetype === y.archetype &&
    x.desc === y.desc &&
    x.mission === y.mission &&
    x.dimmed === y.dimmed &&
    x.focused === y.focused
  );
}

export const NeonStepNode = memo(NeonStepNodeImpl, areEqual);
