// ── Classic OrchestrationDiagram (@xyflow/react) ─────────────────────────────
// Extracted VERBATIM out of phaseHelpers.tsx (React 300-LOC budget) so the classic
// @xyflow/react graph lives in its own module. PRESENTATIONAL only: no durable
// state, no reducer access (INV-1); the ONE op-chain edit surface is untouched
// (INV-2). phaseHelpers re-exports OrchestrationDiagram so existing importers
// (OrchestratePhase + the TeamCreation host re-export) keep resolving it unchanged.
import { useMemo } from 'react';
import { useIntl } from 'react-intl';
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  Panel,
  type Node,
  type Edge,
} from '@xyflow/react';
import { archetypeColorVar, archetypeGroupLabel, ARCHETYPE_LEGEND } from '@/components/neon-flow/statusVisual';
import { layoutWithParallelGroups } from '@/components/neon-flow/layout';
import { useAgentTypes } from '@/hooks/useAgentTypes';
import { type AgentData } from './draftReducer';

// ── Orchestration Diagram (Vertical with parallel rows) ──────────────────────

interface OrchestrationProps {
  agents: AgentData[];
  orchestration: { edges: Array<{ source: string; target: string }>; parallel_groups: string[][] };
  onNodeClick: (id: string) => void;
}

// R-26/T-26: Phase 3 graph rendered with @xyflow/react (reuse pattern from Builder per Q6).
// Auto layout via dagre, zoom/pan controls + minimap + background grid built-in.
const ORCH_NODE_W = 200;
const ORCH_NODE_H = 80;
// Classic-view nodes theme via CSS tokens (light/dark aware): neutral paper surface +
// ink text, distinguished per archetype by a colored left-border accent. Archetype →
// token mapping reuses the shared neon-flow vocabulary so both views stay consistent.

// DRY: the dagre layout (now parallel-group aware) is shared with the Neon view
// via layoutWithParallelGroups; this wrapper only injects the classic node dims.
function orchestrationLayout(
  nodes: Node[],
  edges: Edge[],
  parallelGroups?: string[][],
): Node[] {
  return layoutWithParallelGroups(nodes, edges, parallelGroups, {
    nodeW: ORCH_NODE_W,
    nodeH: ORCH_NODE_H,
    nodesep: 30,
    ranksep: 50,
  });
}

function OrchestrationDiagramInner({ agents, orchestration, onNodeClick }: OrchestrationProps) {
  const intl = useIntl();
  const { displayName } = useAgentTypes();
  const groupLabel = (archetype: string) => archetypeGroupLabel(archetype, intl, displayName);
  const getShortDesc = (mission: string) => mission.split('\n')[0]?.replace(/^[•\-]\s*/, '').substring(0, 60) || '';

  const { rfNodes, rfEdges } = useMemo(() => {
    const nodes: Node[] = agents.map((a) => ({
      id: a.id,
      data: { label: a.name, archetype: a.archetype, group: groupLabel(a.archetype), desc: getShortDesc(a.mission) },
      position: { x: 0, y: 0 },
      // Pin BOTH width and height to the dagre constants so the rendered node
      // matches the reserved layout box and the MiniMap gets non-degenerate
      // bounds on first paint (height was previously missing → blank minimap).
      style: {
        width: ORCH_NODE_W,
        height: ORCH_NODE_H,
        boxSizing: 'border-box',
        display: 'flex',
        flexDirection: 'column',
        justifyContent: 'center',
        background: 'var(--paper-2)',
        color: 'var(--ink)',
        border: '1px solid var(--line-soft)',
        borderLeft: `3px solid ${archetypeColorVar(a.archetype)}`,
        borderRadius: 12,
        padding: 8,
        fontSize: 12,
      },
    }));
    const edges: Edge[] = (orchestration.edges ?? []).map((e, i) => ({
      id: `e_${e.source}_${e.target}_${i}`,
      source: e.source,
      target: e.target,
      type: 'smoothstep',
      animated: false,
      style: { stroke: 'var(--line-soft)', strokeWidth: 1.5 },
    }));
    // Honour backend parallel_groups AS-IS (same-rank for concurrent agents).
    return {
      rfNodes: orchestrationLayout(nodes, edges, orchestration.parallel_groups),
      rfEdges: edges,
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agents, orchestration.edges, orchestration.parallel_groups]);

  // Distinct archetypes actually present, in canonical legend order (shared SoT).
  const legendArchetypes = useMemo(() => {
    const present = new Set(agents.map((a) => a.archetype));
    return ARCHETYPE_LEGEND.filter((a) => present.has(a));
  }, [agents]);

  return (
    <div className="w-full h-[480px]" data-testid="orchestration-flow">
      <ReactFlow
        nodes={rfNodes}
        edges={rfEdges}
        onNodeClick={(_, n) => onNodeClick(n.id)}
        fitView
        fitViewOptions={{ padding: 0.15 }}
        proOptions={{ hideAttribution: true }}
        nodesDraggable={false}
        nodesConnectable={false}
        elementsSelectable
      >
        <Background variant={BackgroundVariant.Dots} gap={20} size={1} />
        <Controls showInteractive={false} position="bottom-right" />
        <MiniMap pannable zoomable position="bottom-left" nodeColor={(n) => archetypeColorVar((n.data as { archetype?: string })?.archetype ?? '')} />
        {legendArchetypes.length > 0 && (
          <Panel position="top-right" className="orch-legend" data-testid="orch-legend">
            <span className="orch-legend__title">
              {intl.formatMessage({ id: 'orchestration.legend.title', defaultMessage: 'Legend' })}
            </span>
            <ul className="orch-legend__list">
              {legendArchetypes.map((a) => (
                <li key={a} className="orch-legend__item" data-archetype={a}>
                  <span
                    className="orch-legend__swatch"
                    style={{ background: archetypeColorVar(a) }}
                    aria-hidden="true"
                  />
                  <span className="orch-legend__label">{groupLabel(a)}</span>
                </li>
              ))}
            </ul>
          </Panel>
        )}
      </ReactFlow>
    </div>
  );
}

// Exported (named) so the classic-diagram dimension-contract test can render it in
// isolation — analogous to NeonOrchestrationDiagram. The page imports it locally;
// the named export adds no behaviour, only test surface.
export function OrchestrationDiagram(props: OrchestrationProps) {
  return (
    <ReactFlowProvider>
      <OrchestrationDiagramInner {...props} />
    </ReactFlowProvider>
  );
}
