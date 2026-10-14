import { useCallback, useEffect, useMemo, useState, useRef } from "react";
import {
  useNodesState,
  useEdgesState,
  addEdge,
  useReactFlow,
  type Node,
  type Edge,
  type Connection,
} from "@xyflow/react";
import { useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useIntl } from "react-intl";
import { toast } from "sonner";
import dagre from "@dagrejs/dagre";
import { api } from "@/lib/api";
import { useBuilderKinds } from "@/hooks/useBuilderKinds";
import type { Workflow, WorkflowStep } from "@/types/api";

// ── Step-type presentation catalog ───────────────────────────────────────────
// STEP_TYPES is the FE PRESENTATION catalog for builder nodes: it maps a step type
// to its i18n label key + graph color, and is consumed structurally by the graph
// (StepNode lookup, BuilderCanvas nodeTypes, DSL serialization). It is intentionally
// a superset of the validator's canonical `step_types`: the synthetic builder kinds
// ("rules", "governance_gate", "action") are FE-only palette affordances that are
// NOT runtime DSL steps, so they have no backend source and legitimately live here.
//
// The CANONICAL set of which step types exist comes from the agent-spec validator
// via GET /builder/kinds (useBuilderStepTypes below) — the palette renders from that
// API list (enriched with this presentation metadata), with this array as the
// fallback. So the "what step types exist" enum is API-sourced; only the per-type
// label/color presentation stays in the FE.
export const STEP_TYPES = [
  { type: "transform", label: "builder.step.transform", color: "var(--status-info)" },
  { type: "rules", label: "builder.step.rules", color: "var(--accent)" },
  { type: "reconcile", label: "builder.step.reconcile", color: "var(--status-info)" },
  { type: "report", label: "builder.step.report", color: "var(--status-ok)" },
  { type: "approval", label: "builder.step.approval", color: "var(--status-warn)" },
  { type: "action", label: "builder.step.action", color: "var(--status-err)" },
  { type: "governance_gate", label: "builder.step.governanceGate", color: "var(--status-warn)" },
  { type: "fetch", label: "builder.step.fetch", color: "var(--accent)" },
  { type: "detect", label: "builder.step.detect", color: "var(--status-err)" },
  { type: "mapping", label: "builder.step.mapping", color: "var(--status-info)" },
  { type: "notify", label: "builder.step.notify", color: "var(--accent)" },
] as const;

export type StepType = (typeof STEP_TYPES)[number]["type"];

/** A renderable palette entry: a step type + its presentation metadata. */
export interface StepTypeMeta {
  type: string;
  label: string;
  color: string;
}

const STEP_TYPE_PRESENTATION = new Map<string, StepTypeMeta>(
  STEP_TYPES.map((s) => [s.type, { type: s.type, label: s.label, color: s.color }]),
);

const FALLBACK_STEP_COLOR = "var(--accent)";

/**
 * The builder palette's step types, sourced from the agent-spec validator via
 * GET /builder/kinds (sot-closeout A1 — SoT = the code validator) and enriched with
 * the FE presentation metadata above.
 *
 * Order: the API's canonical step types first (enriched; an unknown one gets a
 * synthesised label/color so a newly-added validator kind shows up without an FE
 * deploy), then any FE-synthetic palette kinds the API doesn't carry ("rules",
 * "governance_gate", "action") so existing builder affordances are never dropped.
 * Falls back to the full STEP_TYPES presentation list while loading / if unreachable.
 */
export function useBuilderStepTypes(): { stepTypes: StepTypeMeta[]; loading: boolean } {
  const { step_types, loading } = useBuilderKinds();

  const stepTypes = useMemo<StepTypeMeta[]>(() => {
    const canonical = step_types.map<StepTypeMeta>((t) =>
      STEP_TYPE_PRESENTATION.get(t) ?? {
        type: t,
        label: `builder.step.${t}`,
        color: FALLBACK_STEP_COLOR,
      },
    );
    const seen = new Set(canonical.map((s) => s.type));
    // Append FE-synthetic palette kinds not present in the API canonical set.
    const synthetic = STEP_TYPES.filter((s) => !seen.has(s.type)).map<StepTypeMeta>(
      (s) => ({ type: s.type, label: s.label, color: s.color }),
    );
    return [...canonical, ...synthetic];
  }, [step_types]);

  return { stepTypes, loading };
}

const NODE_WIDTH = 200;
const NODE_HEIGHT = 60;

// ── Validation ──────────────────────────────────────────────────────────────
function detectCycles(nodes: Node[], edges: Edge[]): string[] {
  const adj: Record<string, string[]> = {};
  for (const n of nodes) adj[n.id] = [];
  for (const e of edges) {
    if (adj[e.source]) adj[e.source].push(e.target);
  }
  const visited = new Set<string>();
  const stack = new Set<string>();
  const errors: string[] = [];

  function dfs(id: string): boolean {
    visited.add(id);
    stack.add(id);
    for (const next of adj[id] || []) {
      if (stack.has(next)) {
        errors.push(`Phát hiện vòng lặp: ${id} → ${next}`);
        return true;
      }
      if (!visited.has(next) && dfs(next)) return true;
    }
    stack.delete(id);
    return false;
  }

  for (const n of nodes) {
    if (!visited.has(n.id)) dfs(n.id);
  }
  return errors;
}

function validateRequiredInputs(nodes: Node[]): string[] {
  const errors: string[] = [];
  for (const n of nodes) {
    if (!n.data?.label || String(n.data.label).trim() === "") {
      errors.push(`Bước ${n.id}: thiếu tên`);
    }
  }
  return errors;
}

function validateOutputConnections(nodes: Node[], edges: Edge[]): string[] {
  const errors: string[] = [];
  const nodeIds = new Set(nodes.map((n) => n.id));
  for (const e of edges) {
    if (!nodeIds.has(e.source)) errors.push(`Cạnh tham chiếu nguồn không tồn tại: ${e.source}`);
    if (!nodeIds.has(e.target)) errors.push(`Cạnh tham chiếu đích không tồn tại: ${e.target}`);
  }
  return errors;
}

export function validateGraph(nodes: Node[], edges: Edge[]): string[] {
  return [
    ...detectCycles(nodes, edges),
    ...validateRequiredInputs(nodes),
    ...validateOutputConnections(nodes, edges),
  ];
}

// ── Dagre Layout ────────────────────────────────────────────────────────────
export function applyDagreLayout(nodes: Node[], edges: Edge[]): Node[] {
  if (nodes.length === 0) return nodes;
  const g = new dagre.graphlib.Graph();
  g.setDefaultEdgeLabel(() => ({}));
  g.setGraph({ rankdir: "TB", nodesep: 60, ranksep: 80 });
  for (const n of nodes) g.setNode(n.id, { width: NODE_WIDTH, height: NODE_HEIGHT });
  for (const e of edges) g.setEdge(e.source, e.target);
  dagre.layout(g);
  return nodes.map((n) => {
    const pos = g.node(n.id);
    return { ...n, position: { x: pos.x - NODE_WIDTH / 2, y: pos.y - NODE_HEIGHT / 2 } };
  });
}

// ── Dry-run types ───────────────────────────────────────────────────────────
export interface DryRunTrace {
  step_id: string;
  kind: string;
  label: string;
  status: string;
  duration_ms: number;
  output: Record<string, unknown>;
  error?: string | null;
}

export interface DryRunResult {
  success: boolean;
  steps_executed: number;
  outputs_per_step: DryRunTrace[];
  errors: string[];
  total_duration_ms: number;
}

// ── Node ID generator ───────────────────────────────────────────────────────
let nodeId = 0;
export const getNodeId = () => `step_${++nodeId}`;

// ── Hook ────────────────────────────────────────────────────────────────────
export function useBuilderGraph() {
  const { templateId } = useParams<{ templateId: string }>();
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>([]);
  const [selectedNode, setSelectedNode] = useState<Node | null>(null);
  const [currentDraftId, setCurrentDraftId] = useState<string | null>(null);
  const [dryRunResult, setDryRunResult] = useState<DryRunResult | null>(null);
  const [showDiff, setShowDiff] = useState(false);
  const [dirty, setDirty] = useState(false);
  const lastSavedRef = useRef<string>("");
  const { screenToFlowPosition, fitView } = useReactFlow();
  const queryClient = useQueryClient();
  const intl = useIntl();

  // Track dirty state
  useEffect(() => {
    const snapshot = JSON.stringify({ nodes, edges });
    if (lastSavedRef.current && snapshot !== lastSavedRef.current) {
      setDirty(true);
    }
  }, [nodes, edges]);

  // ── Queries ─────────────────────────────────────────────────────────────
  const draftsQuery = useQuery({
    queryKey: ["drafts", templateId],
    queryFn: () => api.listDrafts(templateId!),
    enabled: !!templateId && templateId !== "new",
  });

  const workflowQuery = useQuery({
    queryKey: ["workflow", templateId],
    queryFn: () => api.workflow(templateId!),
    enabled: !!templateId && templateId !== "new",
  });

  const agentsQuery = useQuery({
    queryKey: ["agents-catalog"],
    queryFn: () => api.getAgents(),
  });

  // ── Load from workflow ──────────────────────────────────────────────────
  const loadFromWorkflow = useCallback((wf: Workflow) => {
    const steps = wf.steps || (wf.definition_json as Record<string, unknown> | undefined)?.steps as WorkflowStep[] || wf.definition?.steps || [];
    const agents = agentsQuery.data || [];
    const newNodes: Node[] = steps.map((s: WorkflowStep) => {
      const cap = s.capability || "";
      const agent = agents.find((a) => a.capabilities?.includes(cap));
      return {
        id: s.id,
        type: STEP_TYPES.find((t) => t.type === s.type)?.type || "transform",
        position: { x: 0, y: 0 },
        data: {
          label: s.title || s.id,
          stepType: s.type,
          config: s.config || {},
          agentName: agent?.display_name || "",
          capability: cap,
        },
      };
    });
    const newEdges: Edge[] = [];
    for (const s of steps) {
      for (const dep of s.depends_on || []) {
        newEdges.push({ id: `e-${dep}-${s.id}`, source: dep, target: s.id });
      }
    }
    const layoutNodes = applyDagreLayout(newNodes, newEdges);
    setNodes(layoutNodes);
    setEdges(newEdges);
    lastSavedRef.current = JSON.stringify({ nodes: layoutNodes, edges: newEdges });
    setDirty(false);
    setTimeout(() => fitView(), 50);
  }, [setNodes, setEdges, fitView, agentsQuery.data]);

  // Auto-load
  useEffect(() => {
    if (currentDraftId) return;
    if (nodes.length > 0) return;
    if (draftsQuery.data && draftsQuery.data.length > 0) {
      loadDraft(draftsQuery.data[0].id);
    } else if (
      (draftsQuery.isError || (draftsQuery.data && draftsQuery.data.length === 0)) &&
      workflowQuery.data &&
      agentsQuery.data
    ) {
      loadFromWorkflow(workflowQuery.data);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [draftsQuery.data, draftsQuery.isError, workflowQuery.data, currentDraftId, loadFromWorkflow, nodes.length]);

  const loadDraft = useCallback(
    async (draftId: string) => {
      try {
        const draft = await api.getDraft(templateId!, draftId);
        const defn = draft.definition_json || {};
        const loadedNodes = (defn.nodes || []) as Node[];
        const loadedEdges = (defn.edges || []) as Edge[];
        const layoutNodes = applyDagreLayout(loadedNodes, loadedEdges);
        setNodes(layoutNodes);
        setEdges(loadedEdges);
        setCurrentDraftId(draftId);
        lastSavedRef.current = JSON.stringify({ nodes: layoutNodes, edges: loadedEdges });
        setDirty(false);
        setTimeout(() => fitView(), 50);
        toast.success(intl.formatMessage({ id: "builder.toast.draftLoaded" }));
      } catch (e: unknown) {
        toast.error(intl.formatMessage({ id: "builder.toast.draftLoadFailed" }, { error: e instanceof Error ? e.message : String(e) }));
      }
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [templateId, setNodes, setEdges, fitView],
  );

  // ── Connections ─────────────────────────────────────────────────────────
  const onConnect = useCallback(
    (conn: Connection) => setEdges((eds) => addEdge(conn, eds)),
    [setEdges],
  );

  const onDragOver = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
  }, []);

  const onDrop = useCallback(
    (e: React.DragEvent) => {
      e.preventDefault();
      const stepType = e.dataTransfer.getData("application/reactflow") as StepType;
      if (!stepType) return;
      const position = screenToFlowPosition({ x: e.clientX, y: e.clientY });
      const agentJson = e.dataTransfer.getData("application/agent-json");
      if (agentJson) {
        try {
          const agent = JSON.parse(agentJson);
          setNodes((nds) =>
            nds.concat({
              id: getNodeId(),
              type: stepType,
              position,
              data: { label: agent.display_name, stepType, config: agent.config_json || {}, agentName: agent.display_name },
            }),
          );
          return;
        } catch { /* fall through */ }
      }
      const meta = STEP_TYPES.find((s) => s.type === stepType)!;
      setNodes((nds) =>
        nds.concat({ id: getNodeId(), type: stepType, position, data: { label: meta.label, stepType } }),
      );
    },
    [screenToFlowPosition, setNodes],
  );

  const onNodeClick = useCallback((_: React.MouseEvent, node: Node) => setSelectedNode(node), []);

  const handleNodeUpdate = useCallback(
    (id: string, data: Record<string, unknown>) => {
      setNodes((nds) => nds.map((n) => (n.id === id ? { ...n, data: { ...n.data, ...data } } : n)));
      setSelectedNode((prev) => (prev?.id === id ? { ...prev, data: { ...prev.data, ...data } } : prev));
      toast.success(intl.formatMessage({ id: "builder.toast.stepUpdated" }));
    },
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [setNodes],
  );

  // ── Mutations ───────────────────────────────────────────────────────────
  const saveDraft = useMutation({
    mutationFn: async () => {
      if (currentDraftId) return api.updateDraft(templateId!, currentDraftId, { nodes, edges });
      return api.createDraft(templateId!, { nodes, edges });
    },
    onSuccess: (data) => {
      if (!currentDraftId && data.id) setCurrentDraftId(data.id);
      queryClient.invalidateQueries({ queryKey: ["drafts", templateId] });
      lastSavedRef.current = JSON.stringify({ nodes, edges });
      setDirty(false);
      toast.success(intl.formatMessage({ id: "builder.toast.draftSaved" }));
    },
    onError: (e: Error) => toast.error(intl.formatMessage({ id: "builder.toast.saveFailed" }, { error: e.message })),
  });

  const validateMutation = useMutation({
    mutationFn: async () => {
      const local = validateGraph(nodes, edges);
      if (local.length > 0) throw new Error(local.join("; "));
      const res = await api.validateWorkflow(templateId!, { nodes, edges });
      if (!res.valid) throw new Error((res.errors || []).join("; ") || "DSL invalid");
      return res;
    },
    onSuccess: () => toast.success(intl.formatMessage({ id: "builder.toast.validated" })),
    onError: (e: Error) => toast.error(intl.formatMessage({ id: "builder.toast.validateFailed" }, { error: e.message })),
  });

  const dryRunMutation = useMutation({
    mutationFn: async () => {
      const local = validateGraph(nodes, edges);
      if (local.length > 0) throw new Error(local.join("; "));
      return (await api.dryRunWorkflow(templateId!, { nodes, edges, sample_input: {} })) as DryRunResult;
    },
    onSuccess: (data) => {
      setDryRunResult(data);
      if (data.success) {
        toast.success(intl.formatMessage({ id: "builder.toast.dryRunOk" }, { steps: data.steps_executed, ms: data.total_duration_ms }));
      } else {
        toast.error(intl.formatMessage({ id: "builder.toast.dryRunErrors" }, { errors: (data.errors || []).join("; ") }));
      }
    },
    onError: (e: Error) => toast.error(intl.formatMessage({ id: "builder.toast.dryRunFailed" }, { error: e.message })),
  });

  const publishMutation = useMutation({
    mutationFn: async () => {
      const errors = validateGraph(nodes, edges);
      if (errors.length > 0) throw new Error(errors.join("; "));
      if (!currentDraftId) throw new Error(intl.formatMessage({ id: "builder.toast.noDraftPublish" }));
      await api.publishDraft(templateId!, currentDraftId);
      await api.publishWorkflow(templateId!);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["drafts", templateId] });
      lastSavedRef.current = JSON.stringify({ nodes, edges });
      setDirty(false);
      toast.success(intl.formatMessage({ id: "builder.toast.published" }));
    },
    onError: (e: Error) => toast.error(intl.formatMessage({ id: "builder.toast.publishFailed" }, { error: e.message })),
  });

  const autoLayout = useCallback(() => {
    setNodes((nds) => applyDagreLayout(nds, edges));
    setTimeout(() => fitView(), 50);
  }, [edges, setNodes, fitView]);

  return {
    templateId,
    nodes, setNodes, onNodesChange,
    edges, setEdges, onEdgesChange,
    selectedNode, setSelectedNode,
    currentDraftId,
    dryRunResult,
    showDiff, setShowDiff,
    dirty,
    workflowQuery, agentsQuery,
    onConnect, onDragOver, onDrop, onNodeClick,
    handleNodeUpdate,
    saveDraft, validateMutation, dryRunMutation, publishMutation,
    autoLayout, fitView,
    validationErrors: validateGraph(nodes, edges),
  };
}

export type BuilderGraphState = ReturnType<typeof useBuilderGraph>;
