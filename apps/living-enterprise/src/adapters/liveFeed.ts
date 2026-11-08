/**
 * Live Mode's WorkFeed (spec R-28, T-11): runs and pending approvals read every 30 s (GET only), with the
 * SSE run events applied in between, handed to the store with `setLiveFeed`. Features read it through
 * `selectFeed` (engine/feed.ts), which applies the assumption table; nothing here reads that table.
 *
 *   missing   always: slaTargets, delayRates, teamCost, setupCost (the platform has none; the table fills
 *             them in selectFeed) and waitData (no "waiting for data" on the platform)
 *             + runs / approvals when that read failed (no stale numbers) · summary when not read
 *             · stream while the event stream is not open (between reads nothing is interpolated)
 *   asOf      the last time the data changed: a read finishing or an event applied (ms epoch)
 *   events    `run.created` adds a running item; `run.<status>` sets the status (same vocabulary as
 *             `runs.status`); the event's `ts` is the time, else the time it arrived. Events seen while a
 *             read is in flight are applied again on top of its result, so none is lost.
 *   failures  each source on its own (LIVEFIX, liveSources.ts): 403 ⇒ that field missing and the source is not asked
 *             again this session; network / 5xx / 408 / 429 ⇒ missing and read again after a backoff with jitter
 *             (1 s, 2 s, 4 s … never later than the 30 s period); 401 ⇒ `onUnauthorized`, the reads stop.
 */
import { ASSUMABLE_FIELDS, type FeedField, type WorkFeed, type WorkItem } from "@/domain/types";
import { isRecord, type RunEnvelope, type RunGroupIndex } from "./liveMapping";
import { readApprovals, withApprovals, type PortalApproval } from "./liveApprovals";
import { parseTime, readRuns, workStatusOfRun, type GetJson, type RunsRead } from "./liveRuns";
import { failureOf, issueOf, retryDelayMs, type SourceIssue } from "./liveSources";

/** Re-read period for runs and approvals (spec: "đọc lại mỗi 30 giây"). */
export const LIVE_REFRESH_MS = 30_000;
/** Events kept for replay on top of an in-flight read. */
const REPLAY_MAX = 1_000;

/** Fields the platform never has in Live Mode. */
export const ALWAYS_MISSING: readonly FeedField[] = [...ASSUMABLE_FIELDS, "waitData"];

export interface LiveReads {
  runs: RunsRead | null;
  approvals: PortalApproval[] | null;
  summary: boolean;
  stream: boolean;
}

export function missingOf(reads: LiveReads): Set<FeedField> {
  const missing = new Set<FeedField>(ALWAYS_MISSING);
  if (!reads.runs) missing.add("runs");
  if (!reads.approvals) missing.add("approvals");
  if (!reads.summary) missing.add("summary");
  if (!reads.stream) missing.add("stream");
  return missing;
}

export function buildLiveFeed(reads: LiveReads, asOf: number): WorkFeed {
  const runs = reads.runs?.items ?? [];
  return {
    mode: "live",
    asOf,
    items: reads.approvals ? withApprovals(runs, reads.approvals) : [...runs],
    missing: missingOf(reads),
    historyFrom: reads.runs ? reads.runs.historyFrom : null,
    assumptions: null,
  };
}

const VERB_EXTRA: Record<string, WorkItem["status"]> = { created: "running", login_resolved: "running", resumed: "running" };

/**
 * One `run.*` event on the items; the same array when it changes nothing (not a run event, no run id, a
 * verb that is not a status). `receivedAt` is used when the envelope has no `ts`.
 */
export function applyRunEvent(items: readonly WorkItem[], env: RunEnvelope, groups: RunGroupIndex, receivedAt: number): readonly WorkItem[] {
  if (!env.event.startsWith("run.")) return items;
  const verb = env.event.slice(4);
  const status = VERB_EXTRA[verb] ?? workStatusOfRun(verb);
  const data = isRecord(env.data) ? env.data : {};
  const runId = typeof env.run_id === "string" ? env.run_id : typeof data.run_id === "string" ? data.run_id : null;
  if (!status || !runId) return items;
  const at = parseTime(env.ts) ?? receivedAt;
  const idx = items.findIndex((it) => it.id === runId);
  if (idx === -1) {
    if (verb !== "created") return items; // a run we never saw start: the next read brings it with its real times
    const workflowId = typeof data.workflow_id === "string" ? data.workflow_id : null;
    const group = workflowId ? groups.get(workflowId) : undefined;
    return [{ id: runId, groupId: group?.groupId ?? null, workerIds: group ? [...group.workerIds] : [], status, createdAt: at, startedAt: at, finishedAt: null, waitingSince: null, workflowId }, ...items];
  }
  const prev = items[idx];
  if (prev.status === status) return items;
  const next: WorkItem = {
    ...prev,
    status,
    finishedAt: status === "done" || status === "failed" ? at : null,
    waitingSince: status === "waiting_approval" || status === "waiting_login" ? at : null,
  };
  if (status !== "waiting_approval") delete next.approverRole;
  const out = [...items];
  out[idx] = next;
  return out;
}

export interface LiveFeedDeps {
  getJson: GetJson;
  groups: RunGroupIndex;
  now: () => number;
  publish: (feed: WorkFeed) => void;
  /** Whether the summary has been read (liveAdapter.ts reads it; `setSummary` follows it afterwards). */
  summary: boolean;
  /** A status value the feed does not know (the run is left out); called once per value. */
  onUnknownStatus?: (status: string, count: number) => void;
  /** After each read of a source: `null` = read, else why it is N/A (LIVEFIX: every source degrades on its own). */
  onHealth?: (source: "runs" | "approvals", issue: SourceIssue | null) => void;
  /** A source answered 401: the session is gone. The feed stops reading; the caller shows the login flow. */
  onUnauthorized?: (err: unknown) => void;
  /** 0..1 source for the retry jitter (tests pass a constant). */
  jitter?: () => number;
}

export interface LiveFeedSession {
  /** One read of runs + approvals now; resolves when published. */
  refresh(): Promise<void>;
  /** The summary was read (true) or is not available (false). */
  setSummary(ok: boolean): void;
  /** An SSE frame's envelope. */
  onEvent(env: RunEnvelope): void;
  /** The event stream opened (true) or dropped (false). */
  setStream(open: boolean): void;
  dispose(): void;
}

/** Reads now, then every LIVE_REFRESH_MS after the previous read finished (reads never overlap). */
export function startLiveFeed(deps: LiveFeedDeps): LiveFeedSession {
  const reads: LiveReads = { runs: null, approvals: null, summary: deps.summary, stream: false };
  let items: readonly WorkItem[] = [];
  let replay: RunEnvelope[] = [];
  let replayAt: number[] = [];
  let inFlight: Promise<void> | null = null;
  let timer: ReturnType<typeof setTimeout> | null = null;
  let disposed = false;
  const warned = new Set<string>();
  /** Sources the platform refused (403): not asked again this session. */
  const refused = new Set<"runs" | "approvals">();
  let halted = false; // a 401: no more reads
  let transient = false; // a read of this round failed in a way worth retrying soon
  let failures = 0; // consecutive rounds with a transient failure
  let nextDelay = LIVE_REFRESH_MS;

  const publish = () => {
    if (disposed) return;
    deps.publish({
      mode: "live", asOf: deps.now(), items: [...items], missing: missingOf(reads),
      historyFrom: reads.runs ? reads.runs.historyFrom : null, assumptions: null,
    });
  };

  const rebuild = () => {
    let next: readonly WorkItem[] = buildLiveFeed(reads, 0).items;
    replay.forEach((env, i) => { next = applyRunEvent(next, env, deps.groups, replayAt[i]); });
    items = next;
  };

  /** One source: its value, or null when it is refused / failed (the reason goes to `onHealth`). Never throws. */
  async function readSource<T>(source: "runs" | "approvals", run: () => Promise<T>): Promise<T | null> {
    if (refused.has(source)) return null;
    try {
      const value = await run();
      if (!disposed) deps.onHealth?.(source, null);
      return value;
    } catch (err) {
      if (disposed) return null;
      const failure = failureOf(err);
      if (failure === "unauthorized") { halted = true; deps.onUnauthorized?.(err); return null; }
      if (failure === "forbidden") refused.add(source);
      if (failure === "transient") transient = true;
      deps.onHealth?.(source, issueOf(failure));
      return null;
    }
  }

  async function read(): Promise<void> {
    replay = [];
    replayAt = [];
    transient = false;
    const [runs, approvals] = await Promise.all([
      readSource("runs", () => readRuns(deps.getJson, deps.groups, deps.now())),
      readSource("approvals", () => readApprovals(deps.getJson)),
    ]);
    if (disposed) return;
    nextDelay = transient ? Math.min(LIVE_REFRESH_MS, retryDelayMs(failures++, LIVE_REFRESH_MS, deps.jitter)) : LIVE_REFRESH_MS;
    if (!transient) failures = 0;
    reads.runs = runs;
    reads.approvals = approvals;
    for (const [status, count] of Object.entries(reads.runs?.unknownStatuses ?? {})) {
      if (!warned.has(status)) { warned.add(status); deps.onUnknownStatus?.(status, count); }
    }
    rebuild();
    replay = [];
    replayAt = [];
    publish();
  }

  const schedule = () => {
    if (disposed || halted) return;
    timer = setTimeout(() => { timer = null; void session.refresh(); }, nextDelay);
  };

  const session: LiveFeedSession = {
    setSummary(ok) {
      if (disposed || reads.summary === ok) return;
      reads.summary = ok;
      publish();
    },
    refresh() {
      if (disposed) return Promise.resolve();
      if (inFlight) return inFlight;
      if (timer) { clearTimeout(timer); timer = null; }
      inFlight = read().finally(() => { inFlight = null; schedule(); });
      return inFlight;
    },
    onEvent(env) {
      if (disposed) return;
      const at = deps.now();
      if (inFlight && replay.length < REPLAY_MAX) { replay.push(env); replayAt.push(at); }
      const next = applyRunEvent(items, env, deps.groups, at);
      if (!reads.stream) reads.stream = true; // a frame arrived: the stream is open
      else if (next === items) return;
      items = next;
      publish();
    },
    setStream(open) {
      if (disposed || reads.stream === open) return;
      reads.stream = open;
      publish();
    },
    dispose() {
      disposed = true;
      if (timer) clearTimeout(timer);
      timer = null;
    },
  };
  void session.refresh();
  return session;
}
