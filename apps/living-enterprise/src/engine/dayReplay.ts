/**
 * "Một ngày trong 60 giây" (spec R-20, T-17): the schedule that plays a working day, 08:00–18:00, in
 * exactly 60 s, and what the office and the three counters show at each instant of it. Pure: the same
 * day and the same elapsed time give the same frame. ui/day drives the store from it (seek, camera).
 *
 *   intro    DAY_INTRO_MS, the clock stands at 08:00 (title card)
 *   moment   MOMENT_MS each, at normal speed: Demo 6 s of the script (packets readable), Live its 10-minute window
 *   fast     the rest, split over the gaps between moments in proportion to the clock each gap covers
 *            (08:00 → first moment, between moments, last moment → 18:00), so the clock runs at one fast pace
 *   Σ durations = DAY_REPLAY_MS exactly; the clock never goes back (constant only in the intro)
 *
 * Counters (§Design "src/domain/economics.ts — thêm cho R-20"):
 *   Demo  tasks, hours, usd = dayCountersAt(daily, rate, hour of the clock)    (the scripted day, DEMO)
 *   Live  tasks = tasksDoneToday(items, min(clock, asOf)), a real count; "≥" when the history read starts after
 *         00:00 · hours = the platform's hours_saved only when its window is today alone, from asOf on · usd N/A
 *         (the platform has no savings figure) · runs not read ⇒ every counter N/A
 * Moments: Demo the 6 scripted moments of demo/day.ts; Live the 5 busiest 10-minute windows of today so far.
 */
import { DEPARTMENT_IDS, type AskTarget, type DepartmentId, type Mission, type WorkFeed, type WorkItem } from "@/domain/types";
import type { Message } from "@/i18n";
import {
  DAY_END_HOUR, DAY_START_HOUR, VN_OFFSET_MS, dayCountersAt, tasksDoneToday, vnDayStartMs, type DailyTotals,
} from "@/domain/economics";
import { MS_PER_HOUR } from "@/domain/delay";

/** Hour of day (0 ≤ h < 24, fractional) in Vietnam time. */
const vnHourOf = (ms: number) => (ms - vnDayStartMs(ms)) / MS_PER_HOUR;

export const DAY_REPLAY_MS = 60_000;
export const DAY_INTRO_MS = 2_000;
export const MOMENT_MS = 6_000;
/** Demo moments play at normal speed: 1 s of the script per second (the office's usual 4× would run past the beat). */
export const MOMENT_SPEED = 1;
/** Live: a moment is one of today's busiest windows of this width. */
export const LIVE_WINDOW_MS = 10 * 60_000;
export const LIVE_MOMENTS = 5;
/** Moments marked for the summary card. */
export const HIGHLIGHTS = 3;

export type MomentLabel =
  | { kind: "script"; caption: Message }
  | { kind: "busy"; done: number; groupId: DepartmentId | null };

export interface ReplayMoment {
  id: string;
  /** Clock (ms epoch) the moment starts at. */
  at: number;
  /** Clock it covers while it plays for MOMENT_MS. */
  spanMs: number;
  focus: AskTarget;
  highlight: boolean;
  label: MomentLabel;
  /** Demo: the mission and its time at `at`. Live: null (no scripted office). */
  missionId: string | null;
  tMs: number | null;
}

export type DayTotals =
  | { kind: "curve"; daily: DailyTotals; ratePerHourUsd: number | null }
  | { kind: "count"; items: readonly Pick<WorkItem, "status" | "finishedAt">[]; asOf: number; runsKnown: boolean; atLeast: boolean; hoursToday: number | null };

export interface ReplayDay {
  mode: WorkFeed["mode"];
  /** YYYY-MM-DD, Vietnam time. */
  date: string;
  startMs: number;
  endMs: number;
  moments: readonly ReplayMoment[];
  totals: DayTotals;
}

export type SegmentKind = "intro" | "moment" | "fast";
export interface Segment {
  kind: SegmentKind;
  /** Replay time [ms], from ≤ t < to. */
  from: number;
  to: number;
  clockFrom: number;
  clockTo: number;
  /** "moment": its index · "fast": the index of the moment it runs into, null after the last · "intro": the first moment's, or null. */
  moment: number | null;
}

export interface DaySchedule { day: ReplayDay; segments: readonly Segment[]; totalMs: number }

/** Builds the 60 s schedule; fail-loud when the moments do not fit the day or each other. */
export function daySchedule(day: ReplayDay): DaySchedule {
  const { moments, startMs, endMs } = day;
  if (!(endMs > startMs)) throw new Error("dayReplay: the day ends before it starts");
  const fastMs = DAY_REPLAY_MS - DAY_INTRO_MS - moments.length * MOMENT_MS;
  if (fastMs < 0) throw new Error(`dayReplay: ${moments.length} moments do not fit in ${DAY_REPLAY_MS} ms`);
  let cursor = startMs;
  const gaps: [number, number][] = [];
  for (const m of moments) {
    if (m.at < cursor || m.spanMs < 0) throw new Error(`dayReplay: moment "${m.id}" overlaps the one before it or starts before the day`);
    gaps.push([cursor, m.at]);
    cursor = m.at + m.spanMs;
  }
  if (cursor > endMs) throw new Error("dayReplay: the last moment ends after the day");
  gaps.push([cursor, endMs]);
  const total = gaps.reduce((a, [f, t]) => a + (t - f), 0);
  const segments: Segment[] = [{ kind: "intro", from: 0, to: DAY_INTRO_MS, clockFrom: startMs, clockTo: startMs, moment: moments.length ? 0 : null }];
  let t = DAY_INTRO_MS;
  let covered = 0;
  let given = 0;
  gaps.forEach(([gf, gt], i) => {
    covered += gt - gf;
    // Cumulative rounding: the fast parts add up to fastMs exactly. No clock to cover ⇒ the last gap holds the rest.
    const until = total > 0 ? Math.round((fastMs * covered) / total) : i === gaps.length - 1 ? fastMs : 0;
    const ms = until - given;
    given = until;
    const next = i < moments.length ? i : null;
    if (ms > 0) { segments.push({ kind: "fast", from: t, to: t + ms, clockFrom: gf, clockTo: gt, moment: next }); t += ms; }
    if (next !== null) {
      const m = moments[next];
      segments.push({ kind: "moment", from: t, to: t + MOMENT_MS, clockFrom: m.at, clockTo: m.at + m.spanMs, moment: next });
      t += MOMENT_MS;
    }
  });
  return { day, segments, totalMs: t };
}

export interface ReplayFrame {
  /** Replay time, clamped to [0, totalMs]. */
  elapsedMs: number;
  segment: number;
  clock: number;
  done: boolean;
}

export function replayAt(schedule: DaySchedule, elapsedMs: number): ReplayFrame {
  const e = Math.min(schedule.totalMs, Math.max(0, Number.isFinite(elapsedMs) ? elapsedMs : 0));
  const segs = schedule.segments;
  if (e >= schedule.totalMs) return { elapsedMs: e, segment: segs.length - 1, clock: schedule.day.endMs, done: true };
  let i = 0;
  while (i < segs.length - 1 && e >= segs[i].to) i++;
  const s = segs[i];
  const u = s.to > s.from ? (e - s.from) / (s.to - s.from) : 0;
  return { elapsedMs: e, segment: i, clock: s.clockFrom + (s.clockTo - s.clockFrom) * u, done: false };
}

/** The clock the counters read: the frame's, or with reduced motion the start of its segment (they step). */
export function counterClock(schedule: DaySchedule, frame: ReplayFrame, reducedMotion: boolean): number {
  if (frame.done || !reducedMotion) return frame.clock;
  return schedule.segments[frame.segment].clockFrom;
}

export interface Counters { tasks: number | null; hours: number | null; usd: number | null; atLeast: boolean }

/** The three counters at a clock of the day: non-decreasing, and the day's totals at its end. */
export function countersAt(day: ReplayDay, clock: number): Counters {
  const tot = day.totals;
  if (tot.kind === "curve") return { ...dayCountersAt(tot.daily, tot.ratePerHourUsd, vnHourOf(clock)), atLeast: false };
  if (!tot.runsKnown) return { tasks: null, hours: null, usd: null, atLeast: false };
  const at = Math.min(clock, tot.asOf);
  return { tasks: tasksDoneToday(tot.items, at), hours: tot.hoursToday !== null && clock >= tot.asOf ? tot.hoursToday : null, usd: null, atLeast: tot.atLeast };
}

/** Last mission time that still plays: just before the mission ends (the Value Reveal fires on the end). */
export function lastPlayableMs(m: Pick<Mission, "durationMs" | "events">): number {
  const end = m.events.find((ev) => ev.type === "mission.completed")?.t ?? m.durationMs;
  return Math.max(0, end - 1);
}

/**
 * What the Demo office shows: a moment plays its mission from the moment's time; a fast part runs the next
 * moment's mission up to that moment (still at its start while the clock is before it); after the last
 * moment the office stays where it ended. Never past `lastPlayable(missionId)`. Live (no mission): null.
 */
export function officeAt(schedule: DaySchedule, frame: ReplayFrame, lastPlayable: (missionId: string) => number): { missionId: string; tMs: number } | null {
  const { moments } = schedule.day;
  const seg = schedule.segments[frame.segment];
  const atMoment = (m: ReplayMoment, tMs: number) => (m.missionId === null || m.tMs === null ? null : { missionId: m.missionId, tMs: Math.max(0, Math.min(lastPlayable(m.missionId), Math.round(tMs))) });
  if (seg.kind === "moment" && seg.moment !== null) {
    const m = moments[seg.moment];
    return atMoment(m, (m.tMs ?? 0) + (frame.clock - m.at));
  }
  if (seg.moment !== null) {
    const m = moments[seg.moment];
    const missionStart = m.at - (m.tMs ?? 0);
    return atMoment(m, Math.min(m.tMs ?? 0, frame.clock - missionStart));
  }
  const last = moments[moments.length - 1];
  return last ? atMoment(last, (last.tMs ?? 0) + last.spanMs) : null;
}

/** Hour of day (Vietnam time) the replay stands at: what the sky and the light follow while it plays. */
export function replayHour(frame: ReplayFrame): number {
  return vnHourOf(frame.clock);
}

// ── Demo and Live days ───────────────────────────────────────────────────────────────────────────

/** The scripted day (demo/day.ts) as a replay day. */
export function demoReplayDay(demo: {
  date: string; startMs: number; endMs: number; daily: DailyTotals; ratePerHourUsd: number | null;
  moments: readonly { id: string; missionId: string; tMs: number; at: number; focus: AskTarget; caption: Message; highlight: boolean }[];
}): ReplayDay {
  return {
    mode: "demo", date: demo.date, startMs: demo.startMs, endMs: demo.endMs,
    moments: demo.moments.map((m) => ({
      id: m.id, at: m.at, spanMs: MOMENT_MS * MOMENT_SPEED, focus: m.focus, highlight: m.highlight,
      label: { kind: "script", caption: m.caption }, missionId: m.missionId, tMs: m.tMs,
    })),
    totals: { kind: "curve", daily: demo.daily, ratePerHourUsd: demo.ratePerHourUsd },
  };
}

/** Today's busiest complete 10-minute windows in [from, to): most work done first, ties to the earlier; at least one done. */
export function busiestWindows(items: readonly WorkItem[], from: number, to: number, n = LIVE_MOMENTS): ReplayMoment[] {
  const buckets: { at: number; done: number; by: Map<DepartmentId, number> }[] = [];
  for (let at = from; at + LIVE_WINDOW_MS <= to; at += LIVE_WINDOW_MS) buckets.push({ at, done: 0, by: new Map() });
  for (const it of items) {
    if (it.status !== "done" || it.finishedAt === null || it.finishedAt < from) continue;
    const b = buckets[Math.floor((it.finishedAt - from) / LIVE_WINDOW_MS)];
    if (!b) continue;
    b.done++;
    if (it.groupId !== null) b.by.set(it.groupId, (b.by.get(it.groupId) ?? 0) + 1);
  }
  const ranked = buckets.filter((b) => b.done > 0).sort((a, b) => b.done - a.done || a.at - b.at).slice(0, n);
  const top = new Set(ranked.slice(0, HIGHLIGHTS));
  return ranked.sort((a, b) => a.at - b.at).map((b) => {
    let groupId: DepartmentId | null = null;
    for (const id of DEPARTMENT_IDS) if ((b.by.get(id) ?? 0) > (groupId ? b.by.get(groupId) ?? 0 : 0)) groupId = id;
    return {
      id: `live:${b.at}`, at: b.at, spanMs: LIVE_WINDOW_MS, focus: groupId ? { kind: "department", id: groupId } : { kind: "overview" },
      highlight: top.has(b), label: { kind: "busy", done: b.done, groupId }, missionId: null, tMs: null,
    };
  });
}

/** YYYY-MM-DD of `ms` in Vietnam time. */
const vnDate = (ms: number) => new Date(vnDayStartMs(ms) + VN_OFFSET_MS).toISOString().slice(0, 10);

/**
 * Today in Live Mode, from the feed as it stands when the replay starts (frozen for the replay). `summary`:
 * the platform's value summary; its hours count only when its window is today alone.
 */
export function liveReplayDay(feed: WorkFeed, summary: { window: { from: string; to: string }; hoursSaved: number | null } | null, nowMs: number): ReplayDay {
  const asOf = feed.asOf > 0 ? feed.asOf : nowMs;
  const dayStart = vnDayStartMs(asOf);
  const startMs = dayStart + DAY_START_HOUR * MS_PER_HOUR;
  const endMs = dayStart + DAY_END_HOUR * MS_PER_HOUR;
  const runsKnown = feed.asOf > 0 && !feed.missing.has("runs");
  const date = vnDate(asOf);
  const todayOnly = !!summary && !feed.missing.has("summary") && summary.window.from.slice(0, 10) === date && summary.window.to.slice(0, 10) === date;
  return {
    mode: "live", date, startMs, endMs,
    moments: runsKnown ? busiestWindows(feed.items, startMs, Math.min(endMs, asOf)) : [],
    totals: {
      kind: "count", items: feed.items, asOf, runsKnown,
      atLeast: runsKnown && feed.historyFrom !== null && feed.historyFrom > dayStart,
      hoursToday: todayOnly && summary ? summary.hoursSaved : null,
    },
  };
}

// ── The replay in progress (one at a time) ───────────────────────────────────────────────────────

/**
 * The schedule of the replay playing now, frozen when it starts (a Live feed read mid-replay must not change
 * it). Written by ui/day; read by whoever follows the replay's clock (the sky: `activeReplayHour`).
 */
let active: { startedAt: number; schedule: DaySchedule } | null = null;

export function setActiveReplay(run: { startedAt: number; schedule: DaySchedule } | null): void {
  active = run;
}

/** The hour of day the playing replay stands at (Vietnam time), or null when none plays. */
export function activeReplayHour(nowMs: number): number | null {
  return active ? replayHour(replayAt(active.schedule, nowMs - active.startedAt)) : null;
}
