/**
 * The scripted day's queues (demo/backlog.ts, T-12): every number has a reason, derived numbers follow the
 * roster, the simulation conserves work, and the R-27 scenario holds: at 16:30 Accounting has exactly 2 000
 * invoices waiting and is the only department that cannot clear its queue before its SLA.
 */
import { describe, expect, it } from "vitest";
import { DEPARTMENT_IDS, WORK_STATUSES, type DepartmentId, type WorkItem } from "@/domain/types";
import { DEMO_WORKERS } from "./workers";
import { DEMO_HUMAN_BY_ID } from "./humans";
import { clockAt, MS_PER_HOUR, MS_PER_MINUTE } from "./clock";
import {
  batchSizeOf, DEMO_BACKLOG, DEMO_BACKLOG_BY_GROUP, DEMO_HISTORY_MS, DEMO_SETUP_COST_USD_PER_WORKER, flowItemsAt, flowStateAt,
  onlineWorkersOf, scriptedInputsOf, WORK_HOURS_PER_MONTH, type Scripted,
} from "./backlog";

const AT_1630 = clockAt("16:30");
const online = (g: DepartmentId) => DEMO_WORKERS.filter((w) => w.department === g && w.baseState !== "OFFLINE");
const itemsOf = (g: DepartmentId, clock: number) => flowItemsAt(clock).filter((i) => i.groupId === g && !i.id.includes(":wait:"));
const count = (items: WorkItem[], status: WorkItem["status"]) => items.filter((i) => i.status === status).length;
/** Sample clocks across the day, every 7 minutes from 07:30 to 19:30. */
const CLOCKS = Array.from({ length: 104 }, (_, i) => clockAt("07:30") + i * 7 * MS_PER_MINUTE);

describe("the flows", () => {
  it("are one per department with digital workers; the executive space has none (N/A there)", () => {
    const withWorkers = DEPARTMENT_IDS.filter((d) => online(d).length > 0);
    expect(DEMO_BACKLOG.map((f) => f.groupId).sort()).toEqual([...withWorkers].sort());
    expect(DEMO_BACKLOG_BY_GROUP.executive).toBeUndefined();
    expect(scriptedInputsOf("executive")).toBeNull();
  });

  it("give every number a reason line in both languages", () => {
    const scripted: Scripted<unknown>[] = [DEMO_SETUP_COST_USD_PER_WORKER];
    for (const f of DEMO_BACKLOG) {
      scripted.push(f.openQueue, f.arrivalsPerHour, f.perWorkerPerHour, f.approvalShare, f.approvalsPerHour, f.slaTarget, f.delayRatePerHourUsd, f.valuePerItemUsd);
      if (f.batch) scripted.push(f.batch.queueTarget);
      for (const w of f.stuck) expect(w.why.vi.length * w.why.en.length, f.groupId).toBeGreaterThan(0);
      expect(f.unit.vi.length * f.unit.en.length).toBeGreaterThan(0);
    }
    for (const x of scripted) {
      expect(x.why.vi.trim().length, JSON.stringify(x)).toBeGreaterThan(10);
      expect(x.why.en.trim().length, JSON.stringify(x)).toBeGreaterThan(10);
      expect(`${x.why.vi} ${x.why.en}`).not.toMatch(/agent|op-chain|archetype|trợ lý/i); // naming-ignore: the banned copy words this test asserts are absent
    }
  });

  it("keep money in USD, rates finite and non-negative, shares in 0..1, SLA targets as HH:mm", () => {
    for (const f of DEMO_BACKLOG) {
      for (const n of [f.openQueue.value, f.arrivalsPerHour.value, f.delayRatePerHourUsd.value, f.valuePerItemUsd.value ?? 0]) expect(Number.isFinite(n) && n >= 0, f.groupId).toBe(true);
      expect(f.perWorkerPerHour.value).toBeGreaterThan(0);
      expect(f.approvalsPerHour.value).toBeGreaterThan(0);
      expect(f.approvalShare.value).toBeGreaterThanOrEqual(0);
      expect(f.approvalShare.value).toBeLessThanOrEqual(1);
      if (f.slaTarget.value !== null) expect(f.slaTarget.value).toMatch(/^([01]\d|2[0-3]):[0-5]\d$/);
    }
  });

  it("name an approver of their own department, by role, and stuck waits on their own online workers", () => {
    for (const f of DEMO_BACKLOG) {
      const approver = DEMO_HUMAN_BY_ID[f.approverId];
      expect(approver, f.groupId).toBeDefined();
      expect(approver.department).toBe(f.groupId);
      for (const w of f.stuck) expect(online(f.groupId).map((x) => x.id)).toContain(w.workerId);
    }
  });

  it("derive λ, c0, q and v from the roster's October numbers where the queue is the department's own work", () => {
    for (const f of DEMO_BACKLOG.filter((x) => x.groupId !== "finance")) {
      const ws = online(f.groupId);
      const tasks = ws.reduce((a, w) => a + w.stats.tasksCompleted, 0);
      expect(f.arrivalsPerHour.value).toBeCloseTo(tasks / 176, 9);
      expect(f.perWorkerPerHour.value).toBeCloseTo(3_600_000 / (ws.reduce((a, w) => a + w.stats.avgExecutionMs, 0) / ws.length), 9);
      expect(f.approvalShare.value).toBeCloseTo(ws.reduce((a, w) => a + w.stats.approvalsRequested, 0) / tasks, 9);
      expect(f.valuePerItemUsd.value).toBeCloseTo(ws.reduce((a, w) => a + w.stats.businessValueUsd, 0) / tasks, 9);
    }
    expect(WORK_HOURS_PER_MONTH).toBe(176);
  });

  it("serve the forecast the same numbers through scriptedInputsOf, with the roster's capacity", () => {
    const f = DEMO_BACKLOG_BY_GROUP.finance!;
    expect(scriptedInputsOf("finance")).toEqual({
      perWorkerPerHour: 300, approvalShare: 0.01, approvalsPerHour: 30, slaTarget: "17:30", delayRatePerHourUsd: 2.5,
      valuePerItemUsd: f.valuePerItemUsd.value, setupCostUsdPerWorker: 1_200, workers: online("finance").length,
    });
    expect(onlineWorkersOf("hr").every((w) => w.baseState !== "OFFLINE")).toBe(true);
    expect(onlineWorkersOf("hr").length).toBe(DEMO_WORKERS.filter((w) => w.department === "hr").length - 1);
  });
});

describe("the R-27 scenario: Accounting, 2 000 invoices, close at 17:30", () => {
  const f = DEMO_BACKLOG_BY_GROUP.finance!;
  const n0 = online("finance").length;
  const X0 = n0 * f.perWorkerPerHour.value;
  const lambda = f.arrivalsPerHour.value;

  it("has exactly 2 000 invoices queued at 16:30, after the 15:45 batch (solved size)", () => {
    expect(flowStateAt("finance", AT_1630)!.queued).toBe(2_000);
    expect(count(itemsOf("finance", AT_1630), "queued")).toBe(2_000);
    expect(batchSizeOf("finance")).toBeGreaterThan(2_000);
    expect(flowStateAt("finance", clockAt("15:44"))!.queued).toBe(0);
    expect(f.batch).toMatchObject({ at: "15:45", queueAt: "16:30" });
  });

  it("cannot clear before 17:30: T0 = B / (X0 − λ) is longer than the time left, and the queue is still there at 17:30", () => {
    const B = 2_000;
    const T0 = B / (X0 - lambda);
    const left = (clockAt("17:30") - AT_1630) / MS_PER_HOUR;
    expect(T0).toBeGreaterThan(left);
    expect(flowStateAt("finance", clockAt("17:30"))!.queued).toBeGreaterThan(0);
    // The approvals keep up (A/q above the required μ*): adding digital workers is a real answer, not "blocked at approval".
    const muStar = lambda + B / left;
    expect(f.approvalsPerHour.value / f.approvalShare.value).toBeGreaterThan(muStar);
    expect(Math.ceil((muStar - X0) / f.perWorkerPerHour.value)).toBe(2);
  });

  it("is the only department at risk at 16:30: every other queue clears before its SLA", () => {
    for (const g of DEMO_BACKLOG.filter((x) => x.groupId !== "finance")) {
      const st = flowStateAt(g.groupId, AT_1630)!;
      const X = online(g.groupId).length * g.perWorkerPerHour.value;
      expect(X, g.groupId).toBeGreaterThan(g.arrivalsPerHour.value);
      const left = (clockAt(g.slaTarget.value!) - AT_1630) / MS_PER_HOUR;
      expect(st.queued / (X - g.arrivalsPerHour.value), g.groupId).toBeLessThan(left);
    }
  });

  it("processes at the capacity of its workers while the batch lasts: μ over 10 min ≈ X0", () => {
    const done = itemsOf("finance", AT_1630).filter((i) => i.status === "done" && i.finishedAt! > AT_1630 - 10 * MS_PER_MINUTE);
    expect(done.length).toBeGreaterThanOrEqual(Math.floor((X0 * 10) / 60) - n0);
    expect(done.length).toBeLessThanOrEqual(Math.ceil((X0 * 10) / 60) + n0);
    expect(count(itemsOf("finance", AT_1630), "running")).toBe(n0);
  });
});

describe("the simulation", () => {
  it("conserves work: every arrived item is queued, running, waiting or done, and none is lost", () => {
    for (const f of DEMO_BACKLOG) {
      let prevDone = 0;
      for (const c of CLOCKS) {
        const st = flowStateAt(f.groupId, c)!;
        for (const v of Object.values(st)) expect(v).toBeGreaterThanOrEqual(0);
        expect(st.running).toBeLessThanOrEqual(online(f.groupId).length);
        expect(st.done).toBeGreaterThanOrEqual(prevDone);
        prevDone = st.done;
        const items = itemsOf(f.groupId, c);
        expect(count(items, "queued"), `${f.groupId} ${c}`).toBe(st.queued);
        expect(count(items, "running")).toBe(st.running);
        expect(count(items, "waiting_approval")).toBe(st.waitingApproval);
      }
    }
  });

  it("holds the open queue before 08:00 and works nothing until the office opens", () => {
    for (const f of DEMO_BACKLOG) {
      expect(flowStateAt(f.groupId, clockAt("07:59"))).toEqual({ queued: f.openQueue.value, running: 0, waitingApproval: 0, done: 0 });
    }
  });

  it("is a pure function of the clock, and returns the same array while nothing changes", () => {
    const a = flowItemsAt(AT_1630);
    expect(flowItemsAt(AT_1630)).toEqual(a);
    const finance1 = itemsOf("finance", AT_1630 + 100);
    const finance2 = itemsOf("finance", AT_1630 + 200);
    expect(finance2).toEqual(finance1);
  });
});

describe("flowItemsAt", () => {
  it("emits valid, unique items on their own department and online workers", () => {
    for (const c of [clockAt("09:00"), AT_1630, clockAt("17:45")]) {
      const items = flowItemsAt(c);
      expect(new Set(items.map((i) => i.id)).size).toBe(items.length);
      for (const i of items) {
        expect(WORK_STATUSES).toContain(i.status);
        expect(online(i.groupId!).map((w) => w.id)).toEqual(expect.arrayContaining(i.workerIds));
        expect(i.ambient).toBeUndefined();
        expect(i.createdAt!).toBeLessThanOrEqual(c);
        if (i.startedAt !== null) expect(i.startedAt).toBeGreaterThanOrEqual(i.createdAt!);
      }
    }
  });

  it("keeps only the last 30 minutes of done work, and finished times are never in the future", () => {
    for (const c of CLOCKS) {
      for (const i of flowItemsAt(c).filter((x) => x.status === "done")) {
        expect(i.finishedAt!).toBeLessThanOrEqual(c);
        expect(i.finishedAt!).toBeGreaterThanOrEqual(c - DEMO_HISTORY_MS);
      }
    }
  });

  it("shows an approval wait as a control step: since processing ended, the approver by role, not a name", () => {
    const waits = CLOCKS.flatMap((c) => flowItemsAt(c).filter((i) => i.status === "waiting_approval").map((i) => ({ i, c })));
    expect(waits.length).toBeGreaterThan(10);
    for (const { i, c } of waits) {
      expect(i.waitingSince!).toBeLessThanOrEqual(c);
      const flow = DEMO_BACKLOG_BY_GROUP[i.groupId!]!;
      expect(i.approverId).toBe(flow.approverId);
      expect(i.approverRole).toEqual(DEMO_HUMAN_BY_ID[flow.approverId].role);
    }
  });

  it("holds the scripted waits for data and a login, then lets them go", () => {
    const legalData = (c: number) => flowItemsAt(c).filter((i) => i.groupId === "legal" && i.status === "waiting_data");
    expect(legalData(clockAt("09:39"))).toHaveLength(0);
    expect(legalData(AT_1630)).toHaveLength(2);
    expect(legalData(AT_1630).every((i) => i.waitingSince === clockAt("09:40") && i.workerIds[0] === "w_reviewer")).toBe(true);
    const login = (c: number) => flowItemsAt(c).filter((i) => i.id === "flow:it_ops:wait:0");
    expect(login(AT_1630)[0]).toMatchObject({ status: "waiting_login", waitingSince: clockAt("15:50") });
    expect(login(clockAt("17:00"))[0]).toMatchObject({ status: "done", finishedAt: clockAt("16:50") });
    expect(login(clockAt("17:30"))).toHaveLength(0);
    expect(flowItemsAt(AT_1630).filter((i) => i.groupId === "pharmacy" && i.status === "waiting_data")).toHaveLength(1);
  });
});
