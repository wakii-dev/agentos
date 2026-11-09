/**
 * Domain model of the Living Enterprise visualization layer.
 *
 * These types are the ONE contract shared by the 3D scene, the executive UI, the simulation
 * engine and the platform adapters. They are deliberately independent from AgentOS API shapes:
 * adapters (src/adapters/*) map platform data (workers, runs, approvals, metrics) into them, so
 * animation logic is never coupled to production APIs (meta-prompt §17).
 */
import type { Message } from "@/i18n";

/**
 * What a digital worker is built on. "unknown": Live Mode, where the platform's roster does not say whether a worker
 * calls a language model, so the kind is not guessed and nothing is claimed either way (R-28).
 */
export type WorkerKind = "ai" | "automation" | "unknown";

/** Visual + behavioural state of a digital worker at one instant (meta-prompt §7). */
export type WorkerState =
  | "IDLE"
  | "WORKING"
  | "COLLABORATING"
  | "WAITING_APPROVAL"
  | "COMPLETED"
  | "FAILED"
  | "OFFLINE";

export const WORKER_STATES: readonly WorkerState[] = [
  "IDLE", "WORKING", "COLLABORATING", "WAITING_APPROVAL", "COMPLETED", "FAILED", "OFFLINE",
];

export type DepartmentId =
  | "executive"
  | "it_ops"
  | "finance"
  | "hr"
  | "legal"
  | "business_ops"
  /** Store-side teams of the FPT Retail chains (Stage 5 roster): FPT Shop, Long Châu pharmacies, Long Châu vaccination. */
  | "fpt_shop"
  | "pharmacy"
  | "vaccination";

/** Every department id; the Record makes the compiler reject a missing or extra id. */
const DEPARTMENT_ID_KEYS: Record<DepartmentId, true> = {
  executive: true, it_ops: true, finance: true, hr: true, legal: true, business_ops: true, fpt_shop: true, pharmacy: true, vaccination: true,
};
export const DEPARTMENT_IDS = Object.keys(DEPARTMENT_ID_KEYS) as readonly DepartmentId[];
export function isDepartmentId(v: unknown): v is DepartmentId {
  return typeof v === "string" && Object.prototype.hasOwnProperty.call(DEPARTMENT_ID_KEYS, v);
}

/** A floor zone of the office. `zone` is in scene units (metres), origin at the office centre. */
export interface Department {
  id: DepartmentId;
  name: Message;
  /** Token suffix: text-dept-<token>, bg-dept-<token>; also the 3D floor tint key. */
  token: "executive" | "it-ops" | "finance" | "hr" | "legal" | "business-ops" | "fpt-shop" | "pharmacy" | "vaccination";
  /** Hex colour used by the 3D renderer (tokens are CSS-only; three.js needs a number/hex). */
  color: string;
  zone: { x: number; z: number; w: number; d: number };
}

export type Vec3 = [number, number, number];

/** Procedural avatar styling (no external assets, meta-prompt §21.8). */
export interface AvatarLook {
  skin: string;
  hair: string;
  outfit: string;
  accent: string;
  /** Pseudo-gender silhouette only affects proportions, nothing else. */
  build: "a" | "b";
  glasses?: boolean;
}

/** Reporting-period statistics for a worker. Every number is tagged with its provenance. */
export interface WorkerStats {
  period: { from: string; to: string };
  tasksCompleted: number;
  tasksFailed: number;
  avgExecutionMs: number;
  humanHoursSaved: number;
  humanInterventions: number;
  approvalsRequested: number;
  approvalsCompliant: number;
  handoffs: number;
  workflowsParticipated: number;
  /** Token totals for the period (0 for automation workers). */
  tokens: TokenUsage;
  /** Non-LLM operating cost for the period (infra, tool/API, runtime, allocated platform). */
  infraCostUsd: number;
  toolCostUsd: number;
  platformCostUsd: number;
  /** Business value attributed to this worker for the period (never double counted across workers). */
  businessValueUsd: number;
  /** Where the number comes from — shown next to every metric (meta-prompt §10 "traceable"). */
  provenance: "simulated" | "measured" | "estimated";
  /**
   * Live Mode only: the groups of numbers the platform actually reported for this worker (`reportedStat`). Every
   * other number here is a placeholder 0 and must render N/A, never as a measured fact (R-28). Undefined in Demo
   * Mode, where every number is simulated and labelled so.
   */
  reported?: readonly StatGroup[];
}

/** A group of a worker's period numbers that a source reports together (see `WorkerStats.reported`). */
export type StatGroup = "tasks" | "duration" | "hoursSaved" | "interventions" | "approvals" | "handoffs" | "workflows" | "tokens" | "cost" | "value";

/** Is this group of numbers a fact for this worker? Demo: yes (simulated, labelled). Live: only what was reported. */
export function reportedStat(stats: Pick<WorkerStats, "reported">, group: StatGroup): boolean {
  return stats.reported === undefined || stats.reported.includes(group);
}

export interface Worker {
  id: string;
  name: string;
  role: Message;
  kind: WorkerKind;
  /**
   * The worker's department. Null in Live Mode when the platform's org unit maps to none of ours: it is shown as
   * "chưa rõ khối" and counted in no department (R-28); its desk still stands in a zone (`workstation`).
   */
  department: DepartmentId | null;
  skills: Message[];
  capabilities: Message[];
  /** Skill-type ids of the platform (services/runtime/skill_types) this worker is built from. */
  skillTypes: string[];
  /** Primary LLM model id for AI workers (pricing key); undefined for automation workers. */
  model?: string;
  /** Platform delegation level L0–L5 (human approval required at ≥ L3, P8.4). */
  delegationLevel: number;
  look: AvatarLook;
  /** Workstation anchor in scene units and the direction the chair faces (radians around Y). */
  workstation: { position: Vec3; rotationY: number };
  /** Human colleague responsible for this worker (illustrative, Demo Mode). One person leads many workers. */
  supervisorId?: string;
  /** Baseline state when no mission touches the worker (e.g. one colleague is OFFLINE for realism). */
  baseState: Extract<WorkerState, "IDLE" | "OFFLINE">;
  stats: WorkerStats;
  /** Short narrative "what I do" blurb for the profile overview. */
  summary: Message;
  /**
   * Where the worker comes from (owner decision 2026-11-07, Stage 5): "platform" = one of the real workers
   * read from the AgentOS CI snapshot (and its parallel runs); "roster" = a demo role built from the real
   * skill types, with no claim that it exists on the platform. Undefined for Live Mode workers.
   */
  source?: "platform" | "roster";
  /**
   * Parallel runs ("bản chạy"): the id of the worker this desk is one run of, its 1-based number, and how many
   * there are. With more than one run, `name` reads "<baseName> · bản k/N" and `baseName` is the worker's own name.
   */
  baseName?: string;
  instanceOf?: string;
  instance?: number;
  instances?: number;
}

/** A Demo Mode worker: the script always knows its department. */
export type DemoWorker = Worker & { department: DepartmentId };

/**
 * A human employee sharing the office with digital workers. Deliberately NOT a `Worker`: humans have
 * no tokens, salary or digital KPIs, so no economy formula can ever count them by accident.
 * Illustrative roles only, never a real person's name. Demo Mode only: Live Mode has none.
 */
export interface HumanColleague {
  id: string;
  /** Role-based display name, e.g. "Trưởng nhóm AMS". */
  role: Message;
  /** The person's own name, shown instead of the role: only someone named by the owner, with their agreement (demo/namedPeople.ts). */
  name?: Message;
  /** Has one place of their own, not a seat of the office's plan, and never leaves it; a visitor stops in front of it (demo/namedPeople.ts). */
  ownPlace?: true;
  /** Their own clothes instead of the office wardrobe (scene/figureLook.ts WARDROBE). */
  attire?: { jacket: string; trousers: string; shirt: string; tie: boolean };
  department: DepartmentId;
  responsibility: Message;
  look: AvatarLook;
  workstation: { position: Vec3; rotationY: number };
  baseState: Extract<WorkerState, "IDLE" | "OFFLINE">;
  /**
   * What kind of seat this is when it is not a pod seat: `"reception"` is the front desk at the lobby counter. A lobby seat
   * belongs to its department by name but stands outside the department's zone, so the camera's department box (which frames
   * the department's pods) does not hold it. Absent = a seat in a pod, in the department's zone.
   */
  seatRole?: "reception";
}

/** Anything that occupies a desk and has a state in a snapshot. `supervisorId` groups digital workers into pods (ambient work). */
export type Actor = Pick<Worker, "id" | "baseState"> & { supervisorId?: string; department?: DepartmentId | null };

/** Token counts for one LLM call or an aggregate. Cached tokens are a SUBSET of input. */
export interface TokenUsage {
  input: number;
  output: number;
  cached: number;
  /** Reasoning tokens when the provider reports them — part of `output`, never added again. */
  reasoning?: number;
}

export const ZERO_TOKENS: TokenUsage = { input: 0, output: 0, cached: 0 };

// ── Missions (scripted, deterministic — meta-prompt §8, §16) ───────────────────────────────

export type StepStatus = "pending" | "running" | "awaiting_approval" | "succeeded" | "failed";

export interface MissionStep {
  id: string;
  name: Message;
  workerId: string;
  /** Step ids whose output feeds this step (drawn as handoff edges in the 2D timeline). */
  inputs: string[];
  requiresApproval?: boolean;
}

export type MissionEvent =
  | { t: number; type: "mission.started" }
  | { t: number; type: "step.started"; stepId: string }
  | { t: number; type: "handoff"; stepId: string; from: string; to: string; label: Message }
  | { t: number; type: "tokens"; stepId: string; model: string; usage: TokenUsage; latencyMs: number }
  | { t: number; type: "output"; stepId: string; text: Message }
  | { t: number; type: "approval.requested"; stepId: string; title: Message; risk: "low" | "med" | "high"; /** Human colleague who decides. */ approverId?: string }
  | { t: number; type: "approval.decided"; stepId: string; decision: "approved" | "rejected"; by: string }
  | { t: number; type: "step.failed"; stepId: string; error: Message }
  | { t: number; type: "step.retried"; stepId: string }
  | { t: number; type: "step.completed"; stepId: string }
  | { t: number; type: "mission.completed"; outcome: Message };

export type MissionEventType = MissionEvent["type"];

export interface Mission {
  id: string;
  title: Message;
  /** Natural-language instruction the executive "typed" (prefilled template). */
  prompt: Message;
  department: DepartmentId;
  /** Wall-clock start used for timeline labels (ISO). */
  startedAt: string;
  durationMs: number;
  steps: MissionStep[];
  /** Sorted by `t` ascending; deterministic — replay always yields the same state. */
  events: MissionEvent[];
  /** Estimated business value of the completed mission (DEMO estimate, labelled). */
  estimatedValueUsd: number;
  /** Value split: `savings` vs `revenue` share (0..1 each, sums to 1) — meta-prompt §12 "distinguish". */
  valueSplit: { savings: number; revenue: number };
  /** Manual effort the same work would take a human team vs human effort actually spent (approvals). */
  manualEffortHours: number;
  humanEffortHours: number;
  /** Non-LLM cost attributed to this mission (automation runtime + infra), USD. */
  infraCostUsd: number;
  summary: Message;
}

// ── Snapshot derived by the engine (what the scene + UI render) ────────────────────────────

export interface ActiveLink {
  from: string;
  to: string;
  stepId: string;
  /** 0..1 progress of the data-transfer animation. */
  progress: number;
  /** What is handed over, in the sender's words (the handoff event's label). Drawn on the work packet. */
  label?: Message;
  /** Background work between colleagues outside the running mission (the office's own daily traffic). */
  ambient?: boolean;
}

export interface StepSnapshot {
  status: StepStatus;
  startedAt?: number;
  finishedAt?: number;
  tokens: TokenUsage;
  llmCostUsd: number;
  outputs: Message[];
  error?: Message;
  approval?: { title: Message; risk: "low" | "med" | "high"; approverId?: string; decision?: "approved" | "rejected"; by?: string; requestedAt: number; decidedAt?: number };
  retries: number;
}

export interface MissionSnapshot {
  missionId: string;
  tMs: number;
  /** Index of the last event with `t <= tMs` (−1 before the first). */
  eventIndex: number;
  status: "idle" | "running" | "finished";
  workerStates: Record<string, WorkerState>;
  steps: Record<string, StepSnapshot>;
  links: ActiveLink[];
  currentStepId: string | null;
  pendingApprovalStepId: string | null;
  tokensByWorker: Record<string, TokenUsage>;
  tokensByModel: Record<string, TokenUsage>;
  llmCostByWorker: Record<string, number>;
  llmCostUsd: number;
  completedSteps: number;
  failedSteps: number;
  /** Events already passed, newest last (feeds the live timeline / activity log). */
  passed: MissionEvent[];
  /**
   * Workers whose state at `tMs` comes from the office's background work (src/engine/ambient.ts), not from
   * the mission. Never counted as "on a mission", never carries tokens or value. Empty when ambient is off.
   */
  ambientWorkerIds?: string[];
}

// ── Round 3: one work feed for every executive feature (spec R-28, §Design "Hợp đồng dữ liệu chung") ──

/**
 * Where a number comes from. "assumed" (R-32): at least one input is from the hand-entered assumption
 * table; it is never shown as measured and always carries "theo giả định · bản n · ngày".
 */
export type Provenance = "simulated" | "measured" | "estimated" | "assumed";

export type WorkStatus = "queued" | "running" | "waiting_approval" | "waiting_data" | "waiting_login" | "done" | "failed";
export const WORK_STATUSES: readonly WorkStatus[] = ["queued", "running", "waiting_approval", "waiting_data", "waiting_login", "done", "failed"];

/** One unit of work in the feed. Times are ms epoch (Live) or ms on the script's clock (Demo); null = unknown. */
export interface WorkItem {
  /** Live: run_id · Demo: step id or scripted work id. */
  id: string;
  /** The department; null = not known (Live: workflow_id null or unmatched). */
  groupId: DepartmentId | null;
  /** Live: through the adapter's workflow index · Demo: step.workerId. */
  workerIds: string[];
  status: WorkStatus;
  createdAt: number | null;
  startedAt: number | null;
  finishedAt: number | null;
  /** When the wait (approval / data / login) began. */
  waitingSince: number | null;
  /** Approver by role, never a person's name. */
  approverRole?: Message | null;
  /** Demo: HumanColleague.id of the approver. */
  approverId?: string;
  workflowId?: string | null;
  /** Demo background work: counts in pulse and work-in-progress, never in money. */
  ambient?: boolean;
}

/** Feed fields a feature can depend on. A field in `WorkFeed.missing` renders as N/A, never as a made-up number. */
export type FeedField = "runs" | "approvals" | "summary" | "stream" | "slaTargets" | "delayRates" | "teamCost" | "setupCost" | "waitData";
export const FEED_FIELDS: readonly FeedField[] = ["runs", "approvals", "summary", "stream", "slaTargets", "delayRates", "teamCost", "setupCost", "waitData"];
/** The four fields the platform does not have and the assumption table can fill (R-32). */
export const ASSUMABLE_FIELDS: readonly FeedField[] = ["slaTargets", "delayRates", "teamCost", "setupCost"];

/**
 * The hand-entered assumption table (R-32, OQ-6), Live Mode only. Money is USD (R-29). An absent key is an
 * empty cell (N/A for that department). Stored only in this browser (domain/assumptions.ts).
 */
export interface AssumptionSet {
  /** +1 on every "Lưu bản mới". */
  version: number;
  /** Day saved, YYYY-MM-DD in Vietnam time. */
  savedAt: string;
  /** Role of the person who entered it (required), never a name. */
  enteredByRole: string;
  /** "HH:mm", Vietnam time. */
  slaTarget: Partial<Record<DepartmentId, string>>;
  /** USD per hour of waiting. */
  delayRatePerHourUsd: Partial<Record<DepartmentId, number>>;
  /** USD per month for the department. */
  teamCostUsdPerMonth: Partial<Record<DepartmentId, number>>;
  /** USD, one-off cost of one more digital worker. */
  setupCostUsdPerWorker: number | null;
}

export interface WorkFeed {
  mode: "demo" | "live";
  /** When the numbers are from; shown next to every answer. 0 = nothing read yet (every field is missing). */
  asOf: number;
  items: WorkItem[];
  /** Fields absent or failed: every dependent feature shows N/A. */
  missing: ReadonlySet<FeedField>;
  /** Start of the history read (the pulse needs ≥ 30 min). */
  historyFrom: number | null;
  /** Live: the assumption table in use (R-32) · Demo: always null (scripted numbers live in demo/backlog.ts). */
  assumptions: AssumptionSet | null;
}

// ── Round 3: shared shapes of the store slices (engine/storeRound3.ts) ──────────────────────

/** Enterprise X-Ray lenses (R-24); "bottleneck" is feature 3 (R-21). */
export type XrayLens = "wip" | "backlog" | "overload" | "cost" | "bottleneck";
export const XRAY_LENSES: readonly XrayLens[] = ["wip", "backlog", "overload", "cost", "bottleneck"];

/** Heartbeat status (R-23, engine/pulse.ts): unknown = under 30 min of history or the stream is down. */
export type PulseStatus = "healthy" | "slow" | "abnormal" | "resting" | "unknown";

/** Question catalogue intents (R-19, §Design "Danh mục câu hỏi"). */
export type AskIntent =
  | "slow" | "longest-approval" | "busiest" | "done-today" | "hours-saved"
  | "failures" | "cost" | "sla-risk" | "waiting-cost" | "worker-status";

/** Where the camera flies for an answer: through the store's existing focusWorker / focusDepartment / overview. */
export type AskTarget =
  | { kind: "worker"; id: string }
  | { kind: "department"; id: DepartmentId }
  | { kind: "overview" };

/** A deterministic answer (R-19): same inputs, same answer. No model writes it. */
export interface Answer {
  kind: AskIntent | "unknown";
  /** The short answer with its numbers, both languages. */
  text: Message;
  /** Null for "unknown": the camera stays where it is. */
  target: AskTarget | null;
  /** "Nguồn" line, e.g. the endpoint and window, or "Bảng giả định bản n, ngày". */
  source: Message | null;
  /** WorkFeed.asOf of the numbers used. */
  asOf: number;
  provenance: Provenance;
  /** Two follow-up questions, or three suggestions when the question was not understood. */
  suggestions: Message[];
}

/** What-If change for one department (R-25): digital workers n1, capacity ×m, budget M (USD/month). */
export interface WhatIfChange {
  groupId: DepartmentId;
  workers: number;
  capacity: number;
  budgetUsd: number;
}

/** A coordinator proposal (R-27). Accepting only records the intent in this session; nothing is sent. */
export interface Proposal {
  id: string;
  status: "open" | "accepted" | "declined";
}
