/**
 * Minimal SSE-over-fetch reader for the read-only live adapter.
 *
 * Re-implements the portal pattern (services/ui-v2/src/lib/sse.ts) without its auth/CSRF
 * plumbing: GET only, cookies via `credentials: "include"`, frames `event: <name>\ndata: <json>\n
 * id: <seq>\n\n`, multiple `data:` lines joined with "\n", frames split across network chunks are
 * buffered until the blank line. `subscribeSse` reconnects with exponential backoff + jitter and
 * replays from `Last-Event-ID` (the server's monotonic seq) so a dropped connection loses nothing.
 */

export interface SseEvent {
  event: string;
  data: unknown;
  /** `id:` field of the frame (server seq) — sent back as `Last-Event-ID` on reconnect. */
  id?: string;
}

export class SseHttpError extends Error {
  constructor(public readonly status: number, statusText: string) {
    super(`HTTP ${status} ${statusText}`.trim());
    this.name = "SseHttpError";
  }
}

export type FetchLike = (input: string, init?: RequestInit) => Promise<Response>;

/** Parse one frame. `null` when it carries nothing (comment / keep-alive). */
export function parseSseFrame(raw: string): SseEvent | null {
  let event = "";
  let id: string | undefined;
  const dataLines: string[] = [];
  for (const line of raw.split(/\r?\n/)) {
    if (!line || line.startsWith(":")) continue;
    const sep = line.indexOf(":");
    const field = sep === -1 ? line : line.slice(0, sep);
    let value = sep === -1 ? "" : line.slice(sep + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "event") event = value;
    else if (field === "data") dataLines.push(value);
    else if (field === "id") id = value;
  }
  if (!event && dataLines.length === 0) return null;
  const text = dataLines.join("\n");
  let data: unknown = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = text; // not JSON → keep the raw string, never drop a frame silently
    }
  }
  const out: SseEvent = { event: event || "message", data };
  if (id !== undefined) out.id = id;
  return out;
}

function nextBoundary(buf: string): { at: number; len: number } | null {
  const lf = buf.indexOf("\n\n");
  const crlf = buf.indexOf("\r\n\r\n");
  if (lf === -1 && crlf === -1) return null;
  if (crlf !== -1 && (lf === -1 || crlf < lf)) return { at: crlf, len: 4 };
  return { at: lf, len: 2 };
}

/** Split a buffer into complete frames + the unterminated remainder. */
export function splitFrames(buf: string): { frames: string[]; rest: string } {
  const frames: string[] = [];
  let rest = buf;
  for (let edge = nextBoundary(rest); edge; edge = nextBoundary(rest)) {
    frames.push(rest.slice(0, edge.at));
    rest = rest.slice(edge.at + edge.len);
  }
  return { frames, rest };
}

function isAbort(err: unknown): boolean {
  return typeof err === "object" && err !== null && (err as { name?: string }).name === "AbortError";
}

export interface StreamOptions {
  signal: AbortSignal;
  headers?: Record<string, string>;
  onEvent: (event: SseEvent) => void;
  fetchImpl?: FetchLike;
}

const defaultFetch: FetchLike = (input, init) => globalThis.fetch(input, init);

/** Read one stream until the server closes it. Abort = clean stop (resolves); HTTP errors throw. */
export async function streamSse(url: string, opts: StreamOptions): Promise<void> {
  const { signal, onEvent, fetchImpl = defaultFetch } = opts;
  let res: Response;
  try {
    res = await fetchImpl(url, {
      method: "GET",
      headers: { ...opts.headers, Accept: "text/event-stream" },
      signal,
      credentials: "include",
    });
  } catch (err) {
    if (isAbort(err)) return;
    throw err;
  }
  if (!res.ok) throw new SseHttpError(res.status, res.statusText);
  if (!res.body) throw new SseHttpError(500, "No stream body");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  try {
    for (;;) {
      const { done, value } = await reader.read();
      if (signal.aborted) return;
      if (done) break;
      buf += decoder.decode(value, { stream: true });
      const { frames, rest } = splitFrames(buf);
      buf = rest;
      for (const raw of frames) {
        const frame = parseSseFrame(raw);
        if (frame) onEvent(frame);
        if (signal.aborted) return;
      }
    }
    const tail = parseSseFrame(buf + decoder.decode());
    if (tail) onEvent(tail);
  } catch (err) {
    if (isAbort(err)) return;
    throw err;
  } finally {
    await reader.cancel().catch(() => undefined);
  }
}

export interface SubscribeOptions extends StreamOptions {
  lastEventId?: string;
  /** 4xx other than 408/429 — not retryable, the loop stops. */
  onFatal?: (error: SseHttpError) => void;
  onConnection?: (state: "open" | "retrying") => void;
  maxDelayMs?: number;
  /** 0..1 source for the backoff jitter (injectable for tests). */
  jitter?: () => number;
}

function isFatal(err: unknown): err is SseHttpError {
  return err instanceof SseHttpError && err.status >= 400 && err.status < 500 && err.status !== 408 && err.status !== 429;
}

/** Subscribe with auto-reconnect; resumes from the last seen `id` via `Last-Event-ID`. */
export async function subscribeSse(url: string, opts: SubscribeOptions): Promise<void> {
  const { signal, onEvent, onFatal, onConnection, maxDelayMs = 15_000, jitter = Math.random } = opts;
  let lastId = opts.lastEventId;
  for (let attempt = 0; !signal.aborted; attempt += 1) {
    try {
      onConnection?.("open");
      await streamSse(url, {
        signal,
        fetchImpl: opts.fetchImpl,
        headers: lastId ? { ...opts.headers, "Last-Event-ID": lastId } : opts.headers,
        onEvent: (event) => {
          if (event.id !== undefined) lastId = event.id;
          attempt = 0;
          onEvent(event);
        },
      });
    } catch (err) {
      if (isFatal(err)) {
        onFatal?.(err);
        return;
      }
    }
    if (signal.aborted) return;
    onConnection?.("retrying");
    const base = Math.min(maxDelayMs, 500 * 2 ** Math.min(attempt, 6));
    await new Promise<void>((resolve) => {
      const timer = setTimeout(resolve, base / 2 + jitter() * (base / 2));
      signal.addEventListener("abort", () => { clearTimeout(timer); resolve(); }, { once: true });
    });
  }
}
