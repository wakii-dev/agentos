import { useCallback, useMemo, useState } from 'react';
import { useIntl } from 'react-intl';
import {
  ReactFlow,
  ReactFlowProvider,
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  type Node,
  type Edge,
  type NodeTypes,
  type EdgeTypes,
  type NodeMouseHandler,
} from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import dagre from '@dagrejs/dagre';
import { PhaseHeader } from '@/components/RunDetail/PhaseHeader';
import type { AgentWorkResponse, AgentWorkNode } from '@/types/agent-work';
import { NeonAgentNode } from './NeonAgentNode';
import { NeonFlowEdge } from './NeonFlowEdge';
import { useNeonHighlight } from './useNeonHighlight';
import { lifecycleColorVar, statusColorVar, statusOf } from './statusVisual';
import './neon-flow.css';

const NODE_W = 240;
const NODE_H = 120;
const SWIMLANE_W = NODE_W + 160;
const EDGE_ANIM_BUDGET = 80;

const nodeTypes: NodeTypes = {
  neonAgent: NeonAgentNode as unknown as NodeTypes[string],
};
const edgeTypes: EdgeTypes = {
  neonFlow: NeonFlowEdge as unknown as EdgeTypes[string],
};

interface Props {
  data: AgentWorkResponse;
  onSelectAgent: (taskId: string, node: AgentWorkNode) => void;
  selectedTaskId?: string | null;
}

// ── Layout: cùng thuật toán với AgentWorkDAG (dagre TB + swimlane theo domain) ──
function layout(rfNodes: Node[], rfEdges: Edge[]): Node[] {
  if (rfNodes.length === 0) return rfNodes;
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: 'TB', nodesep: 40, ranksep: 80 });
  g.setDefaultEdgeLabel(() => ({}));
  rfNodes.forEach((n) => g.setNode(n.id, { width: NODE_W, height: NODE_H }));
  rfEdges.forEach((e) => g.setEdge(e.source, e.target));
  dagre.layout(g);
  return rfNodes.map((n) => {
    const pos = g.node(n.id);
    if (!pos) return n;
    return { ...n, position: { x: pos.x - NODE_W / 2, y: pos.y - NODE_H / 2 } };
  });
}

function layoutSwimlanes(rfNodes: Node[], rfEdges: Edge[]): Node[] {
  const byDomain = new Map<string, Node[]>();
  for (const n of rfNodes) {
    const dom = (n.data as { node?: AgentWorkNode })?.node?.domain || '__none';
    const lane = byDomain.get(dom) ?? [];
    lane.push(n);
    byDomain.set(dom, lane);
  }
  const domains = [...byDomain.keys()].sort();
  const out: Node[] = [];
  domains.forEach((dom, laneIdx) => {
    const laneNodes = byDomain.get(dom) ?? [];
    const laneIds = new Set(laneNodes.map((n) => n.id));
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

/** Cạnh thuộc "active frontier" — data đang chảy tới agent đang chạy. */
function isActiveEdge(srcStatus: string, dstStatus: string): boolean {
  const s = statusOf(srcStatus);
  const t = statusOf(dstStatus);
  return s === 'running' || (s === 'succeeded' && (t === 'running' || t === 'queued'));
}

function DAGInner({ data, onSelectAgent, selectedTaskId }: Props) {
  const intl = useIntl();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const nodesByPhase = useMemo(() => buildNodesByPhase(data), [data]);
  const highlight = useNeonHighlight(data.edges);
  const { focusId, connected, onEnter, onLeave, togglePin, clearPin } = highlight;

  const statusByTask = useMemo(() => {
    const m = new Map<string, string>();
    for (const n of data.nodes) m.set(n.task_id, n.status);
    return m;
  }, [data.nodes]);

  const { rfNodes, rfEdges } = useMemo(() => {
    const visibleTaskIds = new Set<string>();
    for (const p of data.phases) {
      if (collapsed.has(p.id)) continue;
      for (const n of nodesByPhase.get(p.id) ?? []) visibleTaskIds.add(n.task_id);
    }
    const nodes: Node[] = data.nodes
      .filter((n) => visibleTaskIds.has(n.task_id))
      .map((n) => ({
        id: n.task_id,
        type: 'neonAgent',
        position: { x: 0, y: 0 },
        // Explicit dimensions (=== dagre NODE_W/NODE_H, and the CSS-pinned rendered
        // size `.react-flow__node-neonAgent { height: 120px }`) so React Flow
        // reserves the right wrapper size and the MiniMap gets non-degenerate
        // bounds on first paint — same defect fix as NeonOrchestrationDiagram.
        width: NODE_W,
        height: NODE_H,
        style: { width: NODE_W, height: NODE_H },
        data: {
          node: n,
          dimmed: connected ? !connected.has(n.task_id) : false,
          focused: focusId === n.task_id || selectedTaskId === n.task_id,
          // Drives the on-canvas detail card (NodeToolbar) — hover/pin focus only,
          // NOT selection, so the card follows the cursor while the panel stays open.
          hovered: focusId === n.task_id,
        },
        draggable: false,
        selectable: true,
      }));
    const edges: Edge[] = data.edges
      .filter((e) => visibleTaskIds.has(e.from) && visibleTaskIds.has(e.to))
      .map((e, i) => {
        const srcStatus = statusByTask.get(e.from) ?? 'pending';
        const active = isActiveEdge(srcStatus, statusByTask.get(e.to) ?? 'pending');
        const dimmed = connected ? !(connected.has(e.from) && connected.has(e.to)) : false;
        return {
          id: `e-${i}-${e.from}-${e.to}`,
          source: e.from,
          target: e.to,
          type: 'neonFlow',
          data: { color: statusColorVar(statusOf(srcStatus)), active: active && !dimmed },
        };
      });
    const isCrossDomain = (data.domains?.length ?? 0) > 0;
    const laid = isCrossDomain ? layoutSwimlanes(nodes, edges) : layout(nodes, edges);
    return { rfNodes: laid, rfEdges: edges };
  }, [data, collapsed, selectedTaskId, nodesByPhase, connected, focusId, statusByTask]);

  const togglePhase = useCallback((phaseId: string) => {
    setCollapsed((prev) => {
      const next = new Set(prev);
      if (next.has(phaseId)) next.delete(phaseId);
      else next.add(phaseId);
      return next;
    });
  }, []);

  const onNodeEnter: NodeMouseHandler = useCallback((_, n) => onEnter(n.id), [onEnter]);
  const onNodeLeave: NodeMouseHandler = useCallback(() => onLeave(), [onLeave]);
  const onNodeClick: NodeMouseHandler = useCallback(
    (_, n) => {
      togglePin(n.id);
      const original = data.nodes.find((x) => x.task_id === n.id);
      if (original) onSelectAgent(original.task_id, original);
    },
    [data.nodes, onSelectAgent, togglePin],
  );

  const lite = rfEdges.length > EDGE_ANIM_BUDGET;

  return (
    <div
      className="grid grid-cols-1 lg:grid-cols-[220px_1fr] gap-3 h-[640px]"
      data-testid="neon-agent-work-dag"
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
        <div className={`neon-flow${lite ? ' nf-lite' : ''}`}>
          <ReactFlow
            nodes={rfNodes}
            edges={rfEdges}
            nodeTypes={nodeTypes}
            edgeTypes={edgeTypes}
            fitView
            fitViewOptions={{ padding: 0.2, includeHiddenNodes: false }}
            nodesDraggable={false}
            nodesConnectable={false}
            elementsSelectable
            onlyRenderVisibleElements={rfNodes.length > 150}
            minZoom={0.3}
            maxZoom={1.5}
            proOptions={{ hideAttribution: true }}
            onNodeMouseEnter={onNodeEnter}
            onNodeMouseLeave={onNodeLeave}
            onNodeClick={onNodeClick}
            onPaneClick={clearPin}
          >
            <Background variant={BackgroundVariant.Dots} gap={20} size={1} />
            <MiniMap
              pannable
              zoomable
              position="bottom-left"
              bgColor="var(--paper-2)"
              nodeColor={(n) => {
                const node = (n.data as { node?: AgentWorkNode })?.node;
                // Match the nodes: grey→accent→archetype(succeeded)→red, not flat green.
                return lifecycleColorVar(node?.status ?? 'pending', node?.kind);
              }}
            />
            <Controls showInteractive={false} position="bottom-right" />
          </ReactFlow>
        </div>
      </div>
    </div>
  );
}

export function NeonAgentWorkDAG(props: Props) {
  return (
    <ReactFlowProvider>
      <DAGInner {...props} />
    </ReactFlowProvider>
  );
}
