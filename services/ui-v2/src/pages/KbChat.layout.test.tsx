import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi } from "@/lib/kbApi";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
  },
}));

const LONG_TITLE =
  "Kiểm thử giao diện: hội thoại tổng hợp về quy định nội bộ với tiêu đề dài để kiểm tra bố cục mobile";

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.mocked(kbApi.listConversations).mockResolvedValue({
    conversations: [{
      id: "kbc_long", title: LONG_TITLE, scope_id: null, status: "active",
      created_at: null, updated_at: "2026-10-10T09:00:00+07:00",
      scope_label: null, message_count: 2,
    }],
    next_cursor: null, has_more: false,
  });
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

/**
 * jsdom không có layout nên không đo được độ rộng; khẳng định các class chặn
 * min-content của tiêu đề dài kéo cột grid vượt viewport mobile (#1637).
 */
describe("Hỏi đáp quy định — bố cục mobile (#1637)", () => {
  it("grid ngoài có cột mobile minmax(0,1fr) và cột lịch sử min-w-0", async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={["/kb-chat"]}>
          <Routes><Route path="/kb-chat" element={<KbChatPage />} /></Routes>
        </MemoryRouter>
      </QueryClientProvider>,
    );
    const title = await screen.findByText(LONG_TITLE);
    const aside = title.closest("aside") as HTMLElement;
    const grid = aside.parentElement as HTMLElement;
    expect(grid.className).toContain("lg:grid-cols-[16rem_minmax(0,1fr)]");
    expect(grid.className).toContain("grid-cols-[minmax(0,1fr)]");
    expect(aside.className).toContain("min-w-0");
    expect(title.className).toContain("line-clamp-2");
    expect(title.className).toContain("break-words");
    expect(title.className).not.toContain("truncate");
    expect(title.parentElement?.className).toContain("min-w-0");
    expect(title.closest("li")?.className).toContain("min-w-0");
  });
});
