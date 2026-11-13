/**
 * Named SSE events — `id:` / `event:` / `data:` kept, for the two streams that
 * are resumed by id (spec teach-recorded-workflow-e2e D-13):
 *
 *   • `GET /teach/{id}/events` — `id` = `teach_session_events.seq`, `event` =
 *     the kind, `data` = one TeachSessionEvent;
 *   • `GET /runs/{run_id}/events` — `id` = the bus event id, `event` = the kind,
 *     `data` = the ADR-0005 envelope `{event, data, ts, …}`.
 *
 * `api.ts::parseFrames` reads the chat's AI-SDK stream, whose frames carry a
 * `type` and whose `id` nobody needs. These two streams are the opposite: the
 * `id` IS the resume point (`Last-Event-ID`), so they get their own reader
 * rather than bending that one. Pure — the host relays raw text, this decides.
 */

/** One complete SSE event. `data` is the raw (joined) data text. */
export type SseEvent = {
  readonly id: string | null;
  readonly event: string;
  readonly data: string;
};

export type ParsedSse = {
  readonly events: SseEvent[];
  /** Text after the last complete event; feed it back with the next chunk. */
  readonly rest: string;
};

function boundary(buffer: string): { at: number; len: number } | null {
  const lf = buffer.indexOf("\n\n");
  const crlf = buffer.indexOf("\r\n\r\n");
  if (lf === -1 && crlf === -1) return null;
  if (crlf !== -1 && (lf === -1 || crlf < lf)) return { at: crlf, len: 4 };
  return { at: lf, len: 2 };
}

function readBlock(block: string): SseEvent | null {
  let id: string | null = null;
  let event = "message";
  const data: string[] = [];
  for (const line of block.split(/\r?\n/)) {
    // Comments (`: ping`) are the heartbeat: nothing to apply.
    if (!line || line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "id") id = value;
    else if (field === "event") event = value || "message";
    else if (field === "data") data.push(value);
  }
  if (data.length === 0) return null;
  return { id, event, data: data.join("\n") };
}

/** Splits a buffer into complete events, keeping the incomplete tail. */
export function parseSseEvents(buffer: string): ParsedSse {
  const events: SseEvent[] = [];
  let rest = buffer;
  for (let edge = boundary(rest); edge; edge = boundary(rest)) {
    const parsed = readBlock(rest.slice(0, edge.at));
    rest = rest.slice(edge.at + edge.len);
    if (parsed) events.push(parsed);
  }
  return { events, rest };
}

/** The data of an event as a JSON object, or `null` (never throws). */
export function jsonObject(data: string): Record<string, unknown> | null {
  try {
    const value: unknown = JSON.parse(data);
    return typeof value === "object" && value !== null && !Array.isArray(value)
      ? (value as Record<string, unknown>)
      : null;
  } catch {
    return null;
  }
}
