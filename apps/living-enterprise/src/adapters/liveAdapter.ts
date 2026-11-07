/**
 * Live adapter — READ-ONLY bridge from a running AgentOS portal (BFF) to the store.
 *
 *   mode === "live" ──► GET /bff/api/workers?limit=50 ──► mapWorkers ──► store.workers
 *                   ──► GET /bff/api/metrics/value/summary ──► store.liveSummary
 *                   ──► GET /bff/api/runs/stream (SSE) ──► RunResolver ──► store.liveStates
 *
 * Never POSTs, never triggers a workflow. Every failure surfaces as `live.state = "error"` with a
 * short code (`unauthorized` | `forbidden` | `not_found` | `http_<status>` | `network` |
 * `bad_payload`) the UI translates — there is NO fallback to simulated data in live mode.
 * Switching back to demo aborts everything and re-connects the demo adapter.
 */
import { useEffect } from "react";
import type { WorkerState } from "@/domain/types";
import { useStore, type LiveStatus } from "@/engine/store";
import { getLocale } from "@/i18n";
import { createDemoAdapter } from "./demoAdapter";
import {
  RunResolver, TRANSIENT_STATES, isValueSummary, isWorkerPage, mapSummary, mapWorkers, workflowIndex,
  type RunEnvelope,
} from "./liveMapping";
import { SseHttpError, subscribeSse, type FetchLike, type SseEvent } from "./liveSse";

export const BFF_BASE = "/bff/api";
/** Wall-clock hold before COMPLETED / COLLABORATING fades back to IDLE (no idle event exists). */
export const LIVE_STATE_HOLD_MS = 30_000;
const PERIOD_DAYS = 30;

export interface LiveSessionDeps {
  fetchImpl?: FetchLike;
  now?: () => number;
  /** Backoff jitter source for the SSE reconnect (tests pass a constant). */
  jitter?: () => number;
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

  const setLive = (live: LiveStatus, workers?: ReturnType<typeof mapWorkers>, next?: Record<string, WorkerState>) => {
    if (!disposed) useStore.getState().setLive(live, workers, next);
  };
  const fail = (err: unknown) => {
    if (disposed || ac.signal.aborted) return;
    setLive({ state: "error", message: codeFor(err) });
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
    const hit = resolver.resolve({ ...env, event: env.event || ev.event });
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

  async function run(): Promise<void> {
    setLive({ state: "connecting" });
    const page = await getJson("/workers?limit=50");
    if (!isWorkerPage(page)) throw new Error("bad_payload");
    const to = now();
    const period = { from: isoDate(to - PERIOD_DAYS * 86_400_000), to: isoDate(to) };
    const workers = mapWorkers(page.items, period);
    baseStates = Object.fromEntries(workers.map((w) => [w.id, w.baseState]));
    states = { ...baseStates };
    setLive({ state: "connecting" }, workers, states);

    const summary = await getJson("/metrics/value/summary");
    if (!isValueSummary(summary)) throw new Error("bad_payload");
    if (!disposed) useStore.getState().setLiveSummary(mapSummary(summary));

    const resolver = new RunResolver(workflowIndex(workers, page.items));
    setLive({ state: "connected", lastEventAt: now() }, undefined, states);
    await subscribeSse(`${BFF_BASE}/runs/stream`, {
      signal: ac.signal,
      fetchImpl,
      jitter: deps.jitter,
      headers: { "Accept-Language": getLocale() },
      onEvent: (ev) => applyEvent(resolver, ev),
      onFatal: fail,
      onConnection: (st) => { if (st === "retrying") setLive({ state: "connecting", message: "reconnecting" }); },
    });
  }

  run().catch(fail);

  return () => {
    disposed = true;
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
