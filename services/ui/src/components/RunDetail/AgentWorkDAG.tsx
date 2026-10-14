import { useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  BackgroundVariant,
  ConnectionLineType,
  Controls,
  type Node,
  type Edge,
  type NodeTypes,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import dagre from '@dagrejs/dagre';
import { AgentNode } from './AgentNode';
import { PhaseHeader } from './PhaseHeader';
import type { AgentWorkResponse, AgentWorkNode } from '@/types/agent-work';

const NODE_W = 240;
const NODE_H = 120;

const nodeTypes: NodeTypes = {
  agent: AgentNode as unknown as NodeTypes[string],
};

interface Props {
  data: AgentWorkResponse;
  onSelectAgent: (taskId: string, node: AgentWorkNode) => void;
  selectedTaskId?: string | null;
}

const SWIMLANE_W = NODE_W + 160; // horizontal gap between domain lanes

function layout(rfNodes: Node[], rfEdges: Edge[]): Node[] {
  if (rfNodes.length === 0) return rfNodes;
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: 'TB', nodesep: 40, ranksep: 80 });
  g.setDefaultEdgeLabel(() => ({}));
  rfNodes.forEach((n) => g.setNode(n.id, { width: NODE_W, height: NODE_H }));
  rfEdges.forEach((e) => g.setEdge(e.source, e.target));
  dagre.layout(g);
  return rfNodes.map((n) => {
    // Senior review [P2] — dagre may not assign a position to every node
    // when the graph has disconnected components or duplicate ids. Guard
    // against undefined so we don't throw at runtime; keep the existing
    // position as a safe fallback.
    const pos = g.node(n.id);
    if (!pos) return n;
    return {
      ...n,
      position: { x: pos.x - NODE_W / 2, y: pos.y - NODE_H / 2 },
    };
  });
}

/**
 * Cross-domain swimlane layout: lay out each domain's subgraph vertically
 * (dagre, per the sub-flow caveat we must layout each subgraph separately),
 * then offset each lane horizontally so domains read as parallel columns.
 * Nodes with no domain ("__none") go into a trailing lane.
 */
function layoutSwimlanes(rfNodes: Node[], rfEdges: Edge[]): Node[] {
  const byDomain = new Map<string, Node[]>();
  for (const n of rfNodes) {
    const dom = ((n.data as { node?: AgentWorkNode })?.node?.domain) || '__none';
    const lane = byDomain.get(dom) ?? [];
    lane.push(n);
    byDomain.set(dom, lane);
  }
  const domains = [...byDomain.keys()].sort();
  const out: Node[] = [];
  domains.forEach((dom, laneIdx) => {
    const laneNodes = byDomain.get(dom) ?? [];
    const laneIds = new Set(laneNodes.map((n) => n.id));
    // Only edges internal to this lane drive its vertical layout.
    const laneEdges = rfEdges.filter((e) => laneIds.has(e.source) && laneIds.has(e.target));
    const positioned = layout(laneNodes, laneEdges);
    const xOffset = laneIdx * SWIMLANE_W;
    for (const n of positioned) {
      out.push({ ...n, position: { x: n.position.x + xOffset, y: n.position.y } });
    }
  });
  return out;
}

function buildNodesByPhase(data: AgentWorkResponse): Map<string, AgentWorkNode[]> {
  const map = new Map<string, AgentWorkNode[]>();
  for (const p of data.phases) map.set(p.id, []);
  // Bucket nodes by phase via agent_ids membership; nodes whose agent is in no
  // phase go into a synthetic '__other' bucket so they still render somewhere.
  const phaseByAgent = new Map<string, string>();
  for (const p of data.phases) {
    for (const aid of p.agent_ids) phaseByAgent.set(aid, p.id);
  }
  for (const n of data.nodes) {
    const phaseId = phaseByAgent.get(n.agent_id) ?? data.phases[0]?.id ?? '__other';
    const bucket = map.get(phaseId) ?? [];
    bucket.push(n);
    map.set(phaseId, bucket);
  }
  return map;
}

function DAGInner({ data, onSelectAgent, selectedTaskId }: Props) {
  const intl = useIntl();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const nodesByPhase = useMemo(() => buildNodesByPhase(data), [data]);

  const { rfNodes, rfEdges } = useMemo(() => {
    const visibleTaskIds = new Set<string>();
    for (const p of data.phases) {
      if (collapsed.has(p.id)) continue;
      for (const n of nodesByPhase.get(p.id) ?? []) {
        visibleTaskIds.add(n.task_id);
      }
    }
    const nodes: Node[] = data.nodes
      .filter((n) => visibleTaskIds.has(n.task_id))
      .map((n) => ({
        id: n.task_id,
        type: 'agent',
        position: { x: 0, y: 0 },
        data: { node: n, selected: n.task_id === selectedTaskId },
        draggable: false,
        selectable: true,
      }));
    const edges: Edge[] = data.edges
      .filter((e) => visibleTaskIds.has(e.from) && visibleTaskIds.has(e.to))
      .map((e, i) => {
        const sourceNode = data.nodes.find((n) => n.task_id === e.from);
        const animated = sourceNode?.status === 'running';
        let style: Record<string, unknown> = { stroke: 'var(--line)' };
        let label: string | undefined;
        if (e.type === 'cross_domain_handoff') {
          // Boundary hop — thicker accent line + domain label.
          style = { stroke: 'var(--accent)', strokeWidth: 2, strokeDasharray: '6 3' };
          label = intl.formatMessage(
            { id: 'graph.edge.crossDomainHandoff', defaultMessage: '{from} → {to}' },
            { from: e.from_domain ?? '', to: e.to_domain ?? '' },
          );
        } else if (e.type === 'handoff') {
          style = { stroke: 'var(--accent)', strokeDasharray: '4 3' };
        }
        return {
          id: `e-${i}-${e.from}-${e.to}`,
          source: e.from,
          target: e.to,
          type: 'smoothstep',
          animated,
          label,
          labelStyle: label ? { fontSize: 10, fill: 'var(--accent)' } : undefined,
          data: { kind: e.type },
          style,
        };
      });
    // Cross-domain runs (≥1 domain present) → swimlane layout; else flat.
    const isCrossDomain = (data.domains?.length ?? 0) > 0;
    const laid = isCrossDomain ? layoutSwimlanes(nodes, edges) : layout(nodes, edges);
    return { rfNodes: laid, rfEdges: edges };
  }, [data, collapsed, selectedTaskId, nodesByPhase, intl]);

  function togglePhase(phaseId: string) {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(phaseId)) next.delete(phaseId);
      else next.add(phaseId);
      return next;
    });
  }

  return (
    <div
      className="grid grid-cols-1 lg:grid-cols-[220px_1fr] gap-3 h-[640px]"
      data-testid="agent-work-dag"
    >
      <aside
        className="space-y-2 overflow-y-auto pr-1 max-h-[160px] lg:max-h-none"
        aria-label={intl.formatMessage({ id: 'builder.dag.ariaLabel' })}
      >
        {data.phases.map((p) => (
          <PhaseHeader
            key={p.id}
            phase={p}
            nodes={nodesByPhase.get(p.id) ?? []}
            collapsed={collapsed.has(p.id)}
            onToggle={() => togglePhase(p.id)}
          />
        ))}
      </aside>
      <div className="relative h-full border border-line-soft rounded-2xl bg-paper-2 overflow-hidden">
        <ReactFlow
          nodes={rfNodes}
          edges={rfEdges}
          nodeTypes={nodeTypes}
          connectionLineType={ConnectionLineType.SmoothStep}
          defaultEdgeOptions={{ type: 'smoothstep', animated: true }}
          fitView
          fitViewOptions={{ padding: 0.2, includeHiddenNodes: false }}
          nodesDraggable={false}
          nodesConnectable={false}
          elementsSelectable={true}
          panOnDrag={true}
          zoomOnScroll={true}
          minZoom={0.4}
          maxZoom={1.5}
          proOptions={{ hideAttribution: true }}
          onNodeClick={(_, n) => {
            const original = data.nodes.find((x) => x.task_id === n.id);
            if (original) onSelectAgent(original.task_id, original);
          }}
        >
          {/* Senior review [P3] — pass an explicit `BackgroundVariant` so the
              prop matches the xyflow v12 enum (was `undefined`). Dots is the
              prototype default per plan §9.1. */}
          <Background variant={BackgroundVariant.Dots} gap={20} size={1} />
          <Controls showInteractive={false} position="bottom-right" />
        </ReactFlow>
      </div>
    </div>
  );
}

export function AgentWorkDAG(props: Props) {
  return (
    <ReactFlowProvider>
      <DAGInner {...props} />
    </ReactFlowProvider>
  );
}
