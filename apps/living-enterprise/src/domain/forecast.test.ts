// @vitest-environment node
/** Forecast formulas (spec R-25, R-26, R-27; §Design "src/domain/forecast.ts"): a table of cases per formula and branch. */
import { describe, expect, it } from "vitest";
import {
  backlogAfterDays, CAPACITY_MAX, CAPACITY_MIN, clampChange, clearTimeOf, costPerWorkerPerMonthUsd, DAYS_PER_MONTH,
  detectRisks, forecastTeam, okRuns, provenanceFor, ratePerWorkerPerHour, slaCheck, slaTargetsOf, throughputOf,
  vnDeadlineMs, WORK_HOURS_PER_DAY, WORK_HOURS_PER_MONTH, type ForecastBase, type RiskSignals, type SlaContext,
} from "./forecast";
import type { AssumptionSet } from "./types";

const H = 3_600_000;
const NOW = Date.UTC(2026, 10, 9, 6, 0); // 13:00 in Vietnam
/** n0 4 · c0 10/h · λ 60/h · B 200 · k $500/month · v $2 · q 0.1 · A 10/h (ceiling 100/h) · S $1,000. */
const BASE: ForecastBase = { mode: "demo", n0: 4, c0: 10, lambda: 60, B: 200, k: 500, v: 2, q: 0.1, A: 10, S: 1000 };
const D = 60 + 200 / 176;

describe("constants", () => {
  it("H = 176 h/month, h = 8 h/day, a month = 365.25 / 12 days, capacity 0.5–2", () => {
    expect([WORK_HOURS_PER_MONTH, WORK_HOURS_PER_DAY, DAYS_PER_MONTH, CAPACITY_MIN, CAPACITY_MAX]).toEqual([176, 8, 30.4375, 0.5, 2]);
  });
});

describe("X = min(n · c0 · m, q > 0 ? A / q : ∞)", () => {
  it.each([
    ["workers set it", 4, 10, 1, 0.1, 10, 40, false],
    ["the approval step sets it", 12, 10, 1, 0.1, 10, 100, true],
    ["capacity ×1.5", 4, 10, 1.5, 0.1, 10, 60, false],
    ["no approvals needed: no ceiling, A not needed", 20, 10, 1, 0, null, 200, false],
    ["no worker", 0, 10, 1, 0.1, 10, 0, false],
    ["c0 N/A", 4, null, 1, 0.1, 10, null, null],
    ["q N/A", 4, 10, 1, null, 10, null, null],
    ["q > 0 and A N/A", 4, 10, 1, 0.1, null, null, null],
    ["q out of 0..1", 4, 10, 1, 1.5, 10, null, null],
    ["A = 0: nothing gets approved", 4, 10, 1, 0.5, 0, 0, true],
  ] as const)("%s", (_, n, c0, m, q, A, x, bound) => {
    expect(throughputOf(n, c0, m, q, A)).toEqual({ x, approvalBound: bound });
  });
});

describe("T = X > λ ? B / (X − λ) : never", () => {
  it.each([
    ["clears", 80, 60, 200, 10, true],
    ["X = λ: never (denominator 0)", 60, 60, 200, null, false],
    ["X < λ: never (denominator < 0)", 40, 60, 200, null, false],
    ["no backlog and not growing: 0", 60, 60, 0, 0, true],
    ["no backlog but growing: never", 40, 60, 0, null, false],
    ["X N/A", null, 60, 200, null, null],
    ["λ N/A", 80, null, 200, null, null],
    ["B N/A", 80, 60, null, null, null],
  ] as const)("%s", (_, x, l, b, hours, clears) => {
    expect(clearTimeOf(x, l, b)).toEqual({ hours, clears });
  });
});

describe("limits of the change (R-25)", () => {
  it.each([
    ["inside", 4, { workers: 8, capacity: 1.5, budgetUsd: 5000 }, { workers: 8, capacity: 1.5, budgetUsd: 5000 }, false],
    ["at most 3 × n0", 4, { workers: 20, capacity: 1, budgetUsd: 0 }, { workers: 12, capacity: 1, budgetUsd: 0 }, true],
    ["n0 = 0 ⇒ at most 3", 0, { workers: 9, capacity: 1, budgetUsd: 0 }, { workers: 3, capacity: 1, budgetUsd: 0 }, true],
    ["capacity at most 2", 4, { workers: 4, capacity: 3, budgetUsd: 0 }, { workers: 4, capacity: 2, budgetUsd: 0 }, true],
    ["capacity at least 0.5", 4, { workers: 4, capacity: 0.1, budgetUsd: 0 }, { workers: 4, capacity: 0.5, budgetUsd: 0 }, true],
    ["no negative workers or budget", 4, { workers: -2, capacity: 1, budgetUsd: -5 }, { workers: 0, capacity: 1, budgetUsd: 0 }, true],
    ["whole workers", 4, { workers: 5.4, capacity: 1, budgetUsd: 0 }, { workers: 5, capacity: 1, budgetUsd: 0 }, true],
    ["not a number ⇒ the current team", 4, { workers: Number.NaN, capacity: Number.NaN, budgetUsd: Number.NaN }, { workers: 4, capacity: 1, budgetUsd: 0 }, true],
  ] as const)("%s", (_, n0, req, change, clamped) => {
    expect(clampChange(n0, req)).toEqual({ change, clamped });
  });
});

describe("forecastTeam (worked example of the handoff)", () => {
  const f = forecastTeam(BASE, { workers: 8, capacity: 1, budgetUsd: 5000 });
  it("current team: X0 40/h < λ 60/h ⇒ never clears; C0 = 4 × $500 = $2,000", () => {
    expect(f.now).toEqual({ workers: 4, capacity: 1, throughputPerHour: 40, approvalBound: false, costUsdPerMonth: 2000, clearHours: null, clears: false });
  });
  it("8 workers: X1 80/h ⇒ T1 = 200 / 20 = 10 h; C1 = $4,000 ≤ $5,000", () => {
    expect(f.next).toEqual({ workers: 8, capacity: 1, throughputPerHour: 80, approvalBound: false, costUsdPerMonth: 4000, clearHours: 10, clears: true });
    expect(f.overBudget).toBe(false);
  });
  it("D = λ + B / H; ΔV = (min(X1, D) − min(X0, D)) · H · v; ΔC = C1 − C0; payback = S · Δn / (ΔV − ΔC)", () => {
    expect(f.demandPerHour).toBeCloseTo(D, 10);
    expect(f.addedValueUsdPerMonth).toBeCloseTo((D - 40) * 176 * 2, 9); // $7,440
    expect(f.addedValueUsdPerMonth).toBeCloseTo(7440, 9);
    expect(f.addedCostUsdPerMonth).toBe(2000);
    expect(f.paybackMonths).toBeCloseTo((1000 * 4) / 5440, 10); // 0.735 months
    expect(f.paysBack).toBe(true);
    expect(f.clamped).toBe(false);
  });
  it("value counts only real demand: a team far above demand adds no value", () => {
    const g = forecastTeam({ ...BASE, lambda: 10, B: 0 }, { workers: 8, capacity: 1, budgetUsd: 5000 });
    expect(g.addedValueUsdPerMonth).toBe(0);
    expect(g.paysBack).toBe(false);
    expect(g.paybackMonths).toBeNull();
  });
  it("over budget ⇔ C1 > M", () => {
    expect(forecastTeam(BASE, { workers: 8, capacity: 2, budgetUsd: 5000 }).overBudget).toBe(true);
    expect(forecastTeam(BASE, { workers: 8, capacity: 1, budgetUsd: 4000 }).overBudget).toBe(false);
  });
  it("the approval step caps the bigger team", () => {
    const g = forecastTeam(BASE, { workers: 12, capacity: 1, budgetUsd: 1e6 });
    expect(g.next).toMatchObject({ throughputPerHour: 100, approvalBound: true });
  });
  it("never pays back ⇒ paysBack false, months null", () => {
    const g = forecastTeam({ ...BASE, v: 0.1 }, { workers: 8, capacity: 1, budgetUsd: 1e6 });
    expect([g.paysBack, g.paybackMonths]).toEqual([false, null]);
  });
  it("no added worker ⇒ no setup cost, so S is not needed; pays back at once", () => {
    const g = forecastTeam({ ...BASE, S: null }, { workers: 4, capacity: 1.5, budgetUsd: 1e6 });
    expect(g.addedCostUsdPerMonth).toBe(1000);
    expect([g.paysBack, g.paybackMonths]).toEqual([true, 0]);
  });
  it("S N/A with added workers ⇒ payback N/A", () => {
    const g = forecastTeam({ ...BASE, S: null }, { workers: 8, capacity: 1, budgetUsd: 1e6 });
    expect([g.paysBack, g.paybackMonths]).toEqual([null, null]);
  });
  it("Live with inputs missing: every dependent result N/A, cost still shown when k is known", () => {
    const g = forecastTeam({ ...BASE, mode: "live", c0: null, S: null }, { workers: 8, capacity: 1, budgetUsd: 5000 });
    expect(g.next).toMatchObject({ throughputPerHour: null, clearHours: null, clears: null, costUsdPerMonth: 4000 });
    expect([g.addedValueUsdPerMonth, g.paybackMonths, g.paysBack]).toEqual([null, null, null]);
    const noK = forecastTeam({ ...BASE, mode: "live", k: null }, { workers: 8, capacity: 1, budgetUsd: 5000 });
    expect([noK.next.costUsdPerMonth, noK.addedCostUsdPerMonth, noK.overBudget, noK.paybackMonths]).toEqual([null, null, null, null]);
    const noD = forecastTeam({ ...BASE, lambda: null }, { workers: 8, capacity: 1, budgetUsd: 5000 });
    expect([noD.demandPerHour, noD.addedValueUsdPerMonth]).toEqual([null, null]);
  });
  it("applies the limits and says so", () => {
    const g = forecastTeam(BASE, { workers: 50, capacity: 9, budgetUsd: 1 });
    expect(g.change).toEqual({ workers: 12, capacity: 2, budgetUsd: 1 });
    expect(g.clamped).toBe(true);
  });
});

describe("provenance of each result", () => {
  it("Demo ⇒ simulated everywhere", () => {
    expect(Object.values(forecastTeam(BASE, { workers: 8, capacity: 1, budgetUsd: 0 }).provenance)).toEqual(Array(5).fill("simulated"));
  });
  it("Live: a table input makes its results assumed; an estimate makes them estimated; assumed wins", () => {
    const g = forecastTeam({ ...BASE, mode: "live", assumed: ["S"], estimated: ["k"] }, { workers: 8, capacity: 1, budgetUsd: 0 });
    expect(g.provenance).toEqual({ throughput: "measured", cost: "estimated", clear: "measured", value: "measured", payback: "assumed" });
    expect(provenanceFor({ mode: "live" }, ["c0"])).toBe("measured");
  });
});

describe("backlog_f(d) = max(0, B − (X_f − λ) · h · d), d in 0..20 working days (R-26)", () => {
  it.each([
    ["shrinks", 80, 1, 40],
    ["floors at 0", 80, 2, 0],
    ["grows when X < λ", 40, 1, 360],
    ["d above 20 ⇒ 20", 40, 25, 200 + 20 * 8 * 20],
    ["d below 0 ⇒ 0", 80, -1, 200],
    ["X N/A", null, 1, null],
  ] as const)("%s", (_, x, d, want) => {
    expect(backlogAfterDays(BASE, { throughputPerHour: x }, d)).toBe(want);
  });
  it("B N/A ⇒ null", () => {
    expect(backlogAfterDays({ lambda: 60, B: null }, { throughputPerHour: 80 }, 1)).toBeNull();
  });
});

describe("inputs: c0, Σ ok runs, k", () => {
  it("c0 = ok tasks / (workers × days × 8 h)", () => {
    expect(ratePerWorkerPerHour(270, 2, 30)).toBeCloseTo(270 / 480, 12);
    expect(ratePerWorkerPerHour(null, 2, 30)).toBeNull();
    expect(ratePerWorkerPerHour(270, 0, 30)).toBeNull();
    expect(ratePerWorkerPerHour(270, 2, 0)).toBeNull();
  });
  it("Σ runs_30d × ok_rate over known rates; none known ⇒ null", () => {
    expect(okRuns([{ runs: 300, okRate: 0.9 }, { runs: 0, okRate: null }, { runs: 10, okRate: 1 }])).toBe(280);
    expect(okRuns([{ runs: 5, okRate: null }, { runs: null, okRate: 1 }])).toBeNull();
    expect(okRuns([])).toBeNull();
  });
  it("k = period cost / (days / 30.4375) / workers", () => {
    expect(costPerWorkerPerMonthUsd(1000, 30, 2)).toBeCloseTo(1000 / (30 / 30.4375) / 2, 10);
    expect(costPerWorkerPerMonthUsd(null, 30, 2)).toBeNull();
    expect(costPerWorkerPerMonthUsd(1000, 0, 2)).toBeNull();
    expect(costPerWorkerPerMonthUsd(1000, null, 2)).toBeNull();
    expect(costPerWorkerPerMonthUsd(1000, 30, 0)).toBeNull();
  });
});

// ── SLA risk (R-27) ──────────────────────────────────────────────────────────────────────────────

const sig = (p: Partial<RiskSignals> & { groupId: string }): RiskSignals => ({ wip: 0, queue: 0, waiting: 0, arrivalsPerHour: 0, capacity: 0, overload: 0, ...p });
/** Kế toán (finance): 2,000 invoices waiting, 100 arriving per hour, 4 workers of 60/h, deadline 17:30. */
const SIGNALS: Record<string, RiskSignals> = {
  finance: sig({ groupId: "finance", queue: 1990, waiting: 10, arrivalsPerHour: 100, capacity: 4, wip: 4, overload: 498.5 }),
  it_ops: sig({ groupId: "it_ops", capacity: 10, wip: 2, queue: 1, overload: 0.3 }),
  hr: sig({ groupId: "hr", capacity: 9, wip: 1, overload: 0.11 }),
};
const CTX: SlaContext = {
  mode: "demo",
  inputs: {
    finance: { c0: 60, q: 0.1, A: 60, skillTypes: ["document_extraction", "reconciliation"] },
    it_ops: { c0: 60, q: 0, A: null, skillTypes: ["reconciliation"] },
    hr: { c0: 60, q: 0, A: null, skillTypes: ["onboarding"] },
  },
};

describe("vnDeadlineMs and slaTargetsOf", () => {
  it("'17:30' Vietnam time on the day of now", () => {
    expect(vnDeadlineMs(NOW, "17:30")).toBe(Date.UTC(2026, 10, 9, 10, 30));
    expect(vnDeadlineMs(Date.UTC(2026, 10, 8, 18, 0), "08:00")).toBe(Date.UTC(2026, 10, 9, 1, 0)); // already the 9th in Vietnam
    expect(vnDeadlineMs(NOW, "25:00")).toBeNull();
  });
  it("Demo uses the scripted targets; Live only the table's, else none", () => {
    const set = { slaTarget: { finance: "17:30" } } as unknown as AssumptionSet;
    expect(slaTargetsOf({ mode: "demo", assumptions: set }, { hr: "16:00" })).toEqual({ hr: "16:00" });
    expect(slaTargetsOf({ mode: "live", assumptions: set }, { hr: "16:00" })).toEqual({ finance: "17:30" });
    expect(slaTargetsOf({ mode: "live", assumptions: null }, { hr: "16:00" })).toEqual({});
  });
});

describe("slaCheck / detectRisks (worked example of the handoff)", () => {
  it("Kế toán: T0 = 2000 / (240 − 100) = 14.29 h > L = 4.5 h ⇒ risk, 6 more workers, IT can lend 6", () => {
    const c = slaCheck("finance", SIGNALS, { finance: "17:30" }, NOW, CTX);
    expect(c.status).toBe("risk");
    if (c.status !== "risk") return;
    const e = c.evidence;
    expect(e).toMatchObject({ slaTarget: "17:30", backlog: 2000, arrivalsPerHour: 100, throughputPerHour: 240, breach: true, approvalBottleneck: false, provenance: "simulated" });
    expect(e.hoursLeft).toBe(4.5);
    expect(e.clearHours).toBeCloseTo(2000 / 140, 10);
    expect(e.breachAt).toBe(NOW + (2000 / 140) * H);
    expect(e.lateHours).toBeCloseTo(2000 / 140 - 4.5, 10);
    expect(e.requiredPerHour).toBeCloseTo(100 + 2000 / 4.5, 10); // μ* = 544.4/h
    expect(e.extraWorkers).toBe(6); // ceil((544.4 − 240) / 60) = ceil(5.07)
    expect(e.donor).toEqual({ groupId: "it_ops", workers: 6 }); // shares "reconciliation", overload 0.3, 7 idle
  });

  it("μ* > A / q ⇒ approval bottleneck (more workers do not help)", () => {
    const ctx: SlaContext = { ...CTX, inputs: { ...CTX.inputs, finance: { ...CTX.inputs.finance!, A: 30 } } };
    const c = slaCheck("finance", SIGNALS, { finance: "17:30" }, NOW, ctx);
    expect(c.status === "risk" && c.evidence.approvalBottleneck).toBe(true);
  });

  it("throughput ≤ arrivals ⇒ never clears ⇒ risk with no breach time", () => {
    const s = { ...SIGNALS, finance: { ...SIGNALS.finance, arrivalsPerHour: 240 } };
    const c = slaCheck("finance", s, { finance: "17:30" }, NOW, CTX);
    expect(c.status).toBe("risk");
    expect(c.status === "risk" && [c.evidence.clearHours, c.evidence.breachAt, c.evidence.lateHours]).toEqual([null, null, null]);
  });

  it("small backlog ⇒ ok", () => {
    const s = { ...SIGNALS, finance: { ...SIGNALS.finance, queue: 100, waiting: 0 } };
    const c = slaCheck("finance", s, { finance: "17:30" }, NOW, CTX);
    expect(c.status).toBe("ok");
    expect(c.status === "ok" && [c.evidence.breach, c.evidence.extraWorkers, c.evidence.donor]).toEqual([false, null, null]);
  });

  it("deadline passed: backlog left ⇒ risk with no required rate; nothing left ⇒ ok", () => {
    const late = slaCheck("finance", SIGNALS, { finance: "12:00" }, NOW, CTX);
    expect(late.status === "risk" && [late.evidence.hoursLeft, late.evidence.requiredPerHour, late.evidence.extraWorkers]).toEqual([-1, null, null]);
    const empty = { ...SIGNALS, finance: { ...SIGNALS.finance, queue: 0, waiting: 0 } };
    expect(slaCheck("finance", empty, { finance: "12:00" }, NOW, CTX).status).toBe("ok");
  });

  it("no donor when no other department shares a skill, or the only one is busy", () => {
    const ctx: SlaContext = { ...CTX, inputs: { finance: CTX.inputs.finance, hr: CTX.inputs.hr } };
    const c = slaCheck("finance", SIGNALS, { finance: "17:30" }, NOW, ctx);
    expect(c.status === "risk" && c.evidence.donor).toBeNull();
    const busy = { ...SIGNALS, it_ops: { ...SIGNALS.it_ops, overload: 0.5 } };
    const d = slaCheck("finance", busy, { finance: "17:30" }, NOW, CTX);
    expect(d.status === "risk" && d.evidence.donor).toBeNull();
  });

  it("no target ⇒ 'no-target' (Live: 'Chưa có mục tiêu SLA cho khối này'); an input missing ⇒ N/A", () => {
    expect(slaCheck("finance", SIGNALS, {}, NOW, CTX)).toEqual({ groupId: "finance", status: "no-target" });
    const noC0: SlaContext = { ...CTX, inputs: { ...CTX.inputs, finance: { ...CTX.inputs.finance!, c0: null } } };
    expect(slaCheck("finance", SIGNALS, { finance: "17:30" }, NOW, noC0)).toEqual({ groupId: "finance", status: "na", slaTarget: "17:30" });
    const noLambda = { ...SIGNALS, finance: { ...SIGNALS.finance, arrivalsPerHour: null } };
    expect(slaCheck("finance", noLambda, { finance: "17:30" }, NOW, CTX).status).toBe("na");
    expect(slaCheck("legal", SIGNALS, { legal: "17:30" }, NOW, CTX).status).toBe("na");
  });

  it("Live: a target from the table makes the evidence assumed", () => {
    const c = slaCheck("finance", SIGNALS, { finance: "17:30" }, NOW, { ...CTX, mode: "live" });
    expect(c.status === "risk" && c.evidence.provenance).toBe("assumed");
  });

  it("detectRisks: only departments at risk, most late first; Demo Kế toán ⇒ exactly one", () => {
    expect(detectRisks(SIGNALS, { finance: "17:30", it_ops: "17:30", hr: "17:30" }, NOW, CTX).map((e) => e.groupId)).toEqual(["finance"]);
    const two = { ...SIGNALS, hr: { ...SIGNALS.hr, queue: 900, arrivalsPerHour: 600 } }; // hr never clears
    expect(detectRisks(two, { finance: "17:30", hr: "17:30" }, NOW, CTX).map((e) => e.groupId)).toEqual(["hr", "finance"]);
    expect(detectRisks(SIGNALS, {}, NOW, CTX)).toEqual([]);
  });
});
