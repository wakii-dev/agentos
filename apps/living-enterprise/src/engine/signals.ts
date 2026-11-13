/**
 * The one signal layer every Round 3 feature reads (spec R-28, §Design "Công thức"): per department and
 * for the whole company, what is in progress, queued and waiting, and the rates over a window W.
 * Pure: same feed, roster and clock, same signals. No feature computes these itself or reads a source of
 * its own; they call `signalsOf(selectFeed(state), state.workers, now)`.
 *
 *   W                  Live 60 wall-clock minutes · Demo 10 minutes of the script's clock (SIGNAL_WINDOW_MS)
 *   window             (start, now], start = max(now − W, feed.historyFrom): a window the history read does
 *                      not cover is shortened to what was read, never counted as "nothing happened"
 *   λ arrivalsPerHour  = #{createdAt ∈ window} / window [items/hour]   (workArrivalsPerHour: the same, ambient left out)
 *   μ throughputPerHour= #{finishedAt ∈ window, done} / window [items/hour]
 *   errorRate          = failed / (done + failed) in the window ; denominator 0 ⇒ null
 *   capacity           = digital workers of the group whose baseState is not OFFLINE
 *   overload           = (wip + queue) / capacity ; capacity 0 ⇒ null
 *
 * N/A, never 0, when an input is missing: `runs` in `feed.missing` ⇒ every rate, the error rate and the
 * overload are null; a group whose items all lack the timestamp a rate needs ⇒ that rate is null (items
 * without a timestamp are left out of the rate, spec §Design "Nguồn dữ liệu Live"). Counts (wip, queue,
 * waiting) are counts of the feed's items; a consumer that shows them in Live checks `feed.missing` first.
 *
 * Roster: pass the digital workers (`state.workers`), not the human colleagues: capacity counts every
 * actor it is given. Background work (`ambient`) counts in wip, queue and `arrivalsPerHour` (the pulse), never in
 * `waits` / `waiting` (cost of waiting, money, R-21) nor in `workArrivalsPerHour` (SLA and forecast, R-27).
 */
import { DEPARTMENT_IDS, type Actor, type DepartmentId, type FeedField, type WorkFeed, type WorkItem, type WorkStatus } from "@/domain/types";

/** Window W: Live 60 wall-clock minutes, Demo 10 minutes of the script's clock. */
export const SIGNAL_WINDOW_MS: Record<WorkFeed["mode"], number> = { live: 60 * 60_000, demo: 10 * 60_000 };

/** Key of the whole-company row in `signalsOf`'s result. */
export const COMPANY = "company" as const;

const MS_PER_HOUR = 3_600_000;

export interface WaitSignal {
  itemId: string;
  kind: "approval" | "data" | "login";
  since: number;
  waitMs: number;
}

export interface GroupSignals {
  groupId: DepartmentId | typeof COMPANY;
  wip: number;
  queue: number;
  waiting: number;
  waits: WaitSignal[];
  /** λ, items per hour created in W; null when the feed has no runs or no timestamps. Background work included (the pulse). */
  arrivalsPerHour: number | null;
  /**
   * λ of the department's own work: the same rate without background (`ambient`) items. What the SLA check and
   * the forecast read, because background work never drives money or a staffing proposal (WorkItem.ambient).
   */
  workArrivalsPerHour: number | null;
  /** μ, items per hour finished (done) in W. */
  throughputPerHour: number | null;
  okInWindow: number;
  failedInWindow: number;
  /** failed / (done + failed) in W; null when the denominator is 0. */
  errorRate: number | null;
  lastCompletionAt: number | null;
  /** Digital workers of the group that are not OFFLINE. */
  capacity: number;
  /** (wip + queue) / capacity; null when capacity is 0. */
  overload: number | null;
}

const WAIT_KIND: Partial<Record<WorkStatus, WaitSignal["kind"]>> = {
  waiting_approval: "approval", waiting_data: "data", waiting_login: "login",
};
/** The feed field a wait kind's start time comes from: missing ⇒ that kind of wait is not known (N/A). */
const WAIT_SOURCE: Partial<Record<WaitSignal["kind"], FeedField>> = { approval: "approvals", data: "waitData" };

const isWaiting = (it: WorkItem): boolean => WAIT_KIND[it.status] !== undefined;

/**
 * Every item waiting right now (R-21), longest wait first (ties by id). Leaves out background work, items
 * whose wait start is unknown, and kinds whose source is in `feed.missing` (Live has no "waiting for data").
 */
export function waitsOf(feed: { items: readonly WorkItem[]; missing: ReadonlySet<FeedField> }, now: number): WaitSignal[] {
  const out: WaitSignal[] = [];
  for (const it of feed.items) {
    const kind = WAIT_KIND[it.status];
    if (!kind || it.ambient || it.waitingSince === null) continue;
    const source = WAIT_SOURCE[kind];
    if (source && feed.missing.has(source)) continue;
    out.push({ itemId: it.id, kind, since: it.waitingSince, waitMs: Math.max(0, now - it.waitingSince) });
  }
  return out.sort((a, b) => b.waitMs - a.waitMs || (a.itemId < b.itemId ? -1 : a.itemId > b.itemId ? 1 : 0));
}

interface Window { start: number; end: number; hours: number }

/** (max(now − W, historyFrom), now]; null when nothing of it was read. */
function windowOf(feed: Pick<WorkFeed, "mode" | "historyFrom">, now: number): Window | null {
  const start = Math.max(now - SIGNAL_WINDOW_MS[feed.mode], feed.historyFrom ?? -Infinity);
  return now > start ? { start, end: now, hours: (now - start) / MS_PER_HOUR } : null;
}

const inWindow = (t: number | null, w: Window): t is number => t !== null && t > w.start && t <= w.end;

/** Items per hour whose `at` time falls in the window; null when there is no window, or items exist and none has the time. */
function ratePerHour(items: readonly WorkItem[], at: (it: WorkItem) => number | null, w: Window | null): number | null {
  if (!w) return null;
  let known = 0;
  let hits = 0;
  for (const it of items) {
    const t = at(it);
    if (t === null) continue;
    known++;
    if (inWindow(t, w)) hits++;
  }
  if (items.length > 0 && known === 0) return null;
  return hits / w.hours;
}

function groupSignals(
  groupId: GroupSignals["groupId"], items: readonly WorkItem[], actors: readonly Actor[],
  feed: Pick<WorkFeed, "mode" | "historyFrom" | "missing">, now: number,
): GroupSignals {
  const runsKnown = !feed.missing.has("runs");
  const w = runsKnown ? windowOf(feed, now) : null;
  let wip = 0;
  let queue = 0;
  let waiting = 0;
  let ok = 0;
  let failed = 0;
  let lastCompletionAt: number | null = null;
  for (const it of items) {
    if (it.status === "running") wip++;
    else if (it.status === "queued") queue++;
    else if (isWaiting(it) && !it.ambient) waiting++;
    if (it.status === "done" && it.finishedAt !== null && it.finishedAt <= now) {
      lastCompletionAt = Math.max(lastCompletionAt ?? -Infinity, it.finishedAt);
    }
    if (w && inWindow(it.finishedAt, w)) {
      if (it.status === "done") ok++;
      else if (it.status === "failed") failed++;
    }
  }
  const done = items.filter((it) => it.status === "done");
  const capacity = actors.filter((a) => a.baseState !== "OFFLINE").length;
  return {
    groupId,
    wip,
    queue,
    waiting,
    waits: waitsOf({ items, missing: feed.missing }, now),
    arrivalsPerHour: ratePerHour(items, (it) => it.createdAt, w),
    workArrivalsPerHour: ratePerHour(items.filter((it) => !it.ambient), (it) => it.createdAt, w),
    throughputPerHour: ratePerHour(done, (it) => it.finishedAt, w),
    okInWindow: ok,
    failedInWindow: failed,
    errorRate: runsKnown && ok + failed > 0 ? failed / (ok + failed) : null,
    lastCompletionAt,
    capacity,
    overload: runsKnown && capacity > 0 ? (wip + queue) / capacity : null,
  };
}

/**
 * Signals by department id, plus `COMPANY` (every item, including those of no known department, and every
 * worker). A department appears when it has a worker in the roster or an item in the feed; a department
 * that is absent has nothing to show, and every consumer renders it as N/A.
 */
export function signalsOf(feed: WorkFeed, roster: readonly Actor[], now: number): Record<string, GroupSignals> {
  const itemsBy = new Map<DepartmentId, WorkItem[]>();
  const actorsBy = new Map<DepartmentId, Actor[]>();
  const add = <T>(m: Map<DepartmentId, T[]>, k: DepartmentId, v: T) => {
    const list = m.get(k);
    if (list) list.push(v);
    else m.set(k, [v]);
  };
  for (const it of feed.items) if (it.groupId !== null) add(itemsBy, it.groupId, it);
  for (const a of roster) if (a.department !== undefined && a.department !== null) add(actorsBy, a.department, a);
  const out: Record<string, GroupSignals> = {};
  for (const id of DEPARTMENT_IDS) {
    if (!itemsBy.has(id) && !actorsBy.has(id)) continue;
    out[id] = groupSignals(id, itemsBy.get(id) ?? [], actorsBy.get(id) ?? [], feed, now);
  }
  out[COMPANY] = groupSignals(COMPANY, feed.items, roster, feed, now);
  return out;
}
