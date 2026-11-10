/**
 * "Một ngày trong 60 giây" (engine/dayReplay.ts, spec R-20): the 60 s schedule, the clock, the counters and
 * what the office shows, for the scripted day and for Live.
 */
import { describe, expect, it } from "vitest";
import type { WorkFeed, WorkItem } from "@/domain/types";
import { FEED_FIELDS } from "@/domain/types";
import { vnDayStartMs } from "@/domain/economics";
import { DEMO_DAY } from "@/demo/day";
import { DEMO_MISSION_BY_ID } from "@/demo/missions";
import {
  DAY_INTRO_MS, DAY_REPLAY_MS, LIVE_WINDOW_MS, MOMENT_MS, activeReplayHour, busiestWindows, counterClock, countersAt,
  daySchedule, demoReplayDay, lastPlayableMs, liveReplayDay, officeAt, replayAt, setActiveReplay,
  type ReplayDay, type ReplayMoment,
} from "./dayReplay";

const H = 3_600_000;
const demo = demoReplayDay(DEMO_DAY);
const schedule = daySchedule(demo);
const lastPlayable = (id: string) => lastPlayableMs(DEMO_MISSION_BY_ID[id]);
const samples = (step = 50) => Array.from({ length: DAY_REPLAY_MS / step + 1 }, (_, i) => replayAt(schedule, i * step));

/** A day with given moments, for the schedule's properties. */
function dayWith(moments: { at: number; spanMs: number }[], startMs = 0, endMs = 10 * H): ReplayDay {
  return {
    mode: "demo", date: "2026-11-06", startMs, endMs,
    moments: moments.map((m, i): ReplayMoment => ({ id: `m${i}`, ...m, focus: { kind: "overview" }, highlight: false, label: { kind: "busy", done: 1, groupId: null }, missionId: null, tMs: null })),
    totals: { kind: "curve", daily: { tasks: 100, hours: 10 }, ratePerHourUsd: 20 },
  };
}

/** Deterministic pseudo-random numbers (LCG) for the property checks. */
function rng(seed: number): () => number {
  let s = seed >>> 0;
  return () => { s = (s * 1_664_525 + 1_013_904_223) >>> 0; return s / 2 ** 32; };
}

function expectWellFormed(s: ReturnType<typeof daySchedule>): void {
  expect(s.totalMs).toBe(DAY_REPLAY_MS);
  expect(s.segments[0]).toMatchObject({ kind: "intro", from: 0, to: DAY_INTRO_MS, clockFrom: s.day.startMs, clockTo: s.day.startMs });
  for (let i = 1; i < s.segments.length; i++) {
    const [a, b] = [s.segments[i - 1], s.segments[i]];
    expect(b.from).toBe(a.to);
    // The clock never goes back; a gap too short for a whole replay ms is crossed in one step.
    expect(b.clockFrom).toBeGreaterThanOrEqual(a.clockTo);
    expect(b.to).toBeGreaterThan(b.from);
    if (b.kind !== "intro") expect(b.clockTo).toBeGreaterThan(b.clockFrom);
  }
  expect(s.segments[s.segments.length - 1].to).toBe(DAY_REPLAY_MS);
  expect(s.segments[s.segments.length - 1].clockTo).toBe(s.day.endMs);
  expect(s.segments.filter((x) => x.kind === "moment").every((x) => x.to - x.from === MOMENT_MS)).toBe(true);
}

describe("daySchedule", () => {
  it("plays the scripted day 08:00–18:00 in exactly 60 000 ms: a 2 s intro, 6 moments of 6 s, the rest fast", () => {
    expectWellFormed(schedule);
    expect(new Date(schedule.day.startMs).toISOString()).toBe("2026-11-06T01:00:00.000Z");
    expect(new Date(schedule.day.endMs).toISOString()).toBe("2026-11-06T11:00:00.000Z");
    expect(schedule.segments.filter((s) => s.kind === "moment")).toHaveLength(6);
    const fast = schedule.segments.filter((s) => s.kind === "fast");
    expect(fast.reduce((a, s) => a + s.to - s.from, 0)).toBe(DAY_REPLAY_MS - DAY_INTRO_MS - 6 * MOMENT_MS);
    // One fast pace: clock per replay ms is the same in every fast part (rounding to the ms aside).
    const paces = fast.map((s) => (s.clockTo - s.clockFrom) / (s.to - s.from));
    for (const p of paces) expect(p / paces[0]).toBeCloseTo(1, 1);
    // The scripted day has no gap shorter than a replay ms: the clock is continuous.
    for (let i = 1; i < schedule.segments.length; i++) expect(schedule.segments[i].clockFrom).toBe(schedule.segments[i - 1].clockTo);
  });

  it("moments play at normal speed: 6 s of the script in 6 s", () => {
    for (const s of schedule.segments.filter((x) => x.kind === "moment")) expect(s.clockTo - s.clockFrom).toBe(MOMENT_MS);
  });

  it("time of day never goes back (sampled every 50 ms)", () => {
    const frames = samples();
    for (let i = 1; i < frames.length; i++) expect(frames[i].clock).toBeGreaterThanOrEqual(frames[i - 1].clock);
    expect(frames[frames.length - 1]).toMatchObject({ done: true, clock: schedule.day.endMs });
  });

  it("property: any moments that fit give 60 000 ms and a clock that never goes back", () => {
    const r = rng(20261108);
    for (let run = 0; run < 200; run++) {
      const n = Math.floor(r() * 10);
      const moments: { at: number; spanMs: number }[] = [];
      let at = 0;
      for (let i = 0; i < n; i++) { at += Math.floor(r() * H); const spanMs = 1 + Math.floor(r() * 600_000); moments.push({ at, spanMs }); at += spanMs; }
      const s = daySchedule(dayWith(moments, 0, Math.max(at + 1, 10 * H)));
      expectWellFormed(s);
      let prev = -Infinity;
      for (let e = 0; e <= DAY_REPLAY_MS; e += 997) { const c = replayAt(s, e).clock; expect(c).toBeGreaterThanOrEqual(prev); prev = c; }
    }
  });

  it("fails loud when moments overlap, start before the day, end after it, or are too many to fit", () => {
    expect(() => daySchedule(dayWith([{ at: H, spanMs: H }, { at: 1.5 * H, spanMs: 1 }]))).toThrow(/overlaps/);
    expect(() => daySchedule(dayWith([{ at: -1, spanMs: 1 }]))).toThrow(/overlaps|before/);
    expect(() => daySchedule(dayWith([{ at: 9.5 * H, spanMs: H }]))).toThrow(/after the day/);
    expect(() => daySchedule(dayWith(Array.from({ length: 10 }, (_, i) => ({ at: i * H, spanMs: 1 }))))).toThrow(/do not fit/);
  });

  it("a day without moments is one fast run after the intro", () => {
    const s = daySchedule(dayWith([]));
    expectWellFormed(s);
    expect(s.segments.map((x) => x.kind)).toEqual(["intro", "fast"]);
  });
});

describe("countersAt (Demo)", () => {
  it("never decreases, and at 18:00 equals the day's totals (§Design formula)", () => {
    let prev = { tasks: 0, hours: 0, usd: 0 };
    for (const f of samples(100)) {
      const c = countersAt(demo, f.clock);
      for (const k of ["tasks", "hours", "usd"] as const) { expect(c[k]).not.toBeNull(); expect(c[k]!).toBeGreaterThanOrEqual(prev[k] - 1e-9); }
      prev = { tasks: c.tasks!, hours: c.hours!, usd: c.usd! };
    }
    const end = countersAt(demo, demo.endMs);
    expect(end.tasks).toBeCloseTo(DEMO_DAY.daily.tasks!, 9);
    expect(end.hours).toBeCloseTo(DEMO_DAY.daily.hours!, 9);
    expect(end.usd).toBeCloseTo(DEMO_DAY.daily.hours! * DEMO_DAY.ratePerHourUsd!, 6);
    expect(countersAt(demo, demo.startMs)).toMatchObject({ tasks: 0, hours: 0, usd: 0, atLeast: false });
  });

  it("with reduced motion the counters step: one value per segment, the totals at the end", () => {
    for (const f of samples(250)) {
      const clock = counterClock(schedule, f, true);
      expect(clock).toBe(f.done ? demo.endMs : schedule.segments[f.segment].clockFrom);
    }
    expect(counterClock(schedule, replayAt(schedule, 31_234), false)).toBe(replayAt(schedule, 31_234).clock);
  });
});

describe("officeAt (Demo)", () => {
  it("every scripted moment ends before its mission does, so the Value Reveal never fires mid-replay", () => {
    for (const m of demo.moments) expect(m.tMs! + m.spanMs, m.id).toBeLessThan(lastPlayable(m.missionId!));
  });

  it("a moment plays its own mission 1:1 from the moment's time; a fast part never runs past the next moment", () => {
    for (const f of samples(100)) {
      const seg = schedule.segments[f.segment];
      const o = officeAt(schedule, f, lastPlayable);
      expect(o).not.toBeNull();
      expect(o!.tMs).toBeLessThanOrEqual(lastPlayable(o!.missionId));
      if (f.done || seg.moment === null) continue;
      const m = demo.moments[seg.moment];
      expect(o!.missionId).toBe(m.missionId);
      if (seg.kind === "moment") expect(o!.tMs).toBe(Math.round(m.tMs! + (f.clock - m.at)));
      else expect(o!.tMs).toBeLessThanOrEqual(m.tMs!);
    }
  });

  it("after the last moment the office holds where that moment ended", () => {
    const last = demo.moments[demo.moments.length - 1];
    expect(officeAt(schedule, replayAt(schedule, DAY_REPLAY_MS), lastPlayable)).toEqual({ missionId: last.missionId, tMs: last.tMs! + last.spanMs });
  });
});

// ── Live ─────────────────────────────────────────────────────────────────────────────────────────

const NOW = Date.parse("2026-11-08T15:00:00+07:00");
const DAY0 = vnDayStartMs(NOW);
const done = (id: string, finishedAt: number, groupId: WorkItem["groupId"] = "finance"): WorkItem => ({
  id, groupId, workerIds: [], status: "done", createdAt: finishedAt - 60_000, startedAt: finishedAt - 60_000, finishedAt, waitingSince: null,
});
const liveFeed = (items: WorkItem[], over: Partial<WorkFeed> = {}): WorkFeed => ({
  mode: "live", asOf: NOW, items, missing: new Set(["slaTargets", "delayRates", "teamCost", "setupCost", "waitData"]), historyFrom: null, assumptions: null, ...over,
});
const at = (hhmm: string) => Date.parse(`2026-11-08T${hhmm}:00+07:00`);

describe("liveReplayDay", () => {
  it("is today 08:00–18:00 Vietnam time; tasks are a real count of runs done since 00:00, frozen after asOf", () => {
    const items = [done("a", at("07:10")), done("b", at("09:05")), done("c", at("14:59")), { ...done("d", at("10:00")), status: "failed" as const }, done("y", DAY0 - 1)];
    const day = liveReplayDay(liveFeed(items), null, NOW);
    expect(day).toMatchObject({ mode: "live", date: "2026-11-08", startMs: at("08:00"), endMs: at("18:00") });
    expect(countersAt(day, at("08:00")).tasks).toBe(1);
    expect(countersAt(day, at("12:00")).tasks).toBe(2);
    expect(countersAt(day, at("18:00"))).toEqual({ tasks: 3, hours: null, usd: null, atLeast: false });
    expectWellFormed(daySchedule(day));
  });

  it("history read from after 00:00 ⇒ the count is a minimum (≥)", () => {
    const day = liveReplayDay(liveFeed([done("a", at("09:00"))], { historyFrom: at("06:00") }), null, NOW);
    expect(countersAt(day, at("18:00"))).toMatchObject({ tasks: 1, atLeast: true });
    expect(countersAt(liveReplayDay(liveFeed([], { historyFrom: DAY0 - 1 }), null, NOW), at("18:00")).atLeast).toBe(false);
  });

  it("runs not read (or nothing read yet) ⇒ every counter N/A and no moment", () => {
    const missing = liveReplayDay(liveFeed([done("a", at("09:00"))], { missing: new Set(FEED_FIELDS) }), null, NOW);
    expect(countersAt(missing, at("18:00"))).toEqual({ tasks: null, hours: null, usd: null, atLeast: false });
    expect(missing.moments).toEqual([]);
    const empty = liveReplayDay(liveFeed([], { asOf: 0, missing: new Set(FEED_FIELDS) }), null, NOW);
    expect(empty.date).toBe("2026-11-08");
    expect(countersAt(empty, empty.endMs).tasks).toBeNull();
  });

  it("hours saved only when the platform's window is today alone, and only from asOf; USD is always N/A", () => {
    const month = liveReplayDay(liveFeed([]), { window: { from: "2026-10-10", to: "2026-11-08" }, hoursSaved: 40 }, NOW);
    expect(countersAt(month, at("18:00")).hours).toBeNull();
    const today = liveReplayDay(liveFeed([]), { window: { from: "2026-11-08", to: "2026-11-08" }, hoursSaved: 4.5 }, NOW);
    expect(countersAt(today, NOW - 1).hours).toBeNull();
    expect(countersAt(today, NOW)).toMatchObject({ hours: 4.5, usd: null });
    const notRead = liveReplayDay(liveFeed([], { missing: new Set(["summary"]) }), { window: { from: "2026-11-08", to: "2026-11-08" }, hoursSaved: 4.5 }, NOW);
    expect(countersAt(notRead, at("18:00")).hours).toBeNull();
  });

  it("moments are the 5 busiest complete 10-minute windows so far, in time order, the top 3 highlighted, camera on the busiest department", () => {
    const items: WorkItem[] = [];
    const burst = (hhmm: string, n: number, groupId: WorkItem["groupId"] = "finance") => { for (let i = 0; i < n; i++) items.push(done(`${hhmm}:${i}:${groupId}`, at(hhmm) + i * 1000, groupId)); };
    burst("08:01", 2); burst("09:00", 7, "hr"); burst("09:02", 2); burst("10:30", 5); burst("11:00", 1, null); burst("12:10", 6); burst("13:00", 4); burst("14:55", 9);
    const day = liveReplayDay(liveFeed(items), null, NOW);
    expect(day.moments.map((m) => m.at)).toEqual([at("09:00"), at("10:30"), at("12:10"), at("13:00"), at("14:50")]);
    expect(day.moments.map((m) => m.highlight)).toEqual([true, false, true, false, true]);
    expect(day.moments[0]).toMatchObject({ spanMs: LIVE_WINDOW_MS, focus: { kind: "department", id: "hr" }, label: { kind: "busy", done: 9, groupId: "hr" }, missionId: null });
    expect(officeAt(daySchedule(day), replayAt(daySchedule(day), 30_000), lastPlayable)).toBeNull();
    // A window still open at asOf is not complete: left out.
    expect(busiestWindows(items, at("08:00"), at("14:59")).some((m) => m.at === at("14:50"))).toBe(false);
    expect(busiestWindows([], at("08:00"), at("18:00"))).toEqual([]);
  });

  it("a window with no known department points the camera at the whole office", () => {
    const m = busiestWindows([done("x", at("08:05"), null)], at("08:00"), at("09:00"));
    expect(m[0].focus).toEqual({ kind: "overview" });
  });
});

describe("activeReplayHour", () => {
  it("is null with no replay; follows the replay's clock while one plays", () => {
    expect(activeReplayHour(1_000)).toBeNull();
    setActiveReplay({ startedAt: 1_000, schedule });
    expect(activeReplayHour(1_000)).toBeCloseTo(8, 9);
    expect(activeReplayHour(1_000 + DAY_REPLAY_MS)).toBeCloseTo(18, 9);
    setActiveReplay(null);
    expect(activeReplayHour(5_000)).toBeNull();
  });
});
