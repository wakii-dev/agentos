/**
 * Resume after a drop (spec teach-recorded-workflow-e2e D-13): the next
 * connection asks for everything after the last id it applied.
 */
import { afterEach, describe, expect, it, vi } from "vitest";

import type { StreamChunk, StreamEnd } from "./ipc";
import { follow, reconnectDelayMs } from "./liveStream";
import { parseSseEvents } from "./sseEvents";

const bus: { chunk: ((c: StreamChunk) => void)[]; end: ((e: StreamEnd) => void)[] } = { chunk: [], end: [] };

vi.mock("./ipc", () => ({
  onStreamChunk: (handler: (c: StreamChunk) => void) => {
    bus.chunk.push(handler);
    return Promise.resolve(() => {
      bus.chunk = bus.chunk.filter((h) => h !== handler);
    });
  },
  onStreamEnd: (handler: (e: StreamEnd) => void) => {
    bus.end.push(handler);
    return Promise.resolve(() => {
      bus.end = bus.end.filter((h) => h !== handler);
    });
  },
}));

afterEach(() => {
  bus.chunk = [];
  bus.end = [];
});

const emit = (c: StreamChunk) => bus.chunk.forEach((h) => h(c));
const finish = (e: StreamEnd) => bus.end.forEach((h) => h(e));

describe("sse parsing", () => {
  it("keeps id, event and data, skips pings and holds an incomplete tail", () => {
    const parsed = parseSseEvents('id: 7\nevent: chat_turn\ndata: {"a":1}\n\n: ping\n\nid: 8\ndata: {"b"');
    expect(parsed.events).toEqual([{ id: "7", event: "chat_turn", data: '{"a":1}' }]);
    expect(parsed.rest).toBe('id: 8\ndata: {"b"');
    expect(parseSseEvents("id: 1\r\ndata: x\r\n\r\n").events).toEqual([{ id: "1", event: "message", data: "x" }]);
  });
});

describe("follow", () => {
  it("reconnects from the last id it applied, including events relayed before the handle", async () => {
    const opened: (string | undefined)[] = [];
    const seen: string[] = [];
    let n = 0;
    const open = vi.fn((last: string | undefined) => {
      opened.push(last);
      n += 1;
      const id = `s${n}`;
      if (n === 1) {
        // Relayed BEFORE the handle comes back: must be queued, not lost.
        emit({ stream_id: id, text: "id: 4\nevent: k\ndata: {}\n\n" });
        queueMicrotask(() => {
          emit({ stream_id: id, text: "id: 5\nevent: k\ndata: {}\n\n" });
          finish({ stream_id: id, error: "stream:dropped" });
        });
      }
      return Promise.resolve({ stream_id: id });
    });
    const errors: unknown[] = [];
    const sub = follow(open, (e) => seen.push(e.id ?? ""), {
      lastEventId: "3",
      onError: (e) => errors.push(e),
      sleep: () => Promise.resolve(),
    });
    await vi.waitFor(() => expect(open).toHaveBeenCalledTimes(2));
    sub.stop();
    expect(opened).toEqual(["3", "5"]);
    expect(seen).toEqual(["4", "5"]);
    expect(errors).toHaveLength(1);
  });

  it("backs off with jitter and a cap", () => {
    expect(reconnectDelayMs(1, () => 0)).toBe(250);
    expect(reconnectDelayMs(1, () => 1)).toBe(500);
    expect(reconnectDelayMs(30, () => 1)).toBe(15_000);
  });
});
