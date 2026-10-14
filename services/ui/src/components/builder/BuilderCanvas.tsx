import { useMemo } from "react";
import {
  ReactFlow,
  Controls,
  Background,
  MiniMap,
  ConnectionLineType,
  type NodeTypes,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import { useIntl } from "react-intl";
import { Label } from "@/components/ui/label";
import { Input } from "@/components/ui/input";
import { AgentConfigPanel } from "@/components/builder/AgentConfigPanel";
import { ScheduleSection } from "@/components/schedule/ScheduleSection";
import { ValidationPanel } from "@/components/builder/ValidationPanel";
import { StepNode } from "@/components/builder/StepNode";
import { DiffView } from "@/components/composite/DiffView";
import { serializeDsl } from "@/lib/dsl-serializer";
import { useBuilderRBAC } from "@/hooks/useBuilderRBAC";
import { STEP_TYPES, type DryRunResult, type BuilderGraphState } from "@/hooks/useBuilderGraph";

const STEP_TO_AGENT_TYPE: Record<string, string> = {
  transform: "transform",
  rules: "transform",
  reconcile: "reconcile",
  report: "report",
  approval: "approval",
  action: "action",
  governance_gate: "approval",
  fetch: "fetch",
  detect: "detect",
  mapping: "mapping",
  notify: "notify",
};

interface Props {
  graph: BuilderGraphState;
  onNodeTapMobile?: () => void;
  hideInspector?: boolean;
}

export function ancestorIds(nodeId: string, edges: BuilderGraphState['edges']): Set<string> {
  const incoming = new Map<string, string[]>();
  edges.forEach(({ source, target }) => incoming.set(target, [...(incoming.get(target) ?? []), source]));
  const found = new Set<string>();
  const pending = [...(incoming.get(nodeId) ?? [])];
  while (pending.length) {
    const id = pending.pop()!;
    if (found.has(id)) continue;
    found.add(id);
    pending.push(...(incoming.get(id) ?? []));
  }
  return found;
}

/** Extracted inspector body — used inline on desktop, in Sheet on mobile */
function InspectorContent({ graph }: { graph: BuilderGraphState }) {
  const intl = useIntl();
  const selectedNode = graph.selectedNode;
  const stepType = (selectedNode?.data?.stepType as string) || "transform";
  const agentType = STEP_TO_AGENT_TYPE[stepType] || stepType;

  if (!selectedNode) {
    return (
      <div className="p-4 text-sm text-muted-foreground">
        {intl.formatMessage({ id: "builder.inspector.empty" })}
      </div>
    );
  }

  return (
    <div className="p-4 space-y-3">
      <div className="space-y-1">
        <Label htmlFor="step-label">{intl.formatMessage({ id: "builder.form.stepName" })}</Label>
        <Input
          id="step-label"
          value={String(selectedNode.data?.label ?? "")}
          onChange={(e) => graph.handleNodeUpdate(selectedNode.id, { label: e.target.value })}
        />
      </div>
      <AgentConfigPanel
        stepType={agentType}
        config={(selectedNode.data?.config as Record<string, unknown>) ?? {}}
        onChange={(cfg) => graph.handleNodeUpdate(selectedNode.id, { config: cfg })}
        upstreamDatasetSteps={graph.nodes
          .filter((node) => ancestorIds(selectedNode.id, graph.edges).has(node.id)
            && ['dataset_sink', 'dataset_persist'].includes(String(node.data?.stepType ?? '')))
          .map((node) => ({ id: node.id, label: String(node.data?.label ?? node.id) }))}
      />
    </div>
  );
}

export function BuilderCanvas({ graph, onNodeTapMobile, hideInspector }: Props) {
  const intl = useIntl();
  const { canEdit } = useBuilderRBAC();

  const validationErrors = graph.validationErrors;

  // Annotate nodes with validation errors for inline markers (M-P2-19)
  const annotatedNodes = useMemo(() => {
    const nodeErrors = new Map<string, string>();
    for (const err of validationErrors) {
      const match = err.match(/Bước (\S+?):/);
      if (match) nodeErrors.set(match[1], err);
      const cycleMatch = err.match(/: (\S+) → (\S+)/);
      if (cycleMatch) {
        nodeErrors.set(cycleMatch[1], err);
        nodeErrors.set(cycleMatch[2], err);
      }
      const srcMatch = err.match(/nguồn không tồn tại: (\S+)/);
      if (srcMatch) nodeErrors.set(srcMatch[1], err);
      const tgtMatch = err.match(/đích không tồn tại: (\S+)/);
      if (tgtMatch) nodeErrors.set(tgtMatch[1], err);
    }
    return graph.nodes.map((n) => ({
      ...n,
      data: { ...n.data, validationError: nodeErrors.get(n.id) || null },
    }));
  }, [graph.nodes, validationErrors]);

  const nodeTypes: NodeTypes = useMemo(
    () => Object.fromEntries(STEP_TYPES.map((s) => [s.type, StepNode])),
    [],
  );

  const handleNodeClick: typeof graph.onNodeClick = (...args) => {
    graph.onNodeClick(...args);
    onNodeTapMobile?.();
  };

  return (
    <div className="flex flex-col lg:flex-row flex-1 min-h-0">
      {/* Canvas */}
      <div className="flex flex-1 flex-col min-h-[320px]">
        <div className="flex-1">
          <ReactFlow
            nodes={annotatedNodes}
            edges={graph.edges}
            onNodesChange={graph.onNodesChange}
            onEdgesChange={graph.onEdgesChange}
            onConnect={graph.onConnect}
            onDrop={graph.onDrop}
            onDragOver={graph.onDragOver}
            onNodeClick={handleNodeClick}
            nodeTypes={nodeTypes}
            connectionLineType={ConnectionLineType.SmoothStep}
            defaultEdgeOptions={{ type: 'smoothstep', animated: true }}
            fitView
            panOnDrag={[0, 2]}
            panOnScroll={false}
            zoomOnPinch
            zoomOnScroll
            nodesDraggable={canEdit}
            nodesConnectable={canEdit}
            elementsSelectable={canEdit}
          >
            <Controls />
            <MiniMap nodeColor="var(--accent)" pannable zoomable className="hidden md:block" />
            <Background gap={24} size={1} color="var(--line-soft)" />
          </ReactFlow>
        </div>
      </div>

      {/* Inspector — hidden on mobile (shown in Sheet instead) */}
      {!hideInspector && (
        <aside className="w-full lg:w-72 shrink-0 overflow-y-auto border-t lg:border-t-0 lg:border-l max-h-[50vh] lg:max-h-none">
          <h3 className="border-b px-4 py-3 text-xs font-semibold uppercase text-muted-foreground">
            {intl.formatMessage({ id: "builder.inspector.title" })}
          </h3>
          <InspectorContent graph={graph} />
          {graph.templateId && graph.templateId !== "new" && (
            <div className="border-t p-4">
              <ScheduleSection workflowId={graph.templateId} />
            </div>
          )}
          <ValidationPanel errors={validationErrors} />
          {graph.dryRunResult && <DryRunPanel result={graph.dryRunResult} />}
          {graph.showDiff && (
            <div className="border-t p-4">
              <DiffView draft={serializeDsl(graph.nodes, graph.edges)} published={null} title={intl.formatMessage({ id: "builder.diff.title" })} />
            </div>
          )}
        </aside>
      )}
    </div>
  );
}

// Attach InspectorContent as a static property for mobile Sheet usage
BuilderCanvas.InspectorContent = InspectorContent;

function DryRunPanel({ result }: { result: DryRunResult }) {
  const intl = useIntl();
  return (
    <div className="border-t p-4 text-xs" data-testid="dry-run-result">
      <div className="mb-2 flex items-center justify-between">
        <span className="font-semibold uppercase text-muted-foreground">{intl.formatMessage({ id: "builder.dryRun.title" })}</span>
        <span className={result.success ? "text-status-ok" : "text-status-err"}>
          {result.success ? "OK" : "FAILED"} · {intl.formatMessage({ id: "builder.dryRun.steps" }, { steps: result.steps_executed })} · {result.total_duration_ms} ms
        </span>
      </div>
      {result.errors && result.errors.length > 0 && (
        <ul className="mb-2 list-disc pl-4 text-status-err">
          {result.errors.map((e, i) => (<li key={i}>{e}</li>))}
        </ul>
      )}
      <ol className="space-y-1">
        {result.outputs_per_step.map((t) => (
          <li key={t.step_id} className="rounded border border-line-soft bg-paper-2 px-2 py-1">
            <div className="font-medium">{t.label || t.step_id} <span className="text-muted-foreground">[{t.kind}]</span></div>
            <div className="text-muted-foreground">{t.duration_ms} ms · {t.status}</div>
          </li>
        ))}
      </ol>
    </div>
  );
}
