import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { EmbedApp } from "@/embed/EmbedApp";
import { createEmbedSession } from "@/embed/embedSession";
import { createHostBridge, type HostMessage } from "@/embed/hostBridge";
import { kbApi } from "@/lib/kbApi";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
    confirmFollow: vi.fn(), recheck: vi.fn(),
  },
}));
vi.mock("@/lib/kbChatSwitchApi", () => ({
  kbChatSwitchApi: { getNotice: vi.fn(async () => ({ state: "on", message: "", contact: "" })) },
}));

const TOKEN = "eyJhbGciOiJSUzI1NiJ9.payload-part.sig-part";

function makeBridge(online = true) {
  const sent: HostMessage[] = [];
  const bridge = createHostBridge({
    post: (m) => {
      if (!online) return false;
      sent.push(m);
      return true;
    },
    waitMs: 1_000,
  });
  return { bridge, sent };
}

function renderApp(
  bridge: ReturnType<typeof makeBridge>["bridge"],
  apiBaseOk = true,
  session?: ReturnType<typeof createEmbedSession>,
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <EmbedApp bridge={bridge} apiBaseOk={apiBaseOk} session={session} />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.listConversations).mockResolvedValue({ conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.getConversation).mockResolvedValue({
    id: "x", title: "", status: "active", scope: null, created_at: null, updated_at: null,
    messages: [], older_cursor: null, has_more: false, has_older: false,
  } as never);
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});
afterEach(() => {
  vi.useRealTimers();
});

describe("EmbedApp", () => {
  it("báo ready, hiện trạng thái kết nối, rồi dựng trang chat khi có token", async () => {
    const { bridge, sent } = makeBridge();
    renderApp(bridge);

    expect(sent).toEqual([{ type: "ready" }]);
    expect(screen.getByText("Đang kết nối…")).toBeTruthy();

    act(() => {
      bridge.receiveToken(TOKEN);
    });
    expect(await screen.findByRole("heading", { name: "Hỏi đáp quy định" })).toBeTruthy();
  });

  it("host không đưa token ⇒ lỗi rõ ràng + nút Thử lại báo ready lần nữa", async () => {
    vi.useFakeTimers();
    const { bridge, sent } = makeBridge();
    renderApp(bridge);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_001);
    });
    expect(screen.getByRole("alert").textContent).toContain("Không nhận được phiên đăng nhập");

    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(sent.filter((m) => m.type === "ready")).toHaveLength(2);
  });

  it("mở ngoài WebView (không có kênh host) ⇒ lỗi ngay, không chờ", async () => {
    const { bridge } = makeBridge(false);
    renderApp(bridge);
    expect((await screen.findByRole("alert")).textContent).toContain("Không nhận được phiên đăng nhập");
  });

  it("thiếu cấu hình địa chỉ máy chủ ⇒ báo lỗi cấu hình, KHÔNG báo ready", () => {
    const { bridge, sent } = makeBridge();
    renderApp(bridge, false);

    expect(screen.getByRole("alert").textContent).toContain("chưa được cấu hình");
    expect(sent).toEqual([]);
  });

  it("đang chat mà phiên hỏng ⇒ chuyển sang lỗi hết hạn", async () => {
    const { bridge } = makeBridge();
    renderApp(bridge);
    act(() => {
      bridge.receiveToken(TOKEN);
    });
    await screen.findByRole("heading", { name: "Hỏi đáp quy định" });

    act(() => {
      bridge.reportAuthFailed();
    });

    expect((await screen.findByRole("alert")).textContent).toContain("Phiên đăng nhập đã hết hạn");
  });

  it("nút Đóng ở màn lỗi gửi close cho app host", async () => {
    vi.useFakeTimers();
    const { bridge, sent } = makeBridge();
    renderApp(bridge);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1_001);
    });

    fireEvent.click(screen.getByRole("button", { name: "Đóng" }));

    expect(sent).toContainEqual({ type: "close" });
  });
});

describe("EmbedApp — đổi phiên SSO → Keycloak", () => {
  function withSession(response: Response) {
    const { bridge, sent } = makeBridge();
    const fetchMock = vi.fn<typeof fetch>().mockResolvedValue(response);
    const session = createEmbedSession({ base: "/api", bridge, fetch: fetchMock });
    return { bridge, sent, session, fetchMock };
  }
  const json = (status: number, body: unknown) =>
    new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

  it("đổi được token ⇒ dựng trang chat", async () => {
    const { bridge, session, fetchMock } = withSession(json(200, { access_token: "kc-token", expires_in: 300 }));
    renderApp(bridge, true, session);
    act(() => {
      bridge.receiveToken(TOKEN);
    });
    expect(await screen.findByRole("heading", { name: "Hỏi đáp quy định" })).toBeTruthy();
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });

  it.each(["client_not_allowed", "tenant_not_allowed"])("403 %s ⇒ lời 'app chưa được phép'", async (code) => {
    const { bridge, sent, session } = withSession(json(403, { error: code }));
    renderApp(bridge, true, session);
    act(() => {
      bridge.receiveToken(TOKEN);
    });
    expect((await screen.findByRole("alert")).textContent).toContain("chưa được phép dùng chat");
    expect(sent).toContainEqual({ type: "auth_failed" });
  });

  it("403 account_conflict ⇒ lời 'tài khoản xung đột'", async () => {
    const { bridge, session } = withSession(json(403, { error: "account_conflict" }));
    renderApp(bridge, true, session);
    act(() => {
      bridge.receiveToken(TOKEN);
    });
    expect((await screen.findByRole("alert")).textContent).toContain("xung đột");
  });

  it("503 ⇒ lời 'không nhận được phiên đăng nhập'", async () => {
    const { bridge, session } = withSession(json(503, { error: "embed_misconfigured" }));
    renderApp(bridge, true, session);
    act(() => {
      bridge.receiveToken(TOKEN);
    });
    expect((await screen.findByRole("alert")).textContent).toContain("Không nhận được phiên đăng nhập");
  });
});
