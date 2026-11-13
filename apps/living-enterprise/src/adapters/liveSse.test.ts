// @vitest-environment node
import { describe, expect, it, vi } from "vitest";
import { SseHttpError, parseSseFrame, splitFrames, streamSse, subscribeSse, type SseEvent } from "./liveSse";

const enc = new TextEncoder();

/** A Response whose body emits the given chunks (optionally failing on abort like a real socket). */
function streamResponse(chunks: string[], init?: { status?: number; signal?: AbortSignal | null; hold?: boolean }): Response {
  const status = init?.status ?? 200;
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(enc.encode(c));
      if (!init?.hold) controller.close();
      init?.signal?.addEventListener("abort", () => {
        try { controller.error(Object.assign(new Error("aborted"), { name: "AbortError" })); } catch { /* already closed */ }
      });
    },
  });
  return new Response(status === 200 ? body : null, { status, statusText: status === 200 ? "OK" : "Nope" });
}

describe("parseSseFrame", () => {
  it("parses event / data / id, decodes JSON", () => {
    expect(parseSseFrame('event: run.created\ndata: {"event":"run.created","run_id":"r1"}\nid: 7')).toEqual({ event: "run.created", data: { event: "run.created", run_id: "r1" }, id: "7" });
  });
  it("joins multiple data lines with \\n and keeps non-JSON raw", () => {
    expect(parseSseFrame("data: line one\ndata: line two")).toEqual({ event: "message", data: "line one\nline two" });
  });
  it("returns null for comments / keep-alives and null data for an empty data line", () => {
    expect(parseSseFrame(": ping")).toBeNull();
    expect(parseSseFrame("")).toBeNull();
    expect(parseSseFrame("event: heartbeat\ndata:")).toEqual({ event: "heartbeat", data: null });
    expect(parseSseFrame("event:nospace\ndata:{\"a\":1}")).toEqual({ event: "nospace", data: { a: 1 } });
  });
});

describe("splitFrames", () => {
  it("returns complete frames and keeps the unterminated remainder (LF and CRLF)", () => {
    const { frames, rest } = splitFrames("event: a\ndata: 1\n\nevent: b\r\ndata: 2\r\n\r\nevent: c\ndata: 3");
    expect(frames).toEqual(["event: a\ndata: 1", "event: b\r\ndata: 2"]);
    expect(rest).toBe("event: c\ndata: 3");
    expect(splitFrames("")).toEqual({ frames: [], rest: "" });
  });
});

describe("streamSse", () => {
  it("emits frames in order even when a frame is split across chunks, then the unterminated tail", async () => {
    const chunks = ["event: run.created\ndata: {\"n\":1}\nid: 1\n\nevent: run.succ", "eeded\ndata: {\"n\":2}\nid: 2\n\n: ping\n\nevent: tail\ndata: {\"n\":3}"];
    const fetchImpl = vi.fn(async () => streamResponse(chunks));
    const seen: SseEvent[] = [];
    await streamSse("/bff/api/runs/stream", { signal: new AbortController().signal, fetchImpl, onEvent: (e) => seen.push(e) });
    expect(seen.map((e) => e.event)).toEqual(["run.created", "run.succeeded", "tail"]);
    expect(seen.map((e) => e.id)).toEqual(["1", "2", undefined]);
    expect(seen[2].data).toEqual({ n: 3 });
    const [url, init] = fetchImpl.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/bff/api/runs/stream");
    expect(init.method).toBe("GET");
    expect(init.credentials).toBe("include");
    expect((init.headers as Record<string, string>).Accept).toBe("text/event-stream");
  });

  it("throws SseHttpError on a non-2xx response and resolves cleanly on abort", async () => {
    await expect(streamSse("/x", { signal: new AbortController().signal, fetchImpl: async () => streamResponse([], { status: 401 }), onEvent: () => {} }))
      .rejects.toBeInstanceOf(SseHttpError);
    const ac = new AbortController();
    const p = streamSse("/x", { signal: ac.signal, fetchImpl: async (_u, init) => streamResponse(["event: a\ndata: 1\n\n"], { hold: true, signal: init?.signal }), onEvent: () => ac.abort() });
    await expect(p).resolves.toBeUndefined();
  });
});

describe("subscribeSse", () => {
  it("reconnects with Last-Event-ID = last seen id, and stops on abort", async () => {
    const ac = new AbortController();
    const headersSeen: (Record<string, string> | undefined)[] = [];
    let call = 0;
    const fetchImpl = vi.fn(async (_url: string, init?: RequestInit) => {
      headersSeen.push(init?.headers as Record<string, string> | undefined);
      call += 1;
      if (call === 1) return streamResponse(["event: a\ndata: 1\nid: 11\n\nevent: b\ndata: 2\nid: 12\n\n"]);
      ac.abort();
      return streamResponse([]);
    });
    const states: string[] = [];
    const seen: string[] = [];
    await subscribeSse("/s", { signal: ac.signal, fetchImpl, maxDelayMs: 2, jitter: () => 0, onEvent: (e) => seen.push(e.event), onConnection: (s) => states.push(s) });
    expect(seen).toEqual(["a", "b"]);
    expect(headersSeen[0]?.["Last-Event-ID"]).toBeUndefined();
    expect(headersSeen[1]?.["Last-Event-ID"]).toBe("12");
    expect(states).toEqual(["open", "retrying", "open"]);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
  });

  it("stops on a fatal 4xx (onFatal) but retries a 503", async () => {
    const fatal = vi.fn();
    await subscribeSse("/s", { signal: new AbortController().signal, fetchImpl: async () => streamResponse([], { status: 403 }), onEvent: () => {}, onFatal: fatal });
    expect(fatal).toHaveBeenCalledTimes(1);
    expect(fatal.mock.calls[0][0]).toMatchObject({ status: 403 });

    const ac = new AbortController();
    let n = 0;
    const fetchImpl = vi.fn(async () => { n += 1; return n === 1 ? streamResponse([], { status: 503 }) : streamResponse(["event: ok\ndata: 1\n\n"]); });
    const seen: string[] = [];
    await subscribeSse("/s", { signal: ac.signal, fetchImpl, maxDelayMs: 2, jitter: () => 0, onEvent: (e) => { seen.push(e.event); ac.abort(); }, onFatal: fatal });
    expect(seen).toEqual(["ok"]);
    expect(fetchImpl).toHaveBeenCalledTimes(2);
    expect(fatal).toHaveBeenCalledTimes(1);
  });
});
