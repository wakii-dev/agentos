// @vitest-environment node
import { describe, expect, it } from "vitest";
import type { Actor, DepartmentId, FeedField, WorkFeed, WorkItem, WorkStatus } from "@/domain/types";
import { DEMO_WORKERS } from "@/demo/workers";
import { DEMO_HUMANS } from "@/demo/humans";
import { DEMO_PODS } from "@/demo/pods";
import { demoFeedAt } from "@/demo/feed";
import { DEMO_MISSION_BY_ID } from "@/demo/missions";
import { projectMission } from "./projection";
import {
  BPM_MAX, BPM_MIN, IRREGULAR_PATTERN, MIN_HISTORY_MS, REST_BEAT_S, baselinePerHour, beatAt, beatPeriodS, beatPhase,
  departmentGroups, medianGapMs, podGroups, pulseFrameOf, pulseOf, type PulseInput,
} from "./pulse";

const MIN = 60_000;
const NOW = Date.parse("2026-11-06T14:00:00+07:00");

/** A healthy group with 40 min of history, 6 jobs a minute, one running; override per case. */
const input = (o: Partial<PulseInput> = {}): PulseInput => ({
  wip: 1, workRunning: 1, oldestRunningMs: 60 * MIN, queue: 0, capacity: 4, throughputPerHour: 360, lastCompletionAt: NOW - 10_000, failedInWindow: 0, errorRate: null,
  now: NOW, medianGapMs: 10_000, baselinePerHour: null, historyMs: 40 * MIN, connected: true, ...o,
});

describe("pulseOf: bpm, amplitude, status (spec R-23, table of cases)", () => {
  it.each([
    [0, 1, 48], [30, 1, 48 + 12 * 0.5], [360, 1, 120], [200, 1, 48 + 12 * (200 / 60)], [600, 1, BPM_MAX], [6000, 1, BPM_MAX], [0, 3, BPM_MIN],
  ])("μ %s/h with %s running beats at %s bpm", (mu, wip, bpm) => {
    expect(pulseOf(input({ throughputPerHour: mu, wip, workRunning: wip, lastCompletionAt: NOW })).bpm).toBeCloseTo(bpm, 9);
  });

  it("rests (bpm 0, one dim beat every 5 s) when nothing runs and nothing finished", () => {
    const p = pulseOf(input({ wip: 0, workRunning: 0, queue: 0, throughputPerHour: 0, lastCompletionAt: null }));
    expect(p).toMatchObject({ status: "resting", bpm: 0, perMinute: 0 });
    expect(beatPeriodS(0)).toBe(REST_BEAT_S);
  });

  it("is not at rest when a job finished in the window, even with nothing running now", () => {
    expect(pulseOf(input({ wip: 0, workRunning: 0, throughputPerHour: 12 })).status).toBe("healthy");
  });

  it.each([[0, 0, 0.3], [2, 0, 0.3 + 0.7 * 0.5], [4, 0, 1], [3, 5, 1], [0, 0, 0.3]])("amplitude for %s running and %s queued on 4 workers", (wip, queue, amp) => {
    expect(pulseOf(input({ wip, queue, throughputPerHour: 60 })).amplitude).toBeCloseTo(amp, 9);
  });

  it("capacity 0 does not divide by zero (max(1, capacity))", () => {
    expect(pulseOf(input({ capacity: 0, wip: 1 })).amplitude).toBe(1);
  });

  it("is healthy with a recent completion", () => {
    expect(pulseOf(input())).toMatchObject({ status: "healthy", rhythm: "regular", perMinute: 6 });
  });

  describe("stall: running work and no completion for max(3 × median gap, 5 min)", () => {
    it.each([
      [60_000, 4 * MIN + 59_000, "healthy"], [60_000, 5 * MIN + 1_000, "abnormal"],
      [3 * MIN, 8 * MIN, "healthy"], [3 * MIN, 9 * MIN + 1_000, "abnormal"],
      [null, 5 * MIN - 1, "healthy"], [null, 6 * MIN, "healthy"], [null, 3 * 3_600_000, "healthy"],
    ] as const)("median gap %s, last completion %s ms ago ⇒ %s", (gap, ago, status) => {
      expect(pulseOf(input({ medianGapMs: gap, lastCompletionAt: NOW - ago })).status).toBe(status);
    });
    it("a group whose cadence is not known (fewer than two completions held) cannot stall: a sparse flow is not an alarm", () => {
      expect(pulseOf(input({ lastCompletionAt: null, medianGapMs: null, throughputPerHour: 0 })).status).toBe("healthy");
      expect(pulseOf(input({ lastCompletionAt: null, medianGapMs: null, throughputPerHour: 0, wip: 0, workRunning: 0 })).status).toBe("resting");
    });
    it("work that started a moment ago has not stalled, however long since the last completion; one that says nothing of its start cannot be called stalled", () => {
      expect(pulseOf(input({ lastCompletionAt: NOW - 20 * MIN, oldestRunningMs: 30_000 })).status).toBe("healthy");
      expect(pulseOf(input({ lastCompletionAt: NOW - 20 * MIN, oldestRunningMs: 20 * MIN })).status).toBe("abnormal");
      expect(pulseOf(input({ lastCompletionAt: NOW - 20 * MIN, oldestRunningMs: null })).status).toBe("healthy");
    });
    it("background desk work keeps the beat going but is never a stall or a slowdown (it never finishes)", () => {
      const quiet = { wip: 3, workRunning: 0, lastCompletionAt: NOW - 40 * MIN, throughputPerHour: 1, baselinePerHour: 30 };
      expect(pulseOf(input(quiet))).toMatchObject({ status: "healthy", bpm: 48 + 12 / 60 });
    });
    it("an abnormal group beats irregularly", () => {
      expect(pulseOf(input({ lastCompletionAt: NOW - 20 * MIN })).rhythm).toBe("irregular");
    });
  });

  describe("errors: at least 3 failed and a rate of 0.2", () => {
    it.each([[2, 0.5, "healthy"], [3, 0.19, "healthy"], [3, 0.2, "abnormal"], [9, 0.9, "abnormal"]] as const)("%s failed at %s ⇒ %s", (failed, rate, status) => {
      expect(pulseOf(input({ failedInWindow: failed, errorRate: rate })).status).toBe(status);
    });
  });

  describe("slow: running, and below half the group's usual rate", () => {
    it.each([[10, "slow"], [14.9, "slow"], [15, "healthy"], [30, "healthy"]] as const)("μ %s/h against a usual 30/h ⇒ %s", (mu, status) => {
      expect(pulseOf(input({ throughputPerHour: mu, baselinePerHour: 30 })).status).toBe(status);
    });
    it("is not slow without a usual rate, or with nothing running", () => {
      expect(pulseOf(input({ throughputPerHour: 1, baselinePerHour: null })).status).toBe("healthy");
      expect(pulseOf(input({ throughputPerHour: 1, baselinePerHour: 30, wip: 0, workRunning: 0 })).status).toBe("healthy");
    });
    it("a stall or an error spike outranks slow", () => {
      expect(pulseOf(input({ throughputPerHour: 1, baselinePerHour: 30, lastCompletionAt: NOW - 30 * MIN })).status).toBe("abnormal");
    });
  });

  it("work waiting for an approver is a control step, never abnormal: a group with only waiting work is at rest", () => {
    // Waiting items are not `wip` (signals.ts), so there is nothing to stall.
    const p = pulseOf(input({ wip: 0, workRunning: 0, queue: 0, throughputPerHour: 0, lastCompletionAt: NOW - 3 * 3_600_000 }));
    expect(p.status).toBe("resting");
  });

  describe("unknown: never filled in by guessing", () => {
    it.each([
      ["29 min of history", { historyMs: MIN_HISTORY_MS - 1 }],
      ["no history at all", { historyMs: null }],
      ["the stream lost / runs not read", { connected: false }],
      ["no throughput", { throughputPerHour: null }],
    ] as const)("%s", (_name, o) => {
      expect(pulseOf(input(o))).toMatchObject({ status: "unknown", perMinute: null, bpm: 0 });
    });
    it("exactly 30 min of history is enough", () => {
      expect(pulseOf(input({ historyMs: MIN_HISTORY_MS })).status).toBe("healthy");
    });
  });
});

describe("the light's beat", () => {
  const regular = { bpm: 60, rhythm: "regular", amplitude: 1, status: "healthy" } as const;
  it("a regular rhythm beats once per period", () => {
    expect(beatPhase(regular, 0.5)).toMatchObject({ index: 0, sinceS: 0.5 });
    expect(beatPhase(regular, 3.25)).toMatchObject({ index: 3, periodS: 1 });
    expect(beatPhase(regular, 3.25).sinceS).toBeCloseTo(0.25, 9);
  });
  it("an irregular rhythm stretches and squeezes its beats ±25 % by a fixed pattern, with the same average rate", () => {
    const irr = { ...regular, rhythm: "irregular" } as const;
    expect(IRREGULAR_PATTERN.reduce((a, k) => a + k, 0)).toBeCloseTo(IRREGULAR_PATTERN.length, 9);
    expect(Math.max(...IRREGULAR_PATTERN)).toBeLessThanOrEqual(1.25);
    expect(Math.min(...IRREGULAR_PATTERN)).toBeGreaterThanOrEqual(0.75);
    const periods = [0.1, 1.2, 2.1, 3.5, 4.6].map((s) => beatPhase(irr, s).periodS);
    expect(new Set(periods).size).toBeGreaterThan(2);
    // five beats take five periods, whatever the pattern
    expect(beatPhase(irr, 5.01).index).toBe(5);
    expect(beatAt(irr, 1234.5)).toBe(beatAt(irr, 1234.5));
  });
  it("is dark while unknown, a quarter strength at rest, and scales with the amplitude", () => {
    expect(beatAt({ ...regular, status: "unknown" }, 0.05)).toBe(0);
    const full = beatAt(regular, 0.03);
    expect(full).toBeGreaterThan(0.3);
    expect(beatAt({ ...regular, amplitude: 0.5 }, 0.03)).toBeCloseTo(full * 0.5, 9);
    expect(beatAt({ ...regular, bpm: 0, status: "resting" }, 0.03)).toBeCloseTo(beatAt({ ...regular, bpm: 0 }, 0.03), 9);
    expect(beatAt({ ...regular, bpm: 0, status: "resting" }, 0.03)).toBeLessThan(0.3);
    for (let s = 0; s < 3; s += 0.013) { const v = beatAt(regular, s); expect(v).toBeGreaterThanOrEqual(0); expect(v).toBeLessThanOrEqual(1); }
  });
});

// ── From a feed ──────────────────────────────────────────────────────────────────────────────────

let n = 0;
function item(groupId: DepartmentId | null, status: WorkStatus, o: Partial<WorkItem> = {}): WorkItem {
  return { id: `i${n++}`, groupId, workerIds: [], status, createdAt: null, startedAt: null, finishedAt: null, waitingSince: null, ...o };
}
const done = (g: DepartmentId, agoMs: number, o: Partial<WorkItem> = {}) => item(g, "done", { createdAt: NOW - agoMs - 1000, finishedAt: NOW - agoMs, ...o });
const worker = (id: string, department: DepartmentId): Actor => ({ id, department, baseState: "IDLE" } as Actor);
const liveFeed = (items: WorkItem[], o: Partial<WorkFeed> = {}): WorkFeed => ({
  mode: "live", asOf: NOW, items, missing: new Set<FeedField>(["slaTargets", "delayRates", "teamCost", "setupCost", "waitData"]), historyFrom: null, assumptions: null, ...o,
});

describe("pulseFrameOf: Live groups are departments, the company is every item", () => {
  const roster = [worker("a", "finance"), worker("b", "finance"), worker("c", "hr")];
  it("a Live platform with less than 30 min of history is unknown, whatever it holds (no interpolation)", () => {
    const feed = liveFeed([done("finance", 2 * MIN), item("finance", "running", { createdAt: NOW - 10 * MIN })]);
    const f = pulseFrameOf(feed, roster, departmentGroups(roster), NOW);
    expect(f.company.status).toBe("unknown");
    expect(f.groups.finance.status).toBe("unknown");
    expect(f.groups.finance.perMinute).toBeNull();
  });
  it("an empty Live feed (the platform answered, nothing in it) is unknown too, and so is a lost stream", () => {
    expect(pulseFrameOf(liveFeed([]), roster, departmentGroups(roster), NOW).company.status).toBe("unknown");
    const old = [item("finance", "running", { createdAt: NOW - 2 * 3_600_000 }), done("finance", 20_000, { createdAt: NOW - 2 * 3_600_000 })];
    expect(pulseFrameOf(liveFeed(old), roster, departmentGroups(roster), NOW).groups.finance.status).toBe("healthy");
    const lost = liveFeed(old, { missing: new Set<FeedField>(["stream"]) });
    expect(pulseFrameOf(lost, roster, departmentGroups(roster), NOW).groups.finance.status).toBe("unknown");
    expect(pulseFrameOf({ ...liveFeed(old), missing: new Set<FeedField>(["runs"]) }, roster, departmentGroups(roster), NOW).company.status).toBe("unknown");
    expect(pulseFrameOf({ ...liveFeed(old), asOf: 0 }, roster, departmentGroups(roster), NOW).company.status).toBe("unknown");
  });
  it("with an hour of history: a department that finishes work beats, one with work stuck is abnormal, an idle one rests", () => {
    // HR finished two jobs 40 and 50 min ago (a 10 min cadence), has another running, and has been quiet for 40 min: stuck.
    const hr = [done("hr", 40 * MIN), done("hr", 50 * MIN), item("hr", "running", { createdAt: NOW - 45 * MIN, startedAt: NOW - 45 * MIN })];
    const fin = [done("finance", 1 * MIN), done("finance", 2 * MIN), done("finance", 3 * MIN), item("finance", "running", { createdAt: NOW - 3_000, startedAt: NOW - 3_000 })];
    const feed = liveFeed([...fin, ...hr], { historyFrom: NOW - 55 * MIN });
    const f = pulseFrameOf(feed, roster, departmentGroups(roster), NOW);
    expect(f.groups.finance.status).toBe("healthy");
    // the window is the 55 min the history covers, not an hour (signals.ts): 3 jobs in 55 min\n    expect(f.groups.finance.perMinute).toBeCloseTo(3 / (55 / 60) / 60, 9);
    expect(f.groups.hr.status).toBe("abnormal");
    expect(f.company.status).toBe("healthy"); // finished work recently across the company, and HR's lull is one group
    const idle = pulseFrameOf(liveFeed([], { historyFrom: NOW - 55 * MIN }), roster, departmentGroups(roster), NOW);
    expect(idle.company.status).toBe("resting");
    expect(idle.groups.finance).toMatchObject({ status: "resting", bpm: 0 });
  });
  it("waiting for an approver for hours never makes a department abnormal", () => {
    const feed = liveFeed([item("finance", "waiting_approval", { createdAt: NOW - 3 * 3_600_000, waitingSince: NOW - 3 * 3_600_000 })], { historyFrom: NOW - 55 * MIN });
    expect(pulseFrameOf(feed, roster, departmentGroups(roster), NOW).groups.finance.status).toBe("resting");
  });
});

describe("medianGapMs and baselinePerHour", () => {
  it("median gap of the completions inside the window; fewer than two ⇒ null; outside the window ignored", () => {
    const items = [done("finance", 1 * MIN), done("finance", 2 * MIN), done("finance", 5 * MIN), done("finance", 30 * MIN)];
    expect(medianGapMs(items, NOW, 10 * MIN)).toBe(2 * MIN); // gaps 3 min and 1 min ⇒ median 2 min
    expect(medianGapMs([items[0]], NOW, 10 * MIN)).toBeNull();
    expect(medianGapMs([], NOW, 10 * MIN)).toBeNull();
  });
  it("the usual rate is the median over the day's complete windows before the current one", () => {
    const W = 10 * MIN;
    const dayStart = Date.parse("2026-11-06T00:00:00+07:00");
    const from = NOW - 60 * MIN;
    // history from `from`: complete windows [from, from+W) … up to NOW − W. Put 1, 3, 5, 5, 7 completions in them.
    const counts = [1, 3, 5, 5, 7];
    const items = counts.flatMap((c, k) => Array.from({ length: c }, (_, j) => done("finance", NOW - (from + k * W + 1000 + j * 1000))));
    for (const it of items) expect(it.finishedAt).toBeGreaterThanOrEqual(from);
    expect(baselinePerHour(items, NOW, W, from)).toBeCloseTo(5 / (W / 3_600_000), 9);
    expect(dayStart).toBeLessThan(from);
    expect(baselinePerHour(items, NOW, W, NOW - 25 * MIN)).toBeNull(); // fewer than two complete windows
  });
});

describe("Demo: pods from the roster, the scripted day through the one signal layer", () => {
  const roster: readonly Actor[] = DEMO_WORKERS;
  const pods = podGroups(DEMO_PODS.map((p) => ({ leadId: p.headId, groupId: DEMO_HUMANS.find((h) => h.id === p.headId)!.department, members: DEMO_WORKERS.filter((w) => p.memberIds.includes(w.id)) })));
  const mission = DEMO_MISSION_BY_ID.m_today;
  const feedAt = (tMs: number) => demoFeedAt(projectMission(mission, [...DEMO_WORKERS, ...DEMO_HUMANS], tMs, { ambient: true }));

  it("one pulse per pod of the roster, plus the company", () => {
    const feed = feedAt(60_000);
    const f = pulseFrameOf(feed, roster, pods, feed.asOf);
    expect(Object.keys(f.groups).sort()).toEqual(DEMO_PODS.map((p) => p.headId).sort());
    expect(f.company.status).not.toBe("unknown");
  });
  it("the scripted office is not unknown, has a beat, and is never abnormal while it works", () => {
    for (const tMs of [0, 60_000, 200_000, 400_000, 600_000]) {
      const feed = feedAt(tMs);
      const f = pulseFrameOf(feed, roster, pods, feed.asOf);
      expect(f.company.status, `company at ${tMs}`).not.toBe("unknown");
      expect(f.company.bpm).toBeGreaterThanOrEqual(BPM_MIN);
      expect(f.company.perMinute).toBeGreaterThan(0);
      for (const [id, p] of Object.entries(f.groups)) expect(p.status, `${id} at ${tMs}`).not.toBe("unknown");
    }
  });
  it("no pod and not the company is abnormal anywhere in the five scripted missions (every 20 s): the script has no stall and no error spike", () => {
    const all = [...DEMO_WORKERS, ...DEMO_HUMANS];
    for (const m of Object.values(DEMO_MISSION_BY_ID)) {
      for (let t = 0; t < m.durationMs; t += 20_000) {
        const feed = demoFeedAt(projectMission(m, all, t, { ambient: true }));
        const f = pulseFrameOf(feed, roster, pods, feed.asOf);
        const bad = [["company", f.company], ...Object.entries(f.groups)].filter(([, p]) => (p as { status: string }).status === "abnormal" || (p as { status: string }).status === "unknown");
        expect(bad.map(([id]) => id), `${m.id} at ${t}`).toEqual([]);
      }
    }
  });
  it("is deterministic: the same moment gives the same frame", () => {
    const feed = feedAt(123_000);
    expect(pulseFrameOf(feed, roster, pods, feed.asOf)).toEqual(pulseFrameOf(feed, roster, pods, feed.asOf));
  });
  it("a pod counts only its own people's work in its department", () => {
    const feed = feedAt(60_000);
    const lead = DEMO_PODS[0];
    const g = pods.find((p) => p.id === lead.headId)!;
    for (const it of feed.items.filter((i) => g.has(i))) expect(it.workerIds.some((w) => lead.memberIds.includes(w))).toBe(true);
  });
});
