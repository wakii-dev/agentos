/**
 * Pure, deterministic mapping from AgentOS BFF shapes to the visualization domain (read-only).
 *
 * Source contracts (both sides read before mapping — G8 boundary rule):
 *   • `PortalWorker` / `PortalWorkerPage` ← services/ui-v2/src/lib/workforceApi.ts (`Worker`, `WorkerPage`)
 *   • `PortalValueSummary.cost_value`     ← services/ui-v2/src/lib/insightsApi.ts (`ValueCostValue`)
 *   • `RunEnvelope`                       ← services/api/sse_bus.py::_envelope (relayed by /runs/stream)
 *
 * Known limitations (documented, not hidden, R-28 "Live never fabricates"): the roster does not expose a worker's
 * LLM model, token usage, duration, hours, interventions, approvals, handoffs, cost or value, so `stats.reported`
 * names only what it does report (runs, ok rate, workflows) and every other number renders N/A. It does not say
 * whether a worker calls a model either, so `kind` is "unknown". The department is read from the org unit by
 * keyword; an org unit that matches none is `null` ("chưa rõ khối"), never a guess.
 */
import type { AvatarLook, DepartmentId, Worker, WorkerKind, WorkerState, WorkerStats } from "@/domain/types";
import { ZERO_TOKENS } from "@/domain/types";
import { DEPARTMENT_BY_ID } from "@/demo/departments";
import type { LiveSummary } from "@/engine/store";

// ── Portal shapes (subset actually consumed) ────────────────────────────────────────────────

export interface PortalWorkflowRef { id: string; name: string; version?: string | null; status?: string | null }
export interface PortalUsage { runs_30d: number; ok_rate: number | null; last_run_at: string | null }
export interface PortalOrgUnit { id: string; slug: string; name: string; path: string[] }
export interface PortalWorker {
  worker_id: string;
  display_name: string;
  job_role: { id: string; name: string } | null;
  org_unit: PortalOrgUnit | null;
  status: string;
  delegation_level: number;
  workflows: PortalWorkflowRef[];
  usage: PortalUsage | null;
  open_issues: number;
}
export interface PortalWorkerPage { items: PortalWorker[]; next_cursor: string | null; has_more: boolean }
export interface PortalCostValue {
  cost_usd: number;
  input_tokens: number;
  output_tokens: number;
  hours_saved: number | null;
  value_usd: number | null;
  net_value_usd: number | null;
  roi_ratio: number | null;
}
export interface PortalValueSummary { window: { from: string; to: string }; cost_value: PortalCostValue }
/** One frame of GET /runs/stream: `data:` carries this whole envelope, `event:` repeats `event`. */
export interface RunEnvelope {
  event: string;
  data?: unknown;
  ts?: string;
  run_id?: string;
  trace_id?: string;
  tenant?: string;
}

export function isRecord(v: unknown): v is Record<string, unknown> {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

export function isWorkerPage(v: unknown): v is PortalWorkerPage {
  return isRecord(v) && Array.isArray(v.items) && v.items.every((w) => isRecord(w) && typeof w.worker_id === "string");
}

export function isValueSummary(v: unknown): v is PortalValueSummary {
  return isRecord(v) && isRecord(v.window) && isRecord(v.cost_value) && typeof v.cost_value.cost_usd === "number";
}

// ── Heuristics ──────────────────────────────────────────────────────────────────────────────

/** Lower-case, diacritics stripped ("Tài chính" → "tai chinh") so keyword lists stay short. */
export function normalise(s: string): string {
  return s.normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase().replace(/đ/g, "d");
}

const DEPARTMENT_KEYWORDS: [DepartmentId, RegExp][] = [
  ["it_ops", /\b(cntt|it|it-ops|it_ops|cong nghe|ha tang|devops|ky thuat|technology|infrastructure)\b/],
  ["finance", /\b(tai chinh|finance|financial|ke toan|accounting|treasury)\b/],
  ["hr", /\b(nhan su|hr|hrbp|human resources|tuyen dung|recruitment|talent)\b/],
  ["legal", /\b(phap che|phap ly|legal|compliance|tuan thu)\b/],
  ["business_ops", /\b(van hanh|operations|ops|kinh doanh|business|cskh|customer|marketing|truyen thong|brand|thuong hieu|growth)\b/],
];

/** Department from the org unit (name + slug + ancestor path); no org unit, or one that matches none, is null. */
export function mapDepartment(orgUnit: PortalOrgUnit | null): DepartmentId | null {
  if (!orgUnit) return null;
  const hay = normalise([orgUnit.name, orgUnit.slug, ...orgUnit.path].join(" "));
  for (const [dept, re] of DEPARTMENT_KEYWORDS) if (re.test(hay)) return dept;
  return null;
}

/**
 * The roster does not say whether a worker calls a language model (no `execution_mode`, no model), so the kind is
 * "unknown": no AI or automation claim, and no "no language model" line, is ever made from a name.
 */
export function mapKind(_w: PortalWorker): WorkerKind {
  return "unknown";
}

/** Where a worker of no known department sits: a desk in the executive zone, which says nothing about its department. */
export const UNMAPPED_SEAT_ZONE: DepartmentId = "executive";

/** FNV-1a 32-bit — stable across sessions so a worker keeps its look/desk between reloads. */
export function hashId(id: string): number {
  let h = 0x811c9dc5;
  for (let i = 0; i < id.length; i++) {
    h ^= id.charCodeAt(i);
    h = Math.imul(h, 0x01000193) >>> 0;
  }
  return h >>> 0;
}

const LOOKS: Omit<AvatarLook, "build" | "glasses">[] = [
  { skin: "#e8b89a", hair: "#2a1d14", outfit: "#1e2a5a", accent: "#22d3ee" },
  { skin: "#d9a584", hair: "#1b1b1b", outfit: "#243b6b", accent: "#34d399" },
  { skin: "#f0c7a6", hair: "#1a1410", outfit: "#2d4a2f", accent: "#a78bfa" },
  { skin: "#e9bb9d", hair: "#2c1a10", outfit: "#4a2c6b", accent: "#f472b6" },
  { skin: "#d8a27f", hair: "#201612", outfit: "#6b2d4e", accent: "#93a4d4" },
  { skin: "#f3d2b8", hair: "#2a1b12", outfit: "#3a4b7a", accent: "#fb923c" },
];

export function lookFor(id: string): AvatarLook {
  const h = hashId(id);
  const base = LOOKS[h % LOOKS.length];
  const look: AvatarLook = { ...base, build: (h >>> 8) & 1 ? "b" : "a" };
  if (((h >>> 16) & 3) === 0) look.glasses = true;
  return look;
}

export const DESK_SPACING_M = 3;
export const DESKS_PER_ZONE = 6;

/** Round-robin desk inside the department zone: 3 columns × 2 rows, 3 m apart, 6 per zone
 * (a 7th worker shares desk 1 — the zone is a visual grouping, not a capacity limit). */
export function workstationFor(dept: DepartmentId, index: number): Worker["workstation"] {
  const { zone } = DEPARTMENT_BY_ID[dept];
  const slot = ((index % DESKS_PER_ZONE) + DESKS_PER_ZONE) % DESKS_PER_ZONE;
  const col = slot % 3;
  const row = Math.floor(slot / 3);
  return {
    position: [zone.x + (col - 1) * DESK_SPACING_M, 0, zone.z + (row - 0.5) * DESK_SPACING_M],
    rotationY: row === 0 ? Math.PI : 0,
  };
}

const OFFLINE_STATUSES = new Set(["archived", "inactive", "disabled", "paused", "suspended"]);

/**
 * Counters the roster exposes: `runs_30d` × `ok_rate` decomposes into ok/failed runs exactly (ok_rate is ok/runs on
 * the platform), and the workflows it owns. Tasks are reported only when the platform gave both (or zero runs); every
 * other field is a placeholder 0 that `reported` leaves out, so the UI shows N/A (R-28).
 */
export function measuredStats(w: PortalWorker, period: WorkerStats["period"]): WorkerStats {
  const runs = w.usage?.runs_30d ?? 0;
  const ok = w.usage?.ok_rate === null || w.usage?.ok_rate === undefined ? null : Math.round(runs * w.usage.ok_rate);
  const tasksKnown = !!w.usage && (ok !== null || runs === 0);
  return {
    period,
    tasksCompleted: ok ?? 0,
    tasksFailed: ok === null ? 0 : Math.max(0, runs - ok),
    avgExecutionMs: 0,
    humanHoursSaved: 0,
    humanInterventions: 0,
    approvalsRequested: 0,
    approvalsCompliant: 0,
    handoffs: 0,
    workflowsParticipated: w.workflows.length,
    tokens: ZERO_TOKENS,
    infraCostUsd: 0,
    toolCostUsd: 0,
    platformCostUsd: 0,
    businessValueUsd: 0,
    provenance: "measured",
    reported: tasksKnown ? ["tasks", "workflows"] : ["workflows"],
  };
}

export function mapWorker(w: PortalWorker, deskIndex: number, period: WorkerStats["period"]): Worker {
  const department = mapDepartment(w.org_unit);
  const roleName = w.job_role?.name;
  return {
    id: w.worker_id,
    name: w.display_name,
    role: roleName ? { vi: roleName, en: roleName } : { vi: "Nhân viên số", en: "Digital worker" },
    kind: mapKind(w),
    department,
    skills: w.workflows.map((f) => ({ vi: f.name, en: f.name })),
    capabilities: [],
    skillTypes: [],
    delegationLevel: w.delegation_level,
    look: lookFor(w.worker_id),
    workstation: workstationFor(department ?? UNMAPPED_SEAT_ZONE, deskIndex),
    baseState: OFFLINE_STATUSES.has(w.status) ? "OFFLINE" : "IDLE",
    stats: measuredStats(w, period),
    summary: {
      vi: `${w.workflows.length} quy trình phụ trách · trạng thái ${w.status} · ${w.open_issues} vấn đề mở`,
      en: `${w.workflows.length} workflows owned · status ${w.status} · ${w.open_issues} open issues`,
    },
  };
}

/** Map a roster page; desks are assigned round-robin per department in platform order. */
export function mapWorkers(items: PortalWorker[], period: WorkerStats["period"]): Worker[] {
  const perDept: Partial<Record<DepartmentId, number>> = {};
  return items.map((w) => {
    const dept = mapDepartment(w.org_unit) ?? UNMAPPED_SEAT_ZONE;
    const idx = perDept[dept] ?? 0;
    perDept[dept] = idx + 1;
    return mapWorker(w, idx, period);
  });
}

/** A platform `null` (assumptions not configured on the platform) stays null: the UI shows N/A, never 0. */
export function mapSummary(v: PortalValueSummary): LiveSummary {
  const c = v.cost_value;
  return {
    window: { from: v.window.from, to: v.window.to },
    costUsd: c.cost_usd,
    inputTokens: c.input_tokens,
    outputTokens: c.output_tokens,
    hoursSaved: c.hours_saved ?? null,
    valueUsd: c.value_usd ?? null,
    netValueUsd: c.net_value_usd ?? null,
    roiRatio: c.roi_ratio,
  };
}

// ── Run events → worker states ──────────────────────────────────────────────────────────────

/** Verb (after the `run.` / `step.` prefix) → state. Anything else is ignored (null). */
const VERB_STATE: Record<string, WorkerState> = {
  created: "WORKING", started: "WORKING", running: "WORKING", retried: "WORKING",
  login_resolved: "WORKING", resumed: "WORKING",
  succeeded: "COMPLETED", completed: "COMPLETED",
  failed: "FAILED", degraded: "FAILED", partially_failed: "FAILED", cancelled: "FAILED",
  awaiting_login: "WAITING_APPROVAL", awaiting_approval: "WAITING_APPROVAL", approval_requested: "WAITING_APPROVAL",
  handoff: "COLLABORATING",
};

export function stateForEvent(eventName: string): WorkerState | null {
  const verb = eventName.replace(/^(run|step)\./, "");
  return VERB_STATE[verb] ?? null;
}

/** States that fade back to IDLE after a hold (no event tells us a worker went idle). */
export const TRANSIENT_STATES: ReadonlySet<WorkerState> = new Set<WorkerState>(["COMPLETED", "COLLABORATING"]);

export type WorkflowIndex = Map<string, string[]>;

export function workflowIndex(workers: Pick<Worker, "id" | "skills">[], roster: PortalWorker[]): WorkflowIndex {
  const byWorker = new Map(roster.map((w) => [w.worker_id, w.workflows.map((f) => f.id)] as const));
  const idx: WorkflowIndex = new Map();
  for (const w of workers) {
    for (const wf of byWorker.get(w.id) ?? []) idx.set(wf, [...(idx.get(wf) ?? []), w.id]);
  }
  return idx;
}

/** Who a run belongs to (Round 3 feed, spec R-28): the workflow's digital workers and their department. */
export interface RunGroup { workerIds: string[]; groupId: DepartmentId | null }
export type RunGroupIndex = Map<string, RunGroup>;

/**
 * workflow id → its workers and department, from the roster's `workflows[]` (the same index the worker
 * animation uses). Workers of different departments sharing one workflow, or any of them of no known
 * department, ⇒ `groupId` null ("chưa rõ khối"), never a guess between them. A workflow nobody owns is
 * absent: its runs have no department.
 */
export function runGroupIndex(workers: Pick<Worker, "id" | "department">[], index: WorkflowIndex): RunGroupIndex {
  const deptOf = new Map(workers.map((w) => [w.id, w.department] as const));
  const out: RunGroupIndex = new Map();
  for (const [workflowId, workerIds] of index) {
    const depts = new Set(workerIds.map((id) => deptOf.get(id)).filter((d) => d !== undefined));
    const only = depts.size === 1 ? [...depts][0] : null;
    out.set(workflowId, { workerIds: [...workerIds], groupId: only ?? null });
  }
  return out;
}

export interface ResolvedRunEvent { workerIds: string[]; state: WorkerState; terminal: boolean }

const RUN_MEMORY_MAX = 1_000;

/**
 * Resolves a firehose envelope to workers. Only `run.created` carries `workflow_id`; later
 * `run.*` events carry just `run_id`, so the resolver remembers run → workflow (bounded, cleared
 * on terminal events). Unknown run or workflow ⇒ ignored (never guessed).
 */
export class RunResolver {
  private readonly runWorkflow = new Map<string, string>();
  constructor(private readonly index: WorkflowIndex) {}

  resolve(env: RunEnvelope): ResolvedRunEvent | null {
    const data = isRecord(env.data) ? env.data : {};
    const runId = typeof env.run_id === "string" ? env.run_id : typeof data.run_id === "string" ? data.run_id : undefined;
    let workflowId = typeof data.workflow_id === "string" ? data.workflow_id : undefined;
    if (runId && workflowId) this.remember(runId, workflowId);
    if (!workflowId && runId) workflowId = this.runWorkflow.get(runId);
    const state = stateForEvent(env.event);
    if (!state || !workflowId) return null;
    const workerIds = this.index.get(workflowId);
    if (!workerIds?.length) return null;
    const terminal = state === "COMPLETED" || state === "FAILED";
    if (terminal && runId) this.runWorkflow.delete(runId);
    return { workerIds, state, terminal };
  }

  private remember(runId: string, workflowId: string): void {
    this.runWorkflow.set(runId, workflowId);
    if (this.runWorkflow.size > RUN_MEMORY_MAX) {
      const oldest = this.runWorkflow.keys().next().value;
      if (oldest !== undefined) this.runWorkflow.delete(oldest);
    }
  }
}
