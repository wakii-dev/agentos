import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi } from "@/lib/kbApi";
import { ApiError } from "@/lib/http";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
  },
}));

const EMPTY = { conversations: [], next_cursor: null, has_more: false };

function renderPage() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/kb-chat"]}>
        <Routes><Route path="/kb-chat" element={<KbChatPage />} /></Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

/** Lỗi tải lịch sử (5xx/mạng) ≠ danh sách rỗng (#1641): fail-loud + "Thử lại". */
describe("Hỏi đáp quy định — lỗi tải lịch sử hội thoại (#1641)", () => {
  it("API 503 ⇒ role=alert + Thử lại, KHÔNG nói 'Chưa có hội thoại nào'; Thử lại nạp lại được", async () => {
    vi.mocked(kbApi.listConversations)
      .mockRejectedValueOnce(new ApiError(503, "Service Unavailable", ""))
      .mockResolvedValue(EMPTY);
    renderPage();

    const alert = await screen.findByText("Không tải được lịch sử hội thoại.");
    expect(alert.getAttribute("role")).toBe("alert");
    expect(screen.queryByText("Chưa có hội thoại nào.")).toBeNull();
    // Ô soạn vẫn dùng được khi chỉ lịch sử lỗi.
    expect(screen.getByRole("button", { name: "Câu hỏi mới" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Thử tải lại hội thoại" }));
    await waitFor(() => expect(screen.getByText("Chưa có hội thoại nào.")).toBeTruthy());
    expect(screen.queryByText("Không tải được lịch sử hội thoại.")).toBeNull();
    expect(kbApi.listConversations).toHaveBeenCalledTimes(2);
  });

  it("lỗi mạng (không phải ApiError) cũng hiện lỗi, không hiện trạng thái rỗng", async () => {
    vi.mocked(kbApi.listConversations).mockRejectedValue(new TypeError("Failed to fetch"));
    renderPage();
    expect(await screen.findByText("Không tải được lịch sử hội thoại.")).toBeTruthy();
    expect(screen.queryByText("Chưa có hội thoại nào.")).toBeNull();
  });

  it("rỗng thật (200, 0 hội thoại) vẫn hiện 'Chưa có hội thoại nào', không có lỗi", async () => {
    vi.mocked(kbApi.listConversations).mockResolvedValue(EMPTY);
    renderPage();
    expect(await screen.findByText("Chưa có hội thoại nào.")).toBeTruthy();
    expect(screen.queryByText("Không tải được lịch sử hội thoại.")).toBeNull();
  });
});
