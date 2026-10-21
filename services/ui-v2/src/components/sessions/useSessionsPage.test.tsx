/**
 * TD-0148 — màn chụp phiên mở WS bằng **vé ngắn hạn** (`POST /v2/sessions/{id}/browser-ticket`),
 * không bao giờ bằng token đăng nhập trên URL. Vé hỏng ⇒ báo lỗi, KHÔNG mở WS.
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter } from "react-router-dom";
import { type ReactNode } from "react";
import { api } from "@/lib/api";
import type { SessionItem, StartSessionResponse } from "@/lib/types";
import { useSessionsPage } from "./useSessionsPage";

vi.mock("@/lib/api", () => ({
  api: {
    listSessions: vi.fn(async () => []),
    portalCatalog: vi.fn(async () => []),
    sessionBrowserTicket: vi.fn(),
    startSession: vi.fn(),
  },
}));

function wrapper({ children }: { children: ReactNode }) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return (
    <MemoryRouter>
      <QueryClientProvider client={qc}>{children}</QueryClientProvider>
    </MemoryRouter>
  );
}

const started = {
  session_id: "sess_1",
  name: "n",
  target_url: "https://portal.example.vn",
  browser_ws_url: "/v2/sessions/sess_1/browser?token=jwt.leak",
} as unknown as StartSessionResponse;

describe("useSessionsPage — WS chụp phiên dùng vé (TD-0148)", () => {
  beforeEach(() => vi.clearAllMocks());

  it("phiên mới: mint vé rồi mở WS bằng ?ticket=, không token", async () => {
    vi.mocked(api.sessionBrowserTicket).mockResolvedValue({ ticket: "tk-1", expires_in: 60 });
    const { result } = renderHook(() => useSessionsPage(), { wrapper });
    await act(async () => { await result.current.onStarted(started); });
    expect(api.sessionBrowserTicket).toHaveBeenCalledWith("sess_1");
    expect(result.current.capture?.wsUrl).toMatch(/\/v2\/sessions\/sess_1\/browser\?ticket=tk-1$/);
    expect(result.current.capture?.wsUrl).not.toContain("token");
  });

  it("vé lỗi ⇒ báo lỗi rõ, KHÔNG mở WS (không rơi về token)", async () => {
    vi.mocked(api.sessionBrowserTicket).mockRejectedValue(new Error("503"));
    const { result } = renderHook(() => useSessionsPage(), { wrapper });
    await act(async () => { await result.current.onStarted(started); });
    expect(result.current.capture).toBeNull();
    expect(result.current.captureError).toBeTruthy();
  });

  it("đăng nhập lại: cũng mở WS bằng vé của phiên MỚI", async () => {
    vi.mocked(api.startSession).mockResolvedValue({ ...started, session_id: "sess_2",
      browser_ws_url: "/v2/sessions/sess_2/browser" } as StartSessionResponse);
    vi.mocked(api.sessionBrowserTicket).mockResolvedValue({ ticket: "tk-2", expires_in: 60 });
    const { result } = renderHook(() => useSessionsPage(), { wrapper });
    const old = { session_id: "sess_old", name: "o", target_url: "https://p.vn" } as SessionItem;
    await act(async () => { await result.current.onReLogin(old); });
    expect(api.sessionBrowserTicket).toHaveBeenCalledWith("sess_2");
    expect(result.current.capture?.wsUrl).toMatch(/\?ticket=tk-2$/);
  });
});
