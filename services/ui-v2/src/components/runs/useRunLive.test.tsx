import { describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { useRunLive } from "@/components/runs/useRunLive";
import { subscribeSse, type SseSubscribeOptions, type SseEvent } from "@/lib/sse";

vi.mock("@/lib/sse", () => ({ subscribeSse: vi.fn(() => new Promise<void>(() => undefined)) }));

const frame = (id: number, event: string, data: Record<string, unknown>): SseEvent =>
  ({ id: String(id), event, data: { event, data, ts: "2026-10-22T00:00:00Z" } });

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

describe("useRunLive (R-16)", () => {
  it("UI-2: mở trang / F5 ⇒ kết nối đầu đọc từ đầu lượt (Last-Event-ID 0) ⇒ ô chờ đăng nhập đã phát vẫn hiện", () => {
    const { result } = renderHook(() => useRunLive("run_1", true), { wrapper });
    const opts = vi.mocked(subscribeSse).mock.calls[0][1] as SseSubscribeOptions;
    expect(vi.mocked(subscribeSse).mock.calls[0][0]).toBe("/runs/run_1/events");
    expect(opts.lastEventId).toBe("0");
    act(() => {
      opts.onConnection?.("open");
      opts.onEvent(frame(5, "awaiting_login", { step_id: "s", origin: "https://p.example", profile_mode: "default", job_id: "j" }));
    });
    expect(result.current.live.waits).toHaveLength(1);
  });

  it("UI-1: nối lại (kỳ mới) ⇒ frame có id nhỏ hơn id cũ vẫn được áp", () => {
    vi.mocked(subscribeSse).mockClear();
    const { result } = renderHook(() => useRunLive("run_2", true), { wrapper });
    const opts = vi.mocked(subscribeSse).mock.calls[0][1] as SseSubscribeOptions;
    act(() => {
      opts.onConnection?.("open");
      opts.onEvent(frame(57, "map_item", { step_id: "m", index: 0, total: 2, status: "running" }));
      opts.onConnection?.("retrying");
      opts.onConnection?.("open");
      opts.onEvent(frame(3, "map_item", { step_id: "m", index: 1, total: 2, status: "ok" }));
    });
    expect(result.current.live.maps.m.items[1].status).toBe("ok");
    expect(result.current.connection).toBe("open");
  });
});
