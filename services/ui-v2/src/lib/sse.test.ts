import { afterEach, describe, expect, it, vi } from "vitest";
import { parseSseFrame, streamSse, type SseEvent } from "@/lib/sse";

const enc = new TextEncoder();

/** Response giả — `streamSse` chỉ dùng ok/status/statusText/text()/body. */
function fakeResponse(body: ReadableStream<Uint8Array>, init: { ok?: boolean; status?: number } = {}): Response {
  return {
    ok: init.ok ?? true,
    status: init.status ?? 200,
    statusText: "OK",
    body,
    text: async () => "",
  } as unknown as Response;
}

function streamOf(chunks: string[]): ReadableStream<Uint8Array> {
  return new ReadableStream<Uint8Array>({
    start(c) {
      for (const chunk of chunks) c.enqueue(enc.encode(chunk));
      c.close();
    },
  });
}

async function collect(chunks: string[], signal?: AbortSignal): Promise<SseEvent[]> {
  vi.stubGlobal("fetch", vi.fn(async () => fakeResponse(streamOf(chunks))));
  const events: SseEvent[] = [];
  await streamSse("/kb/chat", { body: { message: "x" }, signal, onEvent: (e) => events.push(e) });
  return events;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("parseSseFrame", () => {
  it("gộp nhiều dòng data thành một JSON", () => {
    const frame = parseSseFrame('event: done\ndata: {"reply": "xin chào",\ndata:  "verdict": "answered"}');
    expect(frame?.event).toBe("done");
    expect(frame?.data).toEqual({ reply: "xin chào", verdict: "answered" });
  });

  it("bỏ qua dòng comment keep-alive", () => {
    expect(parseSseFrame(": keep-alive")).toBeNull();
  });

  it("giữ chuỗi thô khi data không phải JSON", () => {
    expect(parseSseFrame("event: delta\ndata: not-json")).toEqual({ event: "delta", data: "not-json" });
  });
});

describe("streamSse", () => {
  it("đọc nhiều frame, kể cả frame bị cắt ngang giữa hai chunk mạng", async () => {
    const events = await collect([
      'event: delta\ndata: {"text":"Theo "}\n\nevent: delta\nda',
      'ta: {"text":"quy định"}\n\n',
      'event: done\ndata: {"reply":"Theo quy định","verdict":"answered"}\n\n',
    ]);
    expect(events.map((e) => e.event)).toEqual(["delta", "delta", "done"]);
    expect(events.slice(0, 2).map((e) => (e.data as { text: string }).text)).toEqual(["Theo ", "quy định"]);
    expect((events[2].data as { verdict: string }).verdict).toBe("answered");
  });

  it("đọc được frame dùng CRLF và frame cuối không có dòng trống kết thúc", async () => {
    const events = await collect([
      'event: tool_call\r\ndata: {"name":"knowledge.search","summary_vi":"Tìm trong kho văn bản"}\r\n\r\n',
      'event: done\ndata: {"verdict":"abstained"}',
    ]);
    expect(events.map((e) => e.event)).toEqual(["tool_call", "done"]);
    expect((events[0].data as { summary_vi: string }).summary_vi).toBe("Tìm trong kho văn bản");
  });

  it("gửi POST kèm bearer + Accept text/event-stream", async () => {
    localStorage.setItem("agentops-v2.token", "tok_1");
    const fetchMock = vi.fn(async () => fakeResponse(streamOf(['event: done\ndata: {}\n\n'])));
    vi.stubGlobal("fetch", fetchMock);
    await streamSse("/kb/chat", { body: { message: "hỏi" }, onEvent: () => undefined });
    const [url, init] = fetchMock.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/kb/chat");
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>).Accept).toBe("text/event-stream");
    expect((init.headers as Record<string, string>).Authorization).toBe("Bearer tok_1");
    expect(init.body).toBe(JSON.stringify({ message: "hỏi" }));
    localStorage.removeItem("agentops-v2.token");
  });

  it("abort dừng sạch: không đẩy frame sau khi hủy và không ném lỗi", async () => {
    const controller = new AbortController();
    let push!: (s: string) => void;
    let close!: () => void;
    const body = new ReadableStream<Uint8Array>({
      start(c) {
        push = (s) => c.enqueue(enc.encode(s));
        close = () => c.close();
      },
    });
    vi.stubGlobal("fetch", vi.fn(async () => fakeResponse(body)));

    const events: SseEvent[] = [];
    const pending = streamSse("/kb/chat", {
      body: { message: "x" }, signal: controller.signal, onEvent: (e) => events.push(e),
    });

    push('event: delta\ndata: {"text":"A"}\n\n');
    await vi.waitFor(() => expect(events).toHaveLength(1));

    controller.abort();
    push('event: delta\ndata: {"text":"B"}\n\n');
    close();

    await expect(pending).resolves.toBeUndefined();
    expect(events.map((e) => (e.data as { text: string }).text)).toEqual(["A"]);
  });

  it("lỗi HTTP ném ApiError kèm status", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => fakeResponse(streamOf([]), { ok: false, status: 403 })));
    await expect(
      streamSse("/kb/chat", { body: {}, onEvent: () => undefined }),
    ).rejects.toMatchObject({ name: "ApiError", status: 403 });
  });
});
