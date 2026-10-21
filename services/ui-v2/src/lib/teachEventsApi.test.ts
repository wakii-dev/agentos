/**
 * Hợp đồng SSE của sự kiện phiên dạy (`GET /teach/{id}/events`, handoff S1-F): frame
 * `id: <seq>` + `data: {seq, kind, at, door, payload}`; mở bằng `Last-Event-ID = seq` qua
 * `subscribeSse` (một cửa đọc stream, tự nối lại); 4xx ⇒ dừng hẳn. Đổi tên field ở BE mà
 * không sửa client ⇒ test đỏ.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/http";
import { subscribeSse } from "@/lib/sse";
import { parseTeachEvent, subscribeTeachEvents } from "@/lib/teachEventsApi";

vi.mock("@/lib/sse", () => ({ subscribeSse: vi.fn(async () => {}) }));

const frame = (seq: number, kind: string, payload: Record<string, unknown> = {}) => ({
  event: kind, id: String(seq), data: { seq, kind, at: "2026-10-22T00:00:00Z", door: "cowork", payload },
});

describe("parseTeachEvent", () => {
  it("đọc đúng các field của hợp đồng", () => {
    expect(parseTeachEvent(frame(3, "draft_patch", { draft_version: 7 }))).toEqual({
      seq: 3, kind: "draft_patch", at: "2026-10-22T00:00:00Z", door: "cowork", payload: { draft_version: 7 },
    });
  });

  it("kind lạ / thiếu seq ⇒ bỏ (không bịa sự kiện)", () => {
    expect(parseTeachEvent(frame(3, "something_else"))).toBeNull();
    expect(parseTeachEvent({ event: "chat_turn", data: { kind: "chat_turn" } })).toBeNull();
    expect(parseTeachEvent({ event: "message", data: "ping" })).toBeNull();
  });
});

describe("subscribeTeachEvents", () => {
  beforeEach(() => {
    vi.mocked(subscribeSse).mockClear();
  });

  it("mở đúng đường với Last-Event-ID = seq bắt đầu, chỉ chuyển sự kiện hợp lệ", () => {
    const seen: number[] = [];
    subscribeTeachEvents("ts 1", { fromSeq: 7, onEvent: (e) => seen.push(e.seq) });
    const [path, opts] = vi.mocked(subscribeSse).mock.calls[0];
    expect(path).toBe("/teach/ts%201/events");
    expect(opts.lastEventId).toBe("7");
    opts.onEvent(frame(8, "chat_turn", { turn_id: "t", role: "user", content: "a" }));
    opts.onEvent({ event: "message", data: "ping" });
    expect(seen).toEqual([8]);
  });

  it("4xx ⇒ báo dừng hẳn; hàm dừng ⇒ huỷ stream", () => {
    const closed = vi.fn();
    const stop = subscribeTeachEvents("ts_1", { fromSeq: 0, onEvent: () => {}, onClosed: closed });
    const [, opts] = vi.mocked(subscribeSse).mock.calls[0];
    opts.onFatal?.(new ApiError(404, "Not Found", ""));
    expect(closed).toHaveBeenCalledWith("http_404");
    expect(opts.signal.aborted).toBe(false);
    stop();
    expect(opts.signal.aborted).toBe(true);
  });
});
