import { afterEach, describe, expect, it, vi } from "vitest";
import { parseSseFrame, subscribeSse, type SseEvent } from "@/lib/sse";
import { ApiError } from "@/lib/http";

const enc = new TextEncoder();

function response(chunks: string[], status = 200): Response {
  return {
    ok: status < 400, status, statusText: "X", text: async () => "",
    body: new ReadableStream<Uint8Array>({ start(c) { chunks.forEach((x) => c.enqueue(enc.encode(x))); c.close(); } }),
  } as unknown as Response;
}

afterEach(() => vi.unstubAllGlobals());

describe("parseSseFrame — id", () => {
  it("giữ trường id: của frame (seq) để nối lại", () => {
    expect(parseSseFrame('id: 42\nevent: map_item\ndata: {"a":1}')).toEqual({ event: "map_item", data: { a: 1 }, id: "42" });
  });
});

describe("subscribeSse", () => {
  it("mất kết nối ⇒ nối lại bằng GET + Last-Event-ID = id frame cuối đã nhận", async () => {
    const ctrl = new AbortController();
    const events: SseEvent[] = [];
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(response(['id: 1\nevent: map_item\ndata: {}\n\n', 'id: 2\nevent: map_item\ndata: {}\n\n']))
      .mockImplementationOnce(async () => {
        ctrl.abort();
        return response(['id: 3\nevent: run_result\ndata: {}\n\n']);
      });
    vi.stubGlobal("fetch", fetchMock);
    await subscribeSse("/runs/r1/events", { signal: ctrl.signal, maxDelayMs: 1, onEvent: (e) => events.push(e) });
    expect(fetchMock).toHaveBeenCalledTimes(2);
    const [, first] = fetchMock.mock.calls[0];
    const [, second] = fetchMock.mock.calls[1];
    expect(first.method).toBe("GET");
    expect(first.headers["Last-Event-ID"]).toBeUndefined();
    expect(second.headers["Last-Event-ID"]).toBe("2");
    expect(events.map((e) => e.id)).toEqual(["1", "2"]);
  });

  it("bắt đầu từ lastEventId cho trước; 404 ⇒ dừng hẳn (onFatal), không thử lại", async () => {
    const fetchMock = vi.fn().mockResolvedValue(response([], 404));
    vi.stubGlobal("fetch", fetchMock);
    const onFatal = vi.fn();
    await subscribeSse("/runs/r1/events", { signal: new AbortController().signal, lastEventId: "7", onFatal, onEvent: () => undefined });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock.mock.calls[0][1].headers["Last-Event-ID"]).toBe("7");
    expect(onFatal).toHaveBeenCalledWith(expect.any(ApiError));
  });
});
