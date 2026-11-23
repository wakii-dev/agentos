import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi } from "@/lib/kbApi";
import { KB_HISTORY_HIDDEN_KEY } from "@/lib/shellLayout";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
  },
}));

const TITLE = "Công tác phí đi tỉnh";

function Where() {
  return <span data-testid="where">{useLocation().pathname}</span>;
}

function renderPage(path = "/kb-chat/kbc_1") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <Where />
        <Routes>
          <Route path="/kb-chat" element={<KbChatPage />} />
          <Route path="/kb-chat/:conversationId" element={<KbChatPage />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  localStorage.clear();
  vi.mocked(kbApi.listConversations).mockResolvedValue({
    conversations: [{
      id: "kbc_1", title: TITLE, scope_id: null, status: "active",
      created_at: null, updated_at: "2026-10-10T09:00:00+07:00",
      scope_label: null, message_count: 2,
    }],
    next_cursor: null, has_more: false,
  });
  vi.mocked(kbApi.getConversation).mockResolvedValue({
    conversation: {
      id: "kbc_1", title: TITLE, scope_id: null, status: "active",
      created_at: null, updated_at: "2026-10-10T09:00:00+07:00",
      scope_label: null, message_count: 0,
    },
    messages: [], next_cursor: null, has_more: false,
  } as never);
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

/** Cùng MỘT cờ, cùng hai nút ở mọi độ rộng (OQ-1 phương án A): chạy với matchMedia false và true. */
describe.each([false, true])("Hỏi đáp quy định — ẩn/hiện lịch sử (matchMedia=%s)", (matches) => {
  beforeEach(() => {
    vi.stubGlobal("matchMedia", (query: string) => ({
      matches, media: query, onchange: null,
      addEventListener: vi.fn(), removeEventListener: vi.fn(),
      addListener: vi.fn(), removeListener: vi.fn(), dispatchEvent: vi.fn(),
    }));
  });

  it("mặc định hiện: có danh sách, lưới có cột 16rem, chưa có hàng nút Lịch sử", async () => {
    renderPage();

    const aside = (await screen.findByText(TITLE, { selector: "span" })).closest("aside") as HTMLElement;
    expect(aside.parentElement?.className).toContain("lg:grid-cols-[16rem_minmax(0,1fr)]");
    expect(screen.queryByRole("button", { name: "Lịch sử" })).toBeNull();
  });

  it("bấm 'Ẩn lịch sử hội thoại' ⇒ danh sách biến mất, lưới một cột, hàng nút là con đầu của cột nội dung, cờ được lưu", async () => {
    renderPage();
    await screen.findByText(TITLE, { selector: "span" });

    fireEvent.click(screen.getByRole("button", { name: "Ẩn lịch sử hội thoại" }));

    expect(screen.queryByRole("complementary", { name: "Hội thoại của bạn" })).toBeNull();
    expect(screen.queryByLabelText("Tìm hội thoại")).toBeNull();
    const show = screen.getByRole("button", { name: "Lịch sử" });
    expect(show.getAttribute("aria-expanded")).toBe("false");
    const bar = show.parentElement as HTMLElement;
    expect(bar.className).toContain("flex");
    expect(bar.className).toContain("gap-2");
    expect(screen.getByRole("button", { name: "Câu hỏi mới" }).parentElement).toBe(bar);
    const section = bar.parentElement as HTMLElement;
    expect(section.firstElementChild).toBe(bar);
    const gridEl = section.parentElement as HTMLElement;
    expect(gridEl.className).toContain("grid-cols-[minmax(0,1fr)]");
    expect(gridEl.className).not.toContain("16rem");
    expect(localStorage.getItem(KB_HISTORY_HIDDEN_KEY)).toBe("1");
  });

  it("đã lưu 'ẩn' ⇒ tải lại vẫn ẩn; bấm 'Lịch sử' ⇒ hiện lại và lưu '0'", async () => {
    localStorage.setItem(KB_HISTORY_HIDDEN_KEY, "1");
    renderPage();

    fireEvent.click(await screen.findByRole("button", { name: "Lịch sử" }));

    const aside = (await screen.findByText(TITLE, { selector: "span" })).closest("aside") as HTMLElement;
    expect(aside.parentElement?.className).toContain("lg:grid-cols-[16rem_minmax(0,1fr)]");
    expect(screen.queryByRole("button", { name: "Lịch sử" })).toBeNull();
    expect(localStorage.getItem(KB_HISTORY_HIDDEN_KEY)).toBe("0");
  });

  it("focus theo nút đối ứng khi người dùng bật/tắt (nút vừa bấm biến mất), không cướp focus lúc tải trang", async () => {
    localStorage.setItem(KB_HISTORY_HIDDEN_KEY, "1");
    renderPage();
    const show = await screen.findByRole("button", { name: "Lịch sử" });
    expect(document.activeElement).not.toBe(show);
    fireEvent.click(show);
    const hide = await screen.findByRole("button", { name: "Ẩn lịch sử hội thoại" });
    expect(document.activeElement).toBe(hide);
    fireEvent.click(hide);
    expect(document.activeElement).toBe(await screen.findByRole("button", { name: "Lịch sử" }));
  });
  it("'Câu hỏi mới' khi ẩn ⇒ điều hướng /kb-chat", async () => {
    localStorage.setItem(KB_HISTORY_HIDDEN_KEY, "1");
    renderPage("/kb-chat/kbc_1");
    expect(screen.getByTestId("where").textContent).toBe("/kb-chat/kbc_1");

    fireEvent.click(await screen.findByRole("button", { name: "Câu hỏi mới" }));

    expect(screen.getByTestId("where").textContent).toBe("/kb-chat");
  });
});
