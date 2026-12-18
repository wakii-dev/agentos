/**
 * Following a resumable stream through the host (R-1 teach events, R-16 run
 * events): the host opens `GET …/events` with the bearer and relays the raw
 * text; this module turns it into [`SseEvent`]s and RECONNECTS from the last id
 * it saw (`Last-Event-ID`), so a dropped connection loses nothing and applies
 * nothing twice (spec D-13: "mất kết nối ⇒ nối lại từ Last-Event-ID").
 *
 * Listeners are attached BEFORE the stream is opened and early chunks are
 * queued — the same rule `api.ts::relayStream` follows — otherwise the first
 * replayed events of a fast stream would fall in the gap between `invoke` and
 * its handle.
 */
import { type StreamChunk, type StreamEnd, type StreamHandle, onStreamChunk, onStreamEnd } from "./ipc";
import { type SseEvent, parseSseEvents } from "./sseEvents";

/** Opens one connection, resuming after `lastEventId` when given. */
export type OpenStream = (lastEventId: string | undefined) => Promise<StreamHandle>;

/** Backoff before reconnect attempt `n` (1-based): exponential, capped, with jitter. */
export function reconnectDelayMs(attempt: number, random: () => number = Math.random): number {
  const base = Math.min(500 * 2 ** Math.max(0, attempt - 1), 15_000);
  return Math.round(base / 2 + random() * (base / 2));
}

/**
 * Runs ONE connection to its end. Resolves when the host ends the stream
 * cleanly, rejects with the host's `code:detail` when it failed.
 */
export async function followOnce(
  open: () => Promise<StreamHandle>,
  onEvent: (event: SseEvent) => void,
): Promise<void> {
  const state: { id: string | null; buffer: string; end: StreamEnd | null } = {
    id: null,
    buffer: "",
    end: null,
  };
  const queued: StreamChunk[] = [];
  let resolve!: () => void;
  let reject!: (reason: unknown) => void;
  const finished = new Promise<void>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  const chunk = (piece: StreamChunk): void => {
    if (state.id === null) {
      queued.push(piece);
      return;
    }
    if (piece.stream_id !== state.id) return;
    const parsed = parseSseEvents(state.buffer + piece.text);
    state.buffer = parsed.rest;
    for (const event of parsed.events) onEvent(event);
  };
  const end = (done: StreamEnd): void => {
    if (state.id === null) {
      state.end = done;
      return;
    }
    if (done.stream_id !== state.id) return;
    if (done.error) reject(new Error(done.error));
    else resolve();
  };
  const offChunk = await onStreamChunk(chunk);
  const offEnd = await onStreamEnd(end);
  try {
    const handle = await open();
    state.id = handle.stream_id;
    for (const piece of queued.splice(0)) chunk(piece);
    const early = state.end;
    state.end = null;
    if (early) end(early);
    await finished;
  } finally {
    offChunk();
    offEnd();
  }
}

/** A running subscription; `stop()` ends the reconnect loop. */
export type Subscription = { stop(): void };

/**
 * Follows a stream for as long as the caller wants it, reconnecting from the
 * last seen id. `onError` reports each failed connection (the panel shows it);
 * a host that does not know the command keeps failing the same way, which the
 * panel shows instead of a silently empty view.
 */
export function follow(
  open: OpenStream,
  onEvent: (event: SseEvent) => void,
  options: {
    lastEventId?: string;
    onError?: (error: unknown) => void;
    /** `true` for an answer another try cannot change: reported once, then no more connections. */
    isFinal?: (error: unknown) => boolean;
    sleep?: (ms: number) => Promise<void>;
    maxAttempts?: number;
  } = {},
): Subscription {
  let stopped = false;
  let lastId = options.lastEventId;
  const sleep = options.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  const maxAttempts = options.maxAttempts ?? Number.POSITIVE_INFINITY;
  void (async () => {
    for (let attempt = 1; !stopped && attempt <= maxAttempts; attempt += 1) {
      try {
        await followOnce(
          () => open(lastId),
          (event) => {
            if (stopped) return;
            if (event.id) lastId = event.id;
            onEvent(event);
            attempt = 0; // progress made: the next drop starts the backoff again
          },
        );
      } catch (error: unknown) {
        if (stopped) return;
        options.onError?.(error);
        if (options.isFinal?.(error)) return;
      }
      if (!stopped) await sleep(reconnectDelayMs(Math.max(1, attempt)));
    }
  })();
  return {
    stop() {
      stopped = true;
    },
  };
}
