/**
 * Màn chat của nhân viên khi chatbot tạm dừng (spec kb-doc-faq-lifecycle v2 R-41, R-40;
 * OQ-20 / TD-2169). Tách khỏi `KbChat.test.tsx` (đã chạm trần 800 dòng của file test).
 */
import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { KbChatPage } from "@/pages/KbChat";
import { kbApi, type KbChatRequest } from "@/lib/kbApi";
import { kbChatSwitchApi } from "@/lib/kbChatSwitchApi";
import type { SseEvent } from "@/lib/sse";
import type { KbConversationDetail, KbDone, KbMessage } from "@/lib/kbTypes";

vi.mock("@/lib/kbApi", () => ({
  kbApi: {
    chat: vi.fn(), listConversations: vi.fn(), getConversation: vi.fn(),
    myScopes: vi.fn(), sendFeedback: vi.fn(), documentSource: vi.fn(),
  },
}));
vi.mock("@/lib/kbChatSwitchApi", () => ({ kbChatSwitchApi: { getNotice: vi.fn() } }));

const CONVERSATION = "kbc_1";
const NOTICE = "Trợ lý hỏi đáp đang tạm dừng. Vui lòng liên hệ đầu mối bên dưới.";
const CONTACT = "Phòng Nhân sự · ext 1010";

function message(over: Partial<KbMessage>): KbMessage {
  return {
    id: "kbm_x", role: "assistant", content: "", citations: null, verdict: null, tier: null, intent: null,
    scope_id: null, scope_label: null, standalone_question: null, clarify_options: null,
    feedback: null, feedback_note: null, created_at: null, ...over,
  };
}
function conversation(messages: KbMessage[]): KbConversationDetail {
  return {
    id: CONVERSATION, title: "Hỏi phép", status: "active", scope: null,
    created_at: null, updated_at: null, messages, older_cursor: null, has_older: false,
  };
}
const pausedDone: KbDone = {
  reply: NOTICE, verdict: "paused", tier: "paused", intent: null, scope: null, scope_options: [],
  citations: [], contact: CONTACT, turn_id: "kbt_1", conversation_id: CONVERSATION, message_id: null,
  standalone_question: null, clarify_options: [], cards: [],
};

function renderChat(initial: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[initial]}>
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
  vi.mocked(kbApi.listConversations).mockResolvedValue({ conversations: [], next_cursor: null, has_more: false });
  vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([]));
  vi.mocked(kbApi.myScopes).mockResolvedValue({ scopes: [], departments: [], account_scope: null });
  vi.mocked(kbChatSwitchApi.getNotice).mockResolvedValue({ state: "on", message: NOTICE, contact: CONTACT });
});

describe("Chat nhân viên — chatbot tạm dừng", () => {
  it("công tắc tắt ⇒ đầu khung chat hiện thông báo + đầu mối", async () => {
    vi.mocked(kbChatSwitchApi.getNotice).mockResolvedValue({ state: "off", message: NOTICE, contact: CONTACT });
    renderChat("/kb-chat");
    expect(await screen.findByText(NOTICE)).toBeTruthy();
    expect(screen.getByText(`Liên hệ: ${CONTACT}`)).toBeTruthy();
  });

  it("công tắc bật ⇒ không có thông báo", async () => {
    renderChat("/kb-chat");
    await waitFor(() => expect(kbChatSwitchApi.getNotice).toHaveBeenCalled());
    expect(screen.queryByText(NOTICE)).toBeNull();
  });

  it("lượt bị tạm dừng: thông báo + đầu mối, không 👍/👎, không hiện hai lần khi transcript nạp lại", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([]));
    vi.mocked(kbApi.chat).mockImplementation(async (_body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      // Server lưu hàng transcript (verdict NULL, tier paused) trước khi gửi `done`.
      vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([
        message({ id: "kbm_q", role: "user", content: "Phép năm bao nhiêu ngày?" }),
        message({ id: "kbm_p", content: NOTICE, tier: "paused" }),
      ]));
      onEvent({ event: "done", data: pausedDone });
    });
    renderChat(`/kb-chat/${CONVERSATION}`);
    await waitFor(() => expect(kbApi.getConversation).toHaveBeenCalled());
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: "Phép năm bao nhiêu ngày?" } });
    fireEvent.keyDown(box, { key: "Enter" });

    expect(await screen.findByText("Chatbot tạm dừng")).toBeTruthy();
    // Lượt tạm được dọn khi transcript có hàng tạm dừng ⇒ đúng MỘT bản thông báo.
    await waitFor(() => expect(screen.getAllByText(NOTICE)).toHaveLength(1));
    expect(screen.queryByRole("button", { name: "Hữu ích" })).toBeNull();
    // Sau mỗi lượt, thông báo tạm dừng được đọc lại (công tắc có thể vừa đổi).
    await waitFor(() => expect(kbChatSwitchApi.getNotice).toHaveBeenCalledTimes(2));
  });

  it("trang transcript đã đầy (số tin không tăng) ⇒ lượt tạm vẫn được dọn theo id, không hiện 2 lần", async () => {
    const before = [
      message({ id: "kbm_q0", role: "user", content: "Câu cũ?" }),
      message({ id: "kbm_p0", content: NOTICE, tier: "paused" }),
    ];
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation(before));
    vi.mocked(kbApi.chat).mockImplementation(async (_body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      // Trang mới nhất cỡ cố định: tin cũ nhất rơi ra, số tin GIỮ NGUYÊN (2).
      vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([
        message({ id: "kbm_q1", role: "user", content: "Phép năm?" }),
        message({ id: "kbm_p1", content: NOTICE, tier: "paused" }),
      ]));
      onEvent({ event: "done", data: pausedDone });
    });
    renderChat(`/kb-chat/${CONVERSATION}`);
    expect(await screen.findByText(NOTICE)).toBeTruthy();
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: "Phép năm?" } });
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(kbApi.getConversation).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(screen.getAllByText(NOTICE)).toHaveLength(1));
  });

  it("lượt tạm dừng còn đang hiển thị (transcript chưa có hàng) ⇒ có đầu mối, không 👍/👎", async () => {
    vi.mocked(kbApi.chat).mockImplementation(async (_body: KbChatRequest, onEvent: (e: SseEvent) => void) => {
      onEvent({ event: "done", data: pausedDone });
    });
    renderChat(`/kb-chat/${CONVERSATION}`);
    await waitFor(() => expect(kbApi.getConversation).toHaveBeenCalled());
    const box = screen.getByLabelText("Câu hỏi của anh chị");
    fireEvent.change(box, { target: { value: "Phép năm?" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(await screen.findByText(CONTACT)).toBeTruthy();
    expect(screen.getAllByText(NOTICE)).toHaveLength(1);
    expect(screen.queryByRole("button", { name: "Hữu ích" })).toBeNull();
  });

  it("hội thoại mở lại có lượt tạm dừng ⇒ nhãn, không 👍/👎 (OQ-20)", async () => {
    vi.mocked(kbApi.getConversation).mockResolvedValue(conversation([
      message({ id: "kbm_q", role: "user", content: "Phép năm?" }),
      message({ id: "kbm_p", content: NOTICE, tier: "paused" }),
      message({ id: "kbm_q2", role: "user", content: "Thử việc?" }),
      message({ id: "kbm_a", content: "Có, 12 ngày.", verdict: "answered", tier: "T2" }),
    ]));
    renderChat(`/kb-chat/${CONVERSATION}`);
    expect(await screen.findByText(NOTICE)).toBeTruthy();
    expect(screen.getByText("Chatbot tạm dừng")).toBeTruthy();
    // Chỉ lượt trả lời thật có nút đánh giá.
    expect(screen.getAllByRole("button", { name: "Hữu ích" })).toHaveLength(1);
  });
});
