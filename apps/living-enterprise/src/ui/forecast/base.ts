/**
 * The inputs of a department's forecast (spec R-25, §Design "src/domain/forecast.ts"), from the one feed and the
 * one signal layer, so the What-If, the two futures and the coordinator's proposal (engine/watch.ts) read the
 * same numbers. Pure; every formula is domain/forecast.ts's, every input that cannot be known is null (N/A).
 *
 *   Demo   n0 roster (not OFFLINE) · λ = workArrivalsPerHour and B = queue + waiting of the signals (background
 *          work left out, as the SLA check reads them) · c0, q, A, v, S, the SLA target and the unit from
 *          demo/backlog.ts (Finance counts invoices, so every Finance number is per invoice) · k = the team's
 *          period cost per worker per month (self-hosted: no model cost, R-14) · "simulated"
 *   Live   n0 roster · c0 = ok runs of 30 days / (n0 × 30 × 8 h) · λ, B from /v2/runs (N/A when not read) ·
 *          q, A N/A (the platform lists only open approval requests) · k = the table's team cost (assumed),
 *          else the summary's cost over its window, per month, per worker ("bình quân, ước tính") · v = the
 *          summary's value per ok run in its window (estimated) · S and the SLA target only from the table
 */
import type { AssumptionSet, DepartmentId, Provenance, WorkFeed, Worker } from "@/domain/types";
import type { Message } from "@/i18n";
import type { LiveSummary } from "@/engine/store";
import { signalsOf } from "@/engine/signals";
import { scriptedInputsOf, DEMO_BACKLOG_BY_GROUP } from "@/demo/backlog";
import { periodDays, valuePerTask, workerEconomy } from "@/domain/economics";
import {
  DAYS_PER_MONTH, costPerWorkerPerMonthUsd, ratePerWorkerPerHour, type ForecastBase, type ForecastInput,
} from "@/domain/forecast";

/** Days of usage the Live roster reports (`usage.runs_30d`). */
export const LIVE_USAGE_DAYS = 30;

export interface ForecastContext {
  groupId: DepartmentId;
  mode: WorkFeed["mode"];
  /** The clock the forecast runs from: Demo the script's, Live the wall clock. */
  now: number;
  base: ForecastBase;
  /** What one item is (Demo's queue unit); null ⇒ "việc". */
  unit: Message | null;
  /** Today's SLA target "HH:mm" (Vietnam time); null ⇒ none. */
  slaTarget: string | null;
  /** Where the target came from. */
  slaProvenance: Provenance;
  /** Live: the table in use, for the "theo giả định · bản n · ngày" tag; null in Demo. */
  assumptions: AssumptionSet | null;
}

export interface ForecastSource {
  feed: WorkFeed;
  workers: readonly Worker[];
  summary: LiveSummary | null;
  /** Live wall clock (Demo uses the feed's own clock). */
  wallNow: number;
}

const online = (workers: readonly Worker[], g: DepartmentId) => workers.filter((w) => w.department === g && w.baseState !== "OFFLINE");

/** Departments a forecast can be tried on: those with a digital worker (Demo: and a scripted queue), in roster order. */
export function forecastGroups(mode: WorkFeed["mode"], workers: readonly Worker[]): DepartmentId[] {
  const out: DepartmentId[] = [];
  for (const w of workers) {
    if (w.department === null || out.includes(w.department)) continue;
    if (mode === "demo" && !DEMO_BACKLOG_BY_GROUP[w.department]) continue;
    out.push(w.department);
  }
  return out;
}

function signalInputs(feed: WorkFeed, workers: readonly Worker[], g: DepartmentId, now: number): { lambda: number | null; B: number | null } {
  if (feed.missing.has("runs") || feed.asOf <= 0) return { lambda: null, B: null };
  const s = signalsOf(feed, workers, now)[g];
  return s ? { lambda: s.workArrivalsPerHour, B: s.queue + s.waiting } : { lambda: null, B: null };
}

function demoContext(g: DepartmentId, src: ForecastSource): ForecastContext {
  const now = src.feed.asOf;
  const ws = online(src.workers, g);
  const inp = scriptedInputsOf(g);
  const days = ws[0] ? periodDays(ws[0].stats.period) : null;
  const k = costPerWorkerPerMonthUsd(ws.reduce((a, w) => a + workerEconomy(w, 0).totalCostUsd, 0), days, ws.length);
  const base: ForecastBase = {
    mode: "demo", n0: ws.length, ...signalInputs(src.feed, src.workers, g, now),
    c0: inp?.perWorkerPerHour ?? null, k, v: inp?.valuePerItemUsd ?? null,
    q: inp?.approvalShare ?? null, A: inp?.approvalsPerHour ?? null, S: inp?.setupCostUsdPerWorker ?? null,
  };
  return { groupId: g, mode: "demo", now, base, unit: DEMO_BACKLOG_BY_GROUP[g]?.unit ?? null, slaTarget: inp?.slaTarget ?? null, slaProvenance: "simulated", assumptions: null };
}

function liveContext(g: DepartmentId, src: ForecastSource): ForecastContext {
  const now = src.wallNow;
  const { feed, summary } = src;
  const set = feed.assumptions;
  const ws = online(src.workers, g);
  const ok = ws.reduce((a, w) => a + w.stats.tasksCompleted, 0);
  const assumed: ForecastInput[] = [];
  const estimated: ForecastInput[] = ["v"];
  const team = set?.teamCostUsdPerMonth[g];
  let k: number | null;
  if (team !== undefined) {
    // The table gives a month of the whole department: one month of it, per worker.
    k = costPerWorkerPerMonthUsd(team, DAYS_PER_MONTH, ws.length);
    assumed.push("k");
  } else {
    // The tenant's cost over the summary's window, per month, shared by every digital worker: an average.
    const allOnline = src.workers.filter((w) => w.baseState !== "OFFLINE").length;
    k = summary ? costPerWorkerPerMonthUsd(summary.costUsd, periodDays(summary.window), allOnline) : null;
    estimated.push("k");
  }
  const windowDays = summary ? periodDays(summary.window) : null;
  const allOk = src.workers.reduce((a, w) => a + w.stats.tasksCompleted, 0);
  const okInWindow = windowDays === null ? 0 : (allOk * windowDays) / LIVE_USAGE_DAYS;
  const v = summary?.valueUsd == null ? null : valuePerTask(summary.valueUsd, okInWindow);
  const S = set?.setupCostUsdPerWorker ?? null;
  if (S !== null) assumed.push("S");
  const target = set?.slaTarget[g] ?? null;
  // No ok run at all is "not known", never "0 an hour" (engine/watch.ts reads it the same way). Otherwise it is the
  // roster's 30-day count spread evenly over every hour and worker: an average, so an estimate, not a measured rate.
  const c0 = ok > 0 ? ratePerWorkerPerHour(ok, ws.length, LIVE_USAGE_DAYS) : null;
  if (c0 !== null) estimated.push("c0");
  const base: ForecastBase = {
    mode: "live", n0: ws.length, ...signalInputs(feed, src.workers, g, now),
    c0, k, v, q: null, A: null, S, assumed, estimated,
  };
  return { groupId: g, mode: "live", now, base, unit: null, slaTarget: target, slaProvenance: target ? "assumed" : "measured", assumptions: set };
}

export function forecastContextOf(g: DepartmentId, src: ForecastSource): ForecastContext {
  return src.feed.mode === "demo" ? demoContext(g, src) : liveContext(g, src);
}

/** Where an input came from: Demo the script; Live the table, an estimate from totals, or the platform. */
export function inputProvenance(base: ForecastBase, input: ForecastInput): Provenance {
  if (base.mode === "demo") return "simulated";
  if (base.assumed?.includes(input)) return "assumed";
  if (base.estimated?.includes(input)) return "estimated";
  return "measured";
}
