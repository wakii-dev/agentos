// @vitest-environment node
/**
 * Enterprise X-Ray values (spec R-24, R-21): the five lenses, their scales and units, N/A (never 0), the
 * bottleneck's cost of waiting, and the Demo hero scenario read through the one signal layer.
 */
import { describe, expect, it } from "vitest";
import { FEED_FIELDS, XRAY_LENSES, type Actor, type AssumptionSet, type DepartmentId, type FeedField, type WorkFeed, type WorkItem } from "@/domain/types";
import { groupDelayUsd, MS_PER_HOUR } from "@/domain/delay";
import { projectMission } from "@/engine/projection";
import { demoFeedAt } from "@/demo/feed";
import { DEMO_MISSION_BY_ID } from "@/demo/missions";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEPARTMENTS } from "@/demo/departments";
import { scriptedInputsOf } from "@/demo/backlog";
import { COMPANY, signalsOf } from "./signals";
import { demoTeamCostUsdPerMonth, LENS_UNIT, overloadStep, readXray, xrayValues, type XrayInput } from "./xray";

const MIN = 60_000;
const RATE = scriptedInputsOf("finance")!.delayRatePerHourUsd!;
const NOW = Date.UTC(2026, 10, 9, 6, 0);
let seq = 0;
const item = (p: Partial<WorkItem>): WorkItem => ({
  id: p.id ?? `i${String(++seq).padStart(3, "0")}`, groupId: "finance", workerIds: [], status: "running",
  createdAt: null, startedAt: null, finishedAt: null, waitingSince: null, ...p,
});
const feedOf = (items: WorkItem[], p: Partial<WorkFeed> = {}): WorkFeed => ({ mode: "demo", asOf: NOW, items, missing: new Set<FeedField>(), historyFrom: null, assumptions: null, ...p });
const worker = (id: string, department: DepartmentId): Actor => ({ id, department, baseState: "IDLE" });
const ROSTER: Actor[] = [worker("a", "finance"), worker("b", "finance"), worker("c", "hr"), worker("d", "it_ops"), worker("e", "it_ops")];
const GROUPS: DepartmentId[] = ["finance", "hr", "it_ops", "executive"];
const input = (feed: WorkFeed, p: Partial<XrayInput> = {}): XrayInput => ({ feed, groups: GROUPS, demoCostUsdPerMonth: {}, companyCost: null, now: NOW, ...p });
const view = (lens: Parameters<typeof xrayValues>[0], feed: WorkFeed, p: Partial<XrayInput> = {}) => xrayValues(lens, signalsOf(feed, ROSTER, NOW), input(feed, p));

const set = (p: Partial<AssumptionSet> = {}): AssumptionSet => ({
  version: 3, savedAt: "2026-11-08", enteredByRole: "Kế toán trưởng", slaTarget: {}, delayRatePerHourUsd: {}, teamCostUsdPerMonth: {}, setupCostUsdPerWorker: null, ...p,
});

// Finance: 3 running, 2 queued, 1 waiting 2 h for approval; HR: 1 running; IT: nothing.
const BUSY = feedOf([
  item({}), item({}), item({}), item({ status: "queued" }), item({ status: "queued" }),
  item({ status: "waiting_approval", waitingSince: NOW - 120 * MIN }),
  item({ groupId: "hr" }),
]);

describe("xrayValues: one value per department, its step and unit, for every lens", () => {
  it("gives every lens a unit and a cell per department drawn, in the order given", () => {
    for (const lens of XRAY_LENSES) {
      const v = view(lens, BUSY);
      expect(v.unit).toBe(LENS_UNIT[lens]);
      expect(v.order).toEqual(GROUPS);
      expect(Object.keys(v.cells).sort()).toEqual([...GROUPS].sort());
    }
  });

  it("Đang làm: wip per department, relative scale 0 → max; the busiest is the top step", () => {
    const v = view("wip", BUSY);
    expect([v.cells.finance?.value, v.cells.hr?.value, v.cells.it_ops?.value]).toEqual([3, 1, 0]);
    expect(v.scale).toEqual({ min: 0, max: 3, fixed: false });
    expect([v.cells.finance?.step, v.cells.hr?.step, v.cells.it_ops?.step]).toEqual([4, 1, 0]);
    expect(v.total.value).toBe(signalsOf(BUSY, ROSTER, NOW)[COMPANY].wip);
  });

  it("Tồn đọng: queue + waiting", () => {
    expect(view("backlog", BUSY).cells.finance?.value).toBe(3);
  });

  it("Quá tải: (wip + queue) / capacity on a fixed 0–150 % scale, ≥ 100 % is the top step and reads over", () => {
    const v = view("overload", BUSY);
    expect(v.scale).toEqual({ min: 0, max: 150, fixed: true });
    expect(v.cells.finance).toMatchObject({ value: 250, step: 4, over: true });
    expect(v.cells.hr).toMatchObject({ value: 100, step: 4, over: true });
    expect(v.cells.it_ops).toMatchObject({ value: 0, step: 0, over: false });
    expect([0, 24.9, 25, 74.9, 99.9, 100, 150].map(overloadStep)).toEqual([0, 0, 1, 2, 3, 4, 4]);
  });

  it("a department with no signal row (no digital worker, no item) is N/A: no value, no step", () => {
    for (const lens of XRAY_LENSES) expect(view(lens, BUSY).cells.executive).toMatchObject({ value: null, step: null });
  });

  it("no department has a value ⇒ the scale has no max", () => {
    expect(view("wip", feedOf([], { mode: "live", missing: new Set(FEED_FIELDS) })).scale.max).toBeNull();
  });
});

describe("Điểm nghẽn (R-21): hours waited, the cost of waiting, control steps", () => {
  it("sums the hours waited and prices them with the Demo script's rate through groupDelayUsd", () => {
    const v = view("bottleneck", BUSY);
    const f = v.cells.finance!;
    expect(f.value).toBeCloseTo(2, 10);
    expect(f.waits.map((w) => w.kind)).toEqual(["approval"]);
    expect(f.delay).toEqual(groupDelayUsd([2], RATE));
    expect(f.provenance).toBe("simulated");
    expect(v.cells.hr).toMatchObject({ value: 0, step: 0 });
    expect(f.step).toBe(4);
  });

  it("a waiting item with no known start counts as N/A in the cost (≥), never as 0 hours of cost", () => {
    const v = view("bottleneck", feedOf([item({ status: "waiting_approval", waitingSince: NOW - 60 * MIN }), item({ status: "waiting_approval" })]));
    expect(v.cells.finance?.delay).toEqual(groupDelayUsd([1, null], RATE));
    expect(v.cells.finance?.delay?.atLeast).toBe(true);
  });

  it("Live: no table ⇒ cost N/A; a table rate ⇒ the number, provenance assumed, with the table version", () => {
    const live = feedOf(BUSY.items, { mode: "live", missing: new Set<FeedField>(["delayRates", "slaTargets", "teamCost", "setupCost", "waitData"]) });
    expect(view("bottleneck", live).cells.finance?.delay?.usd).toBeNull();
    // The company total too: a department with nothing waiting ($0) never makes an unpriced wait read "$0".
    expect(view("bottleneck", live).total.delay?.usd).toBeNull();
    const table = set({ delayRatePerHourUsd: { finance: 42.5 } });
    const v = view("bottleneck", { ...live, assumptions: table });
    expect(v.cells.finance?.delay?.usd).toBeCloseTo(85, 10);
    expect(v.cells.finance?.provenance).toBe("assumed");
    expect(v.provenance).toBe("assumed");
    expect(v.assumptions).toBe(table);
  });

  it("Live without /approvals ⇒ N/A (the waits are not known), not 0 hours", () => {
    const v = view("bottleneck", feedOf(BUSY.items, { mode: "live", missing: new Set<FeedField>(["approvals"]) }));
    expect(v.cells.finance).toMatchObject({ value: null, step: null });
    expect(v.total.value).toBeNull();
  });

  it("totals the company's hours and cost of waiting", () => {
    const v = view("bottleneck", BUSY);
    expect(v.total.value).toBeCloseTo(2, 10);
    expect(v.total.delay?.usd).toBeCloseTo(2 * RATE, 10);
  });
});

describe("Chi phí vận hành: Demo from the roster, Live only from the table, company total from the summary", () => {
  it("Demo: the department's monthly cost as given; total = Σ when every department is known", () => {
    const v = view("cost", BUSY, { groups: ["finance", "hr"], demoCostUsdPerMonth: { finance: 900, hr: 300 } });
    expect(v.cells.finance).toMatchObject({ value: 900, step: 4 });
    expect(v.cells.hr).toMatchObject({ value: 300, step: 1 });
    expect(v.total.value).toBe(1200);
  });

  it("Demo cost per department = Σ of each worker's period cost turned monthly", () => {
    const cost = demoTeamCostUsdPerMonth(DEMO_WORKERS);
    const fin = DEMO_WORKERS.filter((w) => w.department === "finance");
    expect(fin.length).toBeGreaterThan(0);
    expect(cost.finance).toBeGreaterThan(0);
    expect(cost.executive).toBeUndefined();
  });

  it("Live: N/A per department without a table cell; the cell ⇒ assumed; the company total is the measured summary", () => {
    const live = feedOf([], { mode: "live", missing: new Set<FeedField>(["teamCost"]) });
    const none = view("cost", live);
    expect(none.cells.finance).toMatchObject({ value: null, step: null });
    expect(none.total.value).toBeNull();
    const withSummary = view("cost", { ...live, assumptions: set({ teamCostUsdPerMonth: { finance: 1500 } }) }, { companyCost: { usd: 321, window: { from: "2026-10-09", to: "2026-11-08" } } });
    expect(withSummary.cells.finance).toMatchObject({ value: 1500, provenance: "assumed", step: 4 });
    expect(withSummary.cells.hr?.value).toBeNull();
    expect(withSummary.total).toMatchObject({ value: 321, provenance: "measured", window: { from: "2026-10-09", to: "2026-11-08" } });
  });
});

describe("Live: N/A when the platform was not read", () => {
  it("runs missing ⇒ every lens N/A in every department", () => {
    const live = feedOf(BUSY.items, { mode: "live", missing: new Set<FeedField>(["runs"]) });
    for (const lens of XRAY_LENSES.filter((l) => l !== "cost")) {
      const v = view(lens, live);
      for (const g of GROUPS) expect(v.cells[g]).toMatchObject({ value: null, step: null });
      expect(v.total.value).toBeNull();
    }
  });

  it("is pure: the same input gives the same view", () => {
    expect(view("bottleneck", BUSY)).toEqual(view("bottleneck", BUSY));
  });
});

describe("Demo hero mission m_today: one number everywhere", () => {
  const actors = [...DEMO_WORKERS, ...DEMO_HUMANS];
  const state = { mode: "demo" as const, workers: DEMO_WORKERS, departments: DEPARTMENTS, liveSummary: null };
  it("Finance's backlog is the signal layer's queue + waiting (the 2 000 invoices) and the top step", () => {
    const feed = demoFeedAt(projectMission(DEMO_MISSION_BY_ID.m_today, actors, 0, { ambient: true }));
    const v = readXray(state, feed, "backlog", 0);
    const s = signalsOf(feed, DEMO_WORKERS, feed.asOf).finance;
    expect(v.cells.finance?.value).toBe(s.queue + s.waiting);
    expect(v.cells.finance?.value).toBeGreaterThanOrEqual(2_000);
    expect(v.cells.finance?.step).toBe(4);
    expect(v.cells.finance?.unit).not.toBeNull();
    expect(v.asOf).toBe(feed.asOf);
  });

  it("the bottleneck hours equal the waits the signal layer lists", () => {
    const feed = demoFeedAt(projectMission(DEMO_MISSION_BY_ID.m_today, actors, 300_000, { ambient: true }));
    const v = readXray(state, feed, "bottleneck", 0);
    const sig = signalsOf(feed, DEMO_WORKERS, feed.asOf);
    for (const g of v.order) {
      const s = sig[g];
      if (!s) continue;
      expect(v.cells[g]?.value).toBeCloseTo(s.waits.reduce((a, w) => a + w.waitMs, 0) / MS_PER_HOUR, 9);
    }
  });
});
