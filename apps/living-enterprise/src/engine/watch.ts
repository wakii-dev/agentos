/**
 * Doanh nghiệp tự quan sát (spec R-27, T-17): the coordinator looks at the whole company through the one
 * signal layer, finds the departments that will miss today's SLA and turns each into a proposal: add digital
 * workers, move them from a department that shares a skill type and has room, or, when the approval step is
 * the ceiling, say so ("Nghẽn ở khâu duyệt: thêm nhân viên số không đủ"). Nothing runs: the executive accepts
 * or dismisses, recorded in this session only (store.proposals). Pure; every number comes from
 * `signalsOf` + `detectRisks` (domain/forecast.ts), none is computed here twice.
 *
 *   Demo  targets, c0, q, A and the queue's unit from demo/backlog.ts (scripted, with reasons); "simulated"
 *   Live  targets only from the assumption table (R-32), so every proposal is "assumed"; a department with no
 *         target there is "no-target" ("Chưa có mục tiêu SLA cho khối này"). c0 = ok runs of the last 30 days
 *         over n0 × 30 × 8 h; q and A are N/A (the platform lists only open approval requests), so a Live
 *         department with a target is "na" unless that changes. Nothing read yet ⇒ not ready.
 *
 * "Thử nếu như" opens the What-If prefilled: n1 = n0 + extra workers, capacity × 1, a budget equal to the
 * forecast monthly cost of that team (forecastTeam's C_1, k per worker; k unknown ⇒ budget 0 and the What-If
 * shows the cost as N/A).
 *
 * This file is the one owner of the SLA context (targets, per-department inputs, units): `watchContextOf` is
 * what the proposal card and Ask's "sla-risk" answer (engine/ask/answerValue.ts) both read, so the two can
 * never tell the executive different things about the same deadline.
 */
import type { AssumptionSet, DepartmentId, Provenance, WhatIfChange, WorkFeed, Worker } from "@/domain/types";
import type { Message } from "@/i18n";
import { periodDays, workerEconomy } from "@/domain/economics";
import {
  DAYS_PER_MONTH, costPerWorkerPerMonthUsd, detectRisks, forecastTeam, ratePerWorkerPerHour, slaCheck, slaTargetsOf,
  type SlaContext, type SlaEvidence, type SlaGroupInputs,
} from "@/domain/forecast";
import { DEMO_BACKLOG, scriptedInputsOf } from "@/demo/backlog";
import { COMPANY, signalsOf } from "./signals";

/** Days of usage the Live roster reports (`usage.runs_30d`). */
const LIVE_USAGE_DAYS = 30;

export interface WatchContext {
  sla: SlaContext;
  /** Demo: the scripted targets. Live: ignored (slaTargetsOf reads the table). */
  scriptedTargets: Partial<Record<DepartmentId, string>>;
  /** What one item of a department's queue is (Demo); null ⇒ "việc". */
  units: Partial<Record<DepartmentId, Message>>;
  /** k [USD/month/worker]; null = N/A. */
  costPerWorker: Partial<Record<DepartmentId, number | null>>;
}

export type ProposalKind = "add-workers" | "move-workers" | "approval-bound" | "past-deadline";

export interface WatchProposal {
  /** Stable for the department and today's deadline, so a decision holds for the rest of the day. */
  id: string;
  groupId: DepartmentId;
  kind: ProposalKind;
  evidence: SlaEvidence;
  unit: Message | null;
  /** The What-If prefill for "Thử nếu như". */
  change: WhatIfChange;
  provenance: Provenance;
  /** The table version the target came from (Live, "theo giả định · bản n · ngày"); null in Demo. */
  assumptions: AssumptionSet | null;
}

export interface QuietGroup { groupId: DepartmentId; status: "no-target" | "na" | "ok" }

export interface WatchResult {
  /** False until Live has read the runs: nothing can be said yet. */
  ready: boolean;
  asOf: number;
  proposals: WatchProposal[];
  /** Departments with digital workers and no risk, with why. */
  quiet: QuietGroup[];
}

const groupsOf = (workers: readonly Worker[]) => {
  const by = new Map<DepartmentId, Worker[]>();
  for (const w of workers) {
    if (w.baseState === "OFFLINE" || w.department === null) continue;
    by.set(w.department, [...(by.get(w.department) ?? []), w]);
  }
  return by;
};
const skillsOf = (ws: readonly Worker[]) => [...new Set(ws.flatMap((w) => w.skillTypes))];

/** k of a department: the mean of each worker's period cost turned monthly (self-hosted: no model cost, R-14). */
function demoCostPerWorker(ws: readonly Worker[]): number | null {
  const ks = ws.map((w) => costPerWorkerPerMonthUsd(workerEconomy(w, 0).totalCostUsd, periodDays(w.stats.period), 1));
  if (ks.length === 0 || ks.some((k) => k === null)) return null;
  return (ks as number[]).reduce((a, k) => a + k, 0) / ks.length;
}

export function demoWatchContext(workers: readonly Worker[]): WatchContext {
  const by = groupsOf(workers);
  const inputs: Partial<Record<DepartmentId, SlaGroupInputs>> = {};
  const costPerWorker: WatchContext["costPerWorker"] = {};
  const scriptedTargets: WatchContext["scriptedTargets"] = {};
  const units: WatchContext["units"] = {};
  for (const f of DEMO_BACKLOG) {
    const inp = scriptedInputsOf(f.groupId);
    const ws = by.get(f.groupId) ?? [];
    if (!inp) continue;
    inputs[f.groupId] = { c0: inp.perWorkerPerHour, q: inp.approvalShare, A: inp.approvalsPerHour, skillTypes: skillsOf(ws) };
    if (inp.slaTarget) scriptedTargets[f.groupId] = inp.slaTarget;
    units[f.groupId] = f.unit;
    costPerWorker[f.groupId] = demoCostPerWorker(ws);
  }
  return { sla: { mode: "demo", inputs }, scriptedTargets, units, costPerWorker };
}

export function liveWatchContext(feed: Pick<WorkFeed, "assumptions">, workers: readonly Worker[]): WatchContext {
  const inputs: Partial<Record<DepartmentId, SlaGroupInputs>> = {};
  const costPerWorker: WatchContext["costPerWorker"] = {};
  for (const [g, ws] of groupsOf(workers)) {
    const ok = ws.reduce((a, w) => a + w.stats.tasksCompleted, 0);
    // No ok run at all is "not known", never "0 tasks an hour" (that would always read as a breach).
    inputs[g] = { c0: ok > 0 ? ratePerWorkerPerHour(ok, ws.length, LIVE_USAGE_DAYS) : null, q: null, A: null, skillTypes: skillsOf(ws) };
    const team = feed.assumptions?.teamCostUsdPerMonth[g];
    // The table gives a month of the whole department: one month of it, per worker.
    costPerWorker[g] = team === undefined ? null : costPerWorkerPerMonthUsd(team, DAYS_PER_MONTH, ws.length);
  }
  return { sla: { mode: "live", inputs }, scriptedTargets: {}, units: {}, costPerWorker };
}

let demoMemo: { workers: readonly Worker[]; ctx: WatchContext } | null = null;

/**
 * The SLA context for the feed's mode: Demo from the script (memoised on the roster, it only changes with
 * it), Live from the roster and the assumption table. Every reader of an SLA deadline goes through here.
 */
export function watchContextOf(feed: Pick<WorkFeed, "mode" | "assumptions">, workers: readonly Worker[]): WatchContext {
  if (feed.mode === "live") return liveWatchContext(feed, workers);
  if (demoMemo?.workers !== workers) demoMemo = { workers, ctx: demoWatchContext(workers) };
  return demoMemo.ctx;
}

function kindOf(e: SlaEvidence): ProposalKind {
  if (e.hoursLeft <= 0) return "past-deadline";
  if (e.approvalBottleneck) return "approval-bound";
  if (e.donor && e.extraWorkers !== null && e.donor.workers >= e.extraWorkers) return "move-workers";
  return "add-workers";
}

/** The What-If prefill: the team with the extra workers (within the What-If limits), at the cost forecast for it. */
function changeOf(e: SlaEvidence, n0: number, k: number | null, mode: WorkFeed["mode"]): WhatIfChange {
  const f = forecastTeam(
    { mode, n0, c0: null, lambda: null, B: null, k, v: null, q: null, A: null, S: null },
    { workers: n0 + (e.extraWorkers ?? 0), capacity: 1, budgetUsd: 0 },
  );
  return { groupId: e.groupId, workers: f.change.workers, capacity: 1, budgetUsd: Math.ceil(f.next.costUsdPerMonth ?? 0) };
}

/** Proposals for the feed as it stands, most urgent first (detectRisks' order), plus why the rest is quiet. */
export function watchOf(feed: WorkFeed, workers: readonly Worker[], ctx: WatchContext): WatchResult {
  const now = feed.asOf;
  if (now <= 0 || feed.missing.has("runs")) return { ready: false, asOf: now, proposals: [], quiet: [] };
  const signals = signalsOf(feed, workers, now);
  const targets = slaTargetsOf(feed, ctx.scriptedTargets);
  const risks = detectRisks(signals, targets, now, ctx.sla);
  const proposals = risks.map((e): WatchProposal => ({
    id: `sla:${e.groupId}:${e.deadlineMs}`,
    groupId: e.groupId,
    kind: kindOf(e),
    evidence: e,
    unit: ctx.units[e.groupId] ?? null,
    change: changeOf(e, signals[e.groupId]?.capacity ?? 0, ctx.costPerWorker[e.groupId] ?? null, feed.mode),
    provenance: e.provenance,
    assumptions: feed.mode === "live" ? feed.assumptions : null,
  }));
  const atRisk = new Set(risks.map((e) => e.groupId));
  const quiet: QuietGroup[] = [];
  for (const [id, s] of Object.entries(signals)) {
    if (id === COMPANY || s.capacity === 0 || atRisk.has(id as DepartmentId)) continue;
    const c = slaCheck(id as DepartmentId, signals, targets, now, ctx.sla);
    quiet.push({ groupId: c.groupId, status: c.status === "risk" ? "ok" : c.status });
  }
  return { ready: true, asOf: now, proposals, quiet };
}
