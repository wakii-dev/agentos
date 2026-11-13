/**
 * Forecast of a department's team (spec R-25 What-If, R-26 Parallel Universe, R-27 SLA risk; §Design
 * "src/domain/forecast.ts"). Pure; money is USD (R-29). A forecast, never a result: every caller labels it
 * "Mô phỏng dự báo". Every input may be null (N/A); every result that depends on a null input is null too,
 * and a zero or negative denominator is null, never Infinity.
 *
 * Inputs of a department (units):
 *   n0 digital workers · c0 tasks/hour/worker · λ tasks/hour arriving · B tasks in backlog · k USD/month/worker
 *   v USD/task · q share of tasks needing approval (0..1) · A approvals/hour · S USD setup cost/worker
 *   H = 176 working hours/month · h = 8 working hours/day (constants, listed on screen with the assumptions)
 * Change: n1 ∈ [0, 3·max(n0,1)] · m ∈ [0.5, 2] (capacity ×) · M USD/month (budget)
 *
 *   X_f  = min(n_f · c0 · m_f, q > 0 ? A / q : ∞)       throughput [tasks/h]; the approval step is the ceiling
 *   C_f  = n_f · k · m_f                                 cost [USD/month]; assumed: cost scales with capacity
 *   over budget ⇔ C_1 > M
 *   T_f  = X_f > λ ? B / (X_f − λ) : "never"             hours to clear the backlog (B = 0 and X_f ≥ λ ⇒ 0)
 *   D    = λ + B / H                                     demand [tasks/h] over one month
 *   ΔV   = (min(X_1, D) − min(X_0, D)) · H · v           added value [USD/month]: only real demand creates value
 *   ΔC   = C_1 − C_0
 *   payback = ΔV − ΔC > 0 ? S · max(0, n1 − n0) / (ΔV − ΔC) : "never"   [months]
 *   backlog_f(d) = max(0, B − (X_f − λ) · h · d)        R-26 future scrubber, d working days (0..20)
 * SLA (R-27): deadline t_SLA today ("HH:mm" Vietnam time), L = t_SLA − now [h]
 *   breach ⇔ T_0 = "never" or T_0 > L (deadline passed: breach while B > 0) ; breachAt = now + T_0
 *   μ* = λ + B / L ; extra = ceil((μ* − X_0) / (c0 · m0)) ; μ* > A / q ⇒ "approval bottleneck: more workers do not help"
 *   donor: another department sharing a skill type with overload < 0.5; moves min(extra, its idle workers)
 */
import { provenanceOf } from "./assumptions";
import { vnDayStartMs } from "./economics";
import type { DepartmentId, Provenance, WhatIfChange, WorkFeed } from "./types";

export const WORK_HOURS_PER_MONTH = 176;
export const WORK_HOURS_PER_DAY = 8;
/** Average calendar days of a month (365.25 / 12), to turn a period's cost into a monthly one. */
export const DAYS_PER_MONTH = 365.25 / 12;
export const MAX_WORKERS_FACTOR = 3;
export const CAPACITY_MIN = 0.5;
export const CAPACITY_MAX = 2;
export const FUTURE_DAYS_MAX = 20;
/** A department lends workers only while its own load is under this share of its capacity. */
export const DONOR_MAX_OVERLOAD = 0.5;

const MS_PER_HOUR = 3_600_000;
/** Float slack for ceil: (μ* − X0)/c0 = 2.0000000001 must stay 2. */
const EPS = 1e-9;

export type ForecastInput = "c0" | "lambda" | "B" | "k" | "v" | "q" | "A" | "S";

export interface ForecastBase {
  mode: WorkFeed["mode"];
  /** n0, digital workers now (roster, not OFFLINE). */
  n0: number;
  /** c0, tasks per hour per worker. */
  c0: number | null;
  /** λ, tasks arriving per hour. */
  lambda: number | null;
  /** B, tasks in the backlog. */
  B: number | null;
  /** k, USD per month per worker. */
  k: number | null;
  /** v, USD per task. */
  v: number | null;
  /** q, share of tasks that need an approval, 0..1. */
  q: number | null;
  /** A, approvals decided per hour. */
  A: number | null;
  /** S, USD one-off setup cost of one more worker. */
  S: number | null;
  /** Live inputs taken from the assumption table (R-32): results using them are "assumed". */
  assumed?: readonly ForecastInput[];
  /** Live inputs estimated from totals (e.g. k = cost of the window / workers): results using them are "estimated". */
  estimated?: readonly ForecastInput[];
}

export type ForecastChange = Pick<WhatIfChange, "workers" | "capacity" | "budgetUsd">;

export interface ForecastSide {
  workers: number;
  capacity: number;
  /** X_f [tasks/h]. */
  throughputPerHour: number | null;
  /** The approval step, not the workers, sets X_f. */
  approvalBound: boolean | null;
  /** C_f [USD/month]. */
  costUsdPerMonth: number | null;
  /** T_f [h]; null when N/A or when it never clears (see `clears`). */
  clearHours: number | null;
  /** true: clears in `clearHours` · false: never clears (X_f ≤ λ) · null: N/A. */
  clears: boolean | null;
}

export type ForecastResult = "throughput" | "cost" | "clear" | "value" | "payback";

export interface TeamForecast {
  /** The change after the limits. */
  change: ForecastChange;
  clamped: boolean;
  now: ForecastSide;
  next: ForecastSide;
  /** D [tasks/h]. */
  demandPerHour: number | null;
  /** C_1 > M; null when C_1 is N/A. */
  overBudget: boolean | null;
  /** ΔV [USD/month]. */
  addedValueUsdPerMonth: number | null;
  /** ΔC [USD/month]. */
  addedCostUsdPerMonth: number | null;
  /** Months to pay back; null when N/A or never (see `paysBack`). */
  paybackMonths: number | null;
  paysBack: boolean | null;
  /** Per result: "simulated" in Demo, "assumed" when an input came from the table, "estimated", else "measured". */
  provenance: Record<ForecastResult, Provenance>;
}

const finite = (x: number | null, min = 0, max = Infinity): number | null =>
  x !== null && Number.isFinite(x) && x >= min && x <= max ? x : null;

const USES: Record<ForecastResult, readonly ForecastInput[]> = {
  throughput: ["c0", "q", "A"],
  cost: ["k"],
  clear: ["c0", "q", "A", "lambda", "B"],
  value: ["c0", "q", "A", "lambda", "B", "v"],
  payback: ["c0", "q", "A", "lambda", "B", "v", "k", "S"],
};

/** Provenance of a result from the inputs it uses. */
export function provenanceFor(base: Pick<ForecastBase, "mode" | "assumed" | "estimated">, uses: readonly ForecastInput[]): Provenance {
  if (base.mode === "demo") return "simulated";
  if (uses.some((u) => base.assumed?.includes(u))) return provenanceOf("live", true);
  if (uses.some((u) => base.estimated?.includes(u))) return "estimated";
  return provenanceOf("live", false);
}

/** The What-If limits: n1 ∈ [0, 3·max(n0,1)] (whole workers), m ∈ [0.5, 2], M ≥ 0. */
export function clampChange(n0: number, change: ForecastChange): { change: ForecastChange; clamped: boolean } {
  const maxWorkers = MAX_WORKERS_FACTOR * Math.max(n0, 1);
  const workers = Number.isFinite(change.workers) ? Math.min(maxWorkers, Math.max(0, Math.round(change.workers))) : n0;
  const capacity = Number.isFinite(change.capacity) ? Math.min(CAPACITY_MAX, Math.max(CAPACITY_MIN, change.capacity)) : 1;
  const budgetUsd = Number.isFinite(change.budgetUsd) ? Math.max(0, change.budgetUsd) : 0;
  const clamped = workers !== change.workers || capacity !== change.capacity || budgetUsd !== change.budgetUsd;
  return { change: { workers, capacity, budgetUsd }, clamped };
}

/** X = min(n · c0 · m, q > 0 ? A / q : ∞), and whether the approval step is the ceiling. */
export function throughputOf(n: number, c0: number | null, m: number, q: number | null, A: number | null): { x: number | null; approvalBound: boolean | null } {
  const rate = finite(c0);
  const share = finite(q, 0, 1);
  if (rate === null || share === null) return { x: null, approvalBound: null };
  const workersX = n * rate * m;
  if (share === 0) return { x: workersX, approvalBound: false };
  const approvals = finite(A);
  if (approvals === null) return { x: null, approvalBound: null };
  const cap = approvals / share;
  return { x: Math.min(workersX, cap), approvalBound: cap < workersX };
}

/** T = B / (X − λ) when X > λ; 0 when there is no backlog and it does not grow; otherwise never. */
export function clearTimeOf(x: number | null, lambda: number | null, B: number | null): { hours: number | null; clears: boolean | null } {
  const l = finite(lambda);
  const b = finite(B);
  if (x === null || l === null || b === null) return { hours: null, clears: null };
  if (b === 0 && x >= l) return { hours: 0, clears: true };
  if (x > l) return { hours: b / (x - l), clears: true };
  return { hours: null, clears: false };
}

function sideOf(base: ForecastBase, workers: number, capacity: number): ForecastSide {
  const { x, approvalBound } = throughputOf(workers, base.c0, capacity, base.q, base.A);
  const k = finite(base.k);
  const t = clearTimeOf(x, base.lambda, base.B);
  return {
    workers, capacity, throughputPerHour: x, approvalBound,
    costUsdPerMonth: k === null ? null : workers * k * capacity,
    clearHours: t.hours, clears: t.clears,
  };
}

/** Current team (n0, ×1) against the changed team (n1, ×m), with the limits applied. */
export function forecastTeam(base: ForecastBase, requested: ForecastChange): TeamForecast {
  const n0 = Math.max(0, Math.round(base.n0));
  const { change, clamped } = clampChange(n0, requested);
  const now = sideOf(base, n0, 1);
  const next = sideOf(base, change.workers, change.capacity);
  const lambda = finite(base.lambda);
  const B = finite(base.B);
  const v = finite(base.v);
  const demandPerHour = lambda === null || B === null ? null : lambda + B / WORK_HOURS_PER_MONTH;
  const addedValueUsdPerMonth = now.throughputPerHour === null || next.throughputPerHour === null || demandPerHour === null || v === null ? null
    : (Math.min(next.throughputPerHour, demandPerHour) - Math.min(now.throughputPerHour, demandPerHour)) * WORK_HOURS_PER_MONTH * v;
  const addedCostUsdPerMonth = now.costUsdPerMonth === null || next.costUsdPerMonth === null ? null : next.costUsdPerMonth - now.costUsdPerMonth;
  const added = Math.max(0, change.workers - n0);
  const S = finite(base.S);
  let paybackMonths: number | null = null;
  let paysBack: boolean | null = null;
  if (addedValueUsdPerMonth !== null && addedCostUsdPerMonth !== null && (added === 0 || S !== null)) {
    const net = addedValueUsdPerMonth - addedCostUsdPerMonth;
    paysBack = net > 0;
    paybackMonths = net > 0 ? ((S ?? 0) * added) / net : null;
  }
  const provenance = Object.fromEntries(
    (Object.keys(USES) as ForecastResult[]).map((r) => [r, provenanceFor(base, USES[r])]),
  ) as Record<ForecastResult, Provenance>;
  return {
    change, clamped, now, next, demandPerHour,
    overBudget: next.costUsdPerMonth === null ? null : next.costUsdPerMonth > change.budgetUsd,
    addedValueUsdPerMonth, addedCostUsdPerMonth, paybackMonths, paysBack, provenance,
  };
}

/** R-26 scrubber: backlog after d working days (d clamped to 0..20); null when N/A. Grows when X < λ. */
export function backlogAfterDays(base: Pick<ForecastBase, "lambda" | "B">, side: Pick<ForecastSide, "throughputPerHour">, days: number): number | null {
  const lambda = finite(base.lambda);
  const B = finite(base.B);
  const x = side.throughputPerHour;
  if (lambda === null || B === null || x === null || !Number.isFinite(days)) return null;
  const d = Math.min(FUTURE_DAYS_MAX, Math.max(0, days));
  return Math.max(0, B - (x - lambda) * WORK_HOURS_PER_DAY * d);
}

// ── Inputs (Demo and Live derive them the same way, spec §Design) ─────────────────────────────────

/** c0 = tasks done / (workers × days × h). Live: Σ(runs_30d × ok_rate) over 30 days. */
export function ratePerWorkerPerHour(okTasks: number | null, workers: number, days: number): number | null {
  if (finite(okTasks) === null || workers <= 0 || days <= 0) return null;
  return (okTasks as number) / (workers * days * WORK_HOURS_PER_DAY);
}

/** Σ(runs_30d × ok_rate) over the workers whose rate is known (null ok_rate = never ran = 0 tasks); null when none is known. */
export function okRuns(usage: readonly { runs: number | null; okRate: number | null }[]): number | null {
  let sum = 0;
  let known = 0;
  for (const u of usage) {
    if (finite(u.runs) === null || finite(u.okRate, 0, 1) === null) continue;
    sum += (u.runs as number) * (u.okRate as number);
    known++;
  }
  return known > 0 ? sum : null;
}

/** k = cost of a period / months of the period / workers [USD/month/worker]. */
export function costPerWorkerPerMonthUsd(periodCostUsd: number | null, periodDays: number | null, workers: number): number | null {
  const cost = finite(periodCostUsd);
  if (cost === null || periodDays === null || periodDays <= 0 || workers <= 0) return null;
  return cost / (periodDays / DAYS_PER_MONTH) / workers;
}

// ── SLA risk (R-27) ────────────────────────────────────────────────────────────────────────────────

/** What `detectRisks` reads of a department's signals (engine/signals.ts GroupSignals fits). */
export interface RiskSignals {
  groupId: string;
  wip: number;
  queue: number;
  waiting: number;
  arrivalsPerHour: number | null;
  /**
   * λ of the department's own work (background work left out: it never drives a staffing proposal). When
   * present, the SLA check reads this; signals that carry no split fall back to `arrivalsPerHour`.
   */
  workArrivalsPerHour?: number | null;
  capacity: number;
  overload: number | null;
}

/** Per-department inputs the signals do not carry: c0, q, A (Demo backlog.ts, Live roster and /approvals). */
export interface SlaGroupInputs {
  c0: number | null;
  q: number | null;
  A: number | null;
  skillTypes: readonly string[];
}

export interface SlaContext {
  mode: WorkFeed["mode"];
  inputs: Partial<Record<DepartmentId, SlaGroupInputs>>;
}

export interface SlaEvidence {
  groupId: DepartmentId;
  slaTarget: string;
  deadlineMs: number;
  /** L [h]; ≤ 0 once the deadline has passed. */
  hoursLeft: number;
  /** B = queue + waiting [tasks]. */
  backlog: number;
  arrivalsPerHour: number;
  /** X_0 [tasks/h]. */
  throughputPerHour: number;
  /** T_0 [h]; null = never clears. */
  clearHours: number | null;
  breach: boolean;
  /** now + T_0; null when it never clears. */
  breachAt: number | null;
  /** T_0 − L [h]; null when it never clears. */
  lateHours: number | null;
  /** μ* [tasks/h] needed to meet the deadline; null once it has passed. */
  requiredPerHour: number | null;
  /** More workers needed; null when it cannot be worked out. */
  extraWorkers: number | null;
  /** μ* > A / q: the approval step is the bottleneck, more workers do not help. */
  approvalBottleneck: boolean;
  donor: { groupId: DepartmentId; workers: number } | null;
  /** "simulated" in Demo; "assumed" in Live (the target is always from the table). */
  provenance: Provenance;
}

export type SlaCheck =
  | { groupId: DepartmentId; status: "no-target" }
  | { groupId: DepartmentId; status: "na"; slaTarget: string }
  | { groupId: DepartmentId; status: "ok" | "risk"; evidence: SlaEvidence };

const HH_MM = /^([01]\d|2[0-3]):([0-5]\d)$/;

/** Today's deadline "HH:mm" (Vietnam time) as ms epoch, on the day of `now`; null when unreadable. */
export function vnDeadlineMs(now: number, hhmm: string): number | null {
  const m = HH_MM.exec(hhmm);
  if (!m) return null;
  return vnDayStartMs(now) + Number(m[1]) * MS_PER_HOUR + Number(m[2]) * 60_000;
}

/** SLA targets in force: Demo the scripted ones (demo/backlog.ts); Live only the assumption table's, else none. */
export function slaTargetsOf(feed: Pick<WorkFeed, "mode" | "assumptions">, scripted: Partial<Record<DepartmentId, string>>): Partial<Record<DepartmentId, string>> {
  return feed.mode === "demo" ? scripted : feed.assumptions?.slaTarget ?? {};
}

function donorFor(groupId: DepartmentId, extra: number, signals: Record<string, RiskSignals>, ctx: SlaContext): SlaEvidence["donor"] {
  const skills = new Set(ctx.inputs[groupId]?.skillTypes ?? []);
  let best: { groupId: DepartmentId; spare: number } | null = null;
  for (const [id, inputs] of Object.entries(ctx.inputs) as [DepartmentId, SlaGroupInputs][]) {
    const s = signals[id];
    if (id === groupId || !s || s.overload === null || s.overload >= DONOR_MAX_OVERLOAD) continue;
    if (!inputs.skillTypes.some((k) => skills.has(k))) continue;
    const spare = Math.max(0, Math.floor(s.capacity - (s.wip + s.queue)));
    if (spare > 0 && (!best || spare > best.spare || (spare === best.spare && id < best.groupId))) best = { groupId: id, spare };
  }
  return best ? { groupId: best.groupId, workers: Math.min(extra, best.spare) } : null;
}

/** SLA status of one department: no target, N/A (an input is missing), ok, or at risk with its evidence. */
export function slaCheck(groupId: DepartmentId, signals: Record<string, RiskSignals>, slaTargets: Partial<Record<DepartmentId, string>>, now: number, ctx: SlaContext): SlaCheck {
  const target = slaTargets[groupId];
  if (target === undefined) return { groupId, status: "no-target" };
  const s = signals[groupId];
  const inputs = ctx.inputs[groupId];
  const deadlineMs = vnDeadlineMs(now, target);
  const lambda = s ? finite(s.workArrivalsPerHour !== undefined ? s.workArrivalsPerHour : s.arrivalsPerHour) : null;
  const { x, approvalBound } = s && inputs ? throughputOf(s.capacity, inputs.c0, 1, inputs.q, inputs.A) : { x: null, approvalBound: null };
  if (!s || !inputs || deadlineMs === null || lambda === null || x === null || approvalBound === null) return { groupId, status: "na", slaTarget: target };
  const backlog = s.queue + s.waiting;
  const hoursLeft = (deadlineMs - now) / MS_PER_HOUR;
  const t = clearTimeOf(x, lambda, backlog);
  const breach = hoursLeft <= 0 ? backlog > 0 : t.clears === false || (t.hours as number) > hoursLeft;
  const requiredPerHour = hoursLeft > 0 ? lambda + backlog / hoursLeft : null;
  const perWorker = inputs.c0 as number;
  const extraWorkers = breach && requiredPerHour !== null && perWorker > 0 ? Math.max(0, Math.ceil((requiredPerHour - x) / perWorker - EPS)) : null;
  const approvalCap = (inputs.q as number) > 0 ? (inputs.A as number) / (inputs.q as number) : Infinity;
  const evidence: SlaEvidence = {
    groupId, slaTarget: target, deadlineMs, hoursLeft, backlog, arrivalsPerHour: lambda, throughputPerHour: x,
    clearHours: t.hours, breach,
    breachAt: t.hours === null ? null : now + t.hours * MS_PER_HOUR,
    lateHours: t.hours === null ? null : Math.max(0, t.hours - Math.max(0, hoursLeft)),
    requiredPerHour, extraWorkers,
    approvalBottleneck: breach && requiredPerHour !== null && requiredPerHour > approvalCap,
    donor: extraWorkers ? donorFor(groupId, extraWorkers, signals, ctx) : null,
    provenance: provenanceOf(ctx.mode, ctx.mode === "live"),
  };
  return { groupId, status: breach ? "risk" : "ok", evidence };
}

/**
 * Departments at risk of missing their SLA today, latest first (never-clears first, then by hours late,
 * then by id). A risk exists when the time to clear the backlog is longer than the time left, or when
 * throughput ≤ arrivals ("never clears"). Live: a department without a target in the table is not checked.
 */
export function detectRisks(signals: Record<string, RiskSignals>, slaTargets: Partial<Record<DepartmentId, string>>, now: number, ctx: SlaContext): SlaEvidence[] {
  const ids = (Object.keys(slaTargets) as DepartmentId[]).sort();
  const risks = ids.map((id) => slaCheck(id, signals, slaTargets, now, ctx))
    .flatMap((c) => (c.status === "risk" ? [c.evidence] : []));
  const late = (e: SlaEvidence) => (e.lateHours === null ? Infinity : e.lateHours);
  return risks.sort((a, b) => late(b) - late(a) || (a.groupId < b.groupId ? -1 : 1));
}
