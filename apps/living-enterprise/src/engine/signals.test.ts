// @vitest-environment node
/**
 * The signal layer (spec R-28, §Design "src/engine/signals.ts"): counts, window rates, error rate, capacity,
 * overload and waits, with every formula branch and every "N/A, never 0" rule as its own case.
 */
import { describe, expect, it } from "vitest";
import { FEED_FIELDS, type Actor, type FeedField, type WorkFeed, type WorkItem } from "@/domain/types";
import { COMPANY, SIGNAL_WINDOW_MS, signalsOf, waitsOf } from "./signals";
import { detectRisks, slaCheck, type SlaContext } from "@/domain/forecast";

/** Same shape as engine/feed.ts EMPTY_LIVE_FEED (not imported: that pulls in the store). */
const EMPTY_LIVE_FEED: WorkFeed = { mode: "live", asOf: 0, items: [], missing: new Set(FEED_FIELDS), historyFrom: null, assumptions: null };

const MIN = 60_000;
const NOW = Date.UTC(2026, 10, 9, 6, 0); // 13:00 in Vietnam

let seq = 0;
function item(p: Partial<WorkItem>): WorkItem {
  seq++;
  return {
    id: p.id ?? `i${String(seq).padStart(3, "0")}`, groupId: "finance", workerIds: [], status: "running",
    createdAt: null, startedAt: null, finishedAt: null, waitingSince: null, ...p,
  };
}
function feed(items: WorkItem[], p: Partial<WorkFeed> = {}): WorkFeed {
  return { mode: "demo", asOf: NOW, items, missing: new Set<FeedField>(), historyFrom: null, assumptions: null, ...p };
}
const worker = (id: string, department: Actor["department"], baseState: Actor["baseState"] = "IDLE"): Actor => ({ id, department, baseState });
const ROSTER: Actor[] = [worker("a", "finance"), worker("b", "finance"), worker("c", "finance", "OFFLINE"), worker("d", "hr")];

describe("signalsOf: empty and missing feeds are N/A, never 0", () => {
  it("Live before the first read: only the company row, every rate and the overload null, nobody busy", () => {
    const s = signalsOf(EMPTY_LIVE_FEED, [], NOW);
    expect(Object.keys(s)).toEqual([COMPANY]);
    expect(s[COMPANY]).toMatchObject({
      wip: 0, queue: 0, waiting: 0, waits: [], arrivalsPerHour: null, throughputPerHour: null,
      errorRate: null, lastCompletionAt: null, capacity: 0, overload: null,
    });
  });

  it("runs missing ⇒ rates, error rate and overload null even with workers", () => {
    const s = signalsOf(feed([], { mode: "live", missing: new Set(["runs"]) }), ROSTER, NOW);
    expect(s.finance).toMatchObject({ capacity: 2, arrivalsPerHour: null, throughputPerHour: null, errorRate: null, overload: null });
  });

  it("an empty Demo feed: rates are a true 0, overload 0, nobody waits (R-22 no motion without work)", () => {
    const s = signalsOf(feed([]), ROSTER, NOW);
    expect(s.finance).toMatchObject({ wip: 0, queue: 0, waits: [], arrivalsPerHour: 0, throughputPerHour: 0, errorRate: null, overload: 0 });
  });

  it("items of a group with no timestamp at all ⇒ that rate is null; partly known ⇒ the unknown ones are left out", () => {
    const none = signalsOf(feed([item({ status: "done" }), item({ status: "queued" })]), [], NOW).finance;
    expect(none.arrivalsPerHour).toBeNull();
    expect(none.throughputPerHour).toBeNull();
    const some = signalsOf(feed([item({ createdAt: NOW - MIN }), item({})]), [], NOW).finance;
    expect(some.arrivalsPerHour).toBe(6); // 1 in 10 min
  });
});

describe("signalsOf: counts, window W and rates", () => {
  it("wip = running, queue = queued, waiting = waiting_* (not in wip)", () => {
    const s = signalsOf(feed([
      item({ status: "running" }), item({ status: "running" }), item({ status: "queued" }),
      item({ status: "waiting_approval", waitingSince: NOW - 5 * MIN }), item({ status: "waiting_login", waitingSince: NOW }),
    ]), ROSTER, NOW).finance;
    expect([s.wip, s.queue, s.waiting]).toEqual([2, 1, 2]);
  });

  it("λ and μ count (now − W, now]: the start is excluded, now is included; Demo W = 10 min", () => {
    expect(SIGNAL_WINDOW_MS).toEqual({ live: 3_600_000, demo: 600_000 });
    const s = signalsOf(feed([
      item({ status: "done", createdAt: NOW - 10 * MIN, finishedAt: NOW }),
      item({ status: "done", createdAt: NOW - 5 * MIN, finishedAt: NOW - 10 * MIN }),
      item({ status: "running", createdAt: NOW }),
      item({ status: "queued", createdAt: NOW + MIN }),
    ]), [], NOW).finance;
    expect(s.arrivalsPerHour).toBe(12); // 2 in 10 min
    expect(s.throughputPerHour).toBe(6); // 1 in 10 min
  });

  it("Live W = 60 min", () => {
    const items = [0, 20, 40, 59].map((m) => item({ status: "done", createdAt: NOW - m * MIN, finishedAt: NOW - m * MIN }));
    const s = signalsOf(feed([...items, item({ status: "done", createdAt: NOW - 61 * MIN, finishedAt: NOW - 61 * MIN })], { mode: "live" }), [], NOW).finance;
    expect(s.arrivalsPerHour).toBe(4);
    expect(s.throughputPerHour).toBe(4);
  });

  it("a history read shorter than W shortens the window to what was read", () => {
    const items = [5, 10, 25].map((m) => item({ createdAt: NOW - m * MIN }));
    const s = signalsOf(feed(items, { mode: "live", historyFrom: NOW - 30 * MIN }), [], NOW).finance;
    expect(s.arrivalsPerHour).toBe(6); // 3 in 30 min, not 3 in 60 min
    const none = signalsOf(feed(items, { mode: "live", historyFrom: NOW }), [], NOW).finance;
    expect(none.arrivalsPerHour).toBeNull();
    expect(none.throughputPerHour).toBeNull();
  });

  it("errorRate = failed / (done + failed) in W; outside W not counted; denominator 0 ⇒ null", () => {
    const s = signalsOf(feed([
      ...[1, 2, 3].map((m) => item({ status: "done", finishedAt: NOW - m * MIN })),
      item({ status: "failed", finishedAt: NOW - 4 * MIN }),
      item({ status: "failed", finishedAt: NOW - 30 * MIN }),
    ]), [], NOW).finance;
    expect([s.okInWindow, s.failedInWindow, s.errorRate]).toEqual([3, 1, 0.25]);
    expect(signalsOf(feed([item({ status: "failed", finishedAt: NOW - 30 * MIN })]), [], NOW).finance.errorRate).toBeNull();
  });

  it("lastCompletionAt = newest done finishedAt at or before now, any age; failed and future ones ignored", () => {
    const s = signalsOf(feed([
      item({ status: "done", finishedAt: NOW - 90 * MIN }), item({ status: "done", finishedAt: NOW - 70 * MIN }),
      item({ status: "failed", finishedAt: NOW - MIN }), item({ status: "done", finishedAt: NOW + MIN }),
    ]), [], NOW).finance;
    expect(s.lastCompletionAt).toBe(NOW - 70 * MIN);
  });

  it("capacity = workers not OFFLINE; overload = (wip + queue) / capacity; capacity 0 ⇒ null", () => {
    const s = signalsOf(feed([item({ status: "running" }), item({ status: "queued" }), item({ status: "queued" }), item({ groupId: "legal" })]), ROSTER, NOW);
    expect(s.finance.capacity).toBe(2);
    expect(s.finance.overload).toBe(1.5);
    expect(s.legal).toMatchObject({ capacity: 0, overload: null, wip: 1 });
    expect(s.hr).toMatchObject({ capacity: 1, overload: 0 });
  });

  it("background work counts in wip and the rates, never in waiting or waits", () => {
    const s = signalsOf(feed([
      item({ ambient: true, createdAt: NOW - MIN }),
      item({ ambient: true, status: "waiting_approval", waitingSince: NOW - MIN }),
    ]), [], NOW).finance;
    expect([s.wip, s.waiting, s.waits.length, s.arrivalsPerHour]).toEqual([1, 0, 0, 6]);
  });

  it("background work stays out of the department's own arrivals (what the SLA check reads)", () => {
    const s = signalsOf(feed([
      item({ ambient: true, createdAt: NOW - MIN }),
      item({ ambient: true, createdAt: NOW - 2 * MIN }),
      item({ status: "queued", createdAt: NOW - 3 * MIN }),
    ]), [], NOW).finance;
    expect([s.arrivalsPerHour, s.workArrivalsPerHour]).toEqual([18, 6]);
  });

  it("background arrivals alone never raise an SLA risk, however many (R-27)", () => {
    // Approval-bound department: X0 = min(2 × 60, A/q = 12 / 0.9) = 13.3 /h. 20 background arrivals in 10 min
    // (120 /h) would make "never clears" if they counted; the one queued item of its own clears in minutes.
    const items = [item({ status: "queued", createdAt: NOW - 30 * MIN }), ...Array.from({ length: 20 }, (_, i) => item({ ambient: true, createdAt: NOW - i * 20_000 }))];
    const roster = [worker("a", "finance"), worker("b", "finance")];
    const ctx: SlaContext = { mode: "demo", inputs: { finance: { c0: 60, q: 0.9, A: 12, skillTypes: [] } } };
    const s = signalsOf(feed(items), roster, NOW);
    expect(s.finance.arrivalsPerHour).toBeGreaterThan(100);
    expect(detectRisks(s, { finance: "17:30" }, NOW, ctx)).toEqual([]);
    expect(slaCheck("finance", s, { finance: "17:30" }, NOW, ctx)).toMatchObject({ status: "ok", evidence: { arrivalsPerHour: 0, backlog: 1 } });
  });
});

describe("signalsOf: groups", () => {
  it("one row per department with a worker or an item, plus the company with everything", () => {
    const s = signalsOf(feed([item({ groupId: "legal" }), item({ groupId: null, status: "queued" })]), ROSTER, NOW);
    expect(Object.keys(s).sort()).toEqual([COMPANY, "finance", "hr", "legal"].sort());
    expect(s[COMPANY]).toMatchObject({ wip: 1, queue: 1, capacity: 3 });
  });

  it("pure: same input, same output; the feed is not changed", () => {
    const f = feed([item({ status: "waiting_approval", waitingSince: NOW - MIN, createdAt: NOW - 2 * MIN })]);
    const before = JSON.stringify(f.items);
    expect(signalsOf(f, ROSTER, NOW)).toEqual(signalsOf(f, ROSTER, NOW));
    expect(JSON.stringify(f.items)).toBe(before);
  });
});

describe("waitsOf (R-21)", () => {
  it("lists every wait with its kind, start and length, longest first, ties by id", () => {
    const f = feed([
      item({ id: "b", status: "waiting_approval", waitingSince: NOW - 10 * MIN }),
      item({ id: "a", status: "waiting_approval", waitingSince: NOW - 10 * MIN }),
      item({ id: "c", status: "waiting_data", waitingSince: NOW - 30 * MIN }),
      item({ id: "d", status: "waiting_login", waitingSince: NOW - MIN }),
      item({ id: "e", status: "running", waitingSince: NOW - 99 * MIN }),
    ]);
    expect(waitsOf(f, NOW)).toEqual([
      { itemId: "c", kind: "data", since: NOW - 30 * MIN, waitMs: 30 * MIN },
      { itemId: "a", kind: "approval", since: NOW - 10 * MIN, waitMs: 10 * MIN },
      { itemId: "b", kind: "approval", since: NOW - 10 * MIN, waitMs: 10 * MIN },
      { itemId: "d", kind: "login", since: NOW - MIN, waitMs: MIN },
    ]);
  });

  it("an unknown start is left out (N/A); a start after now waits 0", () => {
    const f = feed([item({ status: "waiting_approval" }), item({ id: "z", status: "waiting_login", waitingSince: NOW + MIN })]);
    expect(waitsOf(f, NOW)).toEqual([{ itemId: "z", kind: "login", since: NOW + MIN, waitMs: 0 }]);
  });

  it("Live: a kind whose source is missing is not listed (no 'waiting for data' on the platform; approvals not read)", () => {
    const items = [item({ status: "waiting_data", waitingSince: NOW - MIN }), item({ status: "waiting_approval", waitingSince: NOW - MIN })];
    expect(waitsOf(feed(items, { missing: new Set(["waitData"]) }), NOW).map((w) => w.kind)).toEqual(["approval"]);
    expect(waitsOf(feed(items, { missing: new Set(["approvals"]) }), NOW).map((w) => w.kind)).toEqual(["data"]);
    expect(waitsOf(feed(items, { missing: new Set(FEED_FIELDS) }), NOW)).toEqual([]);
  });
});
