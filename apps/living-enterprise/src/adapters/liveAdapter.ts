/**
 * Live adapter — READ-ONLY bridge from a running AgentOS portal (BFF) to the store.
 *
 *   mode === "live" ──► GET /bff/api/workers?limit=50 (+ next_cursor, ≤ 10 pages) ──► mapWorkers ──► store.workers
 *                   ──► GET /bff/api/metrics/value/summary ──► store.liveSummary
 *                   ──► GET /bff/api/runs/stream (SSE) ──► RunResolver ──► store.liveStates
 *                   ──► GET /bff/api/v2/runs + /bff/api/approvals every 30 s, + the SSE events
 *                       ──► liveFeed.ts ──► store.liveFeed (Round 3 WorkFeed, read through selectFeed)
 *
 * Never POSTs, never triggers a workflow. There is NO fallback to simulated data in live mode, and each
 * source degrades on its own (liveSources.ts): a 401 anywhere stops the session and goes through the same
 * portal login redirect as boot (session.ts `redirectToLogin`, back to this page), not the error state;
 * a malformed roster is `live.state = "error"` / `bad_payload`; a 403 on the roster,
 * summary, runs, approvals or stream makes only that source N/A with a visible reason; network / 5xx is N/A
 * and retried with backoff + jitter. A failing source marks only its own field missing in the feed.
 * Switching back to demo aborts everything and re-connects the demo adapter.
 */
import { useEffect } from "react";
import type { WorkerState } from "@/domain/types";
import { useStore, type LiveStatus } from "@/engine/store";
import { getLocale } from "@/i18n";
import { createDemoAdapter } from "./demoAdapter";
import {
  RunResolver, TRANSIENT_STATES, isValueSummary, isWorkerPage, mapSummary, mapWorkers, runGroupIndex, workflowIndex,
  type PortalWorker, type PortalWorkerPage, type RunEnvelope,
} from "./liveMapping";
import { APPROVALS_PATH } from "./liveApprovals";
import { startLiveFeed, type LiveFeedSession } from "./liveFeed";
import { SseHttpError, subscribeSse, type FetchLike, type SseEvent } from "./liveSse";
import { failureOf, issueOf, retryTransient, useLiveSources, type LiveSource, type SourceIssue } from "./liveSources";
import { redirectToLogin } from "./session";

export const BFF_BASE = "/bff/api";
/** Every endpoint Live Mode reads (all GET), as listed in Settings. */
export const LIVE_ENDPOINTS: readonly string[] = [
  `${BFF_BASE}/workers`, `${BFF_BASE}/metrics/value/summary`, `${BFF_BASE}/runs/stream`,
  `${BFF_BASE}/v2/runs`, `${BFF_BASE}${APPROVALS_PATH.split("?")[0]}`,
];
/** Wall-clock hold before COMPLETED / COLLABORATING fades back to IDLE (no idle event exists). */
export const LIVE_STATE_HOLD_MS = 30_000;
const PERIOD_DAYS = 30;
/** The roster is read page by page (keyset `next_cursor`), at most this many pages of `WORKERS_PAGE_SIZE`. */
export const WORKERS_PAGE_SIZE = 50;
export const WORKERS_MAX_PAGES = 10;
/** Attempts for a roster page after the first (the first page is retried for as long as the session lives). */
const LATER_PAGE_ATTEMPTS = 3;
const RETRY_MAX_MS = 15_000;
const SUMMARY_RETRY_MAX_MS = 60_000;

export interface LiveSessionDeps {
  fetchImpl?: FetchLike;
  now?: () => number;
  /** Backoff jitter source for the SSE reconnect (tests pass a constant). */
  jitter?: () => number;
  /** A source answered 401. Default: the portal login redirect, back to this page (session.ts `redirectToLogin`). */
  onUnauthorized?: () => void;
}

export function errorCode(status: number): string {
  if (status === 401) return "unauthorized";
  if (status === 403) return "forbidden";
  if (status === 404) return "not_found";
  return `http_${status}`;
}

function codeFor(err: unknown): string {
  if (err instanceof SseHttpError) return errorCode(err.status);
  if (err instanceof SyntaxError) return "bad_payload";
  if (err instanceof Error && err.message === "bad_payload") return "bad_payload";
  return "network";
}

function isoDate(ms: number): string {
  return new Date(ms).toISOString().slice(0, 10);
}

/**
 * Start one live session; returns a disposer that aborts every request/timer. Exported (not
 * only the hook) so the orchestration is testable with a stubbed `fetch`.
 */
export function startLiveSession(deps: LiveSessionDeps = {}): () => void {
  const fetchImpl: FetchLike = deps.fetchImpl ?? ((input, init) => globalThis.fetch(input, init));
  const now = deps.now ?? (() => Date.now());
  const ac = new AbortController();
  const timers = new Map<string, ReturnType<typeof setTimeout>>();
  let states: Record<string, WorkerState> = {};
  let baseStates: Record<string, WorkerState> = {};
  let disposed = false;
  let feed: LiveFeedSession | null = null;
  let summaryRead = false;
  useLiveSources.getState().reset();

  const report = (source: LiveSource, issue: SourceIssue | null) => {
    if (!disposed) useLiveSources.getState().report(source, issue);
  };

  const setLive = (live: LiveStatus, workers?: ReturnType<typeof mapWorkers>, next?: Record<string, WorkerState>) => {
    if (!disposed) useStore.getState().setLive(live, workers, next);
  };
  const fail = (err: unknown) => {
    if (disposed || ac.signal.aborted) return;
    const unauthorized = failureOf(err) === "unauthorized";
    // A 401 is the session ending, not a connection fault: the same login redirect as at boot (session.ts), no error state.
    if (!unauthorized) setLive({ state: "error", message: codeFor(err) });
    // The session is over: stop every read and timer, keep the error on screen.
    feed?.dispose();
    ac.abort();
    for (const t of timers.values()) clearTimeout(t);
    timers.clear();
    if (unauthorized) (deps.onUnauthorized ?? redirectToLogin)();
  };

  async function getJson(path: string): Promise<unknown> {
    const res = await fetchImpl(`${BFF_BASE}${path}`, {
      method: "GET",
      headers: { Accept: "application/json", "Accept-Language": getLocale() },
      credentials: "include",
      signal: ac.signal,
    });
    if (!res.ok) throw new SseHttpError(res.status, res.statusText);
    return res.json();
  }

  const scheduleFade = (workerId: string) => {
    const prev = timers.get(workerId);
    if (prev) clearTimeout(prev);
    timers.set(workerId, setTimeout(() => {
      timers.delete(workerId);
      if (disposed || !TRANSIENT_STATES.has(states[workerId])) return;
      states = { ...states, [workerId]: baseStates[workerId] ?? "IDLE" };
      setLive({ state: "connected", lastEventAt: now() }, undefined, states);
    }, LIVE_STATE_HOLD_MS));
  };

  const applyEvent = (resolver: RunResolver, ev: SseEvent) => {
    const env: RunEnvelope = typeof ev.data === "object" && ev.data !== null && "event" in ev.data
      ? (ev.data as RunEnvelope)
      : { event: ev.event, data: ev.data };
    const named = { ...env, event: env.event || ev.event };
    feed?.onEvent(named);
    const hit = resolver.resolve(named);
    const live: LiveStatus = { state: "connected", lastEventAt: now() };
    if (!hit) { setLive(live); return; }
    const next = { ...states };
    for (const id of hit.workerIds) {
      if (baseStates[id] === "OFFLINE") continue; // an offline colleague never animates
      next[id] = hit.state;
      const t = timers.get(id);
      if (t) { clearTimeout(t); timers.delete(id); }
      if (TRANSIENT_STATES.has(hit.state)) scheduleFade(id);
    }
    states = next;
    setLive(live, undefined, states);
  };

  /** The roster: follows `next_cursor` (bounded). Page 1 is retried while the network / platform is down. */
  async function readRoster(): Promise<{ items: PortalWorker[]; partial: boolean }> {
    const items: PortalWorker[] = [];
    const seenIds = new Set<string>();
    const seenCursors = new Set<string>();
    let path = `/workers?limit=${WORKERS_PAGE_SIZE}`;
    for (let page = 1; page <= WORKERS_MAX_PAGES; page += 1) {
      let body: PortalWorkerPage;
      try {
        body = await retryTransient(async () => {
          const raw = await getJson(path);
          if (!isWorkerPage(raw)) throw new Error("bad_payload");
          return raw;
        }, {
          maxAttempts: page === 1 ? Infinity : LATER_PAGE_ATTEMPTS, maxDelayMs: RETRY_MAX_MS, signal: ac.signal, jitter: deps.jitter,
          onRetry: (err) => { report("workers", "unavailable"); if (page === 1) setLive({ state: "error", message: codeFor(err) }); },
        });
      } catch (err) {
        // The first page decides the session; a later page failing keeps the people already read.
        if (page === 1 || failureOf(err) === "unauthorized" || ac.signal.aborted) throw err;
        return { items, partial: true };
      }
      for (const w of body.items) if (!seenIds.has(w.worker_id)) { seenIds.add(w.worker_id); items.push(w); }
      const cursor = body.next_cursor;
      if (typeof cursor !== "string" || cursor === "") return { items, partial: false };
      if (seenCursors.has(cursor)) return { items, partial: true }; // a cursor that does not advance: stop, say so
      seenCursors.add(cursor);
      path = `/workers?limit=${WORKERS_PAGE_SIZE}&cursor=${encodeURIComponent(cursor)}`;
    }
    return { items, partial: true };
  }

  /** The value summary, on its own: refused ⇒ N/A with a reason; down ⇒ N/A and retried with backoff + jitter. */
  async function readSummary(): Promise<void> {
    try {
      const body = await retryTransient(async () => {
        const raw = await getJson("/metrics/value/summary");
        if (!isValueSummary(raw)) throw new Error("bad_payload");
        return raw;
      }, {
        maxAttempts: Infinity, maxDelayMs: SUMMARY_RETRY_MAX_MS, signal: ac.signal, jitter: deps.jitter,
        onRetry: () => report("summary", "unavailable"),
      });
      if (disposed) return;
      useStore.getState().setLiveSummary(mapSummary(body));
      report("summary", null);
      feed?.setSummary(true);
      summaryRead = true;
    } catch (err) {
      if (disposed || ac.signal.aborted) return;
      const failure = failureOf(err);
      if (failure === "unauthorized") { fail(err); return; }
      report("summary", issueOf(failure));
    }
  }

  async function run(): Promise<void> {
    setLive({ state: "connecting" });
    let roster: { items: PortalWorker[]; partial: boolean };
    let refused = false;
    try {
      roster = await readRoster();
    } catch (err) {
      if (failureOf(err) !== "forbidden") throw err;
      refused = true;
      roster = { items: [], partial: false }; // no right to the roster: an empty office, runs and approvals still read
    }
    if (disposed) return;
    report("workers", refused ? "forbidden" : roster.partial ? "partial" : null);
    const to = now();
    const period = { from: isoDate(to - PERIOD_DAYS * 86_400_000), to: isoDate(to) };
    const workers = mapWorkers(roster.items, period);
    baseStates = Object.fromEntries(workers.map((w) => [w.id, w.baseState]));
    states = { ...baseStates };
    setLive({ state: "connecting" }, workers, states);

    // Independent of the feed and the stream: a refused or failing summary never holds the others back.
    void readSummary();

    const index = workflowIndex(workers, roster.items);
    const resolver = new RunResolver(index);
    feed = startLiveFeed({
      getJson,
      groups: runGroupIndex(workers, index),
      now,
      summary: summaryRead,
      jitter: deps.jitter,
      publish: (f) => { if (!disposed) useStore.getState().setLiveFeed(f); },
      onUnknownStatus: (status, count) => console.warn(`live feed: ${count} run(s) with unknown status "${status}" left out`),
      onHealth: report,
      onUnauthorized: fail,
    });
    setLive({ state: "connected", lastEventAt: now() }, undefined, states);
    // The stream counts as open once its response is in, and as dropped while the loop retries.
    const streamFetch: FetchLike = async (input, init) => {
      const res = await fetchImpl(input, init);
      if (res.ok) { feed?.setStream(true); report("stream", null); }
      return res;
    };
    await subscribeSse(`${BFF_BASE}/runs/stream`, {
      signal: ac.signal,
      fetchImpl: streamFetch,
      jitter: deps.jitter,
      headers: { "Accept-Language": getLocale() },
      onEvent: (ev) => applyEvent(resolver, ev),
      onFatal: (err) => {
        feed?.setStream(false);
        const failure = failureOf(err);
        if (failure === "unauthorized") { fail(err); return; }
        // 403 (no `sse.run`) or another 4xx: no live events, everything else keeps working.
        report("stream", issueOf(failure));
        setLive({ state: "connected", lastEventAt: now() });
      },
      onConnection: (st) => {
        if (st !== "retrying") return;
        feed?.setStream(false);
        report("stream", "unavailable");
        setLive({ state: "connecting", message: "reconnecting" });
      },
    });
  }
  run().catch(fail);

  return () => {
    disposed = true;
    useLiveSources.getState().reset();
    feed?.dispose();
    ac.abort();
    for (const t of timers.values()) clearTimeout(t);
    timers.clear();
  };
}

/** Mount once (App). Follows `store.mode`: live ⇒ start a session; demo ⇒ dispose + demo adapter. */
export function useLiveAdapter(): void {
  useEffect(() => {
    let dispose: (() => void) | null = null;
    const apply = (mode: "demo" | "live") => {
      dispose?.();
      dispose = null;
      if (mode === "live") dispose = startLiveSession();
      else dispose = createDemoAdapter().connect();
    };
    const unsub = useStore.subscribe((s) => s.mode, apply, { fireImmediately: true });
    return () => { unsub(); dispose?.(); };
  }, []);
}
