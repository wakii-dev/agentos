/**
 * Enterprise X-Ray (spec R-24, R-21; T-14): one value per department for the lens the executive picked, its
 * step on the lens's colour scale, and the unit, read from the one signal layer (engine/signals.ts) on the one
 * feed (`selectFeed`). Pure: same lens, signals, feed and context, same view. Nothing is computed twice: waits
 * and the cost of waiting come from `waitsOf` / `groupDelayUsd` (domain/delay.ts), the Demo running cost from
 * the roster's own economics (domain/economics.ts, domain/forecast.ts).
 *
 *   wip         Đang làm           wip of the department [items]; relative scale 0 → max of the departments
 *   backlog     Tồn đọng           queue + waiting [items]; relative scale
 *   overload    Quá tải            (wip + queue) / capacity × 100 [%]; FIXED scale 0–150 %, ≥ 100 % is the top
 *                                  step and reads "quá tải"
 *   cost        Chi phí vận hành   [USD / month]. Demo: Σ over the department's workers of their period cost
 *                                  turned monthly. Live: the assumption table's team cost (R-32, "assumed"),
 *                                  else N/A; the company total is the platform summary for its window
 *   bottleneck  Điểm nghẽn         hours waited in the department, Σ waitMs [h]; warm relative scale; with the
 *                                  cost of waiting (rate: Demo script, Live table only) and the waits listed
 *
 *   step        relative: v ≤ 0 or max ≤ 0 ⇒ 0, else min(4, ⌊5 · v / max⌋) · overload: ≥ 100 ⇒ 4, else min(3, ⌊v / 25⌋)
 *
 * N/A, never 0 (R-28): a department with no signal row, Live `runs` missing (every lens), Live `approvals`
 * missing (bottleneck), no team cost in the table (Live cost) ⇒ value null and step null (neutral colour).
 * A wait for an approver is a control step (human-in-the-loop), never an error: `waits[].kind` says which.
 */
import { XRAY_LENSES, type AssumptionSet, type DepartmentId, type Provenance, type WorkFeed, type Worker, type XrayLens } from "@/domain/types";
import type { Message } from "@/i18n";
import { periodDays, workerEconomy } from "@/domain/economics";
import { costPerWorkerPerMonthUsd } from "@/domain/forecast";
import { costOfDelayUsd, delayRateOf, groupDelayUsd, MS_PER_HOUR, type GroupDelay } from "@/domain/delay";
import { provenanceOf } from "@/domain/assumptions";
import { DEMO_BACKLOG_BY_GROUP, scriptedInputsOf } from "@/demo/backlog";
import { COMPANY, signalsOf, type GroupSignals, type WaitSignal } from "./signals";

export type XrayUnit = "items" | "percent" | "usdPerMonth" | "hours";
export type XrayStep = 0 | 1 | 2 | 3 | 4;

/** Overload scale (fixed): 0–150 %, at or over 100 % is the top step. */
export const OVERLOAD_MAX_PCT = 150;
export const OVERLOAD_PCT = 100;

export const LENS_UNIT: Record<XrayLens, XrayUnit> = { wip: "items", backlog: "items", overload: "percent", cost: "usdPerMonth", bottleneck: "hours" };

export interface XrayCell {
  groupId: DepartmentId;
  /** In the lens's unit; null = N/A. */
  value: number | null;
  /** Colour step 0..4; null = N/A (neutral). */
  step: XrayStep | null;
  /** Overload lens: at or over 100 %. */
  over: boolean;
  /** What one item of the queue is (Demo, e.g. invoices); null = "việc". */
  unit: Message | null;
  provenance: Provenance;
  /** Bottleneck lens: what waits (longest first), how many wait in all, and the cost of waiting. */
  waits: WaitSignal[];
  waiting: number;
  delay: GroupDelay | null;
  /** Bottleneck lens: the cost of each wait (USD, same order as `waits`; null = N/A) and the rate used [USD/h]. */
  waitCosts: (number | null)[];
  ratePerHourUsd: number | null;
}

export interface XrayTotal { value: number | null; provenance: Provenance; window: { from: string; to: string } | null; delay: GroupDelay | null }

export interface XrayView {
  lens: XrayLens;
  mode: WorkFeed["mode"];
  unit: XrayUnit;
  /** Legend: min and max of the scale; max null when no department has a value. */
  scale: { min: number; max: number | null; fixed: boolean };
  cells: Partial<Record<DepartmentId, XrayCell>>;
  /** Departments in the order given, for lists. */
  order: DepartmentId[];
  total: XrayTotal;
  /** "assumed" when any number came from the assumption table, else the mode's provenance. */
  provenance: Provenance;
  assumptions: AssumptionSet | null;
  asOf: number;
}

export interface XrayInput {
  feed: Pick<WorkFeed, "mode" | "missing" | "assumptions" | "asOf">;
  /** Departments drawn in the office, in display order. */
  groups: readonly DepartmentId[];
  /** Demo: monthly running cost of each department [USD]; Live: not read. */
  demoCostUsdPerMonth: Partial<Record<DepartmentId, number | null>>;
  /** Live: the platform's company cost for its window (GET /metrics/value/summary); null ⇒ N/A. */
  companyCost: { usd: number; window: { from: string; to: string } } | null;
  now: number;
}

const relativeStep = (v: number, max: number): XrayStep => (v <= 0 || max <= 0 ? 0 : (Math.min(4, Math.floor((5 * v) / max)) as XrayStep));
export const overloadStep = (pct: number): XrayStep => (pct >= OVERLOAD_PCT ? 4 : (Math.min(3, Math.max(0, Math.floor(pct / 25))) as XrayStep));

const waitHoursOf = (s: GroupSignals): (number | null)[] => [
  ...s.waits.map((w) => w.waitMs / MS_PER_HOUR),
  // Waiting items whose start is unknown count, as N/A, in the cost of waiting.
  ...Array<null>(Math.max(0, s.waiting - s.waits.length)).fill(null),
];
const sum = (xs: readonly number[]) => xs.reduce((a, b) => a + b, 0);

function cellOf(lens: XrayLens, g: DepartmentId, s: GroupSignals | undefined, input: XrayInput): Omit<XrayCell, "step"> {
  const { feed } = input;
  const live = feed.mode === "live";
  const runs = !(live && feed.missing.has("runs"));
  const base = { groupId: g, over: false, unit: live ? null : DEMO_BACKLOG_BY_GROUP[g]?.unit ?? null, provenance: provenanceOf(feed.mode, false), waits: [] as WaitSignal[], waiting: 0, delay: null, waitCosts: [] as (number | null)[], ratePerHourUsd: null };
  switch (lens) {
    case "wip": return { ...base, value: s && runs ? s.wip : null };
    case "backlog": return { ...base, value: s && runs ? s.queue + s.waiting : null };
    case "overload": {
      const v = s && runs && s.overload !== null ? s.overload * 100 : null;
      return { ...base, value: v, over: v !== null && v >= OVERLOAD_PCT };
    }
    case "cost": {
      if (!live) return { ...base, value: input.demoCostUsdPerMonth[g] ?? null };
      const team = feed.assumptions?.teamCostUsdPerMonth[g];
      return team === undefined ? { ...base, value: null } : { ...base, value: team, provenance: provenanceOf("live", true) };
    }
    case "bottleneck": {
      if (!s || !runs || (live && feed.missing.has("approvals"))) return { ...base, value: null };
      const rate = delayRateOf(feed, g, scriptedInputsOf(g)?.delayRatePerHourUsd ?? null);
      return {
        ...base, value: sum(s.waits.map((w) => w.waitMs)) / MS_PER_HOUR, waits: s.waits, waiting: s.waiting,
        delay: groupDelayUsd(waitHoursOf(s), rate.ratePerHourUsd), provenance: rate.provenance, ratePerHourUsd: rate.ratePerHourUsd,
        waitCosts: s.waits.map((w) => costOfDelayUsd(w.waitMs / MS_PER_HOUR, rate.ratePerHourUsd)),
      };
    }
  }
}

function totalOf(lens: XrayLens, cells: XrayCell[], company: GroupSignals | undefined, input: XrayInput): XrayTotal {
  const { feed } = input;
  const live = feed.mode === "live";
  const runs = !(live && feed.missing.has("runs"));
  const prov = provenanceOf(feed.mode, false);
  const plain = (value: number | null): XrayTotal => ({ value, provenance: prov, window: null, delay: null });
  switch (lens) {
    case "wip": return plain(company && runs ? company.wip : null);
    case "backlog": return plain(company && runs ? company.queue + company.waiting : null);
    case "overload": return plain(company && runs && company.overload !== null ? company.overload * 100 : null);
    case "cost":
      if (live) return input.companyCost ? { value: input.companyCost.usd, provenance: "measured", window: input.companyCost.window, delay: null } : plain(null);
      return plain(cells.some((c) => c.value === null) || cells.length === 0 ? null : sum(cells.map((c) => c.value as number)));
    case "bottleneck": {
      const known = cells.filter((c) => c.value !== null);
      if (known.length === 0) return plain(null);
      const usd = known.map((c) => c.delay).filter((d): d is GroupDelay => d !== null && d.count > 0);
      // Only departments with something waiting count: one with no wait has a true $0 and must not make an
      // unpriced wait elsewhere read "$0" (Live with no table rate).
      const priced = usd.filter((d) => d.usd !== null);
      const delay: GroupDelay = {
        usd: usd.length > 0 && priced.length === 0 ? null : sum(priced.map((d) => d.usd as number)),
        naCount: sum(usd.map((d) => d.naCount)), count: sum(usd.map((d) => d.count)),
        atLeast: usd.some((d) => d.naCount > 0) && priced.length > 0,
      };
      return { value: sum(known.map((c) => c.value as number)), provenance: known.some((c) => c.provenance === "assumed") ? "assumed" : prov, window: null, delay };
    }
  }
}

/** The X-Ray of one lens over the given signals (signalsOf's result). */
export function xrayValues(lens: XrayLens, signals: Readonly<Record<string, GroupSignals>>, input: XrayInput): XrayView {
  const raw = input.groups.map((g) => cellOf(lens, g, signals[g], input));
  const fixed = lens === "overload";
  const known = raw.map((c) => c.value).filter((v): v is number => v !== null);
  const max = fixed ? OVERLOAD_MAX_PCT : known.length > 0 ? Math.max(...known) : null;
  const cells: Partial<Record<DepartmentId, XrayCell>> = {};
  const list: XrayCell[] = [];
  for (const c of raw) {
    const step = c.value === null ? null : fixed ? overloadStep(c.value) : relativeStep(c.value, max ?? 0);
    const cell = { ...c, step };
    cells[c.groupId] = cell;
    list.push(cell);
  }
  const total = totalOf(lens, list, signals[COMPANY], input);
  const assumed = list.some((c) => c.provenance === "assumed") || total.provenance === "assumed";
  return {
    lens, mode: input.feed.mode, unit: LENS_UNIT[lens], scale: { min: 0, max, fixed }, cells, order: [...input.groups], total,
    provenance: assumed ? "assumed" : provenanceOf(input.feed.mode, false),
    assumptions: input.feed.mode === "live" && assumed ? input.feed.assumptions : null,
    asOf: input.feed.asOf,
  };
}

/** Demo running cost of each department per month: Σ over its workers of their period cost turned monthly (R-14: self-hosted). */
export function demoTeamCostUsdPerMonth(workers: readonly Worker[]): Partial<Record<DepartmentId, number | null>> {
  const out: Partial<Record<DepartmentId, number | null>> = {};
  for (const w of workers) {
    if (w.department === null) continue;
    const k = costPerWorkerPerMonthUsd(workerEconomy(w, 0).totalCostUsd, periodDays(w.stats.period), 1);
    const prev = out[w.department];
    out[w.department] = k === null || prev === null ? null : (prev ?? 0) + k;
  }
  return out;
}

/** What `readXray` needs from the store (a structural subset of AppState). */
export interface XrayState {
  mode: WorkFeed["mode"];
  workers: Worker[];
  departments: readonly { id: DepartmentId }[];
  liveSummary: { costUsd: number; window: { from: string; to: string } } | null;
}

let costMemo: { workers: readonly Worker[]; cost: Partial<Record<DepartmentId, number | null>> } | null = null;

/**
 * The X-Ray of the store as it stands: `feed` is `selectFeed(state)`; "now" is the script's clock in Demo
 * (the feed's asOf, so the X-Ray, the answers and the proposals agree) and the wall clock in Live.
 */
export function readXray(s: XrayState, feed: WorkFeed, lens: XrayLens, wallNow: number): XrayView {
  const { signals, input } = contextOf(s, feed, wallNow);
  return xrayValues(lens, signals, input);
}

/** Every lens at once over one read of the signals (the department card shows all five). */
export function readXrayAll(s: XrayState, feed: WorkFeed, wallNow: number): Record<XrayLens, XrayView> {
  const { signals, input } = contextOf(s, feed, wallNow);
  return Object.fromEntries(XRAY_LENSES.map((l) => [l, xrayValues(l, signals, input)])) as Record<XrayLens, XrayView>;
}

let signalMemo: { asOf: number; workers: readonly Worker[]; signals: Record<string, GroupSignals> } | null = null;

/**
 * Demo: the numbers of one moment of the script's clock are one set. The office's background work goes on while that clock stands
 * (paused, held at a gate), and the numbers moved under an unchanged "Số liệu lúc" (review of the film: 49 to 47 at one stamp).
 */
function demoSignals(feed: WorkFeed, workers: readonly Worker[], now: number): Record<string, GroupSignals> {
  if (signalMemo?.asOf !== feed.asOf || signalMemo.workers !== workers) signalMemo = { asOf: feed.asOf, workers, signals: signalsOf(feed, workers, now) };
  return signalMemo.signals;
}

function contextOf(s: XrayState, feed: WorkFeed, wallNow: number): { signals: Record<string, GroupSignals>; input: XrayInput } {
  if (!costMemo || costMemo.workers !== s.workers) costMemo = { workers: s.workers, cost: demoTeamCostUsdPerMonth(s.workers) };
  const now = feed.mode === "demo" ? feed.asOf : wallNow;
  const live = feed.mode === "live";
  const summary = live && !feed.missing.has("summary") ? s.liveSummary : null;
  return {
    signals: live ? signalsOf(feed, s.workers, now) : demoSignals(feed, s.workers, now),
    input: { feed, groups: s.departments.map((d) => d.id), demoCostUsdPerMonth: costMemo.cost, companyCost: summary ? { usd: summary.costUsd, window: summary.window } : null, now },
  };
}
