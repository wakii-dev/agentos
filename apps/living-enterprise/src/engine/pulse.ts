/**
 * The heartbeat of the work (spec R-23): how fast it flows, how full it is, and whether it is healthy.
 * Pure: the same feed, roster and clock give the same pulse. Reads only the one signal layer
 * (engine/signals.ts) and the feed's items; nothing here asks the platform for anything.
 *
 *   pulseOf(input)            → Pulse    the formulas of §Design "src/engine/pulse.ts (R-23)", one group
 *   pulseFrameOf(feed, …)     → PulseFrame  the company and every group (Demo: pods · Live: departments)
 *   beatAt(pulse, seconds)    → 0..1     the light's envelope at a moment (a beat, then dark)
 *
 *   r         = μ / 60, items finished per minute (μ = throughputPerHour of signals.ts)
 *   bpm       = 0 when nothing runs and nothing finished (rests: one dim beat every 5 s), else clamp(48 + 12·r, 48, 132)
 *   amplitude = 0.3 + 0.7 · min(1, (wip + queue) / max(1, capacity))
 *   stall     = work running and no completion for longer than max(3 × the median gap between completions, 5 min),\n *               and the oldest running work has itself been running that long (work that started a moment ago has not stalled)
 *               The gap is the group's own usual cadence over all the history held (not only W, which a slow group
 *               may not fill with two completions), and a group whose cadence is not known cannot stall: a sparse
 *               flow (a few finished a day) would otherwise be "abnormal" all day (found by running the scripted day).
 *               "Work" is real work: background desk work (`ambient`) never finishes, so it keeps the beat going (wip)\n *               but is no reason to call a quiet group stalled or slow. Work waiting for an approver is not running: a\n *               control step is never a stall.
 *   errors    = at least 3 failures in W and an error rate of at least 0.2
 *   slow      = no stall, no errors, work running, and μ < 0.5 × the group's usual μ (median over the day's windows)
 *   status    = unknown · abnormal (stall or errors) · slow · resting (bpm 0) · healthy
 *   unknown   = less than 30 min of history, the runs not read, or the live stream lost: never filled in by guessing
 */
import type { Actor, DepartmentId, PulseStatus, WorkFeed, WorkItem } from "@/domain/types";
import { vnDayStartMs } from "@/domain/economics";
import { buildPods } from "@/demo/pods";
import { selectFeed } from "./feed";
import { COMPANY, SIGNAL_WINDOW_MS, signalsOf, type GroupSignals } from "./signals";
import type { AppState } from "./store";

export const BPM_MIN = 48;
export const BPM_MAX = 132;
export const BPM_PER_ITEM_PER_MIN = 12;
/** A group at rest gives one dim beat this often. */
export const REST_BEAT_S = 5;
/** Less history than this ⇒ unknown. */
export const MIN_HISTORY_MS = 30 * 60_000;
export const STALL_MIN_MS = 5 * 60_000;
export const STALL_GAP_FACTOR = 3;
export const ERROR_MIN_FAILED = 3;
export const ERROR_MIN_RATE = 0.2;
export const SLOW_FACTOR = 0.5;
/** Complete windows needed to know a group's usual rate. */
const MIN_BASELINE_WINDOWS = 2;

export type Rhythm = "regular" | "irregular";

export interface PulseInput {
  /** Items running, background desk work included: what the beat shows. */
  wip: number;
  /** Items of real work running (no background `ambient` work): what a stall or a slowdown is about. */
  workRunning: number;
  /** How long the oldest of them has been running; null when none runs or none says when it started. */
  oldestRunningMs: number | null;
  queue: number;
  capacity: number;
  /** μ, items finished per hour in W; null ⇒ not known. */
  throughputPerHour: number | null;
  lastCompletionAt: number | null;
  failedInWindow: number;
  errorRate: number | null;
  now: number;
  /** Median gap between completions over the history held; null when fewer than two (the cadence is not known). */
  medianGapMs: number | null;
  /** The group's usual μ (median over the day's complete windows); null when fewer than two windows. */
  baselinePerHour: number | null;
  /** How much history the feed holds up to `now`; null when nothing was read. */
  historyMs: number | null;
  /** The runs were read and, in Live, the stream is open. */
  connected: boolean;
}

export interface Pulse {
  status: PulseStatus;
  bpm: number;
  amplitude: number;
  rhythm: Rhythm;
  /** r, items finished per minute; null when unknown. */
  perMinute: number | null;
  /** Items running now (the number beside the line). */
  wip: number;
}

const clamp = (x: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, x));

/** The pulse of one group. Pure. */
export function pulseOf(i: PulseInput): Pulse {
  const amplitude = 0.3 + 0.7 * Math.min(1, (i.wip + i.queue) / Math.max(1, i.capacity));
  const { throughputPerHour: mu, historyMs: history } = i;
  if (!i.connected || mu === null || history === null || history < MIN_HISTORY_MS) {
    return { status: "unknown", bpm: 0, amplitude, rhythm: "regular", perMinute: null, wip: i.wip };
  }
  const r = mu / 60;
  const bpm = i.wip === 0 && r === 0 ? 0 : clamp(BPM_MIN + BPM_PER_ITEM_PER_MIN * r, BPM_MIN, BPM_MAX);
  const limit = i.medianGapMs === null ? Infinity : Math.max(STALL_GAP_FACTOR * i.medianGapMs, STALL_MIN_MS);
  const stall = i.workRunning > 0 && i.lastCompletionAt !== null && i.oldestRunningMs !== null
    && i.now - i.lastCompletionAt > limit && i.oldestRunningMs > limit;
  const errors = i.failedInWindow >= ERROR_MIN_FAILED && (i.errorRate ?? 0) >= ERROR_MIN_RATE;
  const slow = !stall && !errors && i.workRunning > 0 && i.baselinePerHour !== null && mu < SLOW_FACTOR * i.baselinePerHour;
  const status: PulseStatus = stall || errors ? "abnormal" : slow ? "slow" : bpm === 0 ? "resting" : "healthy";
  return { status, bpm, amplitude, rhythm: stall || errors ? "irregular" : "regular", perMinute: r, wip: i.wip };
}

// ── From the feed ────────────────────────────────────────────────────────────────────────────────

function median(xs: number[]): number | null {
  if (xs.length === 0) return null;
  const s = [...xs].sort((a, b) => a - b);
  const m = s.length >> 1;
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
}

/** Median gap between the completions inside (now − spanMs, now]; null with fewer than two. */
export function medianGapMs(items: readonly WorkItem[], now: number, spanMs: number): number | null {
  const times: number[] = [];
  for (const it of items) if (it.status === "done" && it.finishedAt !== null && it.finishedAt > now - spanMs && it.finishedAt <= now) times.push(it.finishedAt);
  if (times.length < 2) return null;
  times.sort((a, b) => a - b);
  const gaps: number[] = [];
  for (let k = 1; k < times.length; k++) gaps.push(times[k] - times[k - 1]);
  return median(gaps);
}

/**
 * The group's usual μ: the median rate over the day's complete windows of `windowMs` that end before the
 * current window starts, from the later of midnight (Vietnam time) and the start of the history read.
 */
export function baselinePerHour(items: readonly WorkItem[], now: number, windowMs: number, historyFrom: number | null): number | null {
  const from = Math.max(vnDayStartMs(now), historyFrom ?? -Infinity);
  const last = now - windowMs;
  const counts: number[] = [];
  for (let a = from; a + windowMs <= last; a += windowMs) counts.push(0);
  if (counts.length < MIN_BASELINE_WINDOWS) return null;
  for (const it of items) {
    if (it.status !== "done" || it.finishedAt === null || it.finishedAt < from) continue;
    const k = Math.floor((it.finishedAt - from) / windowMs);
    if (k < counts.length) counts[k]++;
  }
  return median(counts.map((c) => c / (windowMs / 3_600_000)));
}

/** A set of work the pulse is read for: a pod (Demo) or a department (Live). */
export interface PulseGroup {
  id: string;
  /** The people whose work it is; capacity counts those not OFFLINE. */
  roster: readonly Actor[];
  /** Whether an item is this group's work. */
  has(item: WorkItem): boolean;
}

export interface PulseFrame {
  at: number;
  company: Pulse;
  /** By group id (a pod's lead in Demo, a department id in Live). A group with nothing to show is absent. */
  groups: Record<string, Pulse>;
}

/** How much history the feed holds at `now`; null when nothing was read. */
function historyOf(feed: Pick<WorkFeed, "asOf" | "historyFrom" | "items" | "missing">, now: number): number | null {
  if (feed.asOf <= 0 || feed.missing.has("runs")) return null;
  if (feed.historyFrom !== null) return Math.max(0, now - feed.historyFrom);
  // The whole list was read: it reaches back to the oldest item; an empty platform has no history yet.
  let oldest = Infinity;
  for (const it of feed.items) {
    const t = it.createdAt ?? it.startedAt;
    if (t !== null && t < oldest) oldest = t;
  }
  return Number.isFinite(oldest) ? Math.max(0, now - oldest) : null;
}

/** Real work running, and how long the oldest of it has been running (start, else arrival; unknown ⇒ null). */
function runningOf(items: readonly WorkItem[], now: number): { count: number; oldestMs: number | null } {
  let count = 0;
  let oldest: number | null = null;
  for (const it of items) {
    if (it.status !== "running" || it.ambient) continue;
    count++;
    const since = it.startedAt ?? it.createdAt;
    if (since !== null && (oldest === null || since < oldest)) oldest = since;
  }
  return { count, oldestMs: oldest === null ? null : Math.max(0, now - oldest) };
}

function inputOf(s: GroupSignals, items: readonly WorkItem[], feed: WorkFeed, now: number, historyMs: number | null, connected: boolean): PulseInput {
  const w = SIGNAL_WINDOW_MS[feed.mode];
  const running = runningOf(items, now);
  return {
    wip: s.wip, workRunning: running.count, oldestRunningMs: running.oldestMs, queue: s.queue, capacity: s.capacity, throughputPerHour: s.throughputPerHour,
    lastCompletionAt: s.lastCompletionAt, failedInWindow: s.failedInWindow, errorRate: s.errorRate, now,
    medianGapMs: medianGapMs(items, now, Math.max(w, historyMs ?? 0)), baselinePerHour: baselinePerHour(items, now, w, feed.historyFrom), historyMs, connected,
  };
}

/**
 * The pulse of the company and of each group at `now`. `groups` are pods in Demo (an item counts for a pod
 * when it is its department's and one of its people does it) and departments in Live (which has no pods:
 * the platform does not say who leads whom). Live is `connected` only while the stream is open.
 */
export function pulseFrameOf(feed: WorkFeed, roster: readonly Actor[], groups: readonly PulseGroup[], now: number): PulseFrame {
  const historyMs = historyOf(feed, now);
  const connected = feed.asOf > 0 && !feed.missing.has("runs") && (feed.mode === "demo" || !feed.missing.has("stream"));
  const all = signalsOf(feed, roster, now);
  const out: PulseFrame = { at: now, company: pulseOf(inputOf(all[COMPANY], feed.items, feed, now, historyMs, connected)), groups: {} };
  for (const g of groups) {
    const items = feed.items.filter((it) => g.has(it));
    const sub = signalsOf({ ...feed, items }, g.roster, now)[COMPANY];
    out.groups[g.id] = pulseOf(inputOf(sub, items, feed, now, historyMs, connected));
  }
  return out;
}

/** Live: one group per department that has an item or a worker. */
export function departmentGroups(roster: readonly Actor[]): PulseGroup[] {
  const by = new Map<DepartmentId, Actor[]>();
  for (const a of roster) {
    // A Live worker of no known department is in no department's pulse (it still counts for the company).
    if (a.department === undefined || a.department === null) continue;
    const list = by.get(a.department);
    if (list) list.push(a);
    else by.set(a.department, [a]);
  }
  return [...by.entries()].map(([id, members]) => ({ id, roster: members, has: (it: WorkItem) => it.groupId === id }));
}

/** Demo: one group per pod (`leadId` → its digital workers, all in the department `groupId`). */
export function podGroups(pods: readonly { leadId: string; groupId: DepartmentId; members: readonly Actor[] }[]): PulseGroup[] {
  return pods.map((p) => {
    const ids = new Set(p.members.map((m) => m.id));
    return { id: p.leadId, roster: p.members, has: (it: WorkItem) => it.groupId === p.groupId && it.workerIds.some((w) => ids.has(w)) };
  });
}

// ── From the store ───────────────────────────────────────────────────────────────────────────────

type PulseState = Pick<AppState, "mode" | "snapshot" | "liveFeed" | "assumptions" | "workers" | "humans">;

let groupsMemo: { workers: unknown; humans: unknown; mode: string; groups: PulseGroup[] } | null = null;
/** Demo: the roster's pods; Live: its departments. The same array while the roster is unchanged. */
function groupsOf(s: PulseState): PulseGroup[] {
  if (groupsMemo && groupsMemo.workers === s.workers && groupsMemo.humans === s.humans && groupsMemo.mode === s.mode) return groupsMemo.groups;
  const groups = s.mode === "live"
    ? departmentGroups(s.workers)
    : podGroups(buildPods(s.workers, s.humans).flatMap((p) => {
      const lead = s.humans.find((h) => h.id === p.headId);
      return lead ? [{ leadId: p.headId, groupId: lead.department, members: s.workers.filter((w) => p.memberIds.includes(w.id)) }] : [];
    }));
  groupsMemo = { workers: s.workers, humans: s.humans, mode: s.mode, groups };
  return groups;
}

let frameMemo: { feed: WorkFeed; at: number; frame: PulseFrame } | null = null;
/**
 * The pulse of the company and of every group as the store stands. Demo reads the script's clock (`feed.asOf`),
 * Live the wall clock (`wallMs`, 500 ms steps). The same frame is handed back while the feed and the step are the
 * same, so the HUD and the scene (which both ask) cost one computation.
 */
export function pulseNow(s: PulseState, wallMs: number): PulseFrame {
  const feed = selectFeed(s);
  const now = feed.mode === "demo" ? feed.asOf : Math.floor(wallMs / 500) * 500;
  if (frameMemo && frameMemo.feed === feed && frameMemo.at === now) return frameMemo.frame;
  const frame = pulseFrameOf(feed, s.workers, groupsOf(s), now);
  frameMemo = { feed, at: now, frame };
  return frame;
}

// ── The light ────────────────────────────────────────────────────────────────────────────────────

/** An irregular rhythm stretches and squeezes its beats by this fixed pattern (±25 %). */
export const IRREGULAR_PATTERN = [1, 0.75, 1.25, 0.8, 1.2] as const;

/** Seconds from one beat to the next. 0 bpm rests. */
export function beatPeriodS(bpm: number): number {
  return bpm > 0 ? 60 / bpm : REST_BEAT_S;
}

/** Where the light is in its beat at `seconds`: the index of the beat and `u`, seconds since it began. Pure. */
export function beatPhase(pulse: Pick<Pulse, "bpm" | "rhythm">, seconds: number): { index: number; sinceS: number; periodS: number } {
  const base = beatPeriodS(pulse.bpm);
  if (pulse.rhythm === "regular") {
    const index = Math.floor(seconds / base);
    return { index, sinceS: seconds - index * base, periodS: base };
  }
  const cycle = IRREGULAR_PATTERN.reduce((a, k) => a + k * base, 0);
  let rest = ((seconds % cycle) + cycle) % cycle;
  const turns = Math.floor(seconds / cycle);
  for (let k = 0; k < IRREGULAR_PATTERN.length; k++) {
    const p = IRREGULAR_PATTERN[k] * base;
    if (rest < p) return { index: turns * IRREGULAR_PATTERN.length + k, sinceS: rest, periodS: p };
    rest -= p;
  }
  return { index: turns * IRREGULAR_PATTERN.length, sinceS: 0, periodS: base };
}

/**
 * The light's envelope at `seconds`, 0..1: a quick rise and a slower fall, then a second, softer beat.
 * Scaled by the amplitude; a resting group only breathes (a quarter of the strength); unknown stays dark.
 */
export function beatAt(pulse: Pick<Pulse, "bpm" | "rhythm" | "amplitude" | "status">, seconds: number): number {
  if (pulse.status === "unknown") return 0;
  const { sinceS } = beatPhase(pulse, seconds);
  const lub = Math.exp(-sinceS * 7) * Math.min(1, sinceS * 40);
  const dub = 0.45 * Math.exp(-((sinceS - 0.2) ** 2) * 300);
  const e = Math.min(1, lub + dub);
  return e * pulse.amplitude * (pulse.bpm === 0 ? 0.25 : 1);
}
